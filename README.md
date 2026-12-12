# Alam Automations

**A business-receptionist product in active development.**

Alam Automations is being built to help businesses manage customer conversations, answer from verified business information, and route uncertain requests to a human operator.

## What works in this repository today

The first executable milestone is a locally runnable web inbox prototype:

- One-time creation of a local business workspace.
- Bearer-token authentication for workspace API requests.
- Add, list, and delete owner-approved business knowledge.
- Create test customer conversations through the web inbox.
- Deterministic matching against approved business knowledge.
- Optional OpenAI-compatible chat-completions adapter that can phrase one matched approved fact.
- Deterministic response fallback when AI is not configured or the provider is unavailable.
- Automatic human-handoff state when no sufficiently clear knowledge match exists.
- Operator replies and conversation resolution.
- SQLite persistence.
- Docker Compose configuration.
- Automated API and AI-adapter tests in GitHub Actions.

**Important:** the AI adapter is configurable but is not connected to a live provider by default. Provider credentials, model selection, provider-specific behavior, grounding evaluations, and real-world reliability have not been validated. The model is instructed to use only one matched approved fact, but prompts alone cannot guarantee factual correctness. The only supported conversation channel in this prototype is `web_demo`. WhatsApp Business, live phone calls, speech recognition/synthesis, mobile applications, payment actions, and production deployment are not connected or implemented.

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

By default, the SQLite database is created at `data/alam_automations.sqlite3`. Set `DATABASE_PATH` to change its location.

### Enable an AI provider (optional)

The adapter supports providers exposing the OpenAI-compatible `/chat/completions` endpoint. Set these environment variables in the server process:

- `AI_API_KEY` — provider secret.
- `AI_MODEL` — exact model identifier supported by your provider.
- `AI_BASE_URL` — API base URL; defaults to `https://api.openai.com/v1`.

Never commit provider keys or put them in browser code. If these variables are absent, or the provider request fails, the application uses its deterministic approved-fact response. The adapter only receives the customer question and one matched business fact. Do not use it with real customer data until privacy, provider terms, retention, and security have been reviewed.

### Run with Docker

```bash
docker compose up --build
```

The application is available at [http://localhost:8000](http://localhost:8000). Docker Compose stores SQLite data in the named `alam_data` volume. Pass provider environment variables through the deployment environment; do not bake secrets into the image.

## API

Interactive API documentation is available at `/docs`.

- `GET /api/health` — health check.
- `POST /api/setup` — create the first workspace.
- `GET /api/workspace` — read the authenticated workspace.
- `GET /api/knowledge` — list approved knowledge.
- `POST /api/knowledge` — add approved knowledge.
- `DELETE /api/knowledge/{id}` — delete a knowledge item.
- `GET /api/conversations` — list conversations.
- `POST /api/conversations` — create a web-demo conversation.
- `GET /api/conversations/{id}` — read a conversation and its messages.
- `POST /api/conversations/{id}/reply` — add an operator reply.
- `POST /api/conversations/{id}/resolve` — resolve a conversation.

All endpoints except health and initial setup require `Authorization: Bearer <workspace-token>`.

## Test suite

```bash
python -m pip install -r requirements-dev.txt
python -m pytest
```

Tests cover workspace setup and authentication, grounded response behavior, human handoff, operator replies, resolution, knowledge access, and the optional AI adapter's configured, unconfigured, and provider-failure paths.

## Product and engineering documents

- [Product brief](docs/PRODUCT_BRIEF.md)
- [Architecture overview](docs/ARCHITECTURE.md)
- [Roadmap](docs/ROADMAP.md)
- [Testing and release gates](docs/TESTING.md)
- [Security policy](SECURITY.md)
- [Contribution guide](CONTRIBUTING.md)

## Production-readiness status

This repository is an early MVP foundation, not a production-ready multi-tenant SaaS. Before handling real customer data or business traffic, the product still needs hardened identity and session management, multi-tenant administration, migrations and backup/restore, rate limiting, audit logging, monitoring, privacy and retention controls, a security review, model evaluation, and operational deployment.

Live WhatsApp messaging requires authorized WhatsApp Business Platform credentials and webhook configuration. Business calling requires a supported telephony provider and routing arrangement. Those integrations must be implemented and tested against real provider sandboxes before they can be called connected.

## License

No open-source license is granted at this stage. Public repository visibility does not itself grant permission to reuse, distribute, or create derivative works from this code.
