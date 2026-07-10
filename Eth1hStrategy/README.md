# Eth1hStrategy

LEAN adapter for the ETHUSDT 1h QQE/SSL/WAE strategy.

The alpha logic is ported from the original vectorized core into an event-driven
state machine fed by 1-hour consolidated Binance USD-M futures OHLCV. The data
is packaged in LEAN crypto minute format so the engine can read it locally, but
the project configuration treats it as a futures/perpetual price proxy.

`account_type=Margin` and `allow_short=true` are mandatory. Disabling shorts
changes the original alpha logic.

Execution defaults:

- `allocation=0.50`: execution notional is `legacy_pos_weight * allocation * virtual_equity`.
- `min_order_quantity=0.00000001`: ignore smaller quantity deltas from float noise.
- `fee_rate=0.0005`: LEAN order fee model, 0.05% per side.
- `slippage_rate=0.0002`: LEAN slippage model, 0.02% per side.
- `commission_rate=0.0001`: virtual strategy equity adjustment only, 0.01% per side.

On entry/exit bars only, the adapter sends `MarketOrder(target_quantity - current_quantity)`, where
`target_quantity = (legacy_pos_weight * allocation * virtual_equity) / close`.
It does not rebalance while the legacy state is holding a position, and it does
not use LEAN portfolio target weight sizing for strategy exposure.

Run from the LEAN workspace root:

```bash
lean backtest "Eth1hStrategy"
```

Useful overrides:

```bash
lean backtest "Eth1hStrategy" \
  --parameter start 2019-11-27 \
  --parameter end 2026-06-30 \
  --parameter account_type Margin \
  --parameter allow_short true
```
