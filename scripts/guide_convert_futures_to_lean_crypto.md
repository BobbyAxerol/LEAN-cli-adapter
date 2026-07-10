# Convert ETHUSDT USD-M Futures 1m To LEAN Crypto Format

Chạy từ root workspace LEAN sau khi downloader futures đã validate xong:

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

Output LEAN:

```text
data/crypto/binance/minute/ethusdt/YYYYMMDD_trade.zip
```

Lưu ý: đây là futures/perpetual OHLCV được đóng gói dưới LEAN crypto minute
trade-bar format để engine đọc được bằng crypto subscription. Không coi output
này là Binance spot data.
