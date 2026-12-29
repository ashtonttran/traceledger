-- A read projection only. Original names, values, payload hashes and source files are untouched.
CREATE VIEW public.source_row_canonical AS
SELECT r.*, CASE WHEN s.manifest ? 'column_mapping' THEN
    (SELECT jsonb_object_agg(field, r.raw_values -> (s.manifest->'column_mapping'->r.sheet_name->>field))
     FROM unnest(ARRAY['Invoice','StockCode','Description','Quantity','InvoiceDate','Price','Customer ID','Country']) field)
    ELSE r.raw_values END canonical_values
FROM public.source_row r JOIN public.dataset_snapshot s ON s.id=r.snapshot_id;

CREATE OR REPLACE VIEW legacy.invoice_line AS
SELECT r.snapshot_id,r.id,r.sheet_name,r.sheet_ordinal,r.row_ordinal,r.selection_ordinal,
 r.raw_values,r.payload_sha256,r.disposition,r.flags,
 n.invoice_number,n.stock_code,n.description,n.quantity,n.unit_price,n.amount_gbp,
 n.invoice_at,n.customer_id,n.country,n.customer_status,
 COALESCE(q.reasons,'[]'::jsonb) reasons,
 (upper(btrim(COALESCE(r.canonical_values->'Invoice'->>'value',''))) LIKE 'C%') cancellation,
 r.canonical_values
FROM public.source_row_canonical r LEFT JOIN public.normalized_line n
 ON (n.snapshot_id,n.source_row_id)=(r.snapshot_id,r.id)
LEFT JOIN public.quarantine_record q ON (q.snapshot_id,q.source_row_id)=(r.snapshot_id,r.id);

CREATE OR REPLACE VIEW legacy.invoice AS
SELECT snapshot_id,canonical_values->'Invoice'->>'value' invoice_number,
 count(*) source_lines,count(*) FILTER(WHERE disposition='ACCEPTED') accepted_lines,
 sum(amount_gbp) accepted_amount,min(invoice_at) invoice_at,
 bool_or(cancellation) cancellation,
 count(DISTINCT COALESCE(customer_id,'UNKNOWN')) customer_variants
FROM legacy.invoice_line GROUP BY snapshot_id,canonical_values->'Invoice'->>'value';

GRANT SELECT ON public.source_row_canonical TO traceledger_assurance;
