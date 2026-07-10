# ETHUSDT LEAN Backtesting Adapter

Local QuantConnect LEAN workspace for backtesting an ETHUSDT 1-hour strategy while preserving the legacy alpha and virtual-equity logic.

This repository contains:

- `Eth1hStrategy/main.py`: event-driven LEAN adapter for the legacy QQE/SSL/WAE alpha.
- `Eth1hStrategy/backtest_code_legacy.py`: source-of-truth legacy implementation used for behavior checks.
- `scripts/download_ethusdt_usdm_futures_1m.py`: Binance USD-M futures 1-minute downloader with validation and optional backfill.
- `scripts/convert_raw_1m_to_lean_crypto.py`: converter from validated raw futures OHLCV into LEAN crypto minute files.
- `lean.json`: local LEAN backtesting configuration.

## Why This Exists

LEAN can backtest local crypto data reliably, but this project uses Binance USD-M futures/perpetual OHLCV as the price source. The adapter therefore stores the futures bars in LEAN crypto minute format and subscribes to `ETHUSDT` as a crypto proxy.

The strategy logic remains legacy-driven:

- The alpha runs on 1-hour bars.
- The algorithm timezone is UTC for crypto 24/7 data.
- `pos_weight` comes from the legacy state machine.
- Order notional is `pos_weight * allocation * virtual_equity`.
- The adapter sends quantity deltas with `MarketOrder`; it does not use LEAN target portfolio weights for exposure.
- Holding bars do not rebalance unless the legacy state emits an entry or exit action.

## Backtest Assumptions

Current default parameters in `Eth1hStrategy/config.json`:

| Setting | Value |
| --- | --- |
| Instrument | `ETHUSDT` |
| Dataset | Binance USD-M futures 1m |
| Strategy interval | 1 hour |
| Account currency | `USDT` |
| Starting cash | `10000` |
| Allocation | `0.50` |
| LEAN trading fee | `0.0005` per side |
| LEAN slippage | `0.0002` per side |
| Legacy virtual commission | `0.0001` per side |
| Account type | `Margin` |
| Shorts | enabled |

Funding is not modeled yet.

## Repository Hygiene

Generated data and backtest output are intentionally ignored:

- `data/`
- `backtests/`
- `storage/`
- compressed raw market data
- LEAN result artifacts

Only source code, project config, and documentation should be committed.

## Setup

Install dependencies with Poetry:

```bash
poetry install
```

All Python utility commands should be run through Poetry:

```bash
poetry run python3 --version
```

LEAN CLI commands should also run through Poetry:

```bash
poetry run lean --version
```

Local LEAN backtests require Docker and a LEAN engine image.

## Download Futures Data

From the repository root:

```bash
poetry run python3 scripts/download_ethusdt_usdm_futures_1m.py \
  --start 2019-01-01 \
  --end 2026-06-30 \
  --workers 6 \
  --request-concurrency 8 \
  --root ./data/raw/binance/usdm_futures/ETHUSDT/1m \
  --backfill-missing-minutes \
  --rebuild-final \
  --fail-on-validation-error
```

The canonical raw CSV schema is:

```text
datetime,open,high,low,close,volume
```

## Convert To LEAN Data

After the raw futures file validates successfully:

```bash
poetry run python3 scripts/convert_raw_1m_to_lean_crypto.py \
  --input ./data/raw/binance/usdm_futures/ETHUSDT/1m/ETHUSDT_usdm_futures_1m.csv.gz \
  --lean-data-root ./data \
  --symbol ethusdt \
  --market binance \
  --source-dataset usdm_futures \
  --overwrite \
  --fail-on-validation-error
```

The converter writes local LEAN files under:

```text
data/crypto/binance/minute/ethusdt/
```

## Run Backtest

Use a pinned LEAN image when reproducing known runs:

```bash
poetry run lean backtest "Eth1hStrategy" \
  --image quantconnect/lean:17910 \
  --no-update \
  --output ./backtests/eth1h_futures_20191127_20260630
```

Useful validation lines in the final log:

```text
hour_bars_seen=57785
Failed data requests 0
```

Those checks confirm that LEAN consumed the same UTC 1-hour coverage as the validated raw minute data and that the local data feed did not miss requested files.

## Important Guardrails

- Do not rewrite the alpha logic unless explicitly requested.
- Do not replace `pos_weight` sizing with LEAN portfolio target weights.
- Do not disable shorts.
- Do not treat the converted data as Binance spot data.
- Do not commit generated `data/`, `backtests/`, or Docker/Poetry caches.

## License

See `LICENSE`.

