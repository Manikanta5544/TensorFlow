"""security hardening: token versions, rate-limit counters, trigram search indexes

Additive only (new column with a default, new table, new indexes), so it is safe
to run before or after the matching code deploy.

Revision ID: 7c1d9a40b2e3
Revises: 465801bc5e98
Create Date: 2026-12-09 04:00:00
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "7c1d9a40b2e3"
down_revision: str | Sequence[str] | None = "465801bc5e98"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

TRIGRAM_INDEXES = (
    ("ix_jobs_title_trgm", "title"),
    ("ix_jobs_description_trgm", "description"),
    ("ix_jobs_location_trgm", "location"),
)


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column("token_version", sa.Integer(), server_default=sa.text("0"), nullable=False),
    )
    op.create_table(
        "rate_limit_counters",
        sa.Column("bucket", sa.String(length=100), nullable=False),
        sa.Column("window_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("count", sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint("bucket", "window_start"),
    )
    op.create_index("ix_rate_limit_counters_window_start", "rate_limit_counters", ["window_start"])

    is_postgres = op.get_bind().dialect.name == "postgresql"
    if is_postgres:
        op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for name, column in TRIGRAM_INDEXES:
        if is_postgres:
            op.create_index(
                name, "jobs", [column], postgresql_using="gin", postgresql_ops={column: "gin_trgm_ops"}
            )
        else:
            op.create_index(name, "jobs", [column])


def downgrade() -> None:
    for name, _ in TRIGRAM_INDEXES:
        op.drop_index(name, table_name="jobs")
    op.drop_index("ix_rate_limit_counters_window_start", table_name="rate_limit_counters")
    op.drop_table("rate_limit_counters")
    op.drop_column("users", "token_version")
