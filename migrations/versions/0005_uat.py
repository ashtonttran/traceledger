"""Minimum viable UAT requirements, versioned cases, durable runs and evidence."""

import json
from pathlib import Path

from alembic import op
from sqlalchemy import text

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None


def upgrade():
    path = Path(__file__)
    op.execute(path.with_suffix(".sql").read_text(encoding="utf-8"))
    c = op.get_bind()
    for case in json.loads(path.with_name("0005_uat_catalog.json").read_text(encoding="utf-8")):
        c.execute(
            text("""INSERT INTO assurance.uat_requirement(id,title,description,acceptance_criteria)
            VALUES (:id,:title,:description,:criteria)"""),
            {
                "id": case["requirement_id"],
                "title": case["title"],
                "description": case["description"],
                "criteria": case["acceptance_criteria"],
            },
        )
        c.execute(
            text("""INSERT INTO assurance.uat_case(id,title,description)
            VALUES (:id,:title,:description)"""),
            case,
        )
        c.execute(
            text("""INSERT INTO assurance.uat_case_version(case_id,revision,definition)
            VALUES (:id,1,CAST(:definition AS jsonb))"""),
            {"id": case["id"], "definition": json.dumps(case["definition"])},
        )
        c.execute(
            text("""INSERT INTO assurance.uat_case_requirement(case_id,requirement_id)
            VALUES (:id,:requirement_id)"""),
            case,
        )


def downgrade():
    raise RuntimeError("UAT execution history and evidence are retained")
