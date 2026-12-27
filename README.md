# Alam Automations

**A business-receptionist product in active development.**

Alam Automations is being built to help businesses manage customer conversations, answer from verified business information, and route uncertain requests to a human operator.

## What works in this repository today

The first executable milestone is a locally runnable web inbox prototype:

- One-time creation of a local business workspace.
- Bearer-token authentication for workspace API requests.
- Add, list, and delete owner-approved business knowledge.
- Create test customer conversations through the web inbox.
- An optional OpenAI JSON-mode response engine that answers only with exact excerpts from approved workspace knowledge.
- A deterministic keyword-matcher fallback when OPENAI_API_KEY is not configured.
- Confidence scoring and automatic human handoff when confidence is below 0.75, knowledge coverage is unclear, or the AI provider fails.
- AI-assisted customer profile capture when a customer explicitly shares an email address or phone number.
- AI-assisted appointment and callback requests, stored as pending until an operator confirms or cancels them.
- Workspace-scoped audit records for each executed AI action and operator appointment-status update.
- Operator views for appointments, AI audit logs, and a workspace Daily Briefing.
- Episodic customer memory summarized from linked, resolved conversations and reused as non-authoritative context in future conversations.
- Operator replies and conversation resolution.
- Status filtering and bounded pagination for the conversation inbox API.
- SQLite persistence.
- Docker Compose configuration.
- Automated API tests in GitHub Actions.

**Important:** the receptionist uses the OpenAI API only when OPENAI_API_KEY is configured. Automated AI answers must be verbatim excerpts from approved knowledge; uncertain or invalid results are handed to a human. Without a key, the original deterministic matcher is used. Supported conversation channels are `web_demo` and an initial WhatsApp Cloud API text-message adapter. WhatsApp requires the webhook and workspace environment variables below. Live phone calls, voice AI, mobile applications, payment actions, and production deployment are not implemented.

## Run locally

Requirements: Python 3.11 or newer.

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000). On first launch, create the business workspace. The API returns a workspace access token once; save it securely. The browser UI stores the token in local storage for this local prototype.

By default, the SQLite database is created at `data/alam_automations.sqlite3`. Set `DATABASE_PATH` to change its location. To enable AI responses, set `OPENAI_API_KEY`; optionally set `OPENAI_MODEL` (defaults to `gpt-4o-mini`). Copy `.env.example` as a starting point, load the values into the application process, and keep real API keys out of Git. Existing SQLite installations are migrated automatically to permit the WhatsApp channel while preserving web-demo conversations and messages.

### Run with Docker

Copy `.env.example` to `.env`, fill in the WhatsApp values you intend to use, then run:

```bash
cp .env.example .env
docker compose up --build
```

On Windows PowerShell, use `Copy-Item .env.example .env` instead of `cp`. Docker Compose passes the WhatsApp variables from `.env` into the application container.

The application is available at [http://localhost:8000](http://localhost:8000). Docker Compose stores SQLite data in the named `alam_data` volume.

## API

Interactive API documentation is available at `/docs`.

- `GET /api/health` — health check.
- `POST /api/setup` — create the first workspace.
- `GET /api/workspace` — read the authenticated workspace.
- `GET /api/knowledge` — list approved knowledge.
- `POST /api/knowledge` — add approved knowledge.
- `DELETE /api/knowledge/{id}` — delete a knowledge item.
- `GET /api/conversations` — list conversations; supports optional `status`, `limit` (1–100, default 50), and `offset` (default 0) query parameters.
- `POST /api/conversations` — create a web-demo conversation.
- `GET /api/webhooks/whatsapp` — Meta webhook verification; requires `WHATSAPP_VERIFY_TOKEN`.
- `POST /api/webhooks/whatsapp` — receive WhatsApp Cloud API text messages; requires a valid `X-Hub-Signature-256` derived from `WHATSAPP_APP_SECRET`.
- `GET /api/conversations/{id}` — read a conversation and its messages.
- `GET /api/customers` — list captured customer profiles; supports bounded `limit` and `offset`.
- `GET /api/appointments` — list appointment/callback requests; supports optional `status` (`pending`, `confirmed`, `cancelled`), `limit`, and `offset`.
- `PATCH /api/appointments/{id}` — set an appointment request status to `pending`, `confirmed`, or `cancelled`.
- `GET /api/audit-logs` — list workspace-scoped action audit entries; supports bounded `limit` and `offset`.
- `GET /api/insights/daily` — workspace-scoped daily metrics, handoff reasons, appointment counts, and operator-reply knowledge suggestions.
- `POST /api/conversations/{id}/reply` — add an operator reply.
- `POST /api/conversations/{id}/resolve` — resolve a conversation.
- `POST /api/conversations/{id}/reopen` — reopen a resolved conversation.

The conversation-list response includes `items` and a `pagination` object containing `limit`, `offset`, `total_count`, and `has_more`. Status filtering and pagination are applied within the authenticated workspace.

All workspace API endpoints except health, initial setup, and the two Meta webhook routes require `Authorization: Bearer <workspace-token>`. The WhatsApp webhook is instead authenticated with the Meta verify token (GET) and the app-secret HMAC signature (POST).

## Test suite

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

The tests cover workspace setup and authentication, grounded response behavior, human handoff, operator replies, resolution, knowledge access, conversation status filters, pagination boundaries, validated mocked OpenAI tool calls, customer capture, appointment requests, audit-log creation, authenticated APIs, WhatsApp challenge verification, valid and invalid webhook signatures, message deduplication, open-conversation reuse, schema migration, mocked outbound messaging, customer-memory migration and reuse across conversations, and daily owner insights.

## Product and engineering documents

- [Product brief](docs/PRODUCT_BRIEF.md)
- [Architecture overview](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Testing and release gates](docs/TESTING.md)
- [Security policy](SECURITY.md)
- [Contribution guide](CONTRIBUTING.md)

## Production-readiness status

This repository is an early MVP foundation, not a production-ready multi-tenant SaaS. Before handling real customer data or business traffic, the product still needs hardened identity and session management, multi-tenant administration, migrations and backup/restore, rate limiting, audit logging, monitoring, privacy and retention controls, a security review, and operational deployment.

Customer memory is refreshed when a linked conversation is resolved. With OPENAI_API_KEY configured, a constrained summarization request compacts the persisted conversation history; if the key is absent or the provider fails, a deterministic extractive summary is stored. Memory is passed separately from approved knowledge and cannot be used as a source of factual business answers. Web-demo conversations can be linked to an existing customer using `customer_id`; WhatsApp senders are linked by their workspace-scoped phone handle. The Daily Briefing is available at `GET /api/insights/daily`; automatic resolution is not enabled, so `auto_resolved` remains zero and operator-resolved totals are reported separately. Knowledge additions suggested from operator replies always require owner review.

The WhatsApp adapter accepts inbound text messages, reuses an open conversation for the same workspace and sender, invokes the existing grounded receptionist, and sends only approved replies through the official Graph API. Human-handoff results are never sent as automated replies. Configure `WHATSAPP_VERIFY_TOKEN`, `WHATSAPP_APP_SECRET`, `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_PHONE_NUMBER_ID`, and `WHATSAPP_WORKSPACE_ID` in the server environment. Set the Meta callback URL to `https://YOUR_HOST/api/webhooks/whatsapp` and subscribe the WhatsApp Business Account to the `messages` field. The app secret is required for every POST; if it is missing, the endpoint fails closed before parsing or processing a webhook. The current adapter handles text messages only; media, delivery receipts, template messaging, queued retries, and production-grade webhook outbox processing are not implemented. Configure HTTPS and follow Meta's opt-in and customer-service-window/template rules before real customer use. Business calling requires a supported telephony provider and routing arrangement.

## License

No open-source license is granted at this stage. Public repository visibility does not itself grant permission to reuse, distribute, or create derivative works from this code.
