# Roadmap

This roadmap describes delivery gates, not promised dates. Work advances when the exit criteria are met.

## Stage 0 — Product and technical foundation

- [x] Establish product direction and boundaries.
- [x] Document a technology-neutral target architecture.
- [x] Identify channel and mobile-platform constraints.
- [x] Add repository ignore rules and consistent editor settings.
- [x] Document contribution, testing, and release quality standards.
- [x] Configure automated Markdown checks in GitHub Actions.
- [ ] Interview businesses in candidate industries.
- [ ] Select one initial industry and one measurable workflow.
- [ ] Define privacy, consent, retention, and data-flow requirements.
- [ ] Record the initial technology decisions.

**Exit gate:** A specific user, painful workflow, buyer, and measurable pilot outcome are supported by evidence.

## Stage 1 — Narrow working prototype

- [ ] Implement workspace identity and tenant isolation.
- [ ] Build business profile and approved knowledge management.
- [ ] Implement one authorized inbound channel.
- [ ] Build a conversation state model and operator inbox.
- [ ] Add grounded AI response generation with source tracking.
- [ ] Add human handoff and owner review.
- [ ] Add webhook validation, idempotency, retries, and audit events.
- [ ] Create automated tests for authorization, grounding, and failure paths.

**Exit gate:** A controlled test business can complete the selected workflow, and unsafe or uncertain cases reliably reach a human.

## Stage 2 — Pilot readiness

- [ ] Add operational dashboards and integration health.
- [ ] Add retention, export, and deletion controls appropriate to the pilot.
- [ ] Run security and privacy reviews.
- [ ] Test provider outages, duplicate events, delayed events, and model failures.
- [ ] Run a limited pilot with explicit business and customer disclosures.
- [ ] Measure quality, resolution, escalation, reliability, and operator time saved.

**Exit gate:** Pilot evidence demonstrates repeatable value without unacceptable correctness, privacy, or reliability failures.

## Stage 3 — Expand carefully

- [ ] Add the next channel only after the first channel is reliable.
- [ ] Add business telephony through a supported provider and routing setup.
- [ ] Introduce narrowly scoped workflow actions with explicit permissions.
- [ ] Add Android and iOS applications when validated workflows require them.
- [ ] Improve analytics, administration, and integration management.

**Exit gate:** Each new channel or action meets the same security, reliability, and user-value standards as the existing product.

## Release rule

Do not mark a capability complete because a screen or demo exists. Completion requires implementation, automated tests, failure-path testing, security review where relevant, and documented operational behavior.
