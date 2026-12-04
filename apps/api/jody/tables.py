"""PostgreSQL schema. Every link between tenant resources includes user_id."""

from datetime import datetime
from typing import Any
from uuid import UUID

from pgvector.sqlalchemy import Vector
from sqlalchemy import (
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Enum,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    LargeBinary,
    MetaData,
    String,
    Table,
    Text,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()
job_source = Enum(
    "whatsapp",
    "linkedin_feed",
    "linkedin_post",
    "manual",
    "gmail",
    "telegram",
    name="job_source_enum",
)
job_status = Enum(
    "discovered",
    "pending_approval",
    "tailoring",
    "applied",
    "outreach_active",
    "shortlisted",
    "assessment",
    "interview",
    "offer",
    "rejected",
    "scam_blocked",
    "skipped",
    name="job_status_enum",
)
apply_method = Enum(
    "cold_email",
    "linkedin_easy_apply",
    "greenhouse",
    "lever",
    "workday",
    "wellfound",
    "internshala",
    "custom_portal",
    name="apply_method_enum",
)
outreach_status = Enum(
    "queued",
    "connect_sent",
    "accepted",
    "dm_sent",
    "followup_sent",
    "replied",
    "failed",
    name="outreach_status_enum",
)
email_class = Enum(
    "application_ack",
    "assessment",
    "shortlist_interview",
    "offer",
    "rejection",
    "scam_spam",
    "unrelated",
    name="email_class_enum",
)


def uid() -> Column[UUID]:
    return Column("id", Uuid, primary_key=True, server_default=func.gen_random_uuid())


def user_id(*, primary: bool = False) -> Column[UUID]:
    return Column(
        "user_id",
        Uuid,
        ForeignKey("users.id", ondelete="CASCADE"),
        primary_key=primary,
        nullable=False,
    )


def timestamp(name: str = "created_at") -> Column[datetime]:
    return Column(name, DateTime(timezone=True), nullable=False, server_default=func.now())


def doc(name: str) -> Column[Any]:
    return Column(name, JSONB, nullable=False, server_default=text("'{}'::jsonb"))


def ref(field: str, parent: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(["user_id", field], [parent + ".user_id", parent + ".id"])


def entity(
    name: str, *fields: Column[Any] | CheckConstraint | UniqueConstraint | ForeignKeyConstraint
) -> Table:
    return Table(
        name, metadata, uid(), user_id(), *fields, timestamp(), UniqueConstraint("user_id", "id")
    )


users = Table(
    "users",
    metadata,
    uid(),
    Column("email", String(255), nullable=False, unique=True),
    Column("full_name", String(255), nullable=False),
    Column("is_active", Boolean, nullable=False, server_default=text("true")),
    timestamp(),
    timestamp("updated_at"),
)
profiles = Table(
    "candidate_profiles",
    metadata,
    user_id(primary=True),
    Column("github_username", String(100)),
    Column("linkedin_profile_url", Text),
    Column("portfolio_url", Text),
    Column("telegram_chat_id", BigInteger, unique=True),
    doc("telegram_config"),
    Column("resume_git_repo_url", Text),
    Column("resume_master_branch", String(50), server_default="main"),
    Column("master_latex_template", Text),
    doc("profile_vault_json"),
    Column("candidate_revision", Integer, nullable=False, server_default="0"),
    Column("candidate_ciphertext", LargeBinary),
    doc("onboarding_steps"),
    timestamp("updated_at"),
)
settings = Table(
    "user_settings",
    metadata,
    user_id(primary=True),
    *[
        Column(k, Integer, nullable=False, server_default=str(v))
        for k, v in [
            ("min_trust_score_auto_apply", 80),
            ("min_ats_score_threshold", 82),
            ("max_daily_linkedin_connects", 12),
            ("max_daily_linkedin_dms", 20),
        ]
    ],
    *[
        Column(k, Boolean, nullable=False, server_default=text("false"))
        for k in ["outbound_enabled", "auto_trash_scams", "auto_archive_rejections"]
    ],
    CheckConstraint(
        "min_trust_score_auto_apply BETWEEN 0 AND 100 AND min_ats_score_threshold BETWEEN 0 AND 100"
    ),
    CheckConstraint(
        "max_daily_linkedin_connects BETWEEN 0 AND 1000 AND max_daily_linkedin_dms BETWEEN 0 AND 1000"
    ),
)
control = Table(
    "system_control",
    metadata,
    Column("singleton", Boolean, primary_key=True),
    Column("is_system_paused", Boolean, nullable=False, server_default=text("true")),
    CheckConstraint("singleton"),
)
identities = Table(
    "login_identities",
    metadata,
    user_id(primary=True),
    Column("invite_email", Text, nullable=False, unique=True),
    Column("invite_until", DateTime(timezone=True), nullable=False),
    Column("subject", Text, unique=True),
)
sessions = Table(
    "sessions",
    metadata,
    Column("digest", String(64), primary_key=True),
    Column("device_id", Uuid, nullable=False, unique=True, server_default=func.gen_random_uuid()),
    Column("renew_until", DateTime(timezone=True)),
    user_id(),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
companies = entity("companies", Column("name", Text, nullable=False), Column("domain", Text))
sources = entity(
    "job_sources",
    Column("kind", job_source, nullable=False),
    Column("identifier", Text, nullable=False),
    Column("is_whitelisted", Boolean, nullable=False, server_default=text("false")),
    UniqueConstraint("user_id", "kind", "identifier"),
)
jobs = entity(
    "jobs",
    Column("canonical", JSONB(none_as_null=True)),
    Column("screening", JSONB(none_as_null=True)),
    Column("fingerprint", String(64), nullable=False),
    Column("description", Text, nullable=False),
    Column("source_url", Text),
    Column("role", Text),
    Column("location", Text),
    Column("is_remote", Boolean),
    Column("application_url", Text),
    Column("recruiter_email", String(255)),
    Column("company_id", Uuid),
    ref("company_id", "companies"),
    Column("status", job_status, nullable=False, server_default="discovered"),
    UniqueConstraint("user_id", "fingerprint"),
)
Index(
    "job_screening_queue",
    jobs.c.user_id,
    jobs.c.id,
    postgresql_where=text("canonical IS NOT NULL AND screening IS NULL"),
)
observations = entity(
    "source_observations",
    Column("facts", JSONB),
    Column("sighting_key", Text),
    UniqueConstraint("user_id", "sighting_key"),
    Column("job_id", Uuid, nullable=False),
    ref("job_id", "jobs"),
    Column("source", job_source, nullable=False),
    Column("source_id", Uuid),
    ref("source_id", "job_sources"),
)
events = entity(
    "job_events",
    Column("job_id", Uuid, nullable=False),
    ref("job_id", "jobs"),
    Column("kind", job_status, nullable=False),
)
trust = entity(
    "trust_evaluations",
    Column("job_id", Uuid, nullable=False),
    ref("job_id", "jobs"),
    Column("score", Integer, nullable=False),
    CheckConstraint("score BETWEEN 0 AND 100"),
    Column("risk_flags", JSONB, nullable=False),
    doc("evidence"),
    Column("rules_version", Text, nullable=False),
)
projects = entity(
    "github_projects",
    Column("repo_url", Text, nullable=False),
    Column("commit_sha", Text, nullable=False),
    Column("description", Text),
    Column("readme_summary", Text),
    Column("tech_stack", JSONB),
    Column("live_links", JSONB),
    doc("verified_metrics"),
    Column("embedding", Vector()),
    UniqueConstraint("user_id", "repo_url", "commit_sha"),
)
resumes = entity(
    "resume_versions",
    Column("latex_source", Text, nullable=False),
    Column("template_revision", Text, nullable=False),
    Column("job_id", Uuid),
    ref("job_id", "jobs"),
    doc("claim_manifest"),
)
artifacts = entity(
    "generated_artifacts",
    Column("sealed_package", LargeBinary),
    Column("input_digest", String(64)),
    UniqueConstraint("user_id", "input_digest"),
    Column("resume_version_id", Uuid),
    ref("resume_version_id", "resume_versions"),
    Column("job_id", Uuid, nullable=False),
    ref("job_id", "jobs"),
    Column("kind", Text, nullable=False),
    Column("storage_key", Text, nullable=False),
    Column("sha256", String(64), nullable=False),
    CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'"),
    Column("ats_score", Integer),
    CheckConstraint("ats_score BETWEEN 0 AND 100"),
)
applications = entity(
    "applications",
    Column("job_id", Uuid, nullable=False),
    ref("job_id", "jobs"),
    Column("method", apply_method, nullable=False),
    Column("status", job_status, nullable=False, server_default="discovered"),
    Column("resume_version_id", Uuid),
    ref("resume_version_id", "resume_versions"),
    UniqueConstraint("user_id", "job_id", "method"),
)
application_statuses = entity(
    "application_statuses",
    Column("application_id", Uuid, nullable=False),
    ref("application_id", "applications"),
    Column("status", job_status, nullable=False),
    Column("reason", Text),
)
outreach = entity(
    "recruiter_outreach",
    Column("application_id", Uuid, nullable=False),
    ref("application_id", "applications"),
    Column("recipient", Text, nullable=False),
    Column("draft", Text, nullable=False),
    Column("status", outreach_status, nullable=False, server_default="queued"),
)
mail = entity(
    "email_events",
    Column("application_id", Uuid),
    ref("application_id", "applications"),
    Column("message_id", Text, nullable=False),
    Column("event_key", Text, nullable=False),
    Column("classification", email_class, nullable=False),
    doc("previous_labels"),
    UniqueConstraint("user_id", "event_key"),
)
connections = entity(
    "integration_connections",
    Column("provider", Text, nullable=False),
    Column("encrypted_credentials", LargeBinary, nullable=False),
    Column("credentials_iv", LargeBinary, nullable=False),
    Column("key_version", Integer, nullable=False),
    CheckConstraint(
        "octet_length(credentials_iv) = 12 AND octet_length(encrypted_credentials) >= 16"
    ),
    UniqueConstraint("user_id", "provider"),
)
approvals = entity(
    "approval_requests",
    Column("application_id", Uuid),
    ref("application_id", "applications"),
    Column("action", Text, nullable=False),
    Column("destination", Text, nullable=False),
    Column("content_digest", String(64), nullable=False),
    CheckConstraint("content_digest ~ '^[0-9a-f]{64}$'"),
    Column("status", Text, nullable=False, server_default="pending"),
    CheckConstraint("status IN ('pending','approved','rejected','consumed','revoked')"),
    Column("expires_at", DateTime(timezone=True), nullable=False),
)
blocks = entity(
    "blocked_entities",
    Column("kind", Text, nullable=False),
    CheckConstraint("kind IN ('company','domain','email')"),
    Column("value", Text, nullable=False),
    Column("reason", Text, nullable=False),
    UniqueConstraint("user_id", "kind", "value"),
)
tasks = entity(
    "background_tasks",
    Column("kind", Text, nullable=False),
    Column("status", Text, nullable=False, server_default="pending"),
    CheckConstraint("status IN ('pending','succeeded','failed')"),
    Column("next_publish_at", DateTime(timezone=True), nullable=False, server_default=func.now()),
)
audits = entity(
    "audit_events",
    Column("action", Text, nullable=False),
    Column("resource_id", Uuid),
    doc("details"),
)
commands = Table(
    "idempotency_keys",
    metadata,
    user_id(primary=True),
    Column("key", Uuid, primary_key=True),
    Column("request_digest", String(64), nullable=False),
    doc("response"),
    timestamp(),
)

uploaded_resumes = entity(
    "uploaded_resumes",
    Column("label", String(160), nullable=False),
    Column("target_role", String(160)),
    Column("byte_size", Integer, nullable=False),
    Column("ciphertext", LargeBinary, nullable=False),
    CheckConstraint("byte_size BETWEEN 1 AND 5242880"),
)

career_sources = entity(
    "career_sources",
    Column("kind", Text, nullable=False),
    Column("fingerprint", String(64), nullable=False),
    Column("original", LargeBinary, nullable=False),
    Column("extraction", LargeBinary, nullable=False),
    UniqueConstraint("user_id", "fingerprint"),
)
career_versions = entity(
    "career_versions",
    Column("revision", Integer, nullable=False),
    Column("decisions", JSONB, nullable=False),
    UniqueConstraint("user_id", "revision"),
)
career_cache = entity(
    "career_cache",
    Column("cache_key", String(64), nullable=False),
    Column("payload", LargeBinary, nullable=False),
    UniqueConstraint("user_id", "cache_key"),
)
career_usage = entity(
    "career_usage",
    Column("operation", Text, nullable=False),
    Column("model", Text, nullable=False),
    Column("tokens", Integer),
    Column("cost_microusd", Integer, nullable=False, server_default="0"),
)
career_proposals = entity(
    "career_proposals",
    Column("application_id", Uuid, nullable=False),
    ref("application_id", "applications"),
    Column("baseline_id", Uuid, nullable=False),
    ref("baseline_id", "career_sources"),
    Column("resume_version_id", Uuid, nullable=False),
    ref("resume_version_id", "resume_versions"),
    Column("revision", Integer, nullable=False),
)

# The OAuth grant is separate from manually provisioned integration credentials.
gmail_accounts = Table(
    "gmail_accounts",
    metadata,
    user_id(primary=True),
    Column("account", Text),
    Column("pending_scope", Text),
    doc("capabilities"),
    Column("grant", LargeBinary),
    Column("state", Text, nullable=False, server_default="Disconnected"),
    Column("history_id", Text),
    doc("policy"),
    Column("last_success", DateTime(timezone=True)),
    Column("state_hash", String(64)),
    Column("session_hash", String(64)),
    Column("verifier", LargeBinary),
    Column("expires", DateTime(timezone=True)),
)
gmail_runs = entity(
    "gmail_runs",
    Column("status", Text, nullable=False),
    Column("attempts", Integer, nullable=False, server_default="0"),
    Column("due", DateTime(timezone=True), nullable=False, server_default=func.now()),
    doc("progress"),
    doc("counts"),
    Column("finished", DateTime(timezone=True)),
)
gmail_messages = entity(
    "gmail_messages",
    Column("account_key", String(64), nullable=False),
    Column("message_key", Text, nullable=False),
    Column("classification", Text, nullable=False),
    UniqueConstraint("user_id", "account_key", "message_key"),
)
gmail_evidence = entity(
    "gmail_job_evidence",
    Column("message_id", Uuid, nullable=False),
    ref("message_id", "gmail_messages"),
    Column("job_id", Uuid, nullable=False),
    ref("job_id", "jobs"),
    Column("platform", Text, nullable=False),
    Column("needs_review", Boolean, nullable=False),
    doc("facts"),
    UniqueConstraint("user_id", "message_id", "job_id"),
)

vault_answers = entity(
    "vault_answers",
    Column("lookup", String(64), nullable=False),
    Column("revision", Integer, nullable=False),
    Column("sealed", LargeBinary, nullable=False),
    Column("withdrawn", Boolean, nullable=False),
    UniqueConstraint("user_id", "lookup", "revision"),
)
packets = entity(
    "application_packets",
    Column("application_id", Uuid, nullable=False),
    ref("application_id", "applications"),
    Column("job_id", Uuid, nullable=False),
    ref("job_id", "jobs"),
    Column("artifact_id", Uuid, nullable=False),
    ref("artifact_id", "generated_artifacts"),
    Column("approval_id", Uuid),
    ref("approval_id", "approval_requests"),
    Column("revision", Integer, nullable=False),
    Column("state", Text, nullable=False),
    Column("digest", String(64), nullable=False),
    Column("sealed", LargeBinary, nullable=False),
    UniqueConstraint("user_id", "job_id", "revision"),
    CheckConstraint(
        "state IN ('needs_clarification','prepared','awaiting_approval','approved','handoff_started','uncertain','submitted','failed','cancelled','rejected','superseded')"
    ),
)

mail_activity = entity(
    "mail_activity",
    Column("event_key", Text, nullable=False),
    Column("kind", Text, nullable=False),
    Column("application_id", Uuid),
    ref("application_id", "applications"),
    Column("sealed", LargeBinary, nullable=False),
    Column("is_read", Boolean, nullable=False, server_default=text("false")),
    UniqueConstraint("user_id", "event_key"),
)
