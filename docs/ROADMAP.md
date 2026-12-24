# Roadmap

This roadmap describes delivery gates, not promised dates. Work advances when the exit criteria are met. Checked items refer only to work present in the repository; they do not imply production readiness.

## Stage 0 — Product and repository foundation

- [x] Establish product direction and boundaries.
- [x] Document a technology-neutral target architecture.
- [x] Identify channel and mobile-platform constraints.
- [x] Add repository ignore rules and consistent editor settings.
- [x] Document contribution, testing, and release quality standards.
- [x] Configure automated Markdown checks in GitHub Actions.
- [x] Add an initial runnable web/API application and SQLite persistence.
- [x] Add workspace setup and bearer-token-protected API routes.
- [x] Add business knowledge management and a deterministic grounded-response baseline.
- [x] Add conversation inbox operations, operator replies, and human-handoff state.
- [x] Add API tests and an application CI workflow.
- [x] Add Docker and Docker Compose configuration.
- [x] Add schema-validated AI proposals for customer capture and appointment/callback requests.
- [x] Add workspace-scoped customer, appointment, and audit-log persistence and operator APIs.
- [x] Add operator views for appointment requests and AI action audit history.

**Exit status:** A local prototype can be run and exercised, with an initial WhatsApp Cloud API text adapter that still requires real Meta sandbox configuration and verification. It is not a production SaaS.

## Stage 1 — Validate the first real customer workflow

- [ ] Interview businesses in candidate industries.
- [ ] Select one initial industry and one measurable workflow.
- [ ] Validate the current workflow with real operators.
- [ ] Define privacy, consent, retention, and data-flow requirements.
- [ ] Test the prototype with representative, non-sensitive scenarios.
- [ ] Record initial technology and deployment decisions based on pilot needs.

**Exit gate:** A specific user, painful workflow, buyer, and measurable pilot outcome are supported by evidence.

## Stage 2 — Secure pilot application

- [ ] Replace single-install setup with production identity, workspace membership, and role-based access.
- [ ] Add database migrations, backup, restore, and retention controls.
- [ ] Add audit events, rate limits, monitoring, and alerting.
- [ ] Add a production-grade AI provider adapter with grounded retrieval and evaluation.
- [ ] Add robust conversation assignment, notifications, and human handoff.
- [ ] Complete threat modelling and security/privacy review.
- [ ] Run integration and end-to-end tests against controlled dependencies.

**Exit gate:** A controlled pilot business can use the selected workflow with tested security, operational recovery, and acceptable quality.

## Stage 3 — Authorized channel integrations

- [x] Implement the initial authorized WhatsApp Business Platform text-message adapter.
- [x] Verify webhook signatures and provider-message idempotency with offline tests.
- [ ] Complete delivery receipts, durable retries, and opt-in/template policy handling.
- [ ] Implement a business telephony adapter using a supported provider and routing arrangement.
- [ ] Test call transfer, consent and recording behavior where applicable, provider outages, and escalation.
- [ ] Add additional channels only after each existing channel is reliable.

**Exit gate:** Each provider integration has passed sandbox and controlled pilot tests with real credentials and documented operational behavior.

## Stage 4 — Expand the product

- [ ] Add narrowly scoped workflow actions with explicit permissions and audit trails.
- [ ] Add Android and iOS applications when validated workflows require them.
- [ ] Improve analytics, administration, and integration management.
- [ ] Validate pricing, retention, and repeatable customer value.

**Exit gate:** Each new capability meets the same security, reliability, and user-value standards as the existing product.

## Release rule

Do not mark a capability complete because a screen or demo exists. Completion requires implementation, automated tests, failure-path testing, security review where relevant, and documented operational behavior.

## Step 4 — WhatsApp Cloud API integration

- [x] Meta webhook verification challenge and optional app-secret HMAC-SHA256 signature enforcement.
- [x] WhatsApp conversation channel with a data-preserving SQLite migration.
- [x] Inbound text-message handling, open-conversation reuse, and provider-message deduplication.
- [x] Existing receptionist and validated customer/appointment actions reused for WhatsApp.
- [x] Grounded outbound text replies through the Meta Graph API; handoff and delivery failures route to operator review.
- [x] Offline webhook and messaging tests with outbound requests mocked.

Remaining production work: media and status callbacks, approved templates, durable outbound queue/retries, delivery reconciliation, monitoring, and real Meta sandbox verification.


## Step 5 — Episodic customer memory and owner daily briefing

- [x] Add a backward-compatible customer memory summary migration and explicit conversation-to-customer links.
- [x] Refresh customer memory when a linked conversation is resolved, with AI summarization and deterministic fallback.
- [x] Pass memory as non-authoritative context while preserving approved-knowledge-only factual answers.
- [x] Add workspace-authenticated daily insights for conversations, handoffs, appointments, and operator-reply knowledge suggestions.
- [x] Add the operator Daily Briefing UI and offline tests for memory reuse and insights.

Remaining production work: customer identity resolution and consent, memory correction/deletion and retention controls, quality evaluation for generated summaries, and scheduled delivery of daily briefings.
