# LEAN Agent Backtest Guide — Chuẩn cấu trúc thư mục, cấu hình, data và `main.py`

> Tài liệu này dùng để hướng dẫn Agent port chiến lược nội bộ sang **QuantConnect LEAN / LEAN CLI** để backtest local một cách chuẩn repo chính thức, không đoán bừa, không tự thêm ticker, không tự đổi thị trường.  
> Workspace hiện tại của user:
>
> ```bash
> root@Bobby:~/bobby/pool_alpha/lean# ls
> backtests  data  Eth1hStrategy  lean.json
>
> root@Bobby:~/bobby/pool_alpha/lean# cd Eth1hStrategy/
> root@Bobby:~/bobby/pool_alpha/lean/Eth1hStrategy# ls
> main.py
> ```

---

## 0. Nguyên tắc bắt buộc cho Agent

Agent phải làm theo các nguyên tắc sau:

1. **Không tự thêm ticker thừa**. Nếu bài toán đang dùng `ETHUSDT` thì chỉ khai báo `ETHUSDT`.
2. **Không tự đổi thị trường**. Nếu user yêu cầu Binance Spot thì không đổi sang futures, không đổi sang Coinbase, không đổi sang BTC.
3. **Không viết lại toàn bộ `lean.json`**. Chỉ patch các field cần thiết, vì `lean.json` là cấu hình engine/workspace do `lean init` sinh ra.
4. **Không chạy `lean init` trong thư mục project strategy**. `lean init` chỉ chạy ở workspace root, tức `~/bobby/pool_alpha/lean`.
5. **Không sửa sai logic alpha gốc**. Khi port sang LEAN, Agent chỉ chuyển đổi interface, data subscription, order sizing, fee/slippage, parameterization; không được tự “cải tiến” signal nếu user chưa yêu cầu.
6. **Không dùng Pandas trong hot path của `main.py`** trừ khi thật sự cần. LEAN `main.py` nên xử lý theo event-driven data slice / consolidated bar.
7. **Tất cả parameter trong `config.json` phải là string**. Trong `main.py` phải ép kiểu lại rõ ràng.
8. **Tất cả file data local phải đặt trong `data/` của LEAN workspace**, vì đây là thư mục data được mount vào container khi LEAN CLI chạy Docker.
9. **Nếu chưa chắc format data**, Agent phải đọc `data/**/readme.md` local sau `lean init` hoặc đối chiếu repo `Lean/Data/...`, không được tự chế format.

---

## 1. Source of Truth chính thức cần bám theo

Các nguồn chính thức cần dùng khi Agent port strategy:

| Mục | Nguồn chính thức |
|---|---|
| LEAN CLI | <https://www.quantconnect.com/docs/v2/lean-cli> |
| Local Platform | <https://www.quantconnect.com/docs/v2/local-platform> |
| LEAN engine repo | <https://github.com/QuantConnect/Lean> |
| LEAN CLI repo | <https://github.com/QuantConnect/lean-cli> |
| Project structure | <https://www.quantconnect.com/docs/v2/lean-cli/projects/structure> |
| Configuration | <https://www.quantconnect.com/docs/v2/lean-cli/initialization/configuration> |
| Local data storage | <https://www.quantconnect.com/docs/v2/lean-cli/datasets/organization> |
| Crypto data format trong repo LEAN | <https://github.com/QuantConnect/Lean/tree/master/Data/crypto> |
| Request Crypto data trong algorithm | <https://www.quantconnect.com/docs/v2/writing-algorithms/securities/asset-classes/crypto/requesting-data> |
| Initialization | <https://www.quantconnect.com/docs/v2/writing-algorithms/initialization> |
| Project parameters | <https://www.quantconnect.com/docs/v2/writing-algorithms/optimization/parameters> |
| Fee model | <https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/transaction-fees/key-concepts> |
| Slippage model | <https://www.quantconnect.com/docs/v2/writing-algorithms/reality-modeling/slippage/key-concepts> |
| SetHoldings / order sizing | <https://www.quantconnect.com/docs/v2/writing-algorithms/trading-and-orders/position-sizing> |
| Consolidating data | <https://www.quantconnect.com/docs/v2/writing-algorithms/consolidating-data/getting-started> |

---

## 2. Cấu trúc workspace hiện tại và cấu trúc nên chuẩn hóa

### 2.1. Workspace hiện tại

```text
~/bobby/pool_alpha/lean/
├── backtests/
├── data/
├── Eth1hStrategy/
│   └── main.py
└── lean.json
```

### 2.2. Cấu trúc nên có cho project Python LEAN

Theo chuẩn LEAN CLI, một project Python thường có `main.py`, `config.json` và có thể có `research.ipynb`. Với workspace hiện tại, Agent nên bổ sung tối thiểu `config.json` vào `Eth1hStrategy/`.

```text
~/bobby/pool_alpha/lean/
├── lean.json                         # cấu hình engine/workspace, sinh bởi lean init
├── data/                             # local LEAN data folder
│   ├── crypto/
│   │   └── binance/
│   │       ├── minute/
│   │       │   └── ethusdt/
│   │       │       ├── 20180101_trade.zip
│   │       │       ├── 20180102_trade.zip
│   │       │       └── ...
│   │       └── hour/                 # optional nếu dùng hour data native
│   ├── market-hours/
│   ├── symbol-properties/
│   └── readme.md
├── Eth1hStrategy/
│   ├── main.py                       # file algorithm chính
│   ├── config.json                   # project config + parameters
│   ├── README.md                     # optional: mô tả chiến lược và cách chạy
│   └── research.ipynb                # optional: research notebook
└── backtests/                        # optional output folder do user tự gom bằng --output
```

### 2.3. Lưu ý về thư mục `backtests/`

LEAN CLI mặc định ghi kết quả backtest vào:

```text
Eth1hStrategy/backtests/<timestamp>/
```

Nếu user muốn gom toàn bộ kết quả vào root-level `~/bobby/pool_alpha/lean/backtests`, dùng option `--output`:

```bash
cd ~/bobby/pool_alpha/lean
lean backtest "Eth1hStrategy" \
  --output "backtests/Eth1hStrategy_$(date -u +%Y%m%d_%H%M%S)"
```

Không nên tự di chuyển file kết quả trong lúc engine đang chạy.

---

## 3. Bootstrap và lệnh vận hành LEAN CLI

### 3.1. Cài LEAN CLI

```bash
python -m pip install --upgrade lean
```

LEAN CLI cần Docker cho nhiều lệnh local, bao gồm backtest local.

### 3.2. Khởi tạo workspace

Chỉ chạy nếu workspace chưa có `lean.json` và `data/`:

```bash
mkdir -p ~/bobby/pool_alpha/lean
cd ~/bobby/pool_alpha/lean
lean init
```

Với workspace hiện tại đã có:

```text
backtests  data  Eth1hStrategy  lean.json
```

thì **không cần chạy lại `lean init`**, trừ khi user muốn rebuild workspace từ đầu.

### 3.3. Tạo project mẫu để đối chiếu nếu cần

Nếu project `Eth1hStrategy` thiếu nhiều file, Agent có thể tạo project tạm để so sánh cấu trúc, nhưng không được overwrite project chính:

```bash
cd ~/bobby/pool_alpha/lean
lean project-create --language python Eth1hStrategy_template_check
```

Sau đó copy thủ công các phần cần thiết như `config.json`, không copy đè `main.py` alpha thật.

### 3.4. Chạy backtest local

```bash
cd ~/bobby/pool_alpha/lean
lean backtest "Eth1hStrategy"
```

Override parameter tại runtime:

```bash
lean backtest "Eth1hStrategy" \
  --parameter symbol ETHUSDT \
  --parameter market BINANCE \
  --parameter start 2018-01-01 \
  --parameter end 2024-12-31 \
  --parameter target_weight 0.50 \
  --parameter fee_rate 0.0005 \
  --parameter slippage_rate 0.0002
```

---

## 4. `lean.json` — cấu hình workspace/engine

`lean.json` nằm ở root workspace:

```text
~/bobby/pool_alpha/lean/lean.json
```

Đây là cấu hình cho LEAN engine local. File này được sinh bởi `lean init`, dựa trên cấu hình launcher của LEAN engine. Agent không nên rewrite toàn bộ.

### 4.1. Field quan trọng nhất: `data-folder`

Cần kiểm tra `lean.json` có trỏ đúng tới thư mục data local:

```jsonc
{
  "data-folder": "data"
}
```

Nếu dùng relative path, path được resolve tương đối với thư mục chứa `lean.json`, tức:

```text
~/bobby/pool_alpha/lean/data
```

### 4.2. Các field có thể patch khi debug

Ví dụ patch nhỏ, không thay toàn bộ file:

```jsonc
{
  "show-missing-data-logs": true,
  "maximum-chart-series": 30,
  "maximum-data-points-per-chart-series": 10000
}
```

### 4.3. Không nên làm

Không nên sửa các field engine nếu không hiểu rõ tác động:

```text
algorithm-manager-time-loop-maximum
maximum-warmup-history-days-look-back
initialization-timeout
results-destination-folder
```

Nếu cần sửa vì lỗi cụ thể, phải ghi rõ lý do trong commit/log.

---

## 5. `Eth1hStrategy/config.json` — project config và parameters

Hiện tại project của user chỉ có:

```text
Eth1hStrategy/main.py
```

Agent nên thêm:

```text
Eth1hStrategy/config.json
```

### 5.1. Template `config.json` tối thiểu

> Lưu ý: `config.json` là JSON chuẩn, **không có comment**. Tất cả key/value trong `parameters` nên để string.

```json
{
  "description": "ETHUSDT 1h strategy backtest on LEAN local engine.",
  "algorithm-language": "Python",
  "parameters": {
    "symbol": "ETHUSDT",
    "market": "BINANCE",
    "resolution": "Minute",
    "bar_minutes": "60",
    "start": "2018-01-01",
    "end": "2024-12-31",
    "account_currency": "USDT",
    "starting_cash": "100000",
    "account_type": "Cash",
    "target_weight": "0.50",
    "fee_rate": "0.0005",
    "slippage_rate": "0.0002",
    "allow_short": "false",
    "ema_fast": "24",
    "ema_slow": "72",
    "bb_period": "20",
    "bb_k": "2.0",
    "warmup_days": "30"
  }
}
```

### 5.2. Ý nghĩa parameter

| Parameter | Ý nghĩa | Kiểu ép trong `main.py` |
|---|---|---|
| `symbol` | Symbol trong algorithm, giữ nguyên `ETHUSDT` | `str` |
| `market` | Market LEAN, với Binance dùng `BINANCE` | `str` |
| `resolution` | Resolution data gốc, khuyến nghị `Minute` rồi consolidate lên 1h | `str` |
| `bar_minutes` | Số phút để consolidate thành bar chiến lược | `int` |
| `start` | Ngày bắt đầu backtest | `YYYY-MM-DD` |
| `end` | Ngày kết thúc backtest | `YYYY-MM-DD` |
| `account_currency` | Quote currency, với `ETHUSDT` nên là `USDT` | `str` |
| `starting_cash` | Vốn khởi tạo | `float` |
| `account_type` | `Cash` hoặc `Margin` | `str` |
| `target_weight` | Tỷ trọng vào lệnh, ví dụ `0.50` = 50% portfolio | `float` |
| `fee_rate` | Fee mỗi chiều, `0.0005` = 0.05% | `float` |
| `slippage_rate` | Slippage mỗi chiều, `0.0002` = 0.02% | `float` |
| `allow_short` | Cho phép short hay không | `bool` |
| `ema_fast`, `ema_slow`, `bb_period`, `bb_k` | Tham số chiến lược mẫu | `int`, `float` |
| `warmup_days` | Warm-up đủ indicator trước khi trade | `int` |

### 5.3. Lưu ý về `account_type`

Nếu dùng **Binance Spot / Cash**, không nên bật short:

```json
"account_type": "Cash",
"allow_short": "false"
```

Nếu strategy gốc có short thật sự, Agent không được tự xử lý bằng cách đổi sang futures. Phải báo rõ với user rằng Binance Spot Cash không short được và cần user xác nhận một trong các hướng:

1. Chạy long-only trên spot.
2. Chuyển sang margin nếu phù hợp với LEAN brokerage model/data.
3. Chuyển sang futures/perpetual nếu bài toán cho phép.

---

## 6. Chuẩn data local cho Crypto Binance

LEAN local data nằm dưới:

```text
~/bobby/pool_alpha/lean/data
```

LEAN dùng flat CSV/JSON nén `.zip`. Với crypto, format chính thức trong repo LEAN chia theo market, resolution, symbol, tick type.

### 6.1. Khuyến nghị cho `ETHUSDT` 1h strategy

Khuyến nghị an toàn nhất:

1. Lưu data gốc `Minute` theo chuẩn LEAN.
2. Trong `main.py`, dùng consolidator để aggregate từ 1 phút lên 1 giờ.

Lý do:

- Dễ kiểm tra missing minute bar.
- Dễ dùng cùng một data source cho nhiều timeframe.
- Giảm rủi ro sai format hour native.
- Giữ đúng event-driven flow của LEAN.

### 6.2. Cây thư mục minute data cho Binance ETHUSDT

Theo chuẩn crypto minute/second của LEAN:

```text
data/
└── crypto/
    └── binance/
        └── minute/
            └── ethusdt/
                ├── 20180101_trade.zip
                ├── 20180102_trade.zip
                ├── 20180103_trade.zip
                └── ...
```

Tên symbol trong đường dẫn/file nên dùng lowercase:

```text
ethusdt
```

Trong algorithm vẫn khai báo uppercase:

```python
self.add_crypto("ETHUSDT", Resolution.MINUTE, Market.BINANCE)
```

### 6.3. Format file zip minute/second

Với mỗi ngày:

```text
data/crypto/binance/minute/ethusdt/20180101_trade.zip
```

Zip chứa đúng 1 file CSV:

```text
20180101_ethusdt_minute_trade.csv
```

CSV **không header**, format:

```text
milliseconds_since_midnight,open,high,low,close,volume
```

Ví dụ minh họa:

```csv
0,733.01,733.50,732.00,733.25,123.456
60000,733.25,734.10,733.00,733.90,98.765
120000,733.90,734.00,732.80,733.10,101.111
```

Trong đó:

| Cột | Ý nghĩa |
|---|---|
| `milliseconds_since_midnight` | Số millisecond từ 00:00:00 UTC của ngày đó |
| `open` | Giá mở cửa |
| `high` | Giá cao nhất |
| `low` | Giá thấp nhất |
| `close` | Giá đóng cửa |
| `volume` | Volume base asset |

### 6.4. Format hour/daily nếu sau này muốn dùng trực tiếp hour data

Nếu không consolidate từ minute mà muốn lưu hour native, format khác minute:

```text
data/crypto/binance/hour/ethusdt_trade.zip
```

Zip chứa:

```text
ethusdt.csv
```

CSV **không header**, format:

```text
YYYYMMDD HH:mm,open,high,low,close,volume
```

Ví dụ:

```csv
20180101 00:00,733.01,738.50,731.00,736.20,10000.123
20180101 01:00,736.20,740.10,735.00,739.80,8000.456
```

Tuy nhiên, với project hiện tại nên ưu tiên minute + consolidate.

### 6.5. Checklist validate data trước khi backtest

Agent phải validate tối thiểu:

```text
[ ] Có folder: data/crypto/binance/minute/ethusdt
[ ] Mỗi ngày có 1 zip dạng YYYYMMDD_trade.zip
[ ] Mỗi zip chỉ có 1 CSV đúng tên YYYYMMDD_ethusdt_minute_trade.csv
[ ] CSV không có header
[ ] Có đúng 6 cột: time, open, high, low, close, volume
[ ] time là milliseconds từ midnight UTC
[ ] time tăng đều theo 60000 ms đối với minute data
[ ] Không duplicate timestamp trong cùng ngày
[ ] OHLC hợp lệ: high >= max(open, low, close), low <= min(open, high, close)
[ ] volume >= 0
[ ] Không tự ép volume float thành int nếu Binance trả volume thập phân
[ ] Toàn bộ thời gian là UTC
[ ] market-hours và symbol-properties tồn tại trong data folder
```

Lệnh kiểm tra nhanh:

```bash
cd ~/bobby/pool_alpha/lean
find data/crypto/binance/minute/ethusdt -maxdepth 1 -name '*_trade.zip' | sort | head
unzip -l data/crypto/binance/minute/ethusdt/20180101_trade.zip
unzip -p data/crypto/binance/minute/ethusdt/20180101_trade.zip | head
```

---

## 7. Thiết kế `main.py` chuẩn LEAN cho Agent port strategy

### 7.1. Skeleton bắt buộc

Một algorithm Python trong LEAN cần:

```python
from AlgorithmImports import *

class Eth1hStrategy(QCAlgorithm):
    def initialize(self):
        pass

    def on_data(self, data: Slice):
        pass
```

Tên class có thể khác, nhưng nên để trùng tên project để dễ debug:

```python
class Eth1hStrategy(QCAlgorithm):
```

### 7.2. Các việc cần làm trong `initialize`

Thứ tự khuyến nghị:

```text
initialize()
│
├── Đọc parameter từ config.json / CLI
├── Validate symbol == ETHUSDT
├── Set ngày start/end
├── Set brokerage model
├── Set account currency USDT
├── AddCrypto ETHUSDT Binance Minute
├── Set fee model custom 0.05%
├── Set slippage model custom 0.02%
├── Tạo indicator / state
├── Tạo consolidator 1h
└── Set warmup
```

### 7.3. Template `main.py` đầy đủ để Agent dùng làm khung port

> Đây là template khung. Agent phải thay phần `_run_alpha_logic_on_closed_bar()` bằng logic alpha thật của user, không tự sửa ý tưởng chiến lược gốc.

```python
from AlgorithmImports import *
from datetime import timedelta


class PercentFeeModel(FeeModel):
    """Fee cố định theo notional: fee = abs(quantity) * price * fee_rate."""

    def __init__(self, rate: float, currency: str):
        self.rate = float(rate)
        self.currency = str(currency)

    def get_order_fee(self, parameters: OrderFeeParameters) -> OrderFee:
        security = parameters.security
        order = parameters.order
        fee = abs(float(order.quantity)) * float(security.price) * self.rate
        return OrderFee(CashAmount(fee, self.currency))


class PercentSlippageModel:
    """Slippage xấp xỉ theo % price mỗi chiều."""

    def __init__(self, rate: float):
        self.rate = float(rate)

    def get_slippage_approximation(self, asset: Security, order: Order) -> float:
        return float(asset.price) * self.rate


class Eth1hStrategy(QCAlgorithm):

    def initialize(self):
        # ===== 1. Parameters =====
        self._symbol_text = self._get_str("symbol", "ETHUSDT")
        self._market_text = self._get_str("market", "BINANCE")
        self._bar_minutes = self._get_int("bar_minutes", 60)

        self._account_currency = self._get_str("account_currency", "USDT")
        self._starting_cash = self._get_float("starting_cash", 100000.0)
        self._account_type_text = self._get_str("account_type", "Cash")

        self._target_weight = self._get_float("target_weight", 0.50)
        self._fee_rate = self._get_float("fee_rate", 0.0005)
        self._slippage_rate = self._get_float("slippage_rate", 0.0002)
        self._allow_short = self._get_bool("allow_short", False)

        # Strategy parameters mẫu. Nếu alpha gốc không dùng EMA/BB thì bỏ phần này.
        self._ema_fast_period = self._get_int("ema_fast", 24)
        self._ema_slow_period = self._get_int("ema_slow", 72)
        self._bb_period = self._get_int("bb_period", 20)
        self._bb_k = self._get_float("bb_k", 2.0)
        self._warmup_days = self._get_int("warmup_days", 30)

        # ===== 2. Hard validation: không cho Agent tự đổi ticker =====
        if self._symbol_text != "ETHUSDT":
            raise ValueError(f"This project is locked to ETHUSDT. Got: {self._symbol_text}")

        if self._market_text.upper() != "BINANCE":
            raise ValueError(f"This project is locked to Binance market. Got: {self._market_text}")

        if self._account_currency != "USDT":
            raise ValueError(f"ETHUSDT should use USDT account currency. Got: {self._account_currency}")

        if self._account_type_text.lower() == "cash" and self._allow_short:
            raise ValueError("Cash account cannot be used with allow_short=true. Confirm margin/futures before enabling shorts.")

        # ===== 3. Dates =====
        sy, sm, sd = self._get_date_tuple("start", "2018-01-01")
        ey, em, ed = self._get_date_tuple("end", "2024-12-31")
        self.set_start_date(sy, sm, sd)
        self.set_end_date(ey, em, ed)

        # ===== 4. Brokerage / cash =====
        account_type = AccountType.MARGIN if self._account_type_text.lower() == "margin" else AccountType.CASH
        self.set_brokerage_model(BrokerageName.BINANCE, account_type)
        self.set_account_currency(self._account_currency, self._starting_cash)

        # ===== 5. Data subscription =====
        crypto = self.add_crypto(
            self._symbol_text,
            Resolution.MINUTE,
            Market.BINANCE,
            fill_forward=False
        )
        self._symbol = crypto.symbol

        # ===== 6. Reality models =====
        crypto.set_fee_model(PercentFeeModel(self._fee_rate, self._account_currency))
        crypto.set_slippage_model(PercentSlippageModel(self._slippage_rate))

        # ===== 7. Indicators/state mẫu =====
        self._ema_fast = ExponentialMovingAverage(self._ema_fast_period)
        self._ema_slow = ExponentialMovingAverage(self._ema_slow_period)
        self._bb = BollingerBands(self._bb_period, self._bb_k, MovingAverageType.SIMPLE)
        self._prev_ema_diff = None

        # ===== 8. Consolidate minute -> 1h =====
        self.consolidate(
            self._symbol,
            timedelta(minutes=self._bar_minutes),
            self._on_closed_bar
        )

        # Warm-up để indicator không trade khi chưa đủ dữ liệu.
        self.set_warm_up(timedelta(days=self._warmup_days))

    def on_data(self, data: Slice):
        # Strategy chạy trên consolidated 1h bar nên OnData không cần xử lý signal.
        pass

    def _on_closed_bar(self, bar: TradeBar):
        # Không trade trong warmup.
        if self.is_warming_up:
            self._update_indicators(bar)
            return

        self._update_indicators(bar)

        if not self._indicators_ready():
            return

        self._run_alpha_logic_on_closed_bar(bar)

    def _update_indicators(self, bar: TradeBar):
        # Dùng bar.EndTime để update theo thời điểm kết thúc bar.
        t = bar.end_time
        close = bar.close
        self._ema_fast.update(t, close)
        self._ema_slow.update(t, close)
        self._bb.update(t, close)

    def _indicators_ready(self) -> bool:
        return self._ema_fast.is_ready and self._ema_slow.is_ready and self._bb.is_ready

    def _run_alpha_logic_on_closed_bar(self, bar: TradeBar):
        """
        Vùng này là nơi port logic alpha thật.

        Ví dụ minh họa EMA + Bollinger:
        - Long khi EMA fast cross up EMA slow và close > upper band
        - Exit long khi close < lower band
        - Short chỉ chạy nếu allow_short=true

        Nếu alpha nội bộ khác logic này, Agent phải thay bằng logic gốc, không tự sửa.
        """
        close = float(bar.close)
        fast = float(self._ema_fast.current.value)
        slow = float(self._ema_slow.current.value)
        upper = float(self._bb.upper_band.current.value)
        lower = float(self._bb.lower_band.current.value)

        ema_diff = fast - slow
        cross_up = self._prev_ema_diff is not None and self._prev_ema_diff <= 0 and ema_diff > 0
        cross_down = self._prev_ema_diff is not None and self._prev_ema_diff >= 0 and ema_diff < 0
        self._prev_ema_diff = ema_diff

        quantity = self.portfolio[self._symbol].quantity

        # Exit trước, entry sau để tránh flip sai logic.
        if quantity > 0 and close < lower:
            self.liquidate(self._symbol, "Exit long: close below lower band")
            return

        if quantity < 0 and close > upper:
            self.liquidate(self._symbol, "Exit short: close above upper band")
            return

        if cross_up and close > upper:
            self.set_holdings(self._symbol, self._target_weight, tag="Enter long")
            return

        if self._allow_short and cross_down and close < lower:
            self.set_holdings(self._symbol, -self._target_weight, tag="Enter short")
            return

    # ===== Parameter helpers =====

    def _get_str(self, name: str, default: str) -> str:
        value = self.get_parameter(name)
        if value is None or str(value).strip() == "":
            return str(default)
        return str(value).strip()

    def _get_int(self, name: str, default: int) -> int:
        return int(float(self._get_str(name, str(default))))

    def _get_float(self, name: str, default: float) -> float:
        return float(self._get_str(name, str(default)))

    def _get_bool(self, name: str, default: bool) -> bool:
        value = self._get_str(name, str(default)).lower()
        return value in ["true", "1", "yes", "y"]

    def _get_date_tuple(self, name: str, default: str):
        text = self._get_str(name, default)
        y, m, d = text.split("-")
        return int(y), int(m), int(d)
```

### 7.4. Những điểm Agent phải chỉnh khi port alpha thật

Agent cần xác định rõ trong alpha nội bộ:

| Thành phần alpha nội bộ | Cách port sang LEAN |
|---|---|
| Input OHLCV DataFrame | Chuyển sang `TradeBar` / consolidated bar |
| Resample 1h bằng Pandas | Chuyển sang `self.consolidate(..., timedelta(minutes=60), handler)` |
| Signal vectorized | Chuyển sang stateful event logic tại `_on_closed_bar` |
| Position target 0/1/-1 | Chuyển sang `self.set_holdings(symbol, target_weight)` |
| Fee/slippage thủ công trong backtester nội bộ | Chuyển sang custom `FeeModel` và `SlippageModel` |
| Start/end date trong config Python | Chuyển sang `config.json` parameters hoặc `set_start_date`, `set_end_date` |
| Ticker hardcode | Validate cứng `ETHUSDT`, không thêm ticker khác |

---

## 8. Khai báo ETHUSDT Binance đúng trong LEAN

### 8.1. Binance Spot ETHUSDT

Trong `initialize`:

```python
self.set_brokerage_model(BrokerageName.BINANCE, AccountType.CASH)
self.set_account_currency("USDT", 100000)
crypto = self.add_crypto("ETHUSDT", Resolution.MINUTE, Market.BINANCE, fill_forward=False)
self._symbol = crypto.symbol
```

Lý do cần `USDT`:

```text
ETHUSDT quote currency là USDT.
Nếu account currency mặc định là USD, broker model không tự giả định USD = USDT.
```

### 8.2. Không tự bật short trên Spot Cash

Nếu `allow_short=false`:

```python
self.set_holdings(self._symbol, 0.50)
self.liquidate(self._symbol)
```

Nếu `allow_short=true`, Agent phải chắc rằng account/brokerage/data cho phép short. Không được tự bật nếu chưa được user xác nhận:

```python
self.set_brokerage_model(BrokerageName.BINANCE, AccountType.MARGIN)
```

---

## 9. Fee, slippage và sizing đúng yêu cầu backtest

### 9.1. Fee 0.05% mỗi chiều

Fee mỗi chiều:

$$
\text{fee} = |q| \times P \times 0.0005
$$

Trong đó:

- $q$ là quantity khớp lệnh.
- $P$ là giá khớp gần đúng.
- $0.0005 = 0.05\%$.

Template:

```python
crypto.set_fee_model(PercentFeeModel(0.0005, "USDT"))
```

### 9.2. Slippage 0.02% mỗi chiều

Slippage xấp xỉ:

$$
\Delta P = P \times 0.0002
$$

Template:

```python
crypto.set_slippage_model(PercentSlippageModel(0.0002))
```

### 9.3. Khối lượng vào lệnh 50% portfolio

Dùng:

```python
self.set_holdings(self._symbol, 0.50)
```

Với short nếu được phép:

```python
self.set_holdings(self._symbol, -0.50)
```

Lưu ý: `SetHoldings` target theo tỷ trọng portfolio/buying power. Agent không tự tính quantity thủ công nếu không cần, vì dễ sai fee, cash, lot size và buying power model.

---

## 10. Consolidate dữ liệu 1 phút lên 1 giờ

Vì project tên `Eth1hStrategy`, hướng chuẩn là subscribe minute data rồi consolidate:

```python
self.consolidate(
    self._symbol,
    timedelta(minutes=60),
    self._on_closed_bar
)
```

Luồng xử lý:

```text
Minute TradeBar từ data local
        │
        ▼
LEAN consolidator 60 phút
        │
        ▼
_on_closed_bar(hour_bar)
        │
        ├── update indicators
        ├── check warmup
        ├── run alpha signal
        └── set_holdings / liquidate
```

Ưu điểm:

1. Không phải tự resample bằng Pandas.
2. Không bị lệch event time trong backtest.
3. Dễ đổi `bar_minutes` qua parameter.
4. Dùng đúng event-driven architecture của LEAN.

---

## 11. Quy trình Agent port một alpha nội bộ sang LEAN

### Bước 1 — Đóng băng yêu cầu

Agent phải ghi rõ:

```text
Symbol: ETHUSDT
Market: Binance
Asset class: Crypto spot nếu user yêu cầu spot
Resolution gốc: Minute
Strategy timeframe: 1h
Fee: 0.05% mỗi chiều
Slippage: 0.02% mỗi chiều
Position size: 50% portfolio
Backtest window: theo parameter start/end
```

### Bước 2 — Chuẩn hóa data

```text
Raw Binance CSV/GZ
    │
    ├── Validate OHLCV/index
    │
    ├── Convert sang LEAN crypto minute zip
    │
    └── Đặt vào data/crypto/binance/minute/ethusdt/
```

Không chạy backtest nếu data chưa validate.

### Bước 3 — Tạo/patch `config.json`

Tạo `Eth1hStrategy/config.json` nếu thiếu. Không sửa `main.py` trước khi parameter hóa xong.

### Bước 4 — Port `main.py`

Port theo thứ tự:

```text
Parameter helpers
    ↓
Initialize dates/cash/brokerage/data
    ↓
Reality models fee/slippage
    ↓
Consolidator 1h
    ↓
Indicator/state
    ↓
Signal function
    ↓
Order function
    ↓
Debug logs / chart optional
```

### Bước 5 — Smoke test

Chạy một backtest ngắn trước:

```bash
lean backtest "Eth1hStrategy" \
  --parameter start 2018-01-01 \
  --parameter end 2018-02-01
```

Nếu pass mới chạy full:

```bash
lean backtest "Eth1hStrategy" \
  --parameter start 2018-01-01 \
  --parameter end 2024-12-31
```

### Bước 6 — Kiểm tra output

Agent phải kiểm tra:

```text
[ ] Có trade hay không
[ ] Fee có được tính không
[ ] Slippage có được tính không
[ ] Position size có gần 50% portfolio không
[ ] Không có missing data log nghiêm trọng
[ ] Không có lỗi account currency USD/USDT
[ ] Không có lệnh short khi account_type=Cash
[ ] Result folder được tạo đúng nơi
```

---

## 12. Checklist sửa project hiện tại của user

Với workspace hiện tại:

```text
~/bobby/pool_alpha/lean/
├── backtests
├── data
├── Eth1hStrategy
│   └── main.py
└── lean.json
```

Agent nên làm:

### 12.1. Kiểm tra root

```bash
cd ~/bobby/pool_alpha/lean
ls -la
test -f lean.json && echo "lean.json OK"
test -d data && echo "data folder OK"
```

### 12.2. Kiểm tra project

```bash
cd ~/bobby/pool_alpha/lean/Eth1hStrategy
ls -la
```

Nếu thiếu `config.json`, tạo:

```bash
cat > config.json <<'JSON'
{
  "description": "ETHUSDT 1h strategy backtest on LEAN local engine.",
  "algorithm-language": "Python",
  "parameters": {
    "symbol": "ETHUSDT",
    "market": "BINANCE",
    "resolution": "Minute",
    "bar_minutes": "60",
    "start": "2018-01-01",
    "end": "2024-12-31",
    "account_currency": "USDT",
    "starting_cash": "100000",
    "account_type": "Cash",
    "target_weight": "0.50",
    "fee_rate": "0.0005",
    "slippage_rate": "0.0002",
    "allow_short": "false",
    "ema_fast": "24",
    "ema_slow": "72",
    "bb_period": "20",
    "bb_k": "2.0",
    "warmup_days": "30"
  }
}
JSON
```

### 12.3. Kiểm tra data ETHUSDT

```bash
cd ~/bobby/pool_alpha/lean
ls data/crypto/binance/minute/ethusdt | head
```

Nếu chưa có data, không được chạy backtest full. Phải convert/download trước.

### 12.4. Chạy smoke test

```bash
cd ~/bobby/pool_alpha/lean
lean backtest "Eth1hStrategy" \
  --parameter start 2018-01-01 \
  --parameter end 2018-02-01
```

### 12.5. Chạy full test

```bash
cd ~/bobby/pool_alpha/lean
lean backtest "Eth1hStrategy" \
  --parameter start 2018-01-01 \
  --parameter end 2024-12-31 \
  --output "backtests/Eth1hStrategy_$(date -u +%Y%m%d_%H%M%S)"
```

---

## 13. Những lỗi thường gặp khi Agent port sai

### 13.1. Sai account currency

Sai:

```python
self.set_cash(100000)
self.add_crypto("ETHUSDT", Resolution.MINUTE, Market.BINANCE)
```

Rủi ro: account mặc định USD, trong khi ETHUSDT quote bằng USDT.

Đúng:

```python
self.set_account_currency("USDT", 100000)
self.add_crypto("ETHUSDT", Resolution.MINUTE, Market.BINANCE)
```

### 13.2. Sai data folder

Sai:

```text
Eth1hStrategy/data/crypto/...
```

Đúng:

```text
~/bobby/pool_alpha/lean/data/crypto/...
```

### 13.3. Sai format minute zip

Sai:

```text
CSV có datetime string, có header, nằm trong 1 file gzip lớn
```

Đúng:

```text
Mỗi ngày 1 zip, mỗi zip 1 CSV không header:
milliseconds_since_midnight,open,high,low,close,volume
```

### 13.4. Dùng Pandas resample trong `main.py`

Không khuyến nghị:

```python
# gom DataFrame rồi resample trong on_data
```

Khuyến nghị:

```python
self.consolidate(self._symbol, timedelta(minutes=60), self._on_closed_bar)
```

### 13.5. Tự đổi Spot sang Futures để short

Sai:

```text
User yêu cầu ETHUSDT spot, Agent tự đổi sang futures vì strategy có short.
```

Đúng:

```text
Báo rõ trade-off và xin xác nhận trước khi đổi asset class/account type.
```

---

## 14. Quy chuẩn log/debug trong `main.py`

Không spam log mỗi bar. Chỉ log:

```python
self.debug(f"Start: {self.start_date}, Symbol: {self._symbol}")
self.debug(f"Fee={self._fee_rate}, Slippage={self._slippage_rate}, Target={self._target_weight}")
```

Khi có trade:

```python
self.debug(f"{self.time} Enter long close={close}")
```

Trong `on_order_event` có thể thêm:

```python
def on_order_event(self, order_event: OrderEvent):
    if order_event.status == OrderStatus.FILLED:
        self.debug(str(order_event))
```

Không log toàn bộ indicator mỗi bar trong full backtest 2018-2024 vì output rất lớn.

---

## 15. Mini diagram tổng thể

```text
~/bobby/pool_alpha/lean
│
├── lean.json
│       └── data-folder = data
│
├── data/
│       └── crypto/binance/minute/ethusdt/YYYYMMDD_trade.zip
│
└── Eth1hStrategy/
        ├── config.json
        │       └── parameters: symbol, start, end, fee, slippage, target_weight
        │
        └── main.py
                ├── initialize()
                │       ├── set_start_date / set_end_date
                │       ├── set_account_currency("USDT")
                │       ├── add_crypto("ETHUSDT", Resolution.MINUTE, Market.BINANCE)
                │       ├── set_fee_model
                │       ├── set_slippage_model
                │       └── consolidate minute -> 1h
                │
                └── _on_closed_bar()
                        ├── update indicators/state
                        ├── run alpha signal
                        └── set_holdings / liquidate
```

Runtime:

```text
lean backtest "Eth1hStrategy"
        │
        ▼
Docker image quantconnect/lean
        │
        ├── mount data-folder
        ├── load project config.json
        ├── execute Eth1hStrategy/main.py
        └── write backtest results
```

---

## 16. Kết luận triển khai cho project hiện tại

Với thư mục hiện tại, việc cần làm tiếp theo là:

1. Giữ `~/bobby/pool_alpha/lean/lean.json` ở root.
2. Giữ `~/bobby/pool_alpha/lean/data` làm data-folder.
3. Bổ sung `~/bobby/pool_alpha/lean/Eth1hStrategy/config.json`.
4. Kiểm tra/convert `ETHUSDT` minute data vào:

```text
~/bobby/pool_alpha/lean/data/crypto/binance/minute/ethusdt/
```

5. Viết lại `Eth1hStrategy/main.py` theo LEAN event-driven template.
6. Dùng consolidator để chạy logic 1h.
7. Set fee/slippage bằng reality model, không tự trừ thủ công trong signal.
8. Dùng `set_holdings(symbol, 0.50)` cho 50% portfolio.
9. Chạy smoke test 1 tháng trước khi chạy full 2018-2024.
10. Nếu strategy cần short, phải xác nhận lại account type/asset class; không tự đổi từ spot sang futures.
