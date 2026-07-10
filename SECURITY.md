# Security Policy

This project should not contain live credentials, exchange API keys, private data feeds, or broker secrets.

## Supported Scope

Security review applies to:

- downloader network handling
- local file generation
- LEAN runtime configuration
- accidental secret exposure

Generated data and backtest result folders are ignored by git and should remain local.

## Reporting

Report issues privately to the repository owner. Do not publish API keys, account identifiers, or private trading logic in public issues.

## Secret Handling

- Use `.env` for local-only values.
- Keep `.env.example` sanitized.
- Rotate any key that was accidentally committed.

