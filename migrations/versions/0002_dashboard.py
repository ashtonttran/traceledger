"""Durable dataset imports and read-side indexes for the Phase 1.5 dashboard."""

from pathlib import Path

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade():
    op.execute(Path(__file__).with_suffix(".sql").read_text(encoding="utf-8"))


def downgrade():
    raise RuntimeError("Restore a trusted backup; dataset import history is retained")
