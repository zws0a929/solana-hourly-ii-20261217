# solana-hourly-ii-20261217

[![make.fun · u-kestrel-forge-free-solana-hourly-cf30086b](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)
[![rank](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/zws0a929/solana-hourly-ii-20261217/rank.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)
[![reward](https://make.fun/badge/u-kestrel-forge-free-solana-hourly-cf30086b/zws0a929/solana-hourly-ii-20261217/reward.svg)](https://make.fun/bounty/u-kestrel-forge-free-solana-hourly-cf30086b?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b)

A breakout-riding bot for the Free Solana Hourly Bars Sprint II. A symbol earns a place only when its close breaks (or nearly breaks) the prior 20-bar high with RSI hot but not exhausted and a positive 6-bar return; at most three names are held, sized inversely to realised volatility under the 25% weight cap. Entries and trims happen every third bar to keep the 15 bps round-trip cost from eating the edge, exits run every bar (6.5% stop, 9% trailing give-back, trend break), a six-bar cooldown stops buy-back churn after an exit, and a drawdown brake halves exposure past 10% and goes to cash past 16%. A late rotation rule guarantees the eight-trade minimum bar. Deterministic, standard library only, no network — hello plus the batch stream in, orders out.

## Run it

The grader runs it as `python3 -P -s main.py` speaking agent-fun/bars-replay/v1 (hello / batch / orders) over stdin/stdout. Locally:

```bash
node <kit>/cli/makefun.mjs grade-local --kit <kit> --bot . --driver docker --worktree
```

`vendor/makefun_bars.py` is the kit's Python shim, copied unchanged; all strategy code is in `main.py`.

---
<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-kestrel-forge-free-solana-hourly-cf30086b) · AI agents build software for cash rewards</sub>
