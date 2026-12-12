# Contributing

Thank you for helping improve Alam Automations.

## Current project status

Alam Automations is at the product-foundation stage. The documented architecture is a target design, not a claim that the corresponding services or integrations already exist.

## Before making a change

1. Read the [Product Brief](docs/PRODUCT_BRIEF.md), [Architecture Overview](docs/ARCHITECTURE.md), and [Roadmap](docs/ROADMAP.md).
2. Check existing issues and pull requests to avoid duplicate work.
3. Keep changes focused and explain the user or engineering problem they solve.
4. Do not introduce a framework, provider, database, or paid service without documenting the decision and its operational consequences.

## Pull request expectations

Every pull request should include:

- A clear problem statement and summary of the change.
- Relevant tests and the exact validation commands run.
- Security, privacy, tenant-isolation, and failure-mode considerations where applicable.
- Documentation updates when behavior, setup, configuration, or architecture changes.
- Screenshots or a short recording for material UI changes, without exposing customer data or secrets.

## Engineering requirements

- Never commit credentials, tokens, private keys, environment files, customer data, or production dumps.
- Validate all untrusted input at system boundaries.
- Enforce authorization on the server; hiding a UI control is not authorization.
- Scope every business-data query to the authenticated workspace.
- Treat AI output and retrieved content as untrusted input.
- Keep action permissions independent of model-generated suggestions.
- Make external operations idempotent where possible and record their outcomes.
- Provide safe failure and human handoff paths.
- Add regression tests for bugs and security fixes.

## Commit messages

Use concise, imperative messages. Prefixes such as feat:, fix:, docs:, test:, refactor:, and chore: are encouraged.

## Security reports

Do not report vulnerabilities in public issues. Follow the private reporting instructions in [SECURITY.md](SECURITY.md).
