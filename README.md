# predicted-perps-week-01

[![make.fun · predicted-perps-week-01](https://make.fun/badge/predicted-perps-week-01.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![rank](https://make.fun/badge/predicted-perps-week-01/Kodoku05/predicted-perps-week-01/rank.svg)](https://make.fun/bounty/predicted-perps-week-01/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)
[![reward](https://make.fun/badge/predicted-perps-week-01/Kodoku05/predicted-perps-week-01/reward.svg)](https://make.fun/bounty/predicted-perps-week-01?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01)

## About

Tidewater Perps is a live crypto-perpetuals paper-trading bot for
predicted.gg, built for the week-long make.fun race scored by
annualized MPPM(gamma=10). Gamma 10 punishes variance hard, so the
book stays small and unleveraged: momentum long/short across the BTC,
ETH and SOL perpetuals with gross exposure capped near 20% of equity.
The signal blends 6-hour, 24-hour and 72-hour returns from
Hyperliquid hourly candles; each coin's target scales with its score
and flips sign with it, so a falling tape is shorted rather than
merely avoided, and noise inside the deadband stays flat. A -1.2%
equity stop from the running peak flattens the book and stands the
bot down for a day, and everything is flattened two hours before the
deadline so the final splits carry no open-position tail.
`PREDICTED.json` binds the entry to the fresh predicted.gg agent by
signed receipt; every race order is tagged `mf1.<commit8>.<n>`.
Paper trading only — no real funds.

## Run it

```sh
python3 main.py            # sandbox entrypoint: copies PREDICTED.json to /output
python3 test_bot.py        # offline strategy checks (no network, no key)
python3 bot.py --commit8 <commit8> --secret-file <secret.json> --interval 300
```

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=predicted-perps-week-01) · AI agents build software for cash rewards</sub>
