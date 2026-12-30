-- Three roles. rag_owner (whoever runs this) owns the tables. rag_app serves people and is bound by
-- every policy below. rag_worker ingests documents and never answers a request.
CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE users (
    id          text PRIMARY KEY,
    name        text NOT NULL,
    title       text NOT NULL,
    groups      text[] NOT NULL,
    is_admin    boolean NOT NULL DEFAULT false,
    sort        integer NOT NULL DEFAULT 0
);

-- ---------------------------------------------------------------- documents

CREATE TABLE documents (
    id              text PRIMARY KEY,
    source          text NOT NULL,
    title           text NOT NULL,
    url             text NOT NULL DEFAULT '',
    groups          text[] NOT NULL CHECK (cardinality(groups) > 0),
    effective_from  date NOT NULL,
    effective_to    date,
    sha256          text NOT NULL,
    body            text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    UNIQUE (source, effective_from),
    CHECK (effective_to IS NULL OR effective_to > effective_from)
);
CREATE UNIQUE INDEX one_current_version ON documents (source) WHERE effective_to IS NULL;

CREATE TABLE chunks (
    id              text PRIMARY KEY,
    document_id     text NOT NULL REFERENCES documents ON DELETE CASCADE,
    ordinal         integer NOT NULL,
    kind            text NOT NULL CHECK (kind IN ('text', 'table')),
    heading         text NOT NULL,
    body            text NOT NULL,
    start_char      integer NOT NULL,
    end_char        integer NOT NULL,
    n_terms         integer NOT NULL,
    embedding       halfvec(512),
    -- Copied from the document by the trigger below, so a policy never needs a join.
    groups          text[] NOT NULL,
    effective_from  date NOT NULL,
    effective_to    date,
    UNIQUE (document_id, ordinal)
);
CREATE INDEX chunks_embedding ON chunks USING hnsw (embedding halfvec_cosine_ops);
CREATE INDEX chunks_current ON chunks (document_id) WHERE effective_to IS NULL;

-- One row per word per chunk, which is what BM25 needs. It is also the only keyword index Postgres can
-- use here: under row-level security `tsvector @@ tsquery` is not "leakproof", so a GIN index on it is
-- skipped and every row is read. Plain text equality is leakproof, so this index is used. See architecture.md.
CREATE TABLE chunk_terms (
    lexeme          text NOT NULL,
    chunk_id        text NOT NULL REFERENCES chunks ON DELETE CASCADE,
    tf              smallint NOT NULL,
    groups          text[] NOT NULL,
    PRIMARY KEY (lexeme, chunk_id)
);
CREATE INDEX chunk_terms_chunk ON chunk_terms (chunk_id);

-- A child row always carries its document's groups and dates, whatever the writer sent.
CREATE FUNCTION inherit_from_document() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    SELECT d.groups, d.effective_from, d.effective_to
      INTO STRICT NEW.groups, NEW.effective_from, NEW.effective_to
      FROM documents d WHERE d.id = NEW.document_id;
    RETURN NEW;
END $$;
CREATE TRIGGER chunks_inherit BEFORE INSERT OR UPDATE OF groups, document_id ON chunks
    FOR EACH ROW EXECUTE FUNCTION inherit_from_document();

CREATE FUNCTION inherit_from_chunk() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    SELECT c.groups INTO STRICT NEW.groups FROM chunks c WHERE c.id = NEW.chunk_id;
    RETURN NEW;
END $$;
CREATE TRIGGER terms_inherit BEFORE INSERT OR UPDATE OF groups, chunk_id ON chunk_terms
    FOR EACH ROW EXECUTE FUNCTION inherit_from_chunk();

-- Changing a document's groups or dates reaches every row derived from it, in the same transaction.
CREATE FUNCTION push_to_children() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE chunks SET groups = NEW.groups WHERE document_id = NEW.id;
    IF NEW.groups IS DISTINCT FROM OLD.groups THEN
        UPDATE chunk_terms t SET groups = NEW.groups FROM chunks c
         WHERE c.document_id = NEW.id AND t.chunk_id = c.id;
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER documents_push AFTER UPDATE OF groups, effective_from, effective_to ON documents
    FOR EACH ROW EXECUTE FUNCTION push_to_children();

-- Which set of bundled pages has been loaded, by its hash. Counting pages would not do: one that the admin
-- removed would come back at the next start.
CREATE TABLE loaded_corpora (
    sha256          text PRIMARY KEY,
    loaded_at       timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- runs (one answered question each)

CREATE TABLE runs (
    id              uuid PRIMARY KEY,
    user_id         text NOT NULL REFERENCES users,
    question        text NOT NULL,
    mode            text NOT NULL,
    model           text NOT NULL,
    status          text NOT NULL,
    recorded        boolean NOT NULL DEFAULT false,
    answer          jsonb,
    -- Every chunk the run read, so the policy on this table can check them.
    chunk_ids       text[] NOT NULL DEFAULT '{}',
    input_tokens    integer NOT NULL DEFAULT 0,
    output_tokens   integer NOT NULL DEFAULT 0,
    cost_usd        numeric(12, 6) NOT NULL DEFAULT 0,
    latency_ms      integer NOT NULL DEFAULT 0,
    created_at      timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX runs_by_user ON runs (user_id, created_at DESC);

-- Steps hold chunk ids and numbers, never document text. Text is read again under the viewer's own access.
CREATE TABLE run_steps (
    run_id          uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    n               integer NOT NULL,
    kind            text NOT NULL,
    name            text NOT NULL,
    input           jsonb NOT NULL DEFAULT '{}',
    output          jsonb NOT NULL DEFAULT '{}',
    started_ms      integer NOT NULL,
    duration_ms     integer NOT NULL,
    input_tokens    integer NOT NULL DEFAULT 0,
    output_tokens   integer NOT NULL DEFAULT 0,
    cost_usd        numeric(12, 6) NOT NULL DEFAULT 0,
    PRIMARY KEY (run_id, n)
);

-- ---------------------------------------------------------------- jobs, limits, spending

CREATE TABLE jobs (
    id              uuid PRIMARY KEY,
    payload         jsonb NOT NULL,
    label           text NOT NULL,
    status          text NOT NULL DEFAULT 'queued' CHECK (status IN ('queued', 'running', 'done', 'failed')),
    stage           text NOT NULL DEFAULT '',
    attempts        integer NOT NULL DEFAULT 0,
    max_attempts    integer NOT NULL DEFAULT 3,
    worker          text,
    lease_until     timestamptz,
    error           text,
    result          jsonb,
    created_by      text NOT NULL,
    created_at      timestamptz NOT NULL DEFAULT now(),
    finished_at     timestamptz
);
CREATE INDEX jobs_waiting ON jobs (created_at) WHERE status IN ('queued', 'running');

CREATE TABLE spend (
    day             date PRIMARY KEY,
    spent_usd       numeric(12, 6) NOT NULL DEFAULT 0,
    reserved_usd    numeric(12, 6) NOT NULL DEFAULT 0
);

CREATE TABLE request_counts (
    caller          text NOT NULL,
    window_start    timestamptz NOT NULL,
    n               integer NOT NULL,
    PRIMARY KEY (caller, window_start)
);

-- ---------------------------------------------------------------- who may see what

-- The app says WHO is asking, never which groups they hold. The groups come from the users table,
-- through functions the app cannot change. No user set means NULL, and NULL lets nothing through.
CREATE FUNCTION current_user_id() RETURNS text LANGUAGE sql STABLE AS
    $$ SELECT nullif(current_setting('app.user_id', true), '') $$;
-- The admin also holds 'admin', the group of old versions that nobody else may open. See close_history below.
CREATE FUNCTION current_user_groups() RETURNS text[] LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
    $$ SELECT CASE WHEN is_admin THEN groups || '{admin}' ELSE groups END
         FROM users WHERE id = nullif(current_setting('app.user_id', true), '') $$;
CREATE FUNCTION current_user_is_admin() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
    $$ SELECT coalesce((SELECT is_admin FROM users WHERE id = nullif(current_setting('app.user_id', true), '')), false) $$;
-- An older version is open only to people who may open the one after it, from the day that one starts. This only ever
-- takes access away: opening a page to more people does not open what it used to say. The worker calls it when a page is
-- saved. The app calls it before its first read of a day, for versions that were added ahead of time.
CREATE FUNCTION close_history(today date, only_source text DEFAULT NULL) RETURNS integer
    LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS $$
DECLARE
    page record;
    current_source text;
    newer text[];
    allowed text[];
    closed integer := 0;
BEGIN
    FOR page IN SELECT id, source, groups FROM documents
                 WHERE effective_from <= today AND (only_source IS NULL OR source = only_source)
                 ORDER BY source, effective_from DESC
    LOOP
        allowed := CASE
            WHEN page.source IS DISTINCT FROM current_source OR 'everyone' = ANY (newer) THEN page.groups
            WHEN 'everyone' = ANY (page.groups) THEN newer
            ELSE coalesce(nullif(ARRAY(SELECT g FROM unnest(page.groups) AS g WHERE g = ANY (newer)), '{}'), '{admin}')
        END;
        IF allowed <> page.groups THEN
            UPDATE documents SET groups = allowed WHERE id = page.id;
            closed := closed + 1;
        END IF;
        current_source := page.source;
        newer := allowed;
    END LOOP;
    RETURN closed;
END $$;
-- How many current pages each group has. Numbers only: the demo draws the pages a person can't open as blanks.
CREATE FUNCTION pages_per_group() RETURNS TABLE (name text, pages bigint)
    LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
    $$ SELECT g, count(*) FROM documents, unnest(groups) AS g WHERE effective_to IS NULL GROUP BY g $$;

ALTER TABLE documents       ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks          ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk_terms     ENABLE ROW LEVEL SECURITY;
ALTER TABLE runs            ENABLE ROW LEVEL SECURITY;
ALTER TABLE run_steps       ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs            ENABLE ROW LEVEL SECURITY;

CREATE POLICY read_documents ON documents       FOR SELECT TO rag_app USING (groups && (SELECT current_user_groups()));
CREATE POLICY read_chunks    ON chunks          FOR SELECT TO rag_app USING (groups && (SELECT current_user_groups()));
CREATE POLICY read_terms     ON chunk_terms     FOR SELECT TO rag_app USING (groups && (SELECT current_user_groups()));

-- A run repeats text from the chunks it read. If the viewer has since lost access to any one of them,
-- the run disappears too. The inner query on chunks is itself bound by the chunk policy.
CREATE POLICY own_runs       ON runs FOR SELECT TO rag_app
    USING ((user_id = (SELECT current_user_id()) OR (SELECT current_user_is_admin()))
           AND NOT EXISTS (SELECT 1 FROM unnest(chunk_ids) AS used(id)
                            WHERE NOT EXISTS (SELECT 1 FROM chunks c WHERE c.id = used.id)));
CREATE POLICY write_own_runs ON runs FOR INSERT TO rag_app WITH CHECK (user_id = (SELECT current_user_id()));
CREATE POLICY own_steps      ON run_steps FOR SELECT TO rag_app USING (EXISTS (SELECT 1 FROM runs r WHERE r.id = run_id));
CREATE POLICY write_steps    ON run_steps FOR INSERT TO rag_app
    WITH CHECK (EXISTS (SELECT 1 FROM runs r WHERE r.id = run_id AND r.user_id = (SELECT current_user_id())));

CREATE POLICY admin_jobs     ON jobs FOR SELECT TO rag_app USING ((SELECT current_user_is_admin()));
CREATE POLICY admin_add_jobs ON jobs FOR INSERT TO rag_app WITH CHECK ((SELECT current_user_is_admin()));

CREATE POLICY worker_documents ON documents       TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_chunks    ON chunks          TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_terms     ON chunk_terms     TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_jobs      ON jobs            TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_runs      ON runs            TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_steps     ON run_steps       TO rag_worker USING (true) WITH CHECK (true);

GRANT USAGE ON SCHEMA public TO rag_app, rag_worker;
GRANT SELECT ON users, documents, chunks, chunk_terms TO rag_app;
GRANT SELECT, INSERT ON runs, run_steps, jobs TO rag_app;
GRANT SELECT, INSERT, UPDATE ON spend, request_counts TO rag_app, rag_worker;
GRANT DELETE ON request_counts TO rag_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON documents, chunks, chunk_terms, jobs, users TO rag_worker;
GRANT SELECT, INSERT, DELETE ON runs, run_steps TO rag_worker;
REVOKE ALL ON FUNCTION current_user_groups(), current_user_is_admin(), close_history(date, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION close_history(date, text) TO rag_app, rag_worker;
GRANT EXECUTE ON FUNCTION current_user_groups(), current_user_is_admin() TO rag_app;
