"""video jobs and audio assets

Revision ID: 45fb62f97306
Revises: 5f2a23a1309a
Create Date: 2026-12-01 17:36:21.944514
"""

from collections.abc import Sequence

from alembic import op

revision: str = "45fb62f97306"
down_revision: str | None = "5f2a23a1309a"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # Enum values live in CHECK constraints (non-native enums); Alembic does not diff them, so replace by hand.
    op.drop_constraint(op.f("ck_jobs_jobtype"), "jobs", type_="check")
    op.create_check_constraint("jobtype", "jobs", "type IN ('cutout', 'scene', 'render', 'batch', 'video')")
    op.drop_constraint(op.f("ck_assets_assetkind"), "assets", type_="check")
    op.create_check_constraint(
        "assetkind",
        "assets",
        "kind IN ('original', 'cutout', 'mask', 'background', 'logo', 'export', 'audio', 'thumbnail')",
    )


def downgrade() -> None:
    op.execute("DELETE FROM jobs WHERE type = 'video'")
    op.execute("DELETE FROM assets WHERE kind = 'audio'")
    op.drop_constraint(op.f("ck_jobs_jobtype"), "jobs", type_="check")
    op.create_check_constraint("jobtype", "jobs", "type IN ('cutout', 'scene', 'render', 'batch')")
    op.drop_constraint(op.f("ck_assets_assetkind"), "assets", type_="check")
    op.create_check_constraint(
        "assetkind",
        "assets",
        "kind IN ('original', 'cutout', 'mask', 'background', 'logo', 'export', 'thumbnail')",
    )
