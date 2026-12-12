# Testing and Quality Gates

## Purpose

A feature is not complete because it works in one happy-path demonstration. Changes must be tested at the level appropriate to their risk and integration boundaries.

## Required test layers

### Unit tests

Test domain rules, input validation, permission decisions, state transitions, and error handling without external services.

### Integration tests

Test database queries, transaction boundaries, tenant isolation, webhook verification, queues, and provider adapters against controlled test dependencies.

### End-to-end tests

Exercise complete user workflows through the API and user interface, including human handoff and failure recovery.

### Security tests

Cover authentication, authorization, cross-tenant access attempts, input abuse, secret handling, webhook replay, rate limits, and audit-event integrity.

### Resilience tests

Cover provider timeouts, duplicate and out-of-order events, retry exhaustion, database unavailability, model unavailability, and graceful shutdown.

## Definition of done

A change may be marked complete only when:

- The implementation matches an accepted product requirement.
- Automated tests cover success and relevant failure paths.
- Formatting, linting, type checking, and build checks pass where applicable.
- Authorization and tenant isolation are verified for data access.
- Logs and metrics do not unnecessarily expose message content, credentials, or personal data.
- Documentation and operational configuration are updated.
- The behavior has been tested in the intended environment.

## Release gates

Production release additionally requires:

- A reviewed threat model and data-flow map.
- A tested backup and restore procedure for persistent data.
- Monitoring and alerting for critical service and provider failures.
- A documented incident and credential-rotation procedure.
- Privacy, consent, retention, and applicable legal review.
- A controlled pilot and measured acceptance criteria.

## Reporting test status

Clearly distinguish tests that were run locally, tests run by CI, manual checks, and checks that remain blocked by unavailable credentials or external services. Never describe an unrun test as passing.
