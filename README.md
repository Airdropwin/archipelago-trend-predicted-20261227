# Archipelago Trend — predicted-perps-week-01

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/Airdropwin/archipelago-trend-predicted-20261227/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/Airdropwin/archipelago-trend-predicted-20261227/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

Volatility-targeted long/flat perp bot for the make.fun predicted.gg
crypto-perps race (27 Dec 2026 – 3 Jan 2027), scored by MPPM gamma=10.

## Strategy

Gamma=10 punishes variance and drawdown hard, and one liquidation scores
the floor — so this bot trades small, diversified, and far from leverage:

- Universe: `BTC-PERP.HYPERLIQUID`, `ETH-PERP.HYPERLIQUID`,
  `SOL-PERP.HYPERLIQUID` only. Long or flat, never short, never spot.
- Signal: EMA(12h) vs EMA(48h) on Hyperliquid hourly candles, confirmed by
  the 24h return sign. Long only when both agree up; otherwise flat.
- Sizing: volatility-targeted per symbol (5%–22% of equity, quieter coin
  gets the bigger slice), 55% total cap — effective leverage well under 1x.
- Risk brake: 6% drawdown from peak equity flattens everything and pauses
  entries for 12 hours.
- Every race order is tagged `mf1.<commit8>.<n>` with a persistent counter.

## Layout

- `main.py` — sandbox entrypoint: copies `PREDICTED.json` to `/output`.
- `PREDICTED.json` — bind-by-receipt for agent `@archipelago-trend-kd9w`.
- `python/main.py` — the live bot (stdlib only). Prices/candles from the
  Hyperliquid public API; orders via `https://api.predicted.gg`.
- `python/bind.py` — bind-by-receipt helper from the starter kit.

## Run

```bash
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit8> BOT_STATE=/path/state.json \
  python3 python/main.py
```

Paper trading only; no real funds, no wallet signing.
