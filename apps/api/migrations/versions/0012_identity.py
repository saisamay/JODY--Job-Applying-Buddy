"""Invited identity bindings and bounded session rotation."""

from alembic import op

revision = "0012_identity"
down_revision = "0011_channels"


def upgrade() -> None:
    op.execute("""CREATE TABLE login_identities (
      user_id uuid PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
      invite_email text NOT NULL UNIQUE, invite_until timestamptz NOT NULL, subject text UNIQUE
    )""")
    op.execute("ALTER TABLE login_identities ENABLE ROW LEVEL SECURITY")
    op.execute("""CREATE POLICY tenant_scope ON login_identities
      USING(user_id=NULLIF(current_setting('jody.user_id',true),'')::uuid)""")
    op.execute("""CREATE FUNCTION jody_login_target(p_sub text,p_email text) RETURNS uuid
      LANGUAGE sql STABLE SECURITY DEFINER SET search_path=pg_catalog AS $$
      SELECT i.user_id FROM public.login_identities i JOIN public.users u ON u.id=i.user_id
      WHERE u.is_active AND (i.subject=p_sub OR (i.subject IS NULL AND i.invite_until>now()
      AND i.invite_email=p_email AND NOT EXISTS(SELECT FROM public.login_identities b WHERE b.subject=p_sub)))
      $$""")
    op.execute("REVOKE ALL ON FUNCTION jody_login_target(text,text) FROM PUBLIC")
    op.execute(
        "ALTER TABLE sessions ADD device_id uuid NOT NULL UNIQUE DEFAULT gen_random_uuid(), ADD renew_until timestamptz"
    )


def downgrade() -> None:
    op.execute("ALTER TABLE sessions DROP device_id, DROP renew_until")
    op.execute("DROP FUNCTION jody_login_target(text,text)")
    op.drop_table("login_identities")
