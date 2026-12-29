export interface Page<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
}
export interface Dataset {
  id: string;
  input_filename: string;
  origin: 'PUBLIC' | 'SYNTHETIC';
  source_count: number;
  accepted_count: number;
  quarantined_count: number;
  excluded_count: number;
  accepted_unique_invoices: number;
  created_at: string;
  rules_version: string;
}
export interface Manifest {
  file_format?: string;
  column_mapping_version?: string;
  column_mapping?: Record<string, Record<string, string | null>>;
  accepted_unique_invoices: number;
  sheets: { name: string; ordinal: number; selected_rows: number }[];
  selection: { mode: string; limit: number | null; order: string };
  synthetic_fixture: { seed: number; version: string } | null;
  transformation_notice: string;
}
export interface DatasetDetail extends Dataset {
  citation: string;
  license: string;
  file_sha256: string;
  manifest_sha256: string;
  manifest: Manifest;
  manifest_verified: boolean;
  sealed: boolean;
  amount_gbp: string;
  unknown_customer_lines: number;
  profile: Record<string, number>;
}
export interface Validation {
  source_count: number;
  accepted_count: number;
  quarantined_count: number;
  excluded_count: number;
  counts_balance: boolean;
  profile: Record<string, number>;
  reasons: { reason: string; count: number }[];
}
export interface Transaction {
  id: string;
  invoice_number: string | null;
  stock_code: string | null;
  description: string | null;
  quantity: string | null;
  source_price: string | null;
  amount_gbp: string | null;
  invoice_at: string | null;
  customer_id: string | null;
  country: string | null;
  sheet_name: string;
  row_ordinal: number;
  selection_ordinal: number;
  disposition: 'ACCEPTED' | 'QUARANTINED' | 'EXCLUDED';
  flags: string[];
  reasons: string[];
}
export interface SourceRow {
  id: string;
  sheet_name: string;
  row_ordinal: number;
  disposition: string;
  payload_sha256: string;
  raw_values: Record<string, { type: string; value: unknown }>;
  reasons: string[];
  flags: string[];
  amount_gbp: string | null;
  customer_status: string | null;
}
export interface ImportJob {
  id: string;
  filename: string;
  origin: string;
  row_limit: number | null;
  uploaded_bytes: number;
  status: 'AWAITING_CONFIRMATION' | 'QUEUED' | 'RUNNING' | 'SUCCEEDED' | 'FAILED';
  stage: string;
  processed_rows: number;
  total_rows: number | null;
  accepted_rows: number;
  quarantined_rows: number;
  snapshot_id: string | null;
  reused_snapshot: boolean;
  error_message: string | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
}
export interface SystemHealth {
  api: string;
  database: string;
  worker: string;
  schema_revision: string | null;
  expected_schema_revision: string;
  worker_last_seen: string | null;
  financial_worker: string;
  financial_worker_last_seen: string | null;
  database_latency_ms: number | null;
  checked_at: string;
}
