# Agent Instructions

This repository ports a legacy ETHUSDT strategy to QuantConnect LEAN. The legacy behavior is the priority.

## Hard Constraints

- Do not change alpha logic without explicit approval.
- Do not replace `pos_weight * allocation * virtual_equity` sizing with LEAN portfolio target weights.
- Do not disable shorting.
- Do not change the backtest timezone away from UTC.
- Do not commit generated `data/`, `backtests/`, or `storage/` folders.

## Commands

Use Poetry wrappers:

```bash
poetry run python3 ...
poetry run lean ...
```

## Key Files

- `Eth1hStrategy/main.py`: LEAN adapter.
- `Eth1hStrategy/backtest_code_legacy.py`: behavior reference.
- `Eth1hStrategy/config.json`: LEAN parameters.
- `scripts/download_ethusdt_usdm_futures_1m.py`: futures downloader.
- `scripts/convert_raw_1m_to_lean_crypto.py`: LEAN data converter.
- `lean_agent_backtest_guide.md`: detailed local LEAN guidance.

