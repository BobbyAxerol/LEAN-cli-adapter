from AlgorithmImports import *

from collections import deque
from datetime import timedelta
import math


def _enum_value(enum_type, *names):
    for name in names:
        if hasattr(enum_type, name):
            return getattr(enum_type, name)
    raise AttributeError(f"None of {names} exist on {enum_type}")


class PercentFeeModel(FeeModel):
    def __init__(self, rate, currency):
        self.rate = float(rate)
        self.currency = str(currency)

    def GetOrderFee(self, parameters):
        security = parameters.Security
        order = parameters.Order
        fee = abs(float(order.Quantity)) * float(security.Price) * self.rate
        return OrderFee(CashAmount(fee, self.currency))

    def get_order_fee(self, parameters):
        return self.GetOrderFee(parameters)


class PercentSlippageModel:
    def __init__(self, rate):
        self.rate = float(rate)

    def GetSlippageApproximation(self, asset, order):
        return float(asset.Price) * self.rate

    def get_slippage_approximation(self, asset, order):
        return self.GetSlippageApproximation(asset, order)


class EmaState:
    def __init__(self, length):
        self.alpha = 2.0 / (float(length) + 1.0)
        self.value = None

    def update(self, x):
        x = float(x)
        if self.value is None:
            self.value = x
        else:
            self.value = self.alpha * x + (1.0 - self.alpha) * self.value
        return self.value


class RmaState:
    def __init__(self, length):
        self.alpha = 1.0 / float(length)
        self.value = None

    def update(self, x):
        x = float(x)
        if self.value is None:
            self.value = x
        else:
            self.value = self.alpha * x + (1.0 - self.alpha) * self.value
        return self.value


class RollingState:
    def __init__(self, length):
        self.length = int(length)
        self.values = deque(maxlen=self.length)

    def update(self, x):
        self.values.append(float(x))

    def min(self):
        return min(self.values)

    def max(self):
        return max(self.values)

    def stdev(self):
        if len(self.values) < self.length:
            return 0.0
        mean = sum(self.values) / float(self.length)
        var = sum((x - mean) * (x - mean) for x in self.values) / float(self.length)
        return math.sqrt(var)


class WmaState:
    def __init__(self, length):
        self.length = int(length)
        self.values = deque(maxlen=self.length)
        self.weight_sum = float(self.length * (self.length + 1) / 2)

    def update(self, x):
        self.values.append(float(x))
        if len(self.values) < self.length:
            return 0.0
        total = 0.0
        for weight, value in enumerate(self.values, start=1):
            total += float(weight) * value
        return total / self.weight_sum


class HmaState:
    def __init__(self, length):
        self.half_wma = WmaState(int(length / 2))
        self.full_wma = WmaState(int(length))
        self.sqrt_wma = WmaState(int(math.sqrt(length)))

    def update(self, x):
        half = self.half_wma.update(x)
        full = self.full_wma.update(x)
        return self.sqrt_wma.update(2.0 * half - full)


class QqeBandState:
    def __init__(self):
        self.long_band = 0.0
        self.short_band = 0.0
        self.trend = 1.0
        self.prev_rsi_ma = None

    def update(self, rsi_ma, dar):
        rsi_ma = float(rsi_ma)
        dar = float(dar)
        if self.prev_rsi_ma is None:
            self.prev_rsi_ma = rsi_ma
            return 0.0

        prev_rsi_ma = self.prev_rsi_ma
        prev_long_band = self.long_band
        prev_short_band = self.short_band
        new_short_band = rsi_ma + dar
        new_long_band = rsi_ma - dar

        if prev_rsi_ma > prev_long_band and rsi_ma > prev_long_band:
            self.long_band = max(prev_long_band, new_long_band)
        else:
            self.long_band = new_long_band

        if prev_rsi_ma < prev_short_band and rsi_ma < prev_short_band:
            self.short_band = min(prev_short_band, new_short_band)
        else:
            self.short_band = new_short_band

        if rsi_ma > prev_short_band and prev_rsi_ma <= prev_short_band:
            self.trend = 1.0
        elif rsi_ma < prev_long_band and prev_rsi_ma >= prev_long_band:
            self.trend = -1.0

        self.prev_rsi_ma = rsi_ma
        return self.long_band if self.trend == 1.0 else self.short_band


class TripleIndicatorAlphaState:
    def __init__(self, params):
        self.initial_cap = float(params["initial_cap"])
        self.account_risk_pct = float(params["account_risk_pct"])
        self.swing_len = int(params["swing_len"])
        self.commission_rate = float(params["commission_rate"])

        self.rsi_per = int(params["rsi_period"])
        self.sf = int(params["sf"])
        self.qqe_f = float(params["qqe_factor"])
        self.qqe_per2 = int(params["rsi_period2"])
        self.sf2 = int(params["sf2"])
        self.qqe_f2 = float(params["qqe_factor2"])
        self.bb_len = int(params["bb_len"])
        self.bb_mult = float(params["bb_mult"])

        self.ssl_len = int(params["ssl_len"])
        self.kelt_mult = float(params["kelt_mult"])
        self.exit_len = int(params["exit_len"])

        self.wae_sens = float(params["wae_sens"])
        self.wae_f = int(params["wae_fast"])
        self.wae_s = int(params["wae_slow"])
        self.wae_c = int(params["wae_channel"])
        self.wae_m = float(params["wae_mult"])

        self.start_idx = max(self.ssl_len * 2, self.bb_len, self.swing_len, 100)

        self.gain_rma_1 = RmaState(self.rsi_per)
        self.loss_rma_1 = RmaState(self.rsi_per)
        self.rsi_ma_1 = EmaState(self.sf)
        atr_len_1 = self.rsi_per * 2 - 1
        self.atr_rsi_ema_1a = EmaState(atr_len_1)
        self.atr_rsi_ema_1b = EmaState(atr_len_1)
        self.qqe_band_1 = QqeBandState()
        self.fast_tl_minus_50_rma = RmaState(self.bb_len)
        self.fast_tl_minus_50_stdev = RollingState(self.bb_len)

        self.gain_rma_2 = RmaState(self.qqe_per2)
        self.loss_rma_2 = RmaState(self.qqe_per2)
        self.rsi_ma_2 = EmaState(self.sf2)

        self.hma_close_ssl = HmaState(self.ssl_len)
        self.tr_ema = EmaState(self.ssl_len)
        self.hma_exit_high = HmaState(self.exit_len)
        self.hma_exit_low = HmaState(self.exit_len)

        self.macd_fast_ema = EmaState(self.wae_f)
        self.macd_slow_ema = EmaState(self.wae_s)
        self.macd_rma = RmaState(self.wae_c)
        self.macd_stdev = RollingState(self.wae_c)

        self.swing_highs = RollingState(self.swing_len)
        self.swing_lows = RollingState(self.swing_len)

        self.index = -1
        self.prev_close = None
        self.prev_rsi_ma_1 = None
        self.prev_macd = None
        self.prev_exit_high = None
        self.prev_exit_low = None

        self.curr_pos_units = 0.0
        self.stop_p = 0.0
        self.locked_weight = 0.0
        self.current_risk = 0.0
        self.equity = self.initial_cap

    def update(self, high, low, close):
        high = float(high)
        low = float(low)
        close = float(close)
        self.index += 1

        chg = 0.0 if self.prev_close is None else close - self.prev_close

        gain_1 = self.gain_rma_1.update(max(chg, 0.0))
        loss_1 = self.loss_rma_1.update(max(-chg, 0.0))
        rsi_1 = 100.0 - (100.0 / (1.0 + gain_1 / (loss_1 + 1e-9)))
        rsi_ma_1 = self.rsi_ma_1.update(rsi_1)

        atr_rsi = 0.0 if self.prev_rsi_ma_1 is None else abs(rsi_ma_1 - self.prev_rsi_ma_1)
        dar = self.atr_rsi_ema_1b.update(self.atr_rsi_ema_1a.update(atr_rsi)) * self.qqe_f
        fast_tl = self.qqe_band_1.update(rsi_ma_1, dar)
        fast_tl_minus_50 = fast_tl - 50.0
        basis = self.fast_tl_minus_50_rma.update(fast_tl_minus_50)
        self.fast_tl_minus_50_stdev.update(fast_tl_minus_50)
        dev = self.bb_mult * self.fast_tl_minus_50_stdev.stdev()
        upper = basis + dev
        lower = basis - dev

        gain_2 = self.gain_rma_2.update(max(chg, 0.0))
        loss_2 = self.loss_rma_2.update(max(-chg, 0.0))
        rsi_2 = 100.0 - (100.0 / (1.0 + gain_2 / (loss_2 + 1e-9)))
        rsi_ma_2 = self.rsi_ma_2.update(rsi_2)

        bb_mc = self.hma_close_ssl.update(close)
        tr = 0.0 if self.prev_close is None else max(high - low, abs(high - self.prev_close), abs(low - self.prev_close))
        range_ma = self.tr_ema.update(tr)
        upper_k = bb_mc + range_ma * self.kelt_mult
        lower_k = bb_mc - range_ma * self.kelt_mult

        exit_high = self.hma_exit_high.update(high)
        exit_low = self.hma_exit_low.update(low)

        macd = self.macd_fast_ema.update(close) - self.macd_slow_ema.update(close)
        t1 = 0.0 if self.prev_macd is None else (macd - self.prev_macd) * self.wae_sens
        self.macd_rma.update(macd)
        self.macd_stdev.update(macd)
        e1 = 2.0 * self.wae_m * self.macd_stdev.stdev()

        self.swing_highs.update(high)
        self.swing_lows.update(low)

        action = "hold"
        raw_target_weight = self.locked_weight

        if self.index >= self.start_idx and self.prev_close is not None:
            self.equity = self.equity + self.curr_pos_units * (close - self.prev_close)

            qqe_up = (rsi_ma_2 - 50.0 > 3.0) and (rsi_ma_1 - 50.0 > upper)
            qqe_dn = (rsi_ma_2 - 50.0 < -3.0) and (rsi_ma_1 - 50.0 < lower)
            ssl_buy = (close > upper_k) and (close > bb_mc)
            ssl_sell = (close < lower_k) and (close < bb_mc)
            wae_buy = (t1 > 0.0) and (t1 > e1)
            wae_sell = (t1 < 0.0) and (abs(t1) > e1)

            base_cross_long = self.prev_exit_low is not None and self.prev_close <= self.prev_exit_low and close > exit_low
            base_cross_short = self.prev_exit_high is not None and self.prev_close >= self.prev_exit_high and close < exit_high

            if self.curr_pos_units == 0.0:
                if qqe_up and ssl_buy and wae_buy:
                    swing_low = self.swing_lows.min()
                    risk_pct = abs(1.0 - (swing_low / close)) * 100.0
                    if risk_pct > 0.1:
                        qty = (self.equity * self.account_risk_pct / 100.0) / (risk_pct / 100.0 * close)
                        self.curr_pos_units = qty
                        self.stop_p = swing_low
                        self.current_risk = risk_pct
                        self.locked_weight = (qty * close) / self.equity
                        self.equity -= qty * close * self.commission_rate
                        action = "enter_long"
                elif qqe_dn and ssl_sell and wae_sell:
                    swing_high = self.swing_highs.max()
                    risk_pct = abs(1.0 - (swing_high / close)) * 100.0
                    if risk_pct > 0.1:
                        qty = (self.equity * self.account_risk_pct / 100.0) / (risk_pct / 100.0 * close)
                        self.curr_pos_units = -qty
                        self.stop_p = swing_high
                        self.current_risk = risk_pct
                        self.locked_weight = -((qty * close) / self.equity)
                        self.equity -= abs(qty) * close * self.commission_rate
                        action = "enter_short"
            else:
                side = 1.0 if self.curr_pos_units > 0.0 else -1.0
                is_sl = (side == 1.0 and low <= self.stop_p) or (side == -1.0 and high >= self.stop_p)
                exit_signal = (side == 1.0 and base_cross_short) or (side == -1.0 and base_cross_long)

                if is_sl or exit_signal:
                    exit_p = self.stop_p if is_sl else close
                    self.equity = self.equity - self.curr_pos_units * (close - self.prev_close)
                    self.equity = self.equity + self.curr_pos_units * (exit_p - self.prev_close)
                    self.equity -= abs(self.curr_pos_units) * exit_p * self.commission_rate
                    self.curr_pos_units = 0.0
                    self.locked_weight = 0.0
                    self.current_risk = 0.0
                    action = "exit_stop" if is_sl else "exit_signal"

            raw_target_weight = self.locked_weight

        self.prev_close = close
        self.prev_rsi_ma_1 = rsi_ma_1
        self.prev_macd = macd
        self.prev_exit_high = exit_high
        self.prev_exit_low = exit_low

        return {
            "action": action,
            "raw_target_weight": raw_target_weight,
            "risk_pct": self.current_risk,
            "virtual_equity": self.equity,
            "stop_price": self.stop_p,
            "bar_index": self.index,
        }


class Eth1hStrategy(QCAlgorithm):
    def Initialize(self):
        self.symbol_text = self._get_str("symbol", "ETHUSDT").upper()
        self.market_text = self._get_str("market", "BINANCE").upper()
        self.source_dataset = self._get_str("source_dataset", "usdm_futures").lower()
        self.data_subscription = self._get_str("data_subscription", "crypto_proxy").lower()
        self.bar_minutes = self._get_int("bar_minutes", 60)
        self.account_currency_text = self._get_str("account_currency", "USDT").upper()
        self.starting_cash = self._get_float("starting_cash", 10000.0)
        self.account_type_text = self._get_str("account_type", "Margin")
        self.allow_short = self._get_bool("allow_short", True)
        self.emit_orders = self._get_bool("emit_orders", True)
        self.allocation = self._get_float("allocation", 0.50)
        self.max_abs_target_weight = self._get_float("max_abs_target_weight", 0.0)
        self.min_order_quantity = self._get_float("min_order_quantity", 0.00000001)
        self.fee_rate = self._get_float("fee_rate", 0.0005)
        self.slippage_rate = self._get_float("slippage_rate", 0.0002)

        if self.symbol_text != "ETHUSDT":
            raise ValueError(f"This project is locked to ETHUSDT. Got: {self.symbol_text}")
        if self.market_text != "BINANCE":
            raise ValueError(f"This project is locked to Binance. Got: {self.market_text}")
        if self.source_dataset != "usdm_futures":
            raise ValueError(f"This adapter expects ETHUSDT USD-M futures data. Got: {self.source_dataset}")
        if self.data_subscription != "crypto_proxy":
            raise ValueError("Futures OHLCV is currently loaded through LEAN crypto minute files; set data_subscription=crypto_proxy.")
        if self.account_currency_text != "USDT":
            raise ValueError(f"ETHUSDT futures should use USDT account currency. Got: {self.account_currency_text}")
        if self.account_type_text.lower() != "margin":
            raise ValueError("The original strategy requires short exposure. Use account_type=Margin.")
        if not self.allow_short:
            raise ValueError("The original strategy requires allow_short=true. Disabling shorts changes the alpha logic.")
        if self.allocation <= 0.0:
            raise ValueError("allocation must be positive.")

        self.SetTimeZone(TimeZones.Utc)
        sy, sm, sd = self._get_date_tuple("start", "2019-11-27")
        ey, em, ed = self._get_date_tuple("end", "2026-06-30")
        self.SetStartDate(sy, sm, sd)
        self.SetEndDate(ey, em, ed)

        account_type = _enum_value(AccountType, "Margin", "MARGIN")
        self.SetBrokerageModel(_enum_value(BrokerageName, "Binance", "BINANCE"), account_type)
        self._set_account_cash(self.account_currency_text, self.starting_cash)

        resolution = _enum_value(Resolution, "Minute", "MINUTE")
        market = _enum_value(Market, "Binance", "BINANCE")
        security = self.AddCrypto(self.symbol_text, resolution, market, False)
        self.lean_symbol = security.Symbol
        self.SetBenchmark(lambda time: 0)
        security.SetFeeModel(PercentFeeModel(self.fee_rate, self.account_currency_text))
        security.SetSlippageModel(PercentSlippageModel(self.slippage_rate))

        self.alpha_state = TripleIndicatorAlphaState(self._alpha_params())
        self.last_target_quantity = 0.0
        self.hour_bars_seen = 0
        self.first_hour_bar_end = None
        self.last_hour_bar_end = None

        consolidator = TradeBarConsolidator(timedelta(minutes=self.bar_minutes))
        consolidator.DataConsolidated += self._on_closed_bar
        self.SubscriptionManager.AddConsolidator(self.lean_symbol, consolidator)

    def OnData(self, data):
        pass

    def OnEndOfAlgorithm(self):
        self.Debug(
            f"hour_bars_seen={self.hour_bars_seen} "
            f"first_hour_bar_end={self.first_hour_bar_end} "
            f"last_hour_bar_end={self.last_hour_bar_end}"
        )

    def _on_closed_bar(self, sender, bar):
        self.hour_bars_seen += 1
        if self.first_hour_bar_end is None:
            self.first_hour_bar_end = bar.EndTime
        self.last_hour_bar_end = bar.EndTime
        signal = self.alpha_state.update(bar.High, bar.Low, bar.Close)
        raw_weight = float(signal["raw_target_weight"])
        exec_weight = raw_weight * self.allocation

        if self.max_abs_target_weight > 0.0:
            exec_weight = max(-self.max_abs_target_weight, min(self.max_abs_target_weight, exec_weight))

        virtual_equity = float(signal["virtual_equity"])
        close = float(bar.Close)
        target_notional = exec_weight * virtual_equity
        target_quantity = 0.0 if close == 0.0 else target_notional / close
        current_quantity = float(self.Portfolio[self.lean_symbol].Quantity)
        delta_quantity = target_quantity - current_quantity

        should_trade = signal["action"] != "hold"
        if self.emit_orders and should_trade and abs(delta_quantity) > self.min_order_quantity:
            self.MarketOrder(self.lean_symbol, delta_quantity)
            self.last_target_quantity = target_quantity

        if signal["action"] != "hold":
            self.Debug(
                f"{bar.EndTime} action={signal['action']} raw_weight={signal['raw_target_weight']:.6f} "
                f"exec_weight={exec_weight:.6f} target_notional={target_notional:.2f} "
                f"target_quantity={target_quantity:.8f} delta_quantity={delta_quantity:.8f} "
                f"risk_pct={signal['risk_pct']:.4f} virtual_equity={virtual_equity:.2f} "
                f"stop={signal['stop_price']:.6f}"
            )

    def _alpha_params(self):
        return {
            "initial_cap": self._get_float("initial_cap", self.starting_cash),
            "account_risk_pct": self._get_float("account_risk_pct", 1.25),
            "swing_len": self._get_int("swing_len", 77),
            "commission_rate": self._get_float("commission_rate", 0.0001),
            "rsi_period": self._get_int("rsi_period", 23),
            "sf": self._get_int("sf", 9),
            "qqe_factor": self._get_float("qqe_factor", 8.5),
            "rsi_period2": self._get_int("rsi_period2", 35),
            "sf2": self._get_int("sf2", 10),
            "qqe_factor2": self._get_float("qqe_factor2", 18.75),
            "bb_len": self._get_int("bb_len", 190),
            "bb_mult": self._get_float("bb_mult", 0.4),
            "ssl_len": self._get_int("ssl_len", 30),
            "kelt_mult": self._get_float("kelt_mult", 2.8),
            "exit_len": self._get_int("exit_len", 65),
            "wae_sens": self._get_float("wae_sens", 540.0),
            "wae_mult": self._get_float("wae_mult", 8.0),
            "wae_fast": self._get_int("wae_fast", 70),
            "wae_slow": self._get_int("wae_slow", 140),
            "wae_channel": self._get_int("wae_channel", 50),
        }

    def _set_account_cash(self, currency, amount):
        try:
            self.SetAccountCurrency(currency, amount)
        except Exception:
            self.SetCash(currency, amount)

    def _get_str(self, name, default):
        value = self.GetParameter(name)
        if value is None or str(value).strip() == "":
            return str(default)
        return str(value).strip()

    def _get_float(self, name, default):
        return float(self._get_str(name, default))

    def _get_int(self, name, default):
        return int(float(self._get_str(name, default)))

    def _get_bool(self, name, default):
        value = self._get_str(name, "true" if default else "false").lower()
        return value in ("1", "true", "yes", "y", "on")

    def _get_date_tuple(self, name, default):
        parts = self._get_str(name, default).split("-")
        if len(parts) != 3:
            raise ValueError(f"Parameter {name} must be YYYY-MM-DD")
        return int(parts[0]), int(parts[1]), int(parts[2])
