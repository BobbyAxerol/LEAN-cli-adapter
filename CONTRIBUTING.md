# Contributing

This repository is maintained as a local LEAN backtesting adapter. Changes should keep the strategy behavior aligned with the legacy implementation unless a deliberate strategy change is approved.

## Development Rules

- Keep generated data out of git.
- Run Python utilities with `poetry run python3`.
- Run LEAN commands with `poetry run lean`.
- Preserve `Eth1hStrategy/backtest_code_legacy.py` as the reference for alpha behavior.
- Keep strategy parameter values in `Eth1hStrategy/config.json` as strings because LEAN project parameters are string-based.
- Document any intentional deviation from legacy behavior in the pull request or commit message.

## Suggested Checks

Before publishing a change:

```bash
poetry run python3 -m compileall Eth1hStrategy scripts
```

When data is available locally, run a backtest and inspect:

```text
Failed data requests 0
hour_bars_seen=<expected UTC hour count>
```

## Commit Scope

Prefer focused commits:

- data downloader fixes
- LEAN converter fixes
- strategy adapter changes
- documentation updates

Do not mix generated backtest output or raw market data into source commits.

