"""Versioned manual handoff and encrypted reusable answers."""

from alembic import op
from sqlalchemy import text

revision = "0009_handoff"
down_revision = "0008_packages"


def upgrade() -> None:
    for table, fields in [
        (
            "vault_answers",
            "lookup varchar(64) NOT NULL, revision integer NOT NULL, sealed bytea NOT NULL, withdrawn boolean NOT NULL, UNIQUE(user_id,lookup,revision)",
        ),
        (
            "application_packets",
            "application_id uuid NOT NULL,job_id uuid NOT NULL,artifact_id uuid NOT NULL,approval_id uuid,revision integer NOT NULL,state text NOT NULL CHECK(state IN ('needs_clarification','prepared','awaiting_approval','approved','handoff_started','uncertain','submitted','failed','cancelled','rejected','superseded')),digest varchar(64) NOT NULL,sealed bytea NOT NULL, UNIQUE(user_id,job_id,revision), FOREIGN KEY(user_id,application_id) REFERENCES applications(user_id,id), FOREIGN KEY(user_id,job_id) REFERENCES jobs(user_id,id), FOREIGN KEY(user_id,artifact_id) REFERENCES generated_artifacts(user_id,id), FOREIGN KEY(user_id,approval_id) REFERENCES approval_requests(user_id,id)",
        ),
    ]:
        op.execute(
            text(
                f"CREATE TABLE {table}(id uuid PRIMARY KEY DEFAULT gen_random_uuid(), user_id uuid NOT NULL REFERENCES users(id) ON DELETE CASCADE, created_at timestamptz NOT NULL DEFAULT now(), UNIQUE(user_id,id), {fields})"
            )
        )
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(
            f"CREATE POLICY tenant_scope ON {table} USING (user_id=NULLIF(current_setting('jody.user_id',true),'')::uuid) WITH CHECK (user_id=NULLIF(current_setting('jody.user_id',true),'')::uuid)"
        )


def downgrade() -> None:
    op.drop_table("application_packets")
    op.drop_table("vault_answers")
