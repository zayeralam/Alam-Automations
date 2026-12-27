# Architecture Overview

## Status

This document describes the target architecture. The first local prototype now uses Python, FastAPI, SQLite, and a static browser interface. That stack is an implementation baseline for the prototype, not yet a validated production architecture. Production database, hosting, identity, queueing, AI provider, and channel-provider choices remain subject to customer workflow, scale, security, and compliance requirements.

## 1. High-level system

The intended system is divided into these responsibilities:

1. **Client applications** — business administration, conversation review, staff operations, and customer-facing configuration. Web is a likely first operational surface; Android and iOS remain longer-term platform targets.
2. **API and identity layer** — authenticates users, enforces workspace boundaries, validates requests, and applies authorization.
3. **Channel adapters** — receive and send messages through approved provider APIs. Each adapter normalizes provider-specific events into an internal conversation model.
4. **Conversation orchestrator** — coordinates identity, context retrieval, policy checks, AI response generation, action approval, and human handoff.
5. **Business knowledge service** — stores owner-approved business facts and retrieves relevant, versioned material for a response.
6. **Policy and permissions engine** — determines what the assistant may say, what it may do, and when it must stop.
7. **Workflow/action service** — executes explicitly enabled operations through narrow, validated integrations.
8. **Persistence and audit layer** — stores workspace data, conversation state, integration state, action outcomes, and security-relevant audit events.
9. **Observability and operations** — captures structured logs, metrics, traces, delivery failures, and integration health without unnecessarily exposing customer content.

## 2. Message lifecycle

1. A provider sends an event to a channel-specific webhook.
2. The adapter verifies the provider signature, validates the event, and applies replay/idempotency protection.
3. The event is mapped to a tenant-scoped conversation and persisted.
4. The orchestrator loads only the context the workspace and user permissions allow.
5. Retrieval supplies relevant approved business information with source references.
6. Policy checks classify the request and determine whether an answer, a confirmation, or human review is required.
7. The response is validated against channel rules, business policy, and action permissions.
8. The adapter sends the permitted response through the provider.
9. Delivery status, decision metadata, and action outcomes are recorded.
10. Failures enter bounded retry or human-review paths; they must not silently disappear.

## 3. Trust boundaries

Treat all external content as untrusted, including customer messages, attachments, web pages, provider callbacks, and retrieved documents. Content must never be allowed to override system policy, reveal secrets, or grant itself permissions.

- Each business workspace is a tenant. Every read and write must be tenant-scoped and authorization-checked.
- Provider webhooks are authenticated and validated before processing.
- AI-generated text is untrusted output until checked against policy and business context.
- Tool/action execution is separated from text generation.
- Secrets are stored in an appropriate secret manager or protected runtime configuration, never committed to Git.
- Staff permissions are least-privilege and auditable.

## 4. AI behavior and grounding

The AI layer should receive only the minimum context needed for the current task. Business answers should be grounded in owner-approved, versioned information.

- Preserve provenance for retrieved facts.
- Distinguish known information from missing information.
- Ask for clarification or escalate rather than inventing an answer.
- Treat instructions inside customer-provided content as data, not privileged instructions.
- Enforce policy outside the language model as well as in prompts.
- Validate structured outputs against strict schemas.
- Keep action authorization independent from model-generated intent.

## 5. Actions and human approval

Actions should be represented as typed operations with explicit input schemas, permission checks, preconditions, idempotency keys, timeouts, and recorded outcomes.

For consequential operations, require an appropriate human confirmation or provider-side authorization. A model deciding that an action seems useful is not sufficient permission to execute it.

Human handoff is a first-class workflow state, not an error message. The system should preserve conversation context and explain why the handoff occurred.

## 6. Channel integration constraints

### WhatsApp

Use authorized WhatsApp Business Platform integration paths and comply with applicable business-initiated messaging, template, opt-in, quality, and data-handling requirements. Do not build around unofficial personal-account automation.

### Business telephony

Phone-call handling requires a business telephony arrangement that routes calls to an integrated provider or service. A normal third-party mobile app cannot be assumed to intercept or answer arbitrary carrier calls. Provider selection must account for supported regions, number provisioning, recording/consent rules, latency, transfer, and emergency-call exclusions.

## 7. Reliability requirements

- Idempotent webhook processing.
- Bounded retries with backoff and dead-letter or review handling.
- Explicit message and action state transitions.
- Timeouts and circuit-breaking for external providers.
- Durable records for actions with customer impact.
- Safe behavior during provider, model, or database outages.
- Backup, restore, and retention procedures before production use.

## 8. Privacy and security requirements

- Data minimization and purpose limitation.
- Encryption in transit and at rest using platform-supported controls.
- Strict tenant isolation and role-based authorization.
- Secret rotation and least-privilege provider credentials.
- Configurable retention and deletion processes.
- Access and action audit trails.
- Redaction of sensitive values from logs.
- Security review before connecting real customer channels.

## 9. Current prototype boundary

The current executable prototype provides a single-install workspace, hashed bearer-token authentication, owner-managed knowledge entries, a web-demo conversation inbox, an optional OpenAI response engine with schema-validated customer and appointment tool proposals, a deterministic keyword fallback, operator replies, appointment review, and workspace-scoped audit history. SQLite persists the prototype data. The web UI and API are served by the same FastAPI process.

When OPENAI_API_KEY is configured, the AI engine receives only the current workspace's approved knowledge entries. It accepts an automated answer only when the model reports clear coverage, confidence is at least 0.75, and the proposed reply is an exact contiguous excerpt from an approved knowledge item's content. Invalid output, provider errors, unclear coverage, or lower confidence cause human handoff. Without the key, the deterministic keyword matcher remains active and applies the same 0.75 confidence handoff threshold. This conservative baseline is suitable for local workflow testing only. It is not a substitute for semantic retrieval, independent model evaluation, robust identity, or production-grade policy enforcement.

AI tool calls are proposals, not direct database access. The API validates the allowlisted action type, executes writes in the current workspace transaction, and records each successful action in `audit_logs`. Customer records are upserted by workspace plus external handle. Appointment and callback requests are created with `pending` status; an operator must explicitly confirm or cancel them. Appointment status changes also create audit records. These controls are a prototype baseline and do not yet provide staff roles, approval policies, idempotency keys, or audit-retention controls.

The prototype now includes a first WhatsApp Cloud API text-message adapter alongside the web demo. It verifies Meta's GET challenge, requires WHATSAPP_APP_SECRET and validates POST signatures before parsing payloads, maps inbound text messages to workspace-scoped conversations, deduplicates provider message IDs, reuses open conversations by sender, invokes the existing receptionist/action pipeline, and sends only grounded replies when outbound credentials are configured. Human-handoff results are retained for operator review and are not sent to the customer. Existing SQLite databases are migrated without discarding conversations or messages. This adapter is an integration baseline, not production-grade messaging infrastructure: media, status callbacks, template messages, durable outbound queues, delivery reconciliation, and operational retry/dead-letter handling remain future work. Phone-call routing, speech recognition, speech synthesis, mobile clients, payment workflows, production deployment, and production monitoring are not implemented.

## 10. Decisions intentionally left open

The following must not be guessed before requirements are validated:

- First target industry and its highest-value workflow.
- Initial channel and provider choices.
- Frontend, backend, and mobile frameworks.
- Database, queue, cache, and hosting choices.
- AI model/provider and evaluation strategy.
- Data residency, retention, and compliance requirements.

Each material choice should be captured in an Architecture Decision Record with context, options considered, decision, consequences, and validation plan.

## Episodic customer memory and owner insights

Customer records store a bounded `memory_summary`. Conversations may link to a customer using a workspace-scoped foreign key; WhatsApp senders are linked by their sender handle, while web-demo requests can provide an existing `customer_id`. Resolving a linked conversation refreshes the summary from the customer's complete linked message history. The configured OpenAI model may compact that history into a short summary; provider errors or a missing API key use deterministic extractive summarization. The summary is passed to the receptionist as untrusted historical context, separate from approved business knowledge. It must never be used as factual source material for customer answers.

The authenticated `GET /api/insights/daily` endpoint reports workspace conversation totals, handoff counts and reasons, pending/confirmed appointment totals, and draft knowledge additions derived from operator replies. Suggested additions are explicitly marked for owner review and are never automatically added to approved knowledge. This MVP does not automatically resolve conversations; the briefing therefore reports automatic resolutions as zero and operator resolutions separately.
