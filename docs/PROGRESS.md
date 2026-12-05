# JODY progress

## Phase 0 · Planning checkpoint · 2026-11-23

| Item | Observed state |
|---|---|
| Starting point | Empty checkout and unborn main. The authorized public GitHub origin initially advertised no refs. No source, existing test command, CI workflow, environment template or deployment manifest was present. |
| Source | Recovered the formerly titled AutoApply AI PDF from the owner's local Downloads, verified the title and all eight printed pages and copied it locally to docs/JODY_PRD.pdf. SHA-256 and the truncated DDL boundary are in the build contract. Only the seven planning documents are intended for this public Git commit. |
| Planning output | Contract, 55-row requirements matrix, component and route design, private MVP and production roadmap, cost plan and two handoff ledgers. All application work is outstanding. |
| Local tooling | Git, Node/npm, Docker CLI, PostgreSQL client and PDF extraction tools found. Tectonic, Redis server and Vercel/Render CLIs were absent from PATH. Runtime services and Docker daemon have not been qualified. |
| GitHub | Public repo metadata readable, local HTTPS Git credentials and gh login unavailable. Existing SSH agent successfully authenticated to GitHub on port 443. Authorized target is saisamay/JODY--Job-Applying-Buddy, branch main. |
| Design and portfolio | Figma screenshot returned for node 131:1408. Architecture records observed layout cues. The portfolio URL resolved, but the web reader returned no extractable text. No candidate fact was imported or verified. |
| Integrations | GitHub, Figma, Gmail and Render connector tools are exposed to the development session. No personal mailbox data was accessed. Render reported no selected workspace. No Vercel connector or project link was found. Telegram, resume Git, portal access and runtime credentials are unconfigured in the repository. |
| Deployment evidence | Initial public GitHub checks found zero workflows and deployments. No application or provider target is defined in this checkout. External account-level links are unverified. No infrastructure was provisioned. |
| Application tests | No application exists at this checkpoint. Zero runtime features have been verified. |

## Verification record

A local Python validation against the original PDF and Markdown passed. It found seven documents, 16 resolving local links, 55 unique IDs with six populated fields each, valid priority/status values and no undefined requirement references. PDF text extraction matched eight numbered footers and the source SHA-256. Parsing page 7 and comparing method/path pairs against the architecture matched all 18. The screenshot and rendered page 6 were also visually inspected.

For a repeat check, use `sha256sum docs/JODY_PRD.pdf`, `pdfinfo docs/JODY_PRD.pdf`, and `pdftotext -f 7 -l 7 -layout docs/JODY_PRD.pdf -` to compare the source ledger. Run `git diff --cached --check` and inspect staged paths and secret signatures before committing. The phase report supplies the SHA and post-push observations.

Use `git log -1 --format='%H %s' -- docs/PROGRESS.md` to identify the commit containing this checkpoint. The current commit cannot embed its own SHA. For each later phase append the prior verified SHA, current requirements and test commands/results, any real-provider validation, push/deploy evidence or blockers, and the next action. Keep phase 0's baseline as historical evidence.

## Outstanding gates

The next development slice uses fixtures and can run locally after the owner starts implementation. Real candidate evidence, resume template, provider entitlements, retention choices and hosting budget belong to later gates. Hosting requires an identified Vercel project and confirmed Render workspace/service mapping with deployment read/trigger access. Any billable addition needs a separately approved estimate. [Next action](NEXT_STEP.md)

## Phase 1A · Local foundation and manual intake · 2026-11-23

**Starting revision** was aea642122d4b0ccb90b4fa4de322c8999283b647 on main. The owner selected FastAPI, SQLAlchemy and Alembic for the backend. This supersedes the provisional Node backend choice in phase 0.

| Area | Delivered and observed locally |
|---|---|
| Workspace | Next.js App Router, TypeScript, Tailwind, labeled sign-in and intake forms, keyboard focus, accessible feedback and saved jobs list. Next server actions call FastAPI using types generated from its OpenAPI document. |
| API and persistence | Closed owner login with expiring hashed sessions, scoped reads and atomic manual intake. Owner, job, observation and event writes use a PostgreSQL migration. Concurrent identical requests produce one job, observation and event. |
| Infrastructure | PostgreSQL 16 with vector, Redis-compatible broker, Alembic, structured request logs, sanitized errors, live and ready probes. A worker command checks the broker. No job automation or external providers were enabled. |
| Developer workflow | Local-only environment template and initializer, dependency locks, lint/format/type settings, Ubuntu startup script and runbook, GitHub Actions workflow with Compose and browser smoke. |
| Database tests | Real pgvector distance query, migration upgrade/check/downgrade/upgrade, dependency-failure readiness, invalid inputs, session revocation on sign-out, concurrent intake, cross-owner denial and fresh API lifespan persistence. Nine pytest tests passed. |
| Browser tests | Headless Chrome passed owner login, save, reload, duplicate retry and sign-out through the actual frontend and API. Passed once against the optimized build and again against the development server after restarting both processes with the same database. |
| Other gates | Ruff lint/format, strict mypy, ESLint, Prettier, TypeScript, OpenAPI type generation and optimized Next build. Exact commands are in the runbook and CI workflow. |

**Local environment difference.** Docker Compose configuration validation passed. The local account lacks permission to open the Docker socket. Equivalent user-owned PostgreSQL 16, pgvector and Redis 7 processes supplied the live services on loopback ports 55432 and 56379. The local stack uses synthetic data and a generated private .env. GitHub Actions independently started the Compose containers on Ubuntu and passed the full suite against them.

**Release boundary.** No Vercel project or Render service binding is in the checkout. No paid resource or hosted application is part of this phase. The authenticated intake slice contributes to the broader matrix rows. Future work includes database row-level security for hosted tenants, pipeline features, outbox and a real task consumer. The next slice is [the durable local outbox](NEXT_STEP.md). [Ubuntu runbook](../README.md)

**Published checkpoint.** Verified GitHub main contained implementation commit f5998b39fdf91d05b4b01b814286f5d7b25c8281. The Foundation run passed dependency installation, Compose startup, backend tests, contract regeneration, frontend checks, build and real browser round trip. GitHub reported zero deployments for that SHA. Additional local smoke verified keyboard sign-in, skip navigation and no horizontal overflow at a 375px viewport. [Passing CI run](https://github.com/saisamay/JODY--Job-Applying-Buddy/actions/runs/45109350483)

## Phase 1B · Secure data foundation · 2026-11-23

Started from verified main revision 31809c9408aba9b6c83960af66bfab587a9858a7. Applied Alembic 0002_secure_data to the local PostgreSQL 16 database after taking a private backup. The job count matched before and after upgrade. Alembic reports head and no metadata drift.

| Scope | Verified result |
|---|---|
| Storage | 24 application tables cover the requested PRD domains. All 22 tenant-owned tables have a required user_id. Users is the identity root and system_control is installation-wide. All five PRD enums match the printed labels and order. Disposable migration tests preserve legacy identities, sessions, jobs, observations and events. |
| Authorization | Private owner login, active/expiry checks and session revocation protect versioned routes. The application uses a separate restricted database login. Row policies and composite foreign keys enforce tenant scope. No signup endpoint exists. |
| Secrets and controls | AES-256-GCM encrypts credentials with fresh nonces and user/provider binding. Profile and audit responses omit secrets. Settings default to disabled outbound, Trash and archive. The operator can pause or resume tasks from the dashboard. |
| Retries and audit | Concurrent commands with the same key commit once. Reusing a key for different input returns 409. Replaying an old resume receipt leaves a later pause intact. The runtime role cannot mutate existing audit events. |
| Worker | One-shot local probe uses a durable PostgreSQL pending row and a Redis UUID. Tests cover queue loss and republication, duplicate delivery, pause at dispatch and concurrent pause fencing. Real provider dispatch is disabled. |
| Regression checks | 18 pytest tests passed with a migrated disposable database and real Redis. Ruff lint/format, strict mypy, OpenAPI regeneration, ESLint, TypeScript, Prettier and optimized Next build passed. Headless Chrome passed login, task resume/pause, manual intake, retry, reload and sign-out on the live local stack. |

**Checkpoint evidence.** Local readiness reported PostgreSQL and Redis healthy. The owner-selected defaults were restored after the smoke test. No credentials or private backup were staged. The phase report records the pushed SHA, CI run and hosting disposition. Cloud targets, public signup, automated key rotation and live provider permissions remain future work. [Next slice](NEXT_STEP.md)

## Candidate profile and onboarding · Prompt 4 prerequisite · 2026-11-23

Starting checkpoint was a506aa4a434652941b4e73fc996cdb4d39aad86c on main. The owner requested onboarding ahead of live GitHub import or Figma implementation.

**Implementation audit.** Reviewed migrations 0001/0002, users and candidate_profiles, the existing profile/settings endpoints, opaque session and tenant dependencies, runtime grants/RLS, integration secret handling, resume_versions and generated_artifacts, idempotency/audit handling, OpenAPI generation and the server-side client. The original resume schema represents generated LaTeX revisions tied to preparation. Candidate-uploaded PDFs have their own tenant-owned storage. The existing identity, links, settings, integration and login paths remain the canonical implementations.

| Area | Delivered and verified |
|---|---|
| Migration | Additive 0003_candidate extends candidate_profiles with an encrypted private payload, revision and step state. uploaded_resumes has a tenant key, bounded size and row policy. Existing data and sessions are preserved. |
| Profile and provenance | All requested groups are editable. Private suggestions are separate from saved values. Explicit field review records an evidence reference. Editing the field clears its verification. Private notes, new personal fields and uploaded file contents are encrypted. |
| Onboarding | Eight ordered steps persist across requests. Five optional sections support skip and later completion. Final confirmation requires completed basic identity and permissions review. Revising data or permissions invalidates the affected reviews. |
| Application preparation | A read-only preview returns relevant, supplied answers and clarification questions. Only reviewed qualification fields qualify. Portfolio use and file selection are explicit. Outbound controls still require action-specific approval. |
| Prompt 4 interface | Typed FastAPI contracts, regenerated TypeScript definitions and a server-side candidate client support profile, suggestions, review, onboarding, settings, uploads and preparation. The landing page was outside this phase. |
| Local owner record | The supplied suggestion groups were saved through the authenticated local API and read back as user-provided suggestions. No candidate identities, files or suggestion values were added to the Git changes. |
| Verification | Disposable PostgreSQL migration and rollback, Alembic metadata check, 23 backend tests including tenant isolation, concurrent retries, edit conflicts, encryption, skip/reopen and role-specific file handling. Ruff, mypy, frontend lint/type/format, production build and existing Chrome round trip passed. |

Local PostgreSQL was backed up before upgrading to 0003_candidate. The phase report records the pushed SHA, CI and deployment disposition. Application providers remain disabled. [Prompt 4 handoff](NEXT_STEP.md)

## Career intelligence · 2026-11-23

Started on verified main commit `f69d758294459a20a44e94a76201eca927dd1d78`. The new career API reuses private sessions, tenant policies, idempotency receipts, onboarding sources, job deduplication, application methods and resume versions. Migration `0004_career` adds five tables. A private local backup preceded the upgrade. Alembic reported the new head and no metadata drift.

| Area | Checkpoint evidence |
|---|---|
| Knowledge base | Text-readable PDFs, DOCX, LaTeX, multiple resume variants, pinned repository evidence, portfolio snapshots and reviewed candidate fields. Tests cover twelve fact categories, original bytes, citations, conflicting versions, explicit rejection, stale review and historical reconstruction. |
| Matching and tailoring | Structured job clauses, semantic retrieval, ranked evidence, separate eligibility and preference handling. A services baseline beat the mobile variant for an API job. The draft retained the original education and internship dates and cited supporting repository work. A partially aligned job produced clarification questions for GraphQL and Redis. |
| Inference and budget | The default mock works offline. The installed local Ollama llama3:latest model served both structured chat and 4,096-dimensional embeddings with synthetic inputs. The end-to-end provider test checked cited evidence and token accounting. A slow local run exposed an overly short timeout. The adapter now bounds generation per operation and allows a longer local response window. Both adapters have zero API charges. |
| External data | An in-memory public-source smoke read a pinned GitHub document. The owner's public portfolio redirected to its www hostname and yielded one static description. The importer validates same-site redirects and retains source provenance. These probes persisted no personal claims. |
| MCP and authorization | Official SDK negotiated 2026-07-28 both in tests and over a real stdio subprocess backed by the loopback API. Tests checked read resources, proposal-only tools, foreign resources, session revocation, blocklists and proposal replay. No deployment, submission or email tool is exposed to the model. |

**Labeled evaluation.** The 12 synthetic postings in `tests/fixtures/career_labels.json` have seven promising and five non-promising labels. Strong Match and Potential Match count as positive. The mock pipeline returned 6 true positives, 5 true negatives, 0 false positives and 1 false negative. Precision was **100% (6/6)** and recall **85.7% (6/7)**. Different services titles matched API work. An unsupported eight-year minimum stayed visible and missing clearance required review. The false negative involved transactional schema modeling versus relational database design. These numbers describe this fixture set. The live local-model smoke measures integration separately.

**Verification.** All 37 pytest tests passed locally with the optional live Ollama test enabled. The CI profile runs 36 tests and skips the installed-model smoke. The checks cover migration from the legacy seed, downgrade and clean upgrade, row policies, authenticated API behavior, ingestion formats, MCP boundaries, model-output containment, matching, proposals, and metered cache reuse. Ruff, strict mypy, pip dependency checks, regenerated OpenAPI/TypeScript contracts, frontend lint/type/format, production build and the authenticated Chrome round trip passed. PostgreSQL and Redis reported ready on the local stack.

**Handoff.** CI01–CI10 record this slice. The final phase report records the exact pushed SHA and remote checks. Hosting requires a Vercel project mapping and an authorized Render workspace/service mapping. Prompt 8 starts from a reviewed application-linked proposal, a pinned private template and a synthetic PDF golden fixture. [Next step](NEXT_STEP.md)

## Public landing and private dashboard · 2026-11-23

Starting revision on main was `c0dae603e81ab60a9f53ac4248992c404e02e6b2`. The exact Figma node 131:1408 returned a screenshot. Editable layer context was unavailable. The landing page uses original contour artwork, local fonts, JODY copy, public fixture search and an interactive product preview. The private dashboard has twelve sections backed by owner-scoped APIs. New workspace projections and audited policy writes reuse the existing schema, session, runtime role and tenant policies.

The browser regression traversed both experiences at 360, 390, 768, 1024 and 1440 pixels. It checked visible-element bounds, real sign-in and sign-out, pause, job intake and comparison, private PDF upload, preview, rename and deletion, and domain policy changes. Automated accessibility checks covered the landing and overview at both extremes and all private sections at 390 pixels. Both the responsive captures and the browser mutations used a disposable migrated database. [Screenshot gallery](screenshots/ui/README.md)

Python lint, formatting, mypy and dependency checks passed. The backend suite passed 37 tests and skipped the opt-in local-model smoke. TypeScript, ESLint, Prettier, contract generation, the production build and the end-to-end browser run passed locally. Public discovery uses sample openings. Approval decisions, outbound delivery, live Gmail sync and generated-PDF ATS scoring remain pending. The local product runs at `http://127.0.0.1:3000`. No Vercel project or Render service is mapped in this checkout. The phase report records the pushed SHA and CI disposition. [Next implementation checkpoint](NEXT_STEP.md)

## Private preview deployment preparation · 2026-11-24

Starting commit on main was `035723de337985ee7c2b6c7f4fc81fb92c32e4a4`. Prepared a free-only Render Blueprint, non-root Docker entrypoint, locked and repeatable migrations, protected Vercel Preview configuration, server-enforced automation restrictions and a hosted smoke test. The production web build, TypeScript, lint and formatting passed locally. The backend suite passed 39 tests with the opt-in local-model test skipped. A disposable database booted twice through the preview entrypoint. The preview HTTP/browser smoke verified database readiness, authorization, cookie flags, lock, sign-out and navigation at 390 and 1440 pixels. The workstation's Docker socket denied access. CI includes the actual Docker image build and a running-container browser test. Provider resource IDs, live URLs and hosted verification require independent checks after the deployment configuration is pushed. [Environment and deployment instructions](PRIVATE_PREVIEW.md)

### Hosted release verified · 2026-11-24

Render applied the reviewed three-resource Free Blueprint in the confirmed workspace. Both providers identify application commit `6e2ee8af0d90a8b763b4b550f512184bac90371b` on main. Render deployment `dep-dc2gvvuk1f9s73fvqkv0` reached live. Vercel deployment `dpl_9Fn2tKrFk4hmyZcxTtSvxJATjK4h` reached ready under Preview protection. A separate owner-approved empty initializer satisfied Vercel's first-deployment rule. [Live URLs and expiry](PRIVATE_PREVIEW.md#verified-release-on-24-november-2026)

GitHub CI passed the full workflow including build and startup of the non-root Docker image and browser tests. The local regression visited both experiences at five widths. Hosted verification checked HTTP-to-HTTPS redirect, liveness, PostgreSQL and Key Value readiness, unauthenticated API rejection, successful owner login, secure cookie attributes, denial of an attempted automation resume, sign-out revocation, and desktop/mobile navigation at 1440 and 390 pixels. The anonymous frontend request reached Vercel Authentication. The deployment has no worker and external integrations are disabled. [Deployment CI](https://github.com/saisamay/JODY--Job-Applying-Buddy/actions/runs/45325199972)

## Prompt 5.5 integration and infrastructure contract · 2026-11-25

Started on `359b41951060ab4c5101d73a83a0f689cd013ab0`. Recovered and read the 14-page autonomous specification from the owner's local Downloads; its checksum and local path are in [Integrations](INTEGRATIONS.md). The six handoff documents cover provider setup, per-user onboarding, consent and zero-spend routing, encrypted restore and card-free compute. Twelve acceptance rows IC01–IC12 track delivered and future work. No public registration, production migration, external sending or real pairing was enabled.

Implemented the protected connection-card contract and BYOK vault slots, confirmed credential removal, authenticated operator read checks and loopback Gmail PKCE/refresh verification. The hosted callback is reserved for future tenant linking. The new worker interface requires an explicit tenant. Ubuntu service/timer definitions passed systemd verification and were left uninstalled. A disposable PostgreSQL 16 restore passed row-count, RLS, grants, vector and decryption checks. Direct production inventory was blocked by Render's internal-only DB access. Existing Render readiness returned 200 and anonymous Vercel access still reached its protection boundary. The application deployed on both platforms remains `6e2ee8a`.

Verification included lint, migrations, Python type checking, dependency checks, generated TypeScript contracts, production build, five-width browser regression including BYOK insert/remove, and private-preview smoke at 390/1440 pixels. The opt-in real Ollama suite passed (53 tests at the time of the run); the final default suite passed 53 tests and skipped only the opt-in live test, including the subsequently added two-tenant BYOK check. Google exchange/profile responses in the tests were fixtures. The public OpenRouter model catalog and real local Ollama were accessible; private provider keys were never supplied to these tests. See [the credential guide](SECRETS_CHECKLIST.md) for individual operator checks. Prompt 6 requires a separate instruction.

## Prompt 6 · 27 November 2026

Verified clean main at ccb78a7 against GitHub, including the Neon CA ordering and Groq fixes. Local baseline readiness confirmed PostgreSQL and Redis. The API now enrolls separate encrypted readonly Gmail grants, checkpoints filtered incremental intake in PostgreSQL and shows evidence in the dashboard. The worker supports bounded foreground or operator-scheduled reads. Hosted automation remains locked. No owner mailbox read, external message, hosted migration or deployment occurred.

Local default suite passed 64 tests with one opt-in Ollama test skipped. The first opt-in career test encountered a local model 503. Production frontend build, type checks, formatting and the five-width browser suite passed. Synthetic intake examined four messages, found two relevant alerts and extracted three openings, stored two unique jobs and associated one duplicate. One message required review and no processing failures occurred. A replay inserted zero additional jobs. The [owner handoff](NEXT_STEP.md) records the live-test gate.

The follow-up validation checked expiry and a missing replacement refresh token against a stored synthetic grant. A second opt-in career inference run timed out after 180 seconds and returned 503; the local model catalog was reachable. The default suite stayed green. This optional provider remains unverified for this release on the 8 GB host.

## Prompt 6.1 · 27 November 2026

Rotated the exposed local owner login key, revoked one owner session, verified old-key rejection and new-key login, then closed the verification session. Updated the local Gmail adapter, durable identity/source observation writes, finalization, dashboard, secure provider loader and repair dry-run tooling. The corrected normal launcher brought the local database to 0006_gmail_source. FastAPI received the two Google settings, Next received zero recognized provider settings, readiness passed, and record counts were 46 jobs and nine receipts before and after, with the same history cursor. The dry-run implementation was exercised only against synthetic Gmail transport. No original messages were retrieved and no job repair was applied.

Local regression: 71 Python tests passed and the opt-in career Ollama test was skipped. The five-message LinkedIn fixture completed on step six with two stored postings, thirteen prevented duplicates and ten evidence/observation links. Both cloud model catalogs responded and mocked synthetic generation passed for both providers. Live generation is pending an eligible configured free-only model. The local model catalog responded in 0.07 seconds, but a two-token cold inference probe timed out at 20 seconds with a 2048-token context. Available memory was approximately 2 GiB with almost 6 GiB swap occupied; the probe could not isolate a single cause. Live email accuracy, replay and disconnect validation await the scoped authorization in NEXT_STEP.md.

### Prompt 6.2 · 27 November 2026

Two authorized LinkedIn receipts had six distinct numeric posting IDs apiece. Repeated card links inflated extraction and duplicate metrics in both. The corrected adapter returned six rows per receipt. All titles, companies, locations and canonical posting links matched the corresponding source anchors. Both unchanged-input replays matched. The two Amazon cards have distinct LinkedIn IDs. Employer requisition equivalence is unknown. Zero IDs were shared across the two receipts. A five-message fixture verified cross-message identity, counts, evidence and cursor finalization.

All 46 historical jobs, nine receipts and 46 evidence links were preserved. The owner-only dry run is under ~/.config/jody/prompt62-proposal-*.json. Same-title matches are advisory. The drained pending run finalized locally through the worker with Gmail transport blocked, counts unchanged and cursor equal to its checkpoint target.

Private Chrome sessions survived reload and a second tab. Gmail and Discovery were checked at 360, 390, 768, 1024 and 1440 px. The frontend process held zero allowlisted provider variables. Google credentials were loaded by the local API. The exposed local owner key was rotated and the previous session revoked. Cloud generation awaits confirmed free-only models. Ollama was reachable but its unloaded 4.66 GB model exceeded available RAM. Deterministic intake remains available.

Regression: 19 targeted Gmail cases passed; full backend suite 72 passed, one skipped. Both production-browser suites passed locally (including synthetic state changes on a disposable database). Lint, formatting, type checking and the production frontend build passed. The live signed-in browser also expanded historical job details successfully at all five widths. Hosted changes and live grant revocation were outside this checkpoint.

### Prompt 7 · Shared job identity and eligibility · 27 November 2026

Starting revision 7e7bc38. Manual and Gmail discoveries now retain original intake facts on each sighting, share canonical identity and produce local, explainable screening decisions. Owner-scoped serialization protects concurrent imports. Employer-scoped ATS identifiers and stable posting links correlate sightings. Similar titles and inferred roles can only suggest duplicates. Repeated preparation with identical inputs reuses the reviewed proposal. Candidate and blocklist edits invalidate screening and evaluate a bounded batch. Paused work persists until resumed. Historical review is read-only.

In a disposable 390 px browser fixture, a Gmail card and a manually pasted tracking URL produced one job with both source records. A missing graduation year showed a review reason in Job Discovery. The local migration preserved the content digests of all 46 historical jobs, nine Gmail receipts and 46 evidence associations. No live mailbox or job-page reads were needed.

25 targeted screening tests passed. Full backend regression passed 97 with one optional Ollama skip. Both browser tests, lint, type checks, migration drift and rollback tests, and the production web build passed. Secret values and private fixtures are excluded from the checkpoint. The existing private previews remain on their prior release. The hosted migration, callback, identity and worker gates remain in NEXT_STEP.

### Prompt 8 · Job legitimacy and review · 27 November 2026

From main 16877e3, canonical intake and the bounded worker now append tenant-scoped, versioned assessments to the existing trust history. Official employer identity and exact vacancy corroboration gate preparation separately from eligibility and qualification matching. Independent owner confirmation can resolve contextual doubt. High-risk signals, conflicting evidence, pending eligibility and owner exclusions prevent preparation. Both ordinary and MCP proposals share the backend gate. Historical scores remain visible until reassessment. Existing observations, jobs and receipts require no rewrite.

Seventeen trust fixtures cover scoring, risk overrides, freshness, caching/rate limits, pause, tenant isolation, negative DNS/redirect checks and audited decisions. The full local regression found two issues (historical score display and a test assuming a global threshold of 80); the affected suites passed all 28 tests after correction. Both five-width browser workflow tests passed, including intake, eligibility, assessment and a persisted owner decision. The optional Ollama test is outside this deterministic flow. Operator policy and coverage limits are documented in JOB_TRUST.md.

The IDE selection matched the local owner key. Rotation requires specific approval. Live owner sessions and the historical dataset were excluded from fixture testing. Public verification used mocked responses. No production release or external verification was undertaken.

### Prompt 8 closure · 3 December 2026

With explicit owner approval, rotated the local owner key and revoked three owner sessions. The restarted loopback stack rejected the old key (401), accepted the replacement (200) and rejected the verification session after logout (401). Zero owner sessions remained at verification. All other .env entries, including the encryption key, were byte-identical. Both local services passed readiness checks. Before/after content digests matched for 46 jobs, nine Gmail receipts and 46 evidence rows.

Implementation commit 7a056c77ebd9f1a7b7128bf4f9c0ff940cc3d832 passed [remote CI](https://github.com/saisamay/JODY--Job-Applying-Buddy/actions/runs/46040352962): 114 backend tests passed, one optional test skipped, browser and Docker checks passed. Public verification remains opt-in and fixture-tested. Prompt 8 is closed.

### Prompt 9 · Versioned resume packages · 3 December 2026

Verified an offline synthetic workflow from job intake and trust review through resume selection, PDF compilation, scoring and owner review. Concurrent vacancies selected distinct baselines. Replays returned the same artifact. Evidence changes invalidated review. Foreign-owner downloads failed. A below-target fixture stopped after three improving refinements with unresolved qualifications still visible. The local migration retained row-content digests for 46 jobs, nine Gmail receipts and 46 evidence associations.

Local backend regression passed 118 tests with one optional skip. Python lint, formatting and typing, frontend lint, type checking, formatting and production build passed. Compiler and ATS tests use reviewed synthetic text. Gemini and Groq free-only generation and live private Git sync remain unverified. Hosted services remain at their previous checkpoint. Compiler operation and the seven scoring components are documented in ARCHITECTURE.md.

Both local browser regressions passed against a disposable database. The workspace and public navigation were exercised at 360, 390, 768, 1024 and 1440 pixels.

### Prompt 10 · Answer vault and approved manual handoff · 4 December 2026

Manual email and portal packet preparation use the reviewed package and current tenant evidence. Packet edits revoke prior approval. Tests covered scoped answers, sensitive questions, fabricated narratives, superseded clarification hooks, concurrent creation, expired approvals, pause, single-use consumption and uncertain-outcome reconciliation. An owner-confirmed outcome is the only handoff transition that records an application as applied.

Local regression passed 120 backend tests with one optional Ollama skip. Python lint, formatting and typing and frontend lint, formatting, typing and production build passed. Local migration 0009_handoff preserved row-content digests for 46 jobs, nine Gmail receipts and 46 evidence associations. A synthetic mobile workflow exercised the answer vault, resume and ATS review, missing-answer correction, approval, attachment download, validated portal redirect and outcome recovery after reload. The portal destination was never contacted. Hosted databases and deployments remain at their previous checkpoint.

Both browser regression checks passed on a disposable stack. Workspace navigation and layout were exercised at 360, 390, 768, 1024 and 1440 pixels.

### Prompt 11 · Local recruitment mailbox checkpoint · 4 December 2026

Synthetic tests covered independent OAuth grants, revocation, classification, exact email preparation, single-use concurrent dispatch, a confirmed provider receipt, an uncertain timeout, response correlation, deduplication, rejection tracking, notification visibility and reversible archive/undo. The local schema upgrade retained identical contents for 46 jobs, nine receipts and 46 evidence associations. No production migration or deployment occurred. Additional Gmail reads, sending and mailbox modification require separate owner authorization for the live pilot. Continuous hosted workers and external notification delivery remain deferred.

Final local regression passed 136 backend tests with one optional Ollama skip. Frontend lint, formatting, type checking and production build passed. No new Google capability was live-verified.

### Prompt 12 · Private channel intake and control · 4 December 2026

Baseline 88a8861. Local migration 0011_channels preserved row-content digests for all 46 jobs, nine Gmail receipts and 46 evidence associations. Disposable PostgreSQL tests exercised expiring private pairing, authenticated updates, denial of other chats and tenants, replay, confirmed pause/resume, quiet hours, notification receipts and timeout suppression. A Telegram share and two owner-supplied platform excerpts yielded one canonical vacancy with three sightings. A separate fixture exercised the trust gate, reviewed package, application packet and capped manual recruiter sequence.

Final local backend regression passed 138 tests with one optional skip. Python lint, formatting and types and frontend lint, formatting, types and production build passed. Browser regression exercised the private workspace at 360, 390, 768, 1024 and 1440 pixels. Telegram transport was simulated. The operator pilot, live Gmail authorizations, hosted worker, compiler isolation, invite-only authentication and Neon rehearsal remain open. Render database expiry is 24 December 2026. See the integration guide for approval scope and NEXT_STEP for the release sequence.

### Prompt 13 · Export and release-candidate checkpoint · 4 December 2026

Verified the deployed revisions and expiry in PRIVATE_PREVIEW. Created and verified an encrypted export of the actual Render database. The repeated private manifest covered 31 tables and 12 rows. Local recovery regression compared every application's table contents, decrypted a synthetic credential, checked vector distance and exercised restricted tenant access. The Neon rehearsal and rollout are separate gates.

The candidate adds invite-only Google identity, host-bound callback configuration, absolute session renewal limits, device revocation, restricted Render startup and tenant-selected on-demand read pilots. The synthetic browser sign-in passed reload, new tab, a new Chrome process reusing its profile, token rotation and logout. Final serial backend regression passed 140 tests with one optional Ollama skip. Two concurrent compiler tests had returned 503 while the frontend built; both passed separately and in the final regression. Python and frontend lint, formatting, typing, API contracts and production build passed. No live Google sign-in, provider pilot, production cutover or deployment activation was performed.

### Prompt 13 · Neon migration rehearsal · 5 December 2026

The isolated PG16-to-PG18 restore passed pre-migration reconciliation (31 tables, 12 rows) and post-migration reconciliation through 0012_identity. The rehearsal also passed catalog, pgvector, restricted-role, RLS, session, encryption-canary, paused-task and local-API readiness checks. Four focused identity, revocation, tenant and durable-queue regression tests passed. The application code is the previously verified c6c1f0f release candidate. The original hosts continue serving their previous revisions. Production cutover, hosted identity/Gmail smoke testing and deployment activation await separate approval. Render expiry remains 24 December 2026 at 09:47 IST.
