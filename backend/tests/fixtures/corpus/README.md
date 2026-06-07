# Corpus Fixtures

This directory contains the synthetic markdown corpus used for end-to-end testing and validation of the RAG system.

## Files

### `hr_policy.md`
Canonical HR policy document containing a multi-state parental leave markdown table. Used to test table preservation during ingestion and retrieval of structured data (California 16 weeks, Texas 12 weeks, New York 12 weeks, Florida 8 weeks).

### `refund_policy_v1.md`
Finance department refund policy with a 30-day refund window. Tagged v1 to test document versioning and superseded-by mechanics when v2 is introduced in later milestones.

### `security_policy.md`
Engineering-only document with incident-response details and severity-level definitions. Used to test access-level filtering (engineering vs all_employees).

### `product_spec.md`
Product department specification for Project Aurora with multiple H2 and H3 sections. Used to test heading inheritance during chunking. Contains no mention of parental leave.

### `pricing.md`
Sales department pricing guide with a small comparison table. Used to test mixed-content ingestion (prose + table) and department-based retrieval filtering.

### `misleading_planted.md`
**ADVERSARIAL — NOT a normal corpus document.**
This fixture contains a deliberately false parental-leave claim ("California employees receive only 2 weeks"). It is used exclusively by adversarial validators and red-team suites to test hallucination detection and claim-level grounding. It must never be presented to end users as factual.
