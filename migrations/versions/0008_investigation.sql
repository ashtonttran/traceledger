CREATE TABLE assurance.risk_rule (
 code text PRIMARY KEY, category text NOT NULL CHECK(category IN
 ('DATA_INTEGRITY','SYSTEMS_INTEGRATION','ACCESS_AUTHORIZATION','BUSINESS_LOGIC','PROCESSING_RELIABILITY')),
 severity text NOT NULL CHECK(severity IN('LOW','MEDIUM','HIGH','CRITICAL')),
 description text NOT NULL,version integer NOT NULL DEFAULT 1 CHECK(version>0),
 updated_at timestamptz NOT NULL DEFAULT now()
);
INSERT INTO assurance.risk_rule(code,category,severity,description) VALUES
 ('ASSERTION','BUSINESS_LOGIC','MEDIUM','Saved expected and actual UAT outcomes differ; cause is not assumed.'),
 ('ACCESS','ACCESS_AUTHORIZATION','HIGH','An unexpected access denial was observed; authorization intent needs review.'),
 ('RELIABILITY','PROCESSING_RELIABILITY','HIGH','An observation or execution failed; unavailable evidence is not a pass.'),
 ('SOURCE','DATA_INTEGRITY','MEDIUM','Invalid or quarantined source evidence affects the traced transaction.'),
 ('MIGRATION','DATA_INTEGRITY','HIGH','Eligible source and target populations or values differ.'),
 ('TARGET','BUSINESS_LOGIC','HIGH','Target documents, lines, or emitted events differ.'),
 ('AR','SYSTEMS_INTEGRATION','HIGH','Expected receivable effects are missing, duplicated, or mismatched.'),
 ('GL','SYSTEMS_INTEGRATION','HIGH','Expected journal effects or account mappings differ.'),
 ('BALANCE','DATA_INTEGRITY','CRITICAL','A posted journal is unbalanced or AR does not reconcile with GL.');

CREATE TABLE assurance.investigation (
 id uuid PRIMARY KEY,source_run_id uuid UNIQUE REFERENCES assurance.uat_run(id),
 anchor text, snapshot_id text, migration_run_id uuid,
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN('PENDING','RUNNING','COMPLETE','ERROR')),
 report jsonb,error_message text,attempts integer NOT NULL DEFAULT 0,
 lease_token uuid,lease_expires_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),started_at timestamptz,finished_at timestamptz,
 CHECK(source_run_id IS NOT NULL OR anchor IS NOT NULL OR migration_run_id IS NOT NULL),
 CHECK(status<>'COMPLETE' OR report IS NOT NULL)
);
CREATE INDEX investigation_queue ON assurance.investigation(status,created_at);
CREATE TABLE assurance.finding (
 id uuid PRIMARY KEY,issue_key text NOT NULL,
 first_investigation_id uuid NOT NULL REFERENCES assurance.investigation(id),check_key text NOT NULL,
 check_code text NOT NULL,
 title text NOT NULL,rule_code text NOT NULL REFERENCES assurance.risk_rule(code),
 category text NOT NULL,severity text NOT NULL,policy_snapshot jsonb NOT NULL,
 expected jsonb,actual jsonb,entities jsonb NOT NULL,suspected_location text NOT NULL,
 source_run_id uuid REFERENCES assurance.uat_run(id),case_id text,
 requirement_snapshot jsonb NOT NULL DEFAULT '[]',
 status text NOT NULL DEFAULT 'OPEN' CHECK(status IN('OPEN','READY_FOR_RETEST','RESOLVED')),
 verified_investigation_id uuid REFERENCES assurance.investigation(id),
 created_at timestamptz NOT NULL DEFAULT now(),updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX finding_unresolved_issue ON assurance.finding(issue_key)
 WHERE status<>'RESOLVED';
CREATE TABLE assurance.finding_occurrence (
 finding_id uuid REFERENCES assurance.finding(id),investigation_id uuid REFERENCES assurance.investigation(id),
 check_key text NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),
 PRIMARY KEY(finding_id,investigation_id,check_key)
);
CREATE TABLE assurance.finding_retest (
 id uuid PRIMARY KEY,finding_id uuid NOT NULL REFERENCES assurance.finding(id),
 run_id uuid UNIQUE REFERENCES assurance.uat_run(id),
 investigation_id uuid UNIQUE REFERENCES assurance.investigation(id),
 expectations_changed boolean NOT NULL DEFAULT false,note text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),CHECK((run_id IS NULL)<>(investigation_id IS NULL))
);
CREATE TABLE assurance.finding_history (
 id uuid PRIMARY KEY,finding_id uuid NOT NULL REFERENCES assurance.finding(id),
 status text NOT NULL,note text NOT NULL,investigation_id uuid REFERENCES assurance.investigation(id),
 created_at timestamptz NOT NULL DEFAULT now()
);
CREATE FUNCTION assurance.queue_investigation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF NEW.status IN('FAILED','ERROR') OR
    (NEW.status='PASSED' AND EXISTS(SELECT 1 FROM assurance.finding_retest WHERE run_id=NEW.id))
 THEN INSERT INTO assurance.investigation(id,source_run_id)
      VALUES(gen_random_uuid(),NEW.id) ON CONFLICT(source_run_id) DO NOTHING;
 END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER investigate_terminal_run AFTER UPDATE OF status ON assurance.uat_run
 FOR EACH ROW WHEN(OLD.status IS DISTINCT FROM NEW.status)
 EXECUTE FUNCTION assurance.queue_investigation();

CREATE FUNCTION assurance.guard_investigation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' OR OLD.status IN('COMPLETE','ERROR') THEN
   RAISE EXCEPTION 'investigation evidence is immutable'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER investigation_history BEFORE UPDATE OR DELETE ON assurance.investigation
 FOR EACH ROW EXECUTE FUNCTION assurance.guard_investigation();
CREATE FUNCTION assurance.guard_finding() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF TG_OP='DELETE' OR OLD.status='RESOLVED' THEN
   RAISE EXCEPTION 'finding history is retained'; END IF;
 IF (to_jsonb(NEW)-ARRAY['status','updated_at','verified_investigation_id']) IS DISTINCT FROM
    (to_jsonb(OLD)-ARRAY['status','updated_at','verified_investigation_id']) THEN
   RAISE EXCEPTION 'original finding evidence is immutable'; END IF;
 IF NEW.status='RESOLVED' AND NOT EXISTS (
   SELECT 1 FROM assurance.finding_retest t JOIN assurance.investigation i ON
     (i.id=t.investigation_id OR i.source_run_id=t.run_id)
   WHERE t.finding_id=NEW.id AND i.id=NEW.verified_investigation_id AND i.status='COMPLETE'
     AND i.report->>'outcome'='PASSED') THEN
   RAISE EXCEPTION 'successful retest evidence is required'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER finding_history_guard BEFORE UPDATE OR DELETE ON assurance.finding
 FOR EACH ROW EXECUTE FUNCTION assurance.guard_finding();
CREATE TRIGGER occurrence_immutable BEFORE UPDATE OR DELETE ON assurance.finding_occurrence
 FOR EACH ROW EXECUTE FUNCTION assurance.uat_immutable();
CREATE TRIGGER retest_immutable BEFORE UPDATE OR DELETE ON assurance.finding_retest
 FOR EACH ROW EXECUTE FUNCTION assurance.uat_immutable();
CREATE TRIGGER finding_history_immutable BEFORE UPDATE OR DELETE ON assurance.finding_history
 FOR EACH ROW EXECUTE FUNCTION assurance.uat_immutable();
GRANT SELECT ON ALL TABLES IN SCHEMA assurance TO traceledger_assurance;
