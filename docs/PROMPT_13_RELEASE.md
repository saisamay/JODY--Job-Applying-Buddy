# Prompt 13 — Production Private Beta Release

Release date: December 5, 2026
Application release: 8cb5c74
Infrastructure configuration: 4237c116
Estimated acceptance score: 97/100

## Deployment

- Vercel: Protected Next.js frontend
- Render: FastAPI backend
- Neon: PostgreSQL production database
- Redis: Hosted queue infrastructure
- Schema revision: 0012_identity
- pgvector: 0.8.7

Workspace:
https://jody-private-beta.vercel.app

## Verified release evidence

- Original 31 tables and 12 rows reconciled.
- Post-migration 30 application tables and 11
  original rows reconciled.
- Production schema upgraded successfully.
- Restricted database runtime established.
- Certificate-verified TLS confirmed.
- No elevated runtime privileges.
- Production tenant isolation verified.
- Google authentication and session lifecycle tested.
- Gmail read-only consent completed.
- Two emails produced seven stored vacancies.
- Seven job evidence associations persisted.
- Repeated synchronization preserved record counts.
- Hosted credential encryption verified.
- Global safety pause restored.
- No background tasks present.
- Outbound and destructive mailbox operations disabled.
- Temporary database inbound access removed.
- Legacy hosted credentials removed.
- Original and post-cutover encrypted backups verified.
- GitHub Foundation CI run 47520234872 passed.
- Render Blueprint planning returned no_changes.

## Recovery

Original Render database retained for recovery,
subject to its provider expiration policy.

Encrypted pre-cutover and post-cutover backups
are retained outside the repository.

Recovery credentials and encryption material
must remain outside version control.

## Known limitations

- Gmail processing remains paused.
- Live synchronization produced no duplicate records,
  but exact original-message replay was not established.
- Latest backup passed integrity and readability
  verification but not a full restoration drill.
- Gmail discovery depends on the shared dispatch gate.
- Hosted resume compilation is restricted.
- WhatsApp and Telegram are not activated.
- Automatic application submission is disabled.

## Cost

No additional paid infrastructure provisioned.
No additional Codex credits consumed during
the manual production cutover.

## Release decision

Working production deployment retained with
external processing paused.

Recommended for controlled private-beta use
and progression to Prompt 14, with the documented
limitations retained as follow-up requirements.
