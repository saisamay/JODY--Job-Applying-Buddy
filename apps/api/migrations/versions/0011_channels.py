"""Private channel pairing and owner-supplied Telegram provenance."""

from alembic import op

revision = "0011_channels"
down_revision = "0010_mail"


def upgrade() -> None:
    op.execute("ALTER TYPE job_source_enum ADD VALUE IF NOT EXISTS 'telegram'")
    op.execute(
        "ALTER TABLE candidate_profiles ADD COLUMN telegram_config jsonb NOT NULL DEFAULT '{}'::jsonb"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE candidate_profiles DROP COLUMN telegram_config")
