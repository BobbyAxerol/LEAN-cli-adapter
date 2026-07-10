# ETHUSDT USD-M Futures 1m Downloader

Chạy từ root workspace LEAN:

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

Output chính:

```text
data/raw/binance/usdm_futures/ETHUSDT/1m/yearly/ETHUSDT_usdm_futures_1m_2019.csv.gz
...
data/raw/binance/usdm_futures/ETHUSDT/1m/ETHUSDT_usdm_futures_1m.csv.gz
data/raw/binance/usdm_futures/ETHUSDT/1m/ETHUSDT_usdm_futures_1m_validation.json
data/raw/binance/usdm_futures/ETHUSDT/1m/ETHUSDT_usdm_futures_1m_manifest.json
```

Canonical CSV schema:

```text
datetime,open,high,low,close,volume
```

Validation giữ giống downloader spot:

- duplicate timestamp = hard error
- non-monotonic timestamp = hard error
- NaN OHLCV = hard error
- bad OHLC = hard error
- negative volume = hard error
- missing minute được backfill bằng previous close OHLC và volume 0 khi bật `--backfill-missing-minutes`
