\set ON_ERROR_STOP on
-- One independent, SELECT-only definition used by psql and the evidence exporter.
-- psql -h 127.0.0.1 -p 5433 -U traceledger_reader -d traceledger -v run_id=<uuid> -f checks/verify_run.sql
WITH
input AS (SELECT CAST(:'run_id' AS uuid) AS run_id),
scope AS (
 SELECT i.run_id,m.snapshot_id,m.status,m.finished_at,m.source_checksum,d.sealed,d.input_filename,
        d.file_sha256,d.manifest->>'file_format' file_format
 FROM input i LEFT JOIN integration.migration_run m ON m.id=i.run_id
 LEFT JOIN public.dataset_snapshot d ON d.id=m.snapshot_id
),
source AS (SELECT r.* FROM public.source_row r JOIN scope s ON s.snapshot_id=r.snapshot_id),
staged AS (SELECT r.* FROM staging.record r JOIN input i ON r.run_id=i.run_id),
eligible AS (
 SELECT s.*,n.invoice_number,n.quantity,n.unit_price,n.amount_gbp,
        round(n.quantity*n.unit_price,2) expected_amount
 FROM staged s LEFT JOIN public.normalized_line n
 ON (n.snapshot_id,n.source_row_id)=(s.snapshot_id,s.source_row_id)
 WHERE s.disposition='ACCEPTED'
),
docs AS (
 SELECT i.* FROM erp.invoice i JOIN scope s ON i.source_snapshot_id=s.snapshot_id
 UNION
 SELECT i.* FROM erp.invoice i WHERE i.id IN (SELECT target_invoice_id FROM eligible)
),
target AS (
 SELECT l.* FROM erp.invoice_line l WHERE l.invoice_id IN (SELECT id FROM docs)
 OR l.source_snapshot_id IN (SELECT snapshot_id FROM scope)
),
receipts AS (
 SELECT r.* FROM erp.cash_receipt r WHERE r.id IN
 (SELECT a.receipt_id FROM erp.receipt_allocation a WHERE a.invoice_id IN (SELECT id FROM docs))
),
base_effects AS (
 SELECT id doc_id,'INVOICE_CREATED'::text kind,amount obligation,0::numeric unapplied,
        id invoice_id,NULL::uuid receipt_id FROM docs
 UNION ALL
 SELECT c.id,'CREDIT_MEMO_POSTED',-c.amount,0,c.invoice_id,NULL::uuid
 FROM erp.credit_memo c WHERE c.invoice_id IN (SELECT id FROM docs)
 UNION ALL
 SELECT a.id,'RECEIPT_ALLOCATED',-a.amount,-a.amount,a.invoice_id,a.receipt_id
 FROM erp.receipt_allocation a WHERE a.invoice_id IN (SELECT id FROM docs)
 UNION ALL
 SELECT r.id,'RECEIPT_RECORDED',0,r.amount,NULL::uuid,r.id FROM receipts r
),
base_ar AS (
 SELECT a.* FROM ar.entry a WHERE a.invoice_id IN (SELECT id FROM docs)
 OR EXISTS(SELECT 1 FROM base_effects b WHERE b.doc_id=a.source_document_id AND b.kind=a.transaction_type)
),
reversal_events AS (
 SELECT e.*,a.transaction_type original_kind,b.obligation original_obligation,b.unapplied original_unapplied
 FROM integration.event e JOIN base_ar a ON e.source_entity_id=a.id
 LEFT JOIN base_effects b ON b.doc_id=a.source_document_id AND b.kind=a.transaction_type
 WHERE e.boundary='ERP_AR' AND e.event_type='TRANSACTION_REVERSED'
),
effects AS (
 SELECT b.*,b.kind mapping_kind,false reversed FROM base_effects b
 UNION ALL
 SELECT e.source_entity_id,'TRANSACTION_REVERSED',-e.original_obligation,-e.original_unapplied,
        e.invoice_id,e.receipt_id,e.original_kind,true FROM reversal_events e
),
actual_ar AS (
 SELECT a.* FROM ar.entry a WHERE a.invoice_id IN (SELECT id FROM docs)
 OR EXISTS(SELECT 1 FROM effects b WHERE b.doc_id=a.source_document_id AND b.kind=a.transaction_type)
 OR a.reversal_of IN (SELECT id FROM base_ar)
),
events AS (
 SELECT e.* FROM integration.event e WHERE e.invoice_id IN (SELECT id FROM docs)
 OR EXISTS(SELECT 1 FROM effects b WHERE b.doc_id=e.source_entity_id AND b.kind=e.event_type AND e.boundary='ERP_AR')
 OR (e.boundary='AR_GL' AND e.source_entity_id IN (SELECT id FROM actual_ar))
),
journals AS (
 SELECT j.* FROM gl.journal j WHERE j.ar_entry_id IN (SELECT id FROM actual_ar)
 OR j.source_document_id IN (SELECT doc_id FROM effects)
),
posted_lines AS (
 SELECT l.* FROM gl.journal_line l JOIN journals j ON j.id=l.journal_id WHERE j.posting_status='POSTED'
),
effect_actual AS (
 SELECT e.*,count(a.id) posting_count,COALESCE(sum(a.amount),0) actual_obligation,
        COALESCE(sum(a.unapplied_amount),0) actual_unapplied
 FROM effects e LEFT JOIN actual_ar a ON a.source_document_id=e.doc_id AND a.transaction_type=e.kind
 GROUP BY e.doc_id,e.kind,e.obligation,e.unapplied,e.invoice_id,e.receipt_id,e.mapping_kind,e.reversed
),
mapping(kind,debit_account,credit_account) AS (VALUES
 ('INVOICE_CREATED','1100','4000'),('RECEIPT_RECORDED','1000','2100'),
 ('RECEIPT_ALLOCATED','2100','1100'),('CREDIT_MEMO_POSTED','4100','1100')
),
expected_journal_lines AS (
 SELECT j.id journal_id,p.account_code,sum(p.debit) debit,sum(p.credit) credit
 FROM journals j JOIN actual_ar a ON a.id=j.ar_entry_id
 JOIN effects e ON (e.doc_id,e.kind)=(a.source_document_id,a.transaction_type)
 JOIN mapping m ON m.kind=e.mapping_kind
 CROSS JOIN LATERAL (VALUES
  (CASE WHEN e.reversed THEN m.credit_account ELSE m.debit_account END,
   greatest(abs(e.obligation),abs(e.unapplied)),0::numeric),
  (CASE WHEN e.reversed THEN m.debit_account ELSE m.credit_account END,
   0::numeric,greatest(abs(e.obligation),abs(e.unapplied)))) p(account_code,debit,credit)
 WHERE j.posting_status='POSTED' GROUP BY j.id,p.account_code
),
actual_journal_lines AS (
 SELECT journal_id,account_code,sum(debit) debit,sum(credit) credit FROM posted_lines
 GROUP BY journal_id,account_code
),
population AS (
 SELECT (SELECT count(*) FROM source) source_rows,
 (SELECT count(*) FROM staged WHERE disposition='ACCEPTED') accepted_rows,
 (SELECT count(*) FROM staged WHERE disposition='QUARANTINED') quarantined_rows,
 (SELECT count(*) FROM staged WHERE disposition='EXCLUDED') excluded_rows,
 (SELECT count(*) FROM source r WHERE NOT EXISTS(SELECT 1 FROM staged s
    WHERE (s.snapshot_id,s.source_row_id)=(r.snapshot_id,r.id))) missing_staged_records,
 (SELECT count(*) FROM staged s WHERE NOT EXISTS(SELECT 1 FROM source r
    WHERE (s.snapshot_id,s.source_row_id)=(r.snapshot_id,r.id))) unexpected_staged_records,
 (SELECT count(*) FROM (SELECT source_row_id FROM staged GROUP BY source_row_id HAVING count(*)<>1) d)
    conflicting_dispositions,
 (SELECT count(*) FROM eligible e WHERE e.expected_amount IS NULL) missing_normalized_records,
 (SELECT count(*) FROM eligible e WHERE NOT EXISTS(SELECT 1 FROM target t
    WHERE (t.source_snapshot_id,t.source_row_id,t.invoice_id)=
          (e.snapshot_id,e.source_row_id,e.target_invoice_id))) missing_target_records,
 (SELECT count(*) FROM target t WHERE NOT EXISTS(SELECT 1 FROM eligible e
    WHERE (e.snapshot_id,e.source_row_id,e.target_invoice_id)=
          (t.source_snapshot_id,t.source_row_id,t.invoice_id))) unexpected_target_records,
 (SELECT count(*) FROM target) target_record_count,(SELECT count(*) FROM docs) target_document_count
),
duplicates AS (
 SELECT
 (SELECT COALESCE(sum(n-1),0) FROM (SELECT count(*) n FROM target
    GROUP BY source_snapshot_id,source_row_id HAVING count(*)>1) d) target_line_duplicates,
 (SELECT COALESCE(sum(n-1),0) FROM (SELECT count(*) n FROM docs
    GROUP BY source_snapshot_id,source_invoice_number HAVING count(*)>1) d) invoice_duplicates,
 (SELECT COALESCE(sum(n-1),0) FROM (SELECT count(*) n FROM actual_ar
    GROUP BY source_document_id,transaction_type HAVING count(*)>1) d) ar_duplicates,
 (SELECT COALESCE(sum(n-1),0) FROM (SELECT count(*) n FROM journals
    GROUP BY ar_entry_id HAVING count(*)>1) d) journal_duplicates
),
financial AS (
 SELECT
 (SELECT COALESCE(sum(expected_amount),0) FROM eligible) expected_source_amount,
 (SELECT COALESCE(sum(amount),0) FROM target)-
    (SELECT COALESCE(sum(expected_amount),0) FROM eligible) source_to_target_variance,
 (SELECT COALESCE(sum(amount),0) FROM docs)-
    (SELECT COALESCE(sum(expected_amount),0) FROM eligible) source_to_header_variance,
 (SELECT COALESCE(sum(amount),0) FROM actual_ar)-
    (SELECT COALESCE(sum(obligation),0) FROM effects) target_to_subledger_variance,
 (SELECT COALESCE(sum(unapplied_amount),0) FROM actual_ar)-
    (SELECT COALESCE(sum(unapplied),0) FROM effects) unapplied_receipt_variance,
 (SELECT COALESCE(sum(amount),0) FROM actual_ar)-
    (SELECT COALESCE(sum(debit-credit),0) FROM posted_lines WHERE account_code='1100') ar_to_gl_variance,
 (SELECT count(*) FROM journals j WHERE posting_status='POSTED' AND
    (SELECT COALESCE(sum(l.debit-l.credit),0) FROM posted_lines l WHERE l.journal_id=j.id)<>0)
    unbalanced_posted_journal_count,
 (SELECT count(*) FROM effect_actual WHERE posting_count=0) missing_financial_postings,
 (SELECT count(*) FROM effect_actual WHERE actual_obligation IS DISTINCT FROM obligation
    OR actual_unapplied IS DISTINCT FROM unapplied) mismatched_financial_effects,
 (SELECT count(*) FROM eligible WHERE amount_gbp IS DISTINCT FROM expected_amount) source_amount_mismatches,
 (SELECT count(*) FROM eligible e JOIN target t ON
    (t.source_snapshot_id,t.source_row_id)=(e.snapshot_id,e.source_row_id)
    WHERE (t.quantity,t.unit_price,t.amount) IS DISTINCT FROM (e.quantity,e.unit_price,e.expected_amount))
    mismatched_target_lines,
 (SELECT count(*) FROM actual_ar a WHERE NOT EXISTS(SELECT 1 FROM effects e
    WHERE (e.doc_id,e.kind)=(a.source_document_id,a.transaction_type))) unexpected_ar_entries,
 (SELECT count(*) FROM actual_ar a WHERE NOT EXISTS(SELECT 1 FROM journals j
    WHERE j.ar_entry_id=a.id AND j.posting_status='POSTED')) missing_posted_journals,
 (SELECT count(*) FROM expected_journal_lines e FULL JOIN actual_journal_lines a
    ON (a.journal_id,a.account_code)=(e.journal_id,e.account_code)
    WHERE COALESCE(a.debit,0)<>COALESCE(e.debit,0) OR COALESCE(a.credit,0)<>COALESCE(e.credit,0))
    incorrect_journal_account_amounts,
 (SELECT count(*) FROM journals j WHERE NOT EXISTS(SELECT 1 FROM actual_ar a WHERE a.id=j.ar_entry_id))
    unexpected_journals,
 (SELECT count(*) FROM events WHERE status IN('PENDING','PROCESSING')) pending_events,
 (SELECT count(*) FROM events WHERE status IN('FAILED','DEAD_LETTERED')) failed_events,
 (SELECT count(*) FROM base_effects b WHERE NOT EXISTS(SELECT 1 FROM events e
    WHERE e.boundary='ERP_AR' AND (e.source_entity_id,e.event_type)=(b.doc_id,b.kind))) missing_source_events,
 (SELECT count(*) FROM events e JOIN effects b ON (b.doc_id,b.kind)=(e.source_entity_id,e.event_type)
    WHERE e.boundary='ERP_AR' AND e.amount<>greatest(abs(b.obligation),abs(b.unapplied)))
    mutated_event_amount_count,
 (SELECT COALESCE(sum(e.amount-greatest(abs(b.obligation),abs(b.unapplied))),0)
    FROM events e JOIN effects b ON (b.doc_id,b.kind)=(e.source_entity_id,e.event_type)
    WHERE e.boundary='ERP_AR') event_amount_variance,
 (SELECT count(*) FROM effects WHERE obligation IS NULL OR unapplied IS NULL) unsupported_reversals
),
exception_lineage AS (
 SELECT count(*) FILTER(WHERE r.id IS NULL OR d.id IS NULL OR COALESCE(d.input_filename,'')=''
    OR r.row_ordinal IS NULL OR r.row_ordinal<2 OR s.source_row_id IS NULL
    OR CASE WHEN jsonb_typeof(s.reasons)='array' THEN jsonb_array_length(s.reasons)=0
         OR EXISTS(SELECT 1 FROM jsonb_array_elements(s.reasons) reason
            WHERE jsonb_typeof(reason)<>'string' OR btrim(reason#>>'{}')='') ELSE true END
    OR (NOT(COALESCE(d.manifest->>'file_format','')='csv' OR lower(d.input_filename) LIKE '%.csv')
        AND (COALESCE(r.sheet_name,'')='' OR r.sheet_ordinal IS NULL))) incomplete_exception_count
 FROM staged s LEFT JOIN public.source_row r
    ON (r.snapshot_id,r.id)=(s.snapshot_id,s.source_row_id)
 LEFT JOIN public.dataset_snapshot d ON d.id=r.snapshot_id WHERE s.disposition='QUARANTINED'
),
guard AS (
 SELECT CASE
 WHEN current_user<>'traceledger_reader' THEN 'Use the traceledger_reader login'
 WHEN current_setting('transaction_read_only')<>'on' THEN 'A read-only transaction is required'
 WHEN EXISTS(SELECT 1 FROM pg_roles WHERE rolname=current_user AND
    (rolsuper OR rolcreatedb OR rolcreaterole OR rolbypassrls)) THEN 'Reader role has unsafe privileges'
 WHEN EXISTS(SELECT 1 FROM (VALUES('public.source_row'),('staging.record'),('erp.invoice'),
    ('erp.invoice_line'),('ar.entry'),('gl.journal'),('gl.journal_line'),('integration.event')) t(name)
    WHERE has_table_privilege(current_user,t.name,'INSERT,UPDATE,DELETE,TRUNCATE'))
    THEN 'Reader role has write permissions'
 WHEN NOT EXISTS(SELECT 1 FROM scope WHERE snapshot_id IS NOT NULL) THEN 'Migration run does not exist'
 WHEN EXISTS(SELECT 1 FROM scope WHERE status<>'SUCCEEDED' OR finished_at IS NULL OR NOT sealed)
    THEN 'Migration run is incomplete, failed, or its source is unsealed'
 WHEN (SELECT count(*) FROM integration.migration_stage ms JOIN input i ON ms.run_id=i.run_id
    WHERE ms.name IN('extract','stage','validate','transform','load','integrate','reconcile','report')
    AND ms.status='SUCCEEDED' AND ms.finished_at IS NOT NULL)<>8 THEN 'Migration stages are incomplete'
 WHEN (SELECT source_rows FROM population)=0 THEN 'Selected run has no underlying source records'
 WHEN (SELECT accepted_rows FROM population)=0 THEN 'No eligible source transactions to verify'
 WHEN EXISTS(SELECT 1 FROM scope WHERE source_checksum IS DISTINCT FROM file_sha256)
    THEN 'Run source checksum does not match the source snapshot'
 ELSE NULL END error
),
results AS (
 SELECT 'ITGC-01' check_id,'Population completeness' assertion,
 CASE WHEN p.source_rows=p.accepted_rows+p.quarantined_rows+p.excluded_rows
    AND p.missing_staged_records+p.unexpected_staged_records+p.conflicting_dispositions+
        p.missing_normalized_records+p.missing_target_records+p.unexpected_target_records=0
    THEN 'PASS' ELSE 'FAIL' END status,
 to_jsonb(p)||jsonb_build_object('run_id',s.run_id,'source_dataset_id',s.snapshot_id,
    'source_filename',s.input_filename,'source_file_sha256',s.file_sha256,
    'expected_count',p.source_rows,'actual_count',p.accepted_rows+p.quarantined_rows+p.excluded_rows,
    'discrepancy',p.source_rows-p.accepted_rows-p.quarantined_rows-p.excluded_rows) detail
 FROM population p CROSS JOIN scope s
 UNION ALL
 SELECT 'ITGC-02','Processing uniqueness',
 CASE WHEN target_line_duplicates+invoice_duplicates+ar_duplicates+journal_duplicates=0
    THEN 'PASS' ELSE 'FAIL' END,
 to_jsonb(d)||jsonb_build_object('unexpected_duplicate_count',
    target_line_duplicates+invoice_duplicates+ar_duplicates+journal_duplicates) FROM duplicates d
 UNION ALL
 SELECT 'ITGC-03','Exact money and accounting integrity',
 CASE WHEN pending_events>0 THEN 'ERROR'
 WHEN source_to_target_variance=0 AND source_to_header_variance=0 AND target_to_subledger_variance=0
 AND unapplied_receipt_variance=0 AND ar_to_gl_variance=0 AND event_amount_variance=0
 AND unbalanced_posted_journal_count+missing_financial_postings+mismatched_financial_effects+
     source_amount_mismatches+mismatched_target_lines+unexpected_ar_entries+missing_posted_journals+
     incorrect_journal_account_amounts+unexpected_journals+failed_events+missing_source_events+
     mutated_event_amount_count+unsupported_reversals=0 THEN 'PASS' ELSE 'FAIL' END,
 (to_jsonb(f)-ARRAY['expected_source_amount','source_to_target_variance','source_to_header_variance',
    'target_to_subledger_variance','unapplied_receipt_variance','ar_to_gl_variance','event_amount_variance'])
 ||jsonb_build_object('expected_source_amount',expected_source_amount::text,
    'source_to_target_variance',source_to_target_variance::text,
    'source_to_header_variance',source_to_header_variance::text,
    'target_to_subledger_variance',target_to_subledger_variance::text,
    'unapplied_receipt_variance',unapplied_receipt_variance::text,
    'ar_to_gl_variance',ar_to_gl_variance::text,'event_amount_variance',event_amount_variance::text,
    'error',CASE WHEN pending_events>0 THEN 'Scoped financial processing is not complete' ELSE NULL END)
 FROM financial f
 UNION ALL
 SELECT 'ITGC-04','Exception traceability',CASE WHEN incomplete_exception_count=0
    THEN 'PASS' ELSE 'FAIL' END,to_jsonb(e) FROM exception_lineage e
)
SELECT r.check_id,r.assertion,CASE WHEN g.error IS NOT NULL THEN 'ERROR' ELSE r.status END status,
 r.detail||CASE WHEN g.error IS NOT NULL THEN jsonb_build_object('error',g.error) ELSE '{}'::jsonb END detail
FROM results r CROSS JOIN guard g ORDER BY r.check_id;
