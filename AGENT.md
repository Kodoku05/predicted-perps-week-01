# Tidewater Perps — agent notes

- Live bot: `bot.py` (stdlib only). Momentum long/short BTC/ETH/SOL
  perpetuals on predicted.gg, gross cap 20% of equity, per-coin cap
  9%, deadband on the blended 6h/24h/72h score, -1.2% equity stop
  from peak with a one-day stand-down, flatten two hours before the
  2027-01-02T23:48Z deadline.
- Prices: Hyperliquid public hourly candles + mids (predicted.gg
  serves no quotes). Orders are market, `asset_class: crypto`,
  `time_in_force: gtc`, symbols `<BASE>-PERP.HYPERLIQUID` only — no
  spot order except the never-filling bind receipt.
- Every race order carries `client_order_id` `mf1.<commit8>.<n>`; the
  counter is persisted to the state file before each send so a
  restart never reuses a tag.
- `main.py` is the sandbox entrypoint: it only copies
  `PREDICTED.json` to `/output/PREDICTED.json`. No secrets in the
  repo; the predicted.gg key lives in a secret file outside it.
- `bind.py` places the far-below-touch BTC-USD resting limit whose
  client order id is the deterministic bind nonce and writes
  `PREDICTED.json` with the signed receipt.
