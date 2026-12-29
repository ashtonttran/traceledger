"""Persistent UAT state; identifiers and SQL here concern assurance, not financial systems."""

import hashlib
import json
import os
import uuid
from pathlib import Path

from sqlalchemy import text


def encode(value):
    return json.dumps(value, default=str)


def query(c, sql, params=None):
    return c.execute(text(sql), params or {})


def records(c, sql, params=None):
    return [dict(row) for row in query(c, sql, params).mappings()]


def evidence_root():
    return Path(os.getenv("UAT_EVIDENCE_DIR", "data/uat-evidence")).resolve()


def claim(engine):
    with engine.begin() as c:
        expired = records(
            c,
            """SELECT id FROM assurance.uat_run
            WHERE status='RUNNING' AND lease_expires_at<now() FOR UPDATE SKIP LOCKED""",
        )
        for run in expired:
            query(
                c,
                """UPDATE assurance.uat_step_result SET status=CASE WHEN status='RUNNING'

            THEN 'ERROR' ELSE 'BLOCKED' END,
                failure_message='Worker interrupted; actions are not replayed',
                finished_at=clock_timestamp(),duration_ms=CASE WHEN started_at IS NOT NULL THEN
                extract(epoch FROM(clock_timestamp()-started_at))*1000 ELSE NULL END
                WHERE run_id=:id AND status IN('PENDING','RUNNING')""",
                run,
            )
            query(
                c,
                """UPDATE assurance.uat_run SET status='ERROR',
                failure_message='Worker interrupted; start a new isolated execution',
                finished_at=clock_timestamp(),duration_ms=extract(epoch FROM
                    (clock_timestamp()-started_at))*1000 WHERE id=:id""",
                run,
            )
        found = records(
            c,
            """SELECT * FROM assurance.uat_run WHERE status='QUEUED'
            ORDER BY created_at,id FOR UPDATE SKIP LOCKED LIMIT 1""",
        )
        if not found:
            return None
        run = found[0]
        token = uuid.uuid4()
        query(
            c,
            """UPDATE assurance.uat_run SET status='RUNNING',started_at=clock_timestamp(),
            lease_token=:token,lease_expires_at=now()+interval '30 seconds' WHERE id=:id""",
            {"id": run["id"], "token": token},
        )
        return {**run, "lease_token": token}


class OwnershipLost(RuntimeError):
    pass


class Store:
    def __init__(self, engine, run):
        self.engine, self.run = engine, run

    def transaction(self, c):
        owned = query(
            c,
            """SELECT id FROM assurance.uat_run WHERE id=:id
            AND lease_token=:token AND status='RUNNING' FOR UPDATE""",
            {"id": self.run["id"], "token": self.run["lease_token"]},
        ).first()
        if not owned:
            raise OwnershipLost("Execution no longer belongs to this worker")

    def context(self, context):
        with self.engine.begin() as c:
            self.transaction(c)
            query(
                c,
                "UPDATE assurance.uat_run SET context=CAST(:context AS jsonb) WHERE id=:id",
                {"id": self.run["id"], "context": encode(context)},
            )

    def start(self, ordinal, inputs):
        with self.engine.begin() as c:
            self.transaction(c)
            query(
                c,
                """UPDATE assurance.uat_step_result SET status='RUNNING',
                started_at=clock_timestamp(),inputs=CAST(:inputs AS jsonb)
                WHERE run_id=:id AND ordinal=:ordinal AND status='PENDING'""",
                {"id": self.run["id"], "ordinal": ordinal, "inputs": encode(inputs)},
            )

    def finish(
        self,
        ordinal,
        status,
        actual,
        context,
        duration,
        message=None,
        evidence=None,
        screenshot=None,
    ):
        with self.engine.begin() as c:
            self.transaction(c)
            params = {
                "id": self.run["id"],
                "ordinal": ordinal,
                "status": status,
                "actual": encode(actual),
                "context": encode(context),
                "duration": duration,
                "message": message,
            }
            query(
                c,
                """UPDATE assurance.uat_step_result
                SET status=:status,actual=CAST(:actual AS jsonb),
                related_entities=CAST(:context
            AS jsonb),duration_ms=:duration,failure_message=:message,
                finished_at=clock_timestamp() WHERE run_id=:id AND ordinal=:ordinal
            AND status='RUNNING'""",
                params,
            )
            query(
                c,
                "UPDATE assurance.uat_run SET context=CAST(:context AS jsonb) WHERE id=:id",
                params,
            )
            if evidence is not None:
                query(
                    c,
                    """INSERT INTO assurance.uat_evidence(id,run_id,ordinal,kind,payload)
                    VALUES (:evidence,:id,:ordinal,'SQL',CAST(:payload AS jsonb))""",
                    {**params, "evidence": uuid.uuid4(), "payload": encode(evidence)},
                )
            if screenshot and screenshot.is_file():
                root = evidence_root()
                path = screenshot.resolve()
                if not path.is_relative_to(root):
                    raise ValueError("Evidence path outside the configured directory")
                query(
                    c,
                    """INSERT INTO assurance.uat_evidence
                    (id,run_id,ordinal,kind,storage_name,sha256)
                    VALUES (:evidence,:id,:ordinal,'SCREENSHOT',:name,:sha)""",
                    {
                        **params,
                        "evidence": uuid.uuid4(),
                        "name": path.relative_to(root).as_posix(),
                        "sha": hashlib.sha256(path.read_bytes()).hexdigest(),
                    },
                )

    def complete(self, status, message=None):
        with self.engine.begin() as c:
            self.transaction(c)
            query(
                c,
                """UPDATE assurance.uat_step_result SET status='ERROR',
                failure_message=:message,finished_at=clock_timestamp(),duration_ms=
                extract(epoch FROM(clock_timestamp()-started_at))*1000
                WHERE run_id=:id AND status='RUNNING' """,
                {
                    "id": self.run["id"],
                    "message": message or "Execution stopped before evidence could be saved",
                },
            )
            query(
                c,
                """UPDATE assurance.uat_step_result SET status='BLOCKED',
                failure_message='Not executed because a prerequisite did not pass',
                finished_at=clock_timestamp() WHERE run_id=:id AND status='PENDING'""",
                {"id": self.run["id"]},
            )
            query(
                c,
                """UPDATE assurance.uat_run SET status=:status,failure_message=:message,
                finished_at=clock_timestamp(),duration_ms=extract(epoch FROM
                (clock_timestamp()-started_at))*1000 WHERE id=:id""",
                {"id": self.run["id"], "status": status, "message": message},
            )
