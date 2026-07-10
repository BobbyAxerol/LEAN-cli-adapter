# ETHUSDT Spot 1m Downloader + LEAN Crypto Converter

Chạy từ root workspace LEAN của bạn, ví dụ:

Dùng poetry run python3 từ pool_alpha nhé

## 1. Tải raw Binance ETHUSDT spot 1m

```bash
poetry run python3 scripts/download_ethusdt_spot_1m.py \
  --start 2018-01-01 \
  --end 2026-06-30 \
  --workers 6 \
  --request-concurrency 8 \
  --root ./data/raw/binance/spot/ETHUSDT/1m \
  --backfill-missing-minutes \
  --fail-on-validation-error
```

Output chính:

```text
data/raw/binance/spot/ETHUSDT/1m/yearly/ETHUSDT_spot_1m_2018.csv.gz
...
data/raw/binance/spot/ETHUSDT/1m/ETHUSDT_spot_1m.csv.gz
```

## 2. Convert sang LEAN crypto minute trade format

```bash
poetry run python3 scripts/convert_raw_1m_to_lean_crypto.py \
  --input ./data/raw/binance/spot/ETHUSDT/1m/ETHUSDT_spot_1m.csv.gz \
  --lean-data-root ./data \
  --symbol ethusdt \
  --market binance \
  --overwrite \
  --fail-on-validation-error
```

Output LEAN:

```text
data/crypto/binance/minute/ethusdt/20180101_trade.zip
```

Trong zip có file:

```text
20180101_ethusdt_minute_trade.csv
```

Mỗi dòng không có header:

```text
milliseconds_since_midnight,open,high,low,close,volume
```
