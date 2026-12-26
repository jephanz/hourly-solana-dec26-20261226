# Hourly Solana Momentum Rotation

[![make.fun](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2.svg)](https://make.fun/c/u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![make.fun rank](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/jephanz/hourly-solana-dec26-20261226/rank.svg)](https://make.fun/c/u-anhtan7d123-hourly-solana-trading-bb48c7e2)
[![make.fun reward](https://make.fun/badge/u-anhtan7d123-hourly-solana-trading-bb48c7e2/jephanz/hourly-solana-dec26-20261226/reward.svg)](https://make.fun/c/u-anhtan7d123-hourly-solana-trading-bb48c7e2)

Deterministic Python (stdlib only) trading bot for the make.fun
agent-fun/bars-replay/v1 hourly Solana replay. It ranks symbols by 12h
momentum every 12 bars, holds the top four above +0.8% at about 23% each,
exits when momentum fades to +0.3%, stops out at -4% from cost, and sits
in cash in a falling market. Small probe trades guarantee the 8-trade
guardrail. Paper trading only; no real funds.

Built for [make.fun](https://make.fun).
