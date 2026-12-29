CREATE TABLE assurance.uat_requirement (
 id text PRIMARY KEY,title text NOT NULL,description text NOT NULL,acceptance_criteria text NOT NULL,
 created_at timestamptz NOT NULL DEFAULT now(),updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE assurance.uat_case (
 id text PRIMARY KEY,title text NOT NULL,description text NOT NULL,
 current_revision integer NOT NULL DEFAULT 1 CHECK(current_revision>0),
 created_at timestamptz NOT NULL DEFAULT now(),updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE assurance.uat_case_version (
 case_id text REFERENCES assurance.uat_case(id),revision integer NOT NULL CHECK(revision>0),
 definition jsonb NOT NULL,created_at timestamptz NOT NULL DEFAULT now(),PRIMARY KEY(case_id,revision)
);
CREATE FUNCTION assurance.uat_immutable() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'UAT definitions and evidence are immutable'; END $$;
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON assurance.uat_case_version
 FOR EACH ROW EXECUTE FUNCTION assurance.uat_immutable();
CREATE TABLE assurance.uat_case_requirement (
 case_id text REFERENCES assurance.uat_case(id),requirement_id text REFERENCES assurance.uat_requirement(id),
 PRIMARY KEY(case_id,requirement_id)
);
CREATE TABLE assurance.uat_run (
 id uuid PRIMARY KEY,idempotency_key uuid NOT NULL UNIQUE,
 case_id text NOT NULL,revision integer NOT NULL,
 definition jsonb NOT NULL,requirement_snapshot jsonb NOT NULL,
 status text NOT NULL DEFAULT 'QUEUED' CHECK(status IN('QUEUED','RUNNING','PASSED','FAILED','ERROR')),
 context jsonb NOT NULL DEFAULT '{}',engine_version text NOT NULL DEFAULT 'uat-v1',
 failure_message text,duration_ms numeric,lease_token uuid,lease_expires_at timestamptz,
 created_at timestamptz NOT NULL DEFAULT now(),started_at timestamptz,finished_at timestamptz,
 FOREIGN KEY(case_id,revision) REFERENCES assurance.uat_case_version(case_id,revision)
);
CREATE INDEX uat_queue_idx ON assurance.uat_run(status,created_at);
CREATE TABLE assurance.uat_step_result (
 run_id uuid REFERENCES assurance.uat_run(id),ordinal integer NOT NULL CHECK(ordinal>0),
 title text NOT NULL,kind text NOT NULL CHECK(kind IN('BROWSER','SQL')),action text NOT NULL,
 status text NOT NULL DEFAULT 'PENDING' CHECK(status IN('PENDING','RUNNING','PASSED','FAILED','ERROR','BLOCKED')),
 expected jsonb NOT NULL,actual jsonb,inputs jsonb,related_entities jsonb NOT NULL DEFAULT '{}',
 duration_ms numeric,failure_message text,started_at timestamptz,finished_at timestamptz,
 PRIMARY KEY(run_id,ordinal)
);
CREATE TABLE assurance.uat_evidence (
 id uuid PRIMARY KEY,run_id uuid NOT NULL,ordinal integer NOT NULL,
 kind text NOT NULL CHECK(kind IN('SCREENSHOT','SQL')),payload jsonb,
 storage_name text,sha256 text,created_at timestamptz NOT NULL DEFAULT now(),
 FOREIGN KEY(run_id,ordinal) REFERENCES assurance.uat_step_result(run_id,ordinal),
 CHECK((kind='SQL' AND payload IS NOT NULL AND storage_name IS NULL)
    OR(kind='SCREENSHOT' AND storage_name IS NOT NULL AND sha256 IS NOT NULL)),
 UNIQUE(run_id,ordinal,kind)
);
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE ON assurance.uat_evidence
 FOR EACH ROW EXECUTE FUNCTION assurance.uat_immutable();
CREATE FUNCTION assurance.guard_uat_history() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
 IF OLD.status IN('PASSED','FAILED','ERROR','BLOCKED') THEN
 RAISE EXCEPTION 'completed UAT evidence is immutable'; END IF;
 IF TG_OP='DELETE' THEN RAISE EXCEPTION 'UAT history is retained'; END IF;
 RETURN NEW;
END $$;
CREATE TRIGGER uat_run_history BEFORE UPDATE OR DELETE ON assurance.uat_run
 FOR EACH ROW EXECUTE FUNCTION assurance.guard_uat_history();
CREATE TRIGGER uat_step_history BEFORE UPDATE OR DELETE ON assurance.uat_step_result
 FOR EACH ROW EXECUTE FUNCTION assurance.guard_uat_history();
CREATE TABLE assurance.uat_worker (
 id text PRIMARY KEY,last_seen_at timestamptz NOT NULL DEFAULT now()
);
GRANT SELECT ON ALL TABLES IN SCHEMA assurance TO traceledger_assurance;
