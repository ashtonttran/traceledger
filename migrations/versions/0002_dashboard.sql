CREATE TABLE dataset_import (
    id uuid PRIMARY KEY,
    filename text NOT NULL,
    storage_name text NOT NULL UNIQUE,
    origin text NOT NULL CHECK (origin IN ('PUBLIC', 'SYNTHETIC')),
    row_limit bigint CHECK (row_limit > 0),
    uploaded_bytes bigint NOT NULL CHECK (uploaded_bytes > 0),
    status text NOT NULL DEFAULT 'QUEUED'
        CHECK (status IN ('QUEUED', 'RUNNING', 'SUCCEEDED', 'FAILED')),
    stage text NOT NULL DEFAULT 'queued',
    processed_rows bigint NOT NULL DEFAULT 0 CHECK (processed_rows >= 0),
    total_rows bigint CHECK (total_rows >= 0),
    accepted_rows bigint NOT NULL DEFAULT 0 CHECK (accepted_rows >= 0),
    quarantined_rows bigint NOT NULL DEFAULT 0 CHECK (quarantined_rows >= 0),
    snapshot_id text REFERENCES dataset_snapshot(id),
    reused_snapshot boolean NOT NULL DEFAULT false,
    error_message text,
    attempts integer NOT NULL DEFAULT 0 CHECK (attempts >= 0),
    lease_token uuid,
    lease_expires_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CHECK (status <> 'SUCCEEDED' OR snapshot_id IS NOT NULL),
    CHECK (status <> 'FAILED' OR error_message IS NOT NULL)
);
CREATE INDEX ix_import_queue ON dataset_import(status, created_at);
CREATE INDEX ix_import_history ON dataset_import(created_at DESC, id);
CREATE TABLE ingestion_worker (
    id text PRIMARY KEY,
    last_seen_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ix_source_browse ON source_row(snapshot_id, disposition, selection_ordinal);
