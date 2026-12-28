CREATE TABLE gl.configuration (
 id boolean PRIMARY KEY DEFAULT true CHECK(id), mapping_version text NOT NULL,
 updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO gl.configuration(id,mapping_version) VALUES(true,'financial-v1');
GRANT SELECT ON gl.configuration TO traceledger_assurance;

CREATE FUNCTION erp.check_invoice_total() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE iid uuid; expected numeric; actual numeric;
BEGIN
 IF TG_TABLE_NAME='invoice' THEN iid:=NEW.id; ELSE iid:=NEW.invoice_id; END IF;
 SELECT amount INTO expected FROM erp.invoice WHERE id=iid;
 SELECT sum(amount) INTO actual FROM erp.invoice_line WHERE invoice_id=iid;
 IF actual IS DISTINCT FROM expected THEN RAISE EXCEPTION 'invoice header and lines must agree'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER invoice_total_header AFTER INSERT ON erp.invoice
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION erp.check_invoice_total();
CREATE CONSTRAINT TRIGGER invoice_total_line AFTER INSERT ON erp.invoice_line
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION erp.check_invoice_total();
CREATE FUNCTION erp.guard_invoice_line_insert() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 PERFORM 1 FROM erp.invoice WHERE id=NEW.invoice_id FOR UPDATE;
 IF EXISTS(SELECT 1 FROM integration.event WHERE invoice_id=NEW.invoice_id AND event_type='INVOICE_CREATED')
 THEN RAISE EXCEPTION 'issued invoice lines cannot be extended'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER invoice_line_insert BEFORE INSERT ON erp.invoice_line
 FOR EACH ROW EXECUTE FUNCTION erp.guard_invoice_line_insert();
CREATE FUNCTION erp.guard_order() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'order history is retained'; END IF;
 IF NEW.customer_id<>OLD.customer_id OR NEW.correlation_id<>OLD.correlation_id
 THEN RAISE EXCEPTION 'order identity cannot change'; END IF;
 IF NEW.status<>OLD.status AND NOT (
  (OLD.status='DRAFT' AND NEW.status IN('APPROVED','CANCELLED')) OR
  (OLD.status='APPROVED' AND NEW.status IN('FULFILLED','CANCELLED')) OR
  (OLD.status='FULFILLED' AND NEW.status='INVOICED')) THEN
 RAISE EXCEPTION 'invalid order state transition'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER order_guard BEFORE UPDATE OR DELETE ON erp.sales_order
 FOR EACH ROW EXECUTE FUNCTION erp.guard_order();

CREATE FUNCTION gl.require_posted_journal() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF EXISTS(SELECT 1 FROM gl.journal WHERE id=NEW.id AND posting_status<>'POSTED') THEN
 RAISE EXCEPTION 'journal and its lines must be posted in one transaction'; END IF;
 RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER journal_atomic AFTER INSERT ON gl.journal
 DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION gl.require_posted_journal();
