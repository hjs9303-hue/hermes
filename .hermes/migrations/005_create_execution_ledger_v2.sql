-- Hermes execution ledger v2 (operational DB 5434 only)
--
-- This migration is intentionally additive.  It does not read, mutate, or
-- remove runtime/execution/jobs.jsonl and it does not reuse either database's
-- task-specific processing_queue table.

BEGIN;

CREATE TABLE IF NOT EXISTS execution_jobs (
    job_id uuid PRIMARY KEY,
    idempotency_key text NOT NULL UNIQUE,
    kind text NOT NULL,
    owner text NOT NULL,
    source_hash text,
    deadline timestamptz,
    state text NOT NULL CHECK (
        state IN ('RECEIVED', 'RUNNING', 'SUCCEEDED', 'RETRYABLE',
                  'FAILED_FINAL', 'CANCELLED')
    ),
    attempt integer NOT NULL DEFAULT 0 CHECK (attempt >= 0),
    lease_expires_at timestamptz,
    worker_pid integer,
    retry_of uuid REFERENCES execution_jobs(job_id),
    retry_number integer CHECK (retry_number IS NULL OR retry_number > 0),
    evidence_path text,
    failure_class text,
    detail text,
    delivery_required boolean NOT NULL DEFAULT false,
    delivery_receipt jsonb,
    release_id text,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CHECK (state <> 'SUCCEEDED' OR evidence_path IS NOT NULL),
    CHECK (
        state <> 'SUCCEEDED'
        OR NOT delivery_required
        OR delivery_receipt IS NOT NULL
    ),
    CHECK (delivery_receipt IS NULL OR state = 'SUCCEEDED')
);

CREATE TABLE IF NOT EXISTS execution_job_events (
    event_id bigserial PRIMARY KEY,
    job_id uuid NOT NULL REFERENCES execution_jobs(job_id) ON DELETE RESTRICT,
    sequence integer NOT NULL CHECK (sequence > 0),
    from_state text,
    to_state text NOT NULL CHECK (
        to_state IN ('RECEIVED', 'RUNNING', 'SUCCEEDED', 'RETRYABLE',
                     'FAILED_FINAL', 'CANCELLED')
    ),
    attempt integer NOT NULL CHECK (attempt >= 0),
    occurred_at timestamptz NOT NULL,
    evidence_path text,
    failure_class text,
    detail text,
    delivery_receipt jsonb,
    release_id text,
    UNIQUE (job_id, sequence)
);

CREATE TABLE IF NOT EXISTS execution_ledger_migration_exceptions (
    exception_id bigserial PRIMARY KEY,
    source_sha256 text NOT NULL,
    source_line integer NOT NULL CHECK (source_line > 0),
    job_id uuid,
    idempotency_key_hash text,
    original_state text,
    classification text NOT NULL CHECK (
        classification IN ('verified_legacy', 'unverifiable_legacy', 'incorrect_legacy')
    ),
    reason text NOT NULL,
    raw_row jsonb NOT NULL,
    evidence_refs jsonb NOT NULL DEFAULT '[]'::jsonb,
    reviewed_at timestamptz NOT NULL,
    UNIQUE (source_sha256, source_line)
);

CREATE INDEX IF NOT EXISTS ix_execution_jobs_state_lease
    ON execution_jobs (state, lease_expires_at);
CREATE INDEX IF NOT EXISTS ix_execution_jobs_owner_updated
    ON execution_jobs (owner, updated_at DESC);
CREATE INDEX IF NOT EXISTS ix_execution_jobs_retry_of
    ON execution_jobs (retry_of) WHERE retry_of IS NOT NULL;
CREATE INDEX IF NOT EXISTS ix_execution_job_events_job_time
    ON execution_job_events (job_id, occurred_at);

COMMENT ON TABLE execution_jobs IS
    'Current durable state of cross-feature Hermes work; owner: 5434 operational execution boundary';
COMMENT ON TABLE execution_job_events IS
    'Append-only state transition evidence for execution_jobs';
COMMENT ON TABLE execution_ledger_migration_exceptions IS
    'Legacy rows excluded from canonical execution state until independently classified';

COMMIT;
