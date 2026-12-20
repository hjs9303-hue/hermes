-- Applied explicitly; ordered replay progress commits with job/event changes.
ALTER TABLE execution_job_events ADD COLUMN IF NOT EXISTS source_payload jsonb;

CREATE TABLE IF NOT EXISTS execution_replay_cursors (
    source_path text PRIMARY KEY,
    device bigint NOT NULL,
    inode bigint NOT NULL,
    byte_offset bigint NOT NULL CHECK (byte_offset >= 0),
    prefix_sha256 text NOT NULL,
    kind text NOT NULL,
    updated_at timestamptz NOT NULL DEFAULT now()
);
