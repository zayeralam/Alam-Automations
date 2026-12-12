# Security Policy

## Scope

Alam Automations is an early-stage project. Do not assume that this repository or any future deployment is production-ready or suitable for real customer data.

## Reporting a vulnerability

Please do not publish exploitable vulnerability details, credentials, personal data, or customer information in a public issue.

Use GitHub's private vulnerability reporting feature for this repository if it is enabled. If private reporting is unavailable, contact the repository owner through a verified private channel and provide only the minimum information needed to reproduce and assess the issue.

## What to include

- A concise description of the issue.
- Affected component, file, or commit.
- Reproduction steps in a non-production environment.
- Potential impact and any relevant logs with secrets and personal data removed.

## Handling principles

- Reports should be assessed before public disclosure.
- Fixes should include regression tests where practical.
- Credentials exposed in a report or commit must be treated as compromised and rotated.
- Do not test against systems, accounts, or customer data without authorization.

## Secure development requirements

- Never commit API keys, access tokens, passwords, private keys, environment files, or customer data.
- Use least-privilege credentials and rotate them when exposure is suspected.
- Validate and authenticate webhooks.
- Enforce tenant isolation and authorization on the server.
- Treat user content and AI output as untrusted.
- Require explicit authorization for external actions.
- Keep dependencies updated and review security advisories.
