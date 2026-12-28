"""Immutable provenance and canonical source population (Phase 1)."""

from pathlib import Path

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    sql = Path(__file__).with_suffix(".sql").read_text(encoding="utf-8")
    op.execute(sql)


def downgrade():
    raise RuntimeError(
        "Immutable source snapshots: restore a backup rather than destructive downgrade"
    )
