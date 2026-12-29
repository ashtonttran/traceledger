ALTER TABLE dataset_import DROP CONSTRAINT dataset_import_status_check;
ALTER TABLE dataset_import ADD CONSTRAINT dataset_import_status_check
  CHECK (status IN ('AWAITING_CONFIRMATION','QUEUED','RUNNING','SUCCEEDED','FAILED'));
ALTER TABLE dataset_import ADD COLUMN column_mapping jsonb;
ALTER TABLE dataset_import ADD COLUMN file_sha256 text CHECK (length(file_sha256)=64);
ALTER TABLE dataset_import ADD COLUMN confirmed_at timestamptz;
