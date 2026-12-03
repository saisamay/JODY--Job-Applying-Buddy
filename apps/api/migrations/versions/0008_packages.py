"""Sealed immutable application package payloads."""

from alembic import op

revision = "0008_packages"
down_revision = "0007_job_filter"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE generated_artifacts ADD COLUMN sealed_package bytea, ADD COLUMN input_digest varchar(64), ADD UNIQUE(user_id,input_digest)"
    )


def downgrade() -> None:
    op.execute(
        "ALTER TABLE generated_artifacts DROP COLUMN sealed_package, DROP COLUMN input_digest"
    )
