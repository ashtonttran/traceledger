CREATE SCHEMA legacy;
CREATE SCHEMA staging;
CREATE SCHEMA erp;
CREATE SCHEMA ar;
CREATE SCHEMA gl;
CREATE SCHEMA integration;
CREATE SCHEMA assurance;

-- Views leave the immutable phase 1 snapshot as the single source of truth.
CREATE VIEW legacy.invoice_line AS
SELECT r.*, n.invoice_number,n.stock_code,n.description,n.quantity,n.unit_price,n.amount_gbp,
 n.invoice_at,n.customer_id,n.country,n.customer_status,
 COALESCE(q.reasons,'[]'::jsonb) reasons,
 (upper(COALESCE(r.raw_values->'Invoice'->>'value','')) LIKE 'C%') cancellation
FROM public.source_row r LEFT JOIN public.normalized_line n
 ON (n.snapshot_id,n.source_row_id)=(r.snapshot_id,r.id)
LEFT JOIN public.quarantine_record q ON (q.snapshot_id,q.source_row_id)=(r.snapshot_id,r.id);
CREATE VIEW legacy.invoice AS
SELECT snapshot_id,raw_values->'Invoice'->>'value' invoice_number,
 count(*) source_lines,count(*) FILTER(WHERE disposition='ACCEPTED') accepted_lines,
 sum(amount_gbp) accepted_amount,min(invoice_at) invoice_at,
 bool_or(cancellation) cancellation,
 count(DISTINCT COALESCE(customer_id,'UNKNOWN')) customer_variants
FROM legacy.invoice_line GROUP BY snapshot_id,raw_values->'Invoice'->>'value';
CREATE VIEW legacy.customer AS
SELECT DISTINCT snapshot_id,customer_id,customer_status,country FROM public.normalized_line;
CREATE VIEW legacy.product AS
SELECT DISTINCT snapshot_id,stock_code,description FROM public.normalized_line;

CREATE TABLE integration.migration_run (
 id uuid PRIMARY KEY, snapshot_id text NOT NULL REFERENCES public.dataset_snapshot(id),
 mapping_version text NOT NULL DEFAULT 'financial-v1', transformation_version text NOT NULL DEFAULT 'migration-v1',
 correlation_id uuid NOT NULL, status text NOT NULL DEFAULT 'PENDING'
 CHECK(status IN ('PENDING','RUNNING','INTEGRATING','SUCCEEDED','FAILED')),
 stage text NOT NULL DEFAULT 'extract', attempts integer NOT NULL DEFAULT 0,
 source_checksum text NOT NULL, source_count bigint NOT NULL, accepted_count bigint NOT NULL DEFAULT 0,
 quarantined_count bigint NOT NULL DEFAULT 0, excluded_count bigint NOT NULL DEFAULT 0,
 metrics jsonb NOT NULL DEFAULT '{}', error_message text,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now(),
 started_at timestamptz, finished_at timestamptz
);
CREATE TABLE integration.migration_stage (
 run_id uuid REFERENCES integration.migration_run(id), name text NOT NULL,
 status text NOT NULL CHECK(status IN ('RUNNING','SUCCEEDED','FAILED')),
 input_count bigint, output_count bigint, started_at timestamptz NOT NULL DEFAULT now(),
 finished_at timestamptz, duration_ms numeric, error_message text,
 PRIMARY KEY(run_id,name)
);
CREATE TABLE staging.record (
 run_id uuid REFERENCES integration.migration_run(id), snapshot_id text NOT NULL,
 source_row_id text NOT NULL, disposition text NOT NULL CHECK(disposition IN ('ACCEPTED','QUARANTINED','EXCLUDED')),
 reasons jsonb NOT NULL DEFAULT '[]', target_invoice_id uuid,
 created_at timestamptz NOT NULL DEFAULT now(), PRIMARY KEY(run_id,source_row_id),
 FOREIGN KEY(snapshot_id,source_row_id) REFERENCES public.source_row(snapshot_id,id)
);
CREATE INDEX staging_target_idx ON staging.record(target_invoice_id);

CREATE TABLE erp.customer (
 id uuid PRIMARY KEY, source_key text NOT NULL UNIQUE, name text NOT NULL,
 metadata_origin text NOT NULL DEFAULT 'SIMULATED', created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE erp.product (
 id uuid PRIMARY KEY, source_key text NOT NULL UNIQUE, description text NOT NULL,
 unit_price numeric(24,6) NOT NULL CHECK(unit_price>0), active boolean NOT NULL DEFAULT true,
 metadata_origin text NOT NULL DEFAULT 'SIMULATED', created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE erp.sales_order (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES erp.customer(id),
 status text NOT NULL DEFAULT 'DRAFT' CHECK(status IN ('DRAFT','APPROVED','FULFILLED','INVOICED','CANCELLED')),
 correlation_id uuid NOT NULL, currency text NOT NULL DEFAULT 'GBP' CHECK(currency='GBP'),
 metadata_origin text NOT NULL DEFAULT 'SIMULATED', created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE erp.order_line (
 id uuid PRIMARY KEY, order_id uuid NOT NULL REFERENCES erp.sales_order(id),
 product_id uuid NOT NULL REFERENCES erp.product(id), quantity bigint NOT NULL CHECK(quantity>0),
 unit_price numeric(24,6) NOT NULL CHECK(unit_price>0), amount numeric(26,2) NOT NULL
 CHECK(amount=round(quantity*unit_price,2)), created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX order_line_order_idx ON erp.order_line(order_id);
CREATE TABLE erp.fulfillment (
 id uuid PRIMARY KEY, order_id uuid NOT NULL UNIQUE REFERENCES erp.sales_order(id),
 metadata_origin text NOT NULL DEFAULT 'SIMULATED', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE gl.accounting_period (
 code text PRIMARY KEY, starts_on date NOT NULL, ends_on date NOT NULL,
 status text NOT NULL DEFAULT 'OPEN' CHECK(status IN ('OPEN','CLOSED')),
 CHECK(starts_on<=ends_on), created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(),
 EXCLUDE USING gist (daterange(starts_on,ends_on,'[]') WITH &&)
);
CREATE TABLE gl.account (
 code text PRIMARY KEY, name text NOT NULL, account_type text NOT NULL,
 normal_balance text NOT NULL CHECK(normal_balance IN ('DEBIT','CREDIT')),
 active boolean NOT NULL DEFAULT true, mapping_version text NOT NULL DEFAULT 'financial-v1',
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO gl.account(code,name,account_type,normal_balance) VALUES
 ('1000','Cash','ASSET','DEBIT'),('1100','Accounts Receivable','ASSET','DEBIT'),
 ('2100','Unapplied Cash Receipts','LIABILITY','CREDIT'),
 ('4000','Sales Revenue','REVENUE','CREDIT'),
 ('4100','Sales Returns and Allowances','CONTRA_REVENUE','DEBIT');
CREATE TABLE gl.account_mapping (
 version text NOT NULL, event_type text NOT NULL, debit_account text NOT NULL REFERENCES gl.account(code),
 credit_account text NOT NULL REFERENCES gl.account(code), created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(version,event_type)
);
INSERT INTO gl.account_mapping VALUES
 ('financial-v1','INVOICE_CREATED','1100','4000',now()),
 ('financial-v1','RECEIPT_RECORDED','1000','2100',now()),
 ('financial-v1','RECEIPT_ALLOCATED','2100','1100',now()),
 ('financial-v1','CREDIT_MEMO_POSTED','4100','1100',now());
CREATE TABLE erp.invoice (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES erp.customer(id),
 order_id uuid UNIQUE REFERENCES erp.sales_order(id), source_snapshot_id text REFERENCES public.dataset_snapshot(id),
 source_invoice_number text, migration_run_id uuid REFERENCES integration.migration_run(id),
 amount numeric(26,2) NOT NULL CHECK(amount>0), currency text NOT NULL DEFAULT 'GBP' CHECK(currency='GBP'),
 document_date date NOT NULL, posting_date date NOT NULL, due_date date NOT NULL,
 due_date_origin text NOT NULL DEFAULT 'SIMULATED', correlation_id uuid NOT NULL,
 metadata_origin text NOT NULL DEFAULT 'SIMULATED', created_at timestamptz NOT NULL DEFAULT now(),
 UNIQUE(source_snapshot_id,source_invoice_number)
);
CREATE TABLE erp.invoice_line (
 id uuid PRIMARY KEY, invoice_id uuid NOT NULL REFERENCES erp.invoice(id),
 product_id uuid NOT NULL REFERENCES erp.product(id), quantity bigint NOT NULL CHECK(quantity>0),
 unit_price numeric(24,6) NOT NULL CHECK(unit_price>0), amount numeric(26,2) NOT NULL
 CHECK(amount=round(quantity*unit_price,2)), source_snapshot_id text, source_row_id text,
 created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(source_snapshot_id,source_row_id),
 FOREIGN KEY(source_snapshot_id,source_row_id) REFERENCES public.source_row(snapshot_id,id)
);
ALTER TABLE staging.record ADD FOREIGN KEY(target_invoice_id) REFERENCES erp.invoice(id);
CREATE INDEX invoice_line_invoice_idx ON erp.invoice_line(invoice_id);
CREATE INDEX invoice_customer_idx ON erp.invoice(customer_id,posting_date);
CREATE TABLE erp.cash_receipt (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES erp.customer(id),
 amount numeric(26,2) NOT NULL CHECK(amount>0), posting_date date NOT NULL,
 currency text NOT NULL DEFAULT 'GBP' CHECK(currency='GBP'), correlation_id uuid NOT NULL,
 metadata_origin text NOT NULL DEFAULT 'SIMULATED', created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE erp.receipt_allocation (
 id uuid PRIMARY KEY, receipt_id uuid NOT NULL REFERENCES erp.cash_receipt(id),
 invoice_id uuid NOT NULL REFERENCES erp.invoice(id), amount numeric(26,2) NOT NULL CHECK(amount>0),
 posting_date date NOT NULL, correlation_id uuid NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX allocation_invoice_idx ON erp.receipt_allocation(invoice_id);
CREATE INDEX allocation_receipt_idx ON erp.receipt_allocation(receipt_id);
CREATE TABLE erp.credit_memo (
 id uuid PRIMARY KEY, invoice_id uuid NOT NULL REFERENCES erp.invoice(id),
 amount numeric(26,2) NOT NULL CHECK(amount>0), posting_date date NOT NULL, reason text NOT NULL,
 correlation_id uuid NOT NULL, metadata_origin text NOT NULL DEFAULT 'SIMULATED',
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX credit_invoice_idx ON erp.credit_memo(invoice_id);
CREATE TABLE integration.event (
 id uuid PRIMARY KEY, event_type text NOT NULL, boundary text NOT NULL CHECK(boundary IN ('ERP_AR','AR_GL','NOTICE')),
 source_entity_id uuid NOT NULL, source_entity_type text NOT NULL,
 customer_id uuid REFERENCES erp.customer(id), invoice_id uuid REFERENCES erp.invoice(id),
 receipt_id uuid REFERENCES erp.cash_receipt(id), amount numeric(26,2) NOT NULL CHECK(amount>0),
 posting_date date NOT NULL, period_code text NOT NULL REFERENCES gl.accounting_period(code),
 correlation_id uuid NOT NULL, causation_id uuid REFERENCES integration.event(id),
 migration_run_id uuid REFERENCES integration.migration_run(id),
 payload jsonb NOT NULL DEFAULT '{}', payload_version integer NOT NULL DEFAULT 1,
 mapping_version text NOT NULL DEFAULT 'financial-v1', idempotency_key text NOT NULL UNIQUE,
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','PROCESSING','PROCESSED','FAILED','DEAD_LETTERED')),
 retry_count integer NOT NULL DEFAULT 0 CHECK(retry_count>=0), error_details text,
 available_at timestamptz NOT NULL DEFAULT now(), created_at timestamptz NOT NULL DEFAULT now(),
 updated_at timestamptz NOT NULL DEFAULT now(), processed_at timestamptz
);
CREATE INDEX event_queue_idx ON integration.event(status,available_at,created_at);
CREATE INDEX event_invoice_idx ON integration.event(invoice_id);
CREATE INDEX event_run_idx ON integration.event(migration_run_id,status);
CREATE TABLE integration.event_history (
 id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
 event_id uuid NOT NULL REFERENCES integration.event(id), status text NOT NULL,
 message text, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX event_history_event_idx ON integration.event_history(event_id,id);
CREATE TABLE integration.dead_letter (
 event_id uuid PRIMARY KEY REFERENCES integration.event(id), reason text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE integration.worker (
 id text PRIMARY KEY, last_seen_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ar.entry (
 id uuid PRIMARY KEY, customer_id uuid NOT NULL REFERENCES erp.customer(id),
 invoice_id uuid REFERENCES erp.invoice(id), receipt_id uuid REFERENCES erp.cash_receipt(id),
 source_document_id uuid NOT NULL, transaction_type text NOT NULL,
 amount numeric(26,2) NOT NULL, unapplied_amount numeric(26,2) NOT NULL DEFAULT 0,
 posting_date date NOT NULL, period_code text NOT NULL REFERENCES gl.accounting_period(code),
 currency text NOT NULL DEFAULT 'GBP' CHECK(currency='GBP'), correlation_id uuid NOT NULL,
 event_id uuid NOT NULL UNIQUE REFERENCES integration.event(id),
 migration_run_id uuid REFERENCES integration.migration_run(id),
 reversal_of uuid UNIQUE REFERENCES ar.entry(id), posting_status text NOT NULL DEFAULT 'POSTED'
 CHECK(posting_status='POSTED'), created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX ar_customer_idx ON ar.entry(customer_id,posting_date);
CREATE INDEX ar_invoice_idx ON ar.entry(invoice_id);
CREATE TABLE gl.posting_batch (
 id uuid PRIMARY KEY, event_id uuid NOT NULL UNIQUE REFERENCES integration.event(id),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE gl.journal (
 id uuid PRIMARY KEY, batch_id uuid NOT NULL REFERENCES gl.posting_batch(id),
 source_document_id uuid NOT NULL, source_system text NOT NULL DEFAULT 'AR',
 accounting_date date NOT NULL, period_code text NOT NULL REFERENCES gl.accounting_period(code),
 posting_status text NOT NULL DEFAULT 'DRAFT' CHECK(posting_status IN ('DRAFT','POSTED')),
 correlation_id uuid NOT NULL, event_id uuid NOT NULL UNIQUE REFERENCES integration.event(id),
 ar_entry_id uuid NOT NULL UNIQUE REFERENCES ar.entry(id), migration_run_id uuid REFERENCES integration.migration_run(id),
 reversal_of uuid UNIQUE REFERENCES gl.journal(id), mapping_version text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(), updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE gl.journal_line (
 id uuid PRIMARY KEY, journal_id uuid NOT NULL REFERENCES gl.journal(id),
 account_code text NOT NULL REFERENCES gl.account(code), debit numeric(26,2) NOT NULL DEFAULT 0,
 credit numeric(26,2) NOT NULL DEFAULT 0, currency text NOT NULL DEFAULT 'GBP' CHECK(currency='GBP'),
 description text NOT NULL, created_at timestamptz NOT NULL DEFAULT now(),
 CHECK(debit>=0 AND credit>=0 AND ((debit>0 AND credit=0) OR (credit>0 AND debit=0)))
);
CREATE INDEX gl_line_journal_idx ON gl.journal_line(journal_id);
CREATE INDEX gl_line_account_idx ON gl.journal_line(account_code,journal_id);
CREATE TABLE assurance.reconciliation (
 run_id uuid PRIMARY KEY REFERENCES integration.migration_run(id), metrics jsonb NOT NULL,
 passed boolean NOT NULL, created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE ar.aging_bucket (
 name text PRIMARY KEY, min_days integer NOT NULL, max_days integer,
 CHECK(max_days IS NULL OR max_days>=min_days)
);
INSERT INTO ar.aging_bucket VALUES ('not due',-2147483647,0),('1-30 days',1,30),
 ('31-60 days',31,60),('61-90 days',61,90),('91+ days',91,NULL);
CREATE VIEW ar.invoice_balance AS
SELECT i.*,COALESCE(a.balance,0)::numeric(26,2) balance,
 CASE WHEN EXISTS(SELECT 1 FROM ar.entry e WHERE e.invoice_id=i.id AND e.transaction_type='TRANSACTION_REVERSED'
  AND e.reversal_of IN (SELECT id FROM ar.entry WHERE transaction_type='INVOICE_CREATED')) THEN 'REVERSED'
 WHEN a.balance IS NULL THEN 'PENDING'
 WHEN a.balance=0 THEN 'PAID' WHEN a.balance<i.amount THEN 'PARTIALLY_PAID' ELSE 'OPEN' END status
FROM erp.invoice i LEFT JOIN (SELECT invoice_id,sum(amount) balance FROM ar.entry GROUP BY invoice_id) a ON a.invoice_id=i.id;
CREATE VIEW gl.trial_balance AS
SELECT a.*,COALESCE(sum(l.debit) FILTER(WHERE j.posting_status='POSTED'),0) debits,
 COALESCE(sum(l.credit) FILTER(WHERE j.posting_status='POSTED'),0) credits,
 COALESCE(sum(l.debit-l.credit) FILTER(WHERE j.posting_status='POSTED'),0) net_debit
FROM gl.account a LEFT JOIN gl.journal_line l ON l.account_code=a.code
LEFT JOIN gl.journal j ON j.id=l.journal_id GROUP BY a.code;

CREATE FUNCTION erp.immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'posted financial history is immutable; use a reversal'; END $$;
DO $$ DECLARE t text; BEGIN
 FOREACH t IN ARRAY ARRAY['erp.invoice','erp.invoice_line','erp.cash_receipt','erp.receipt_allocation',
 'erp.credit_memo','erp.fulfillment','ar.entry'] LOOP
 EXECUTE format('CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON %s FOR EACH ROW EXECUTE FUNCTION erp.immutable()',t);
 END LOOP;
END $$;
CREATE FUNCTION erp.guard_order_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE oid uuid; s text;
BEGIN
 oid:=CASE WHEN TG_OP='DELETE' THEN OLD.order_id ELSE NEW.order_id END;
 SELECT status INTO s FROM erp.sales_order WHERE id=oid FOR UPDATE;
 IF s<>'DRAFT' THEN RAISE EXCEPTION 'order lines can only change in draft'; END IF;
 IF TG_OP='UPDATE' AND NEW.order_id<>OLD.order_id THEN RAISE EXCEPTION 'line cannot move orders'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
CREATE TRIGGER order_line_guard BEFORE INSERT OR UPDATE OR DELETE ON erp.order_line
 FOR EACH ROW EXECUTE FUNCTION erp.guard_order_line();
CREATE FUNCTION gl.guard_line() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE jid uuid; s text;
BEGIN
 jid:=CASE WHEN TG_OP='DELETE' THEN OLD.journal_id ELSE NEW.journal_id END;
 SELECT posting_status INTO s FROM gl.journal WHERE id=jid FOR UPDATE;
 IF s='POSTED' THEN RAISE EXCEPTION 'posted journal lines are immutable'; END IF;
 IF TG_OP='UPDATE' AND NEW.journal_id<>OLD.journal_id THEN RAISE EXCEPTION 'line cannot move journals'; END IF;
 IF TG_OP='DELETE' THEN RETURN OLD; ELSE RETURN NEW; END IF;
END $$;
CREATE TRIGGER journal_line_guard BEFORE INSERT OR UPDATE OR DELETE ON gl.journal_line
 FOR EACH ROW EXECUTE FUNCTION gl.guard_line();
CREATE FUNCTION gl.guard_journal() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE d numeric; c numeric; p text;
BEGIN
 IF TG_OP='DELETE' OR (TG_OP='UPDATE' AND OLD.posting_status='POSTED') THEN
 RAISE EXCEPTION 'posted journal history cannot change'; END IF;
 IF NEW.posting_status='POSTED' THEN
  SELECT status INTO p FROM gl.accounting_period WHERE code=NEW.period_code FOR SHARE;
  IF p IS DISTINCT FROM 'OPEN' THEN RAISE EXCEPTION 'accounting period is closed'; END IF;
  IF NEW.accounting_date NOT BETWEEN (SELECT starts_on FROM gl.accounting_period WHERE code=NEW.period_code)
   AND (SELECT ends_on FROM gl.accounting_period WHERE code=NEW.period_code) THEN RAISE EXCEPTION 'date outside period'; END IF;
  SELECT sum(debit),sum(credit) INTO d,c FROM gl.journal_line WHERE journal_id=NEW.id;
  IF d IS NULL OR d<=0 OR d<>c THEN RAISE EXCEPTION 'journal must balance'; END IF;
  IF EXISTS(SELECT 1 FROM gl.journal_line l JOIN gl.account a ON a.code=l.account_code
    WHERE l.journal_id=NEW.id AND NOT a.active) THEN RAISE EXCEPTION 'account inactive'; END IF;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER journal_guard BEFORE INSERT OR UPDATE OR DELETE ON gl.journal
 FOR EACH ROW EXECUTE FUNCTION gl.guard_journal();
-- A membership role has no password. A separate login is configured from the environment.
DO $$ BEGIN IF NOT EXISTS(SELECT 1 FROM pg_roles WHERE rolname='traceledger_assurance') THEN
 CREATE ROLE traceledger_assurance NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE;
END IF; END $$;
GRANT USAGE ON SCHEMA public,legacy,staging,erp,ar,gl,integration,assurance TO traceledger_assurance;
GRANT SELECT ON ALL TABLES IN SCHEMA public,legacy,staging,erp,ar,gl,integration,assurance TO traceledger_assurance;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
