# Security policy

Agent EthanHunt processes execution traces that may contain sensitive data.

## Reporting

Report vulnerabilities privately through the repository host's private vulnerability reporting feature. Do not include real customer data in reports.

## Data expectations

- Redact prompts, outputs, credentials, and personal data before ingestion.
- Generated replacements are replayed in a subprocess with a hard timeout and minimal environment.
- Replay is not a complete sandbox. Do not run untrusted replacements with production credentials.
- Human approval is required before any user-approval replacement is used. Auto-adoption is opt-in and only activates after validation gates pass.
