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
    ts              tsvector GENERATED ALWAYS AS (to_tsvector('english', heading || ' ' || body)) STORED,
    -- Copied from the document by the trigger below, so a policy never needs a join.
    groups          text[] NOT NULL,
    effective_from  date NOT NULL,
    effective_to    date,
    UNIQUE (document_id, ordinal)
);
CREATE INDEX chunks_embedding ON chunks USING hnsw (embedding halfvec_cosine_ops);
CREATE INDEX chunks_ts ON chunks USING gin (ts);
CREATE INDEX chunks_current ON chunks (document_id) WHERE effective_to IS NULL;

-- One row per word per chunk, which is what BM25 needs. It is a table of its own because of a rule
-- in Postgres: under row-level security, `ts @@ query` is not "leakproof", so its GIN index cannot
-- be used. Plain text equality is leakproof, so this index can. See architecture.md.
CREATE TABLE chunk_terms (
    lexeme          text NOT NULL,
    chunk_id        text NOT NULL REFERENCES chunks ON DELETE CASCADE,
    tf              smallint NOT NULL,
    groups          text[] NOT NULL,
    PRIMARY KEY (lexeme, chunk_id)
);
CREATE INDEX chunk_terms_chunk ON chunk_terms (chunk_id);

CREATE TABLE chunk_questions (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    chunk_id        text NOT NULL REFERENCES chunks ON DELETE CASCADE,
    question        text NOT NULL,
    embedding       halfvec(512) NOT NULL,
    groups          text[] NOT NULL
);
CREATE INDEX chunk_questions_embedding ON chunk_questions USING hnsw (embedding halfvec_cosine_ops);
CREATE INDEX chunk_questions_chunk ON chunk_questions (chunk_id);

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
CREATE TRIGGER questions_inherit BEFORE INSERT OR UPDATE OF groups, chunk_id ON chunk_questions
    FOR EACH ROW EXECUTE FUNCTION inherit_from_chunk();

-- Changing a document's groups or dates reaches every row derived from it, in the same transaction.
CREATE FUNCTION push_to_children() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    UPDATE chunks SET groups = NEW.groups WHERE document_id = NEW.id;
    IF NEW.groups IS DISTINCT FROM OLD.groups THEN
        UPDATE chunk_terms t SET groups = NEW.groups FROM chunks c
         WHERE c.document_id = NEW.id AND t.chunk_id = c.id;
        UPDATE chunk_questions q SET groups = NEW.groups FROM chunks c
         WHERE c.document_id = NEW.id AND q.chunk_id = c.id;
    END IF;
    RETURN NULL;
END $$;
CREATE TRIGGER documents_push AFTER UPDATE OF groups, effective_from, effective_to ON documents
    FOR EACH ROW EXECUTE FUNCTION push_to_children();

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
CREATE FUNCTION current_user_groups() RETURNS text[] LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
    $$ SELECT groups FROM users WHERE id = nullif(current_setting('app.user_id', true), '') $$;
CREATE FUNCTION current_user_is_admin() RETURNS boolean LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
    $$ SELECT coalesce((SELECT is_admin FROM users WHERE id = nullif(current_setting('app.user_id', true), '')), false) $$;

ALTER TABLE documents       ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunks          ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk_terms     ENABLE ROW LEVEL SECURITY;
ALTER TABLE chunk_questions ENABLE ROW LEVEL SECURITY;
ALTER TABLE runs            ENABLE ROW LEVEL SECURITY;
ALTER TABLE run_steps       ENABLE ROW LEVEL SECURITY;
ALTER TABLE jobs            ENABLE ROW LEVEL SECURITY;

CREATE POLICY read_documents ON documents       FOR SELECT TO rag_app USING (groups && (SELECT current_user_groups()));
CREATE POLICY read_chunks    ON chunks          FOR SELECT TO rag_app USING (groups && (SELECT current_user_groups()));
CREATE POLICY read_terms     ON chunk_terms     FOR SELECT TO rag_app USING (groups && (SELECT current_user_groups()));
CREATE POLICY read_questions ON chunk_questions FOR SELECT TO rag_app USING (groups && (SELECT current_user_groups()));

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
CREATE POLICY worker_questions ON chunk_questions TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_jobs      ON jobs            TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_runs      ON runs            TO rag_worker USING (true) WITH CHECK (true);
CREATE POLICY worker_steps     ON run_steps       TO rag_worker USING (true) WITH CHECK (true);

GRANT USAGE ON SCHEMA public TO rag_app, rag_worker;
GRANT SELECT ON users, documents, chunks, chunk_terms, chunk_questions TO rag_app;
GRANT SELECT, INSERT ON runs, run_steps, jobs TO rag_app;
GRANT SELECT, INSERT, UPDATE ON spend, request_counts TO rag_app, rag_worker;
GRANT DELETE ON request_counts TO rag_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON documents, chunks, chunk_terms, chunk_questions, jobs, users TO rag_worker;
GRANT SELECT, INSERT, DELETE ON runs, run_steps TO rag_worker;
REVOKE ALL ON FUNCTION current_user_groups(), current_user_is_admin() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION current_user_groups(), current_user_is_admin() TO rag_app;
