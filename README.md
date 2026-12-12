# Alam Automations

**AI-powered business communication and workflow automation.**

Alam Automations is being developed toward one clear goal: help businesses handle customer conversations and routine operational work more reliably, while keeping people in control.

The long-term product vision is an AI business receptionist that can work across supported channels such as WhatsApp and business telephony, use business-owner-approved information, complete explicitly authorized workflows, and hand conversations to a human when needed.

> **Project status:** Early-stage foundation. This repository currently contains product direction and engineering principles, not a production-ready application. Integrations, supported workflows, and platform capabilities will be documented as they are implemented and verified.

## Product direction

- **One business context:** approved business information, policies, services, hours, and operating rules.
- **Connected conversations:** a consistent view of customer interactions across supported channels.
- **Grounded responses:** answers should be based on approved business information, not invented policies or promises.
- **Controlled actions:** the system should only perform actions that the business has explicitly enabled.
- **Human handoff:** uncertain, sensitive, exceptional, or high-impact requests should reach a person.
- **Operational visibility:** owners should be able to review conversations, actions, failures, and handoffs.

## Principles

1. Reliability before autonomy.
2. Customer privacy and data minimization by design.
3. Explicit consent and authorized channel integrations.
4. Clear audit trails for consequential actions.
5. Safe failure: when confidence or permissions are insufficient, stop and escalate.
6. Measurable product claims only; no capability is considered implemented until tested.

## Repository guide

- [Product brief](docs/PRODUCT_BRIEF.md) — users, problem, product boundaries, and success criteria.
- [Architecture overview](docs/ARCHITECTURE.md) — system responsibilities, trust boundaries, and integration approach.
- [Roadmap](docs/ROADMAP.md) — staged delivery plan and release gates.
- [Security policy](SECURITY.md) — reporting and handling security concerns.
- [Testing standards](docs/TESTING.md) — required test layers and release quality gates.
- [Contributing guide](CONTRIBUTING.md) — engineering and pull-request expectations.

## Important platform constraints

Alam Automations will use supported business-channel integrations. It will not assume that a normal mobile app can silently intercept arbitrary personal cellular calls or bypass WhatsApp/operating-system restrictions. Business calling requires an appropriately configured telephony provider, business number, forwarding, or other supported routing arrangement. WhatsApp automation must use authorized WhatsApp Business integrations and comply with applicable platform policies, consent requirements, and messaging rules.

## Development status

No production stack, customer deployment, service-level guarantee, or completed integration is claimed yet. Technology choices will be made against the product requirements and validated before implementation.

## License

No open-source license is currently provided. Public visibility on GitHub does not itself grant permission to reuse, distribute, or create derivative works from this code.
