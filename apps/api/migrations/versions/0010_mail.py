"""Incremental Gmail grants and private activity inbox."""

from alembic import op

revision = "0010_mail"
down_revision = "0009_handoff"


def upgrade() -> None:
    op.execute(
        "ALTER TABLE gmail_accounts ADD COLUMN pending_scope text, ADD COLUMN capabilities jsonb NOT NULL DEFAULT '{}'::jsonb"
    )
    op.execute(
        """CREATE TABLE mail_activity(id uuid primary key default gen_random_uuid(),user_id uuid not null references users(id) on delete cascade,event_key text not null,kind text not null,application_id uuid,sealed bytea not null,is_read boolean not null default false,created_at timestamptz not null default now(),unique(user_id,id),unique(user_id,event_key),foreign key(user_id,application_id) references applications(user_id,id))"""
    )
    op.execute("ALTER TABLE mail_activity ENABLE ROW LEVEL SECURITY")
    op.execute(
        "CREATE POLICY tenant_scope ON mail_activity USING(user_id=NULLIF(current_setting('jody.user_id',true),'')::uuid) WITH CHECK(user_id=NULLIF(current_setting('jody.user_id',true),'')::uuid)"
    )

    op.execute("""CREATE FUNCTION jody_mail_notice() RETURNS trigger LANGUAGE plpgsql AS $$
    DECLARE category text; BEGIN
      IF TG_TABLE_NAME='jobs' THEN category='opportunity';
      ELSIF TG_TABLE_NAME='approval_requests' THEN category='approval';
      ELSE category=CASE NEW.action WHEN 'handoff.needs_clarification' THEN 'clarification' WHEN 'gmail.disconnected' THEN 'provider_disconnected' WHEN 'gmail.failed' THEN 'worker_failure' END;
      END IF;
      IF category IS NOT NULL THEN INSERT INTO mail_activity(user_id,event_key,kind,sealed)
      VALUES(NEW.user_id,category||':'||NEW.id,category,''::bytea) ON CONFLICT DO NOTHING; END IF;
      RETURN NEW; END $$""")
    for table in ("jobs", "approval_requests", "audit_events"):
        op.execute(
            f"CREATE TRIGGER mail_notice AFTER INSERT ON {table} FOR EACH ROW EXECUTE FUNCTION jody_mail_notice()"
        )


def downgrade() -> None:
    op.execute("DROP FUNCTION jody_mail_notice() CASCADE")
    op.drop_table("mail_activity")
    op.execute("ALTER TABLE gmail_accounts DROP COLUMN pending_scope,DROP COLUMN capabilities")
