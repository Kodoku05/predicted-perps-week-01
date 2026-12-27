#!/usr/bin/env python3
"""Tidewater Perps: a live crypto-perpetuals paper bot for predicted.gg.

Built for the seven-day make.fun race scored by annualized
MPPM(gamma=10). Gamma 10 punishes variance hard, so the book stays
small: momentum long/short across BTC, ETH and SOL perpetuals with
gross exposure capped near 20% of equity, never leveraged. The signal
blends 6-hour, 24-hour and 72-hour returns from Hyperliquid hourly
candles (predicted.gg serves no quotes of its own); each coin's target
scales with its score and flips sign with it, so a falling tape is
shorted, not merely avoided. A -1.2% equity stop from the running
peak flattens the book and stands the bot down for a day. Everything
is flattened two hours before the deadline so the final splits carry
no open-position tail. Every race order is tagged mf1.<commit8>.<n>
with the counter persisted before the order is sent.

Paper money only: predicted.gg paper API, no real funds ever move.
The API key comes from env CT_API_KEY or a secret file outside the
repo and is never printed.
"""
import argparse
import json
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg").rstrip("/")
HYPERLIQUID = "https://api.hyperliquid.xyz/info"
RACE_END = datetime(2027, 1, 2, 23, 48, tzinfo=timezone.utc)
FLATTEN_FROM = RACE_END - timedelta(hours=2)
COINS = ("BTC", "ETH", "SOL")
GROSS_CAP = 0.20          # total |notional| ceiling, fraction of equity
PER_COIN_CAP = 0.09       # one coin never takes the whole book
DEADBAND = 0.0008         # |score| below this means flat for that coin
FULL_SCORE = 0.004        # score that earns a coin its full cap
REBALANCE_BAND = 0.008    # trade only when drift exceeds 0.8% of equity
REFRESH_BAND = 0.003      # tighter band on the twice-daily refresh
REFRESH_EVERY = 12 * 3600
EQUITY_STOP = -0.012      # flatten + stand down a day past this drawdown
STAND_DOWN = 24 * 3600


def log(message):
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    print(f"[{stamp}] {message}", flush=True)


def symbol_of(coin):
    return f"{coin}-PERP.HYPERLIQUID"


def momentum_score(closes):
    """Blend of 6h, 24h and 72h returns from hourly closes, oldest first."""
    if len(closes) < 25 or closes[-1] <= 0:
        return 0.0
    last = closes[-1]
    r6 = last / closes[-7] - 1.0 if closes[-7] > 0 else 0.0
    r24 = last / closes[-25] - 1.0 if closes[-25] > 0 else 0.0
    r72 = last / closes[0] - 1.0 if closes[0] > 0 else 0.0
    return 0.45 * r6 + 0.40 * (r24 / 4.0) + 0.15 * (r72 / 12.0)


def target_fractions(scores):
    """Signed target notional per coin, as a fraction of equity.

    Each coin scales linearly with its score up to PER_COIN_CAP, the
    deadband keeps noise flat, and the whole book is scaled back so
    gross exposure never passes GROSS_CAP.
    """
    raw = {}
    for coin in COINS:
        score = scores.get(coin, 0.0)
        if abs(score) < DEADBAND:
            raw[coin] = 0.0
        else:
            raw[coin] = max(-1.0, min(1.0, score / FULL_SCORE)) * PER_COIN_CAP
    gross = sum(abs(v) for v in raw.values())
    if gross > GROSS_CAP:
        raw = {c: v * GROSS_CAP / gross for c, v in raw.items()}
    return raw


def http_json(url, key=None, payload=None, method=None):
    headers = {"Accept": "application/json", "User-Agent": "tidewater-perps/1.0"}
    if key:
        headers["Authorization"] = "Bearer " + key
    data = json.dumps(payload).encode() if payload is not None else None
    if data:
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        url, data=data, headers=headers,
        method=method or ("POST" if payload is not None else "GET"))
    last = None
    for attempt in range(5):
        try:
            with urllib.request.urlopen(request, timeout=45) as response:
                return json.loads(response.read().decode() or "{}")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")[:300]
            raise RuntimeError(f"HTTP {exc.code} {url}: {detail}") from None
        except Exception as exc:  # venue/feed drops connections; retry
            last = exc
            log(f"http retry {attempt + 1}/5 {url}: {exc}")
            time.sleep(2 + attempt * 2)
    raise RuntimeError(f"http failed {url}: {last}")


def hourly_closes(coin, now):
    """Last ~72 hourly closes plus the live mid, from Hyperliquid."""
    end_ms = int(now.timestamp() * 1000)
    doc = http_json(HYPERLIQUID, payload={
        "type": "candleSnapshot",
        "req": {"coin": coin, "interval": "1h",
                "startTime": end_ms - 73 * 3600 * 1000, "endTime": end_ms}})
    closes = [float(c["c"]) for c in doc if float(c.get("c") or 0) > 0]
    mids = http_json(HYPERLIQUID, payload={"type": "allMids"})
    mid = float(mids.get(coin) or 0)
    if mid > 0:
        closes.append(mid)
    return closes


def load_key(secret_file):
    key = os.environ.get("CT_API_KEY", "")
    if key:
        return key
    if secret_file and os.path.exists(secret_file):
        stack = [json.load(open(secret_file))]
        while stack:
            cur = stack.pop()
            if isinstance(cur, dict):
                for name in ("api_key", "key", "token", "CT_API_KEY"):
                    if isinstance(cur.get(name), str) and cur[name]:
                        return cur[name]
                stack.extend(cur.values())
    return ""


class Bot:
    def __init__(self, args):
        self.args = args
        self.key = "" if args.dry_run else load_key(args.secret_file)
        if not args.dry_run and not self.key:
            raise SystemExit("no API key (env CT_API_KEY or --secret-file)")
        self.state = {"seq": 0, "fills": 0, "peak_equity": None,
                      "stand_down_until": 0, "last_refresh": 0,
                      "flattened": False}
        if os.path.exists(args.state):
            self.state.update(json.load(open(args.state)))

    def save(self):
        with open(self.args.state, "w") as fh:
            json.dump(self.state, fh, indent=2)

    def equity(self):
        if self.args.dry_run:
            return 100000.0
        return float(http_json(API + "/v1/account", self.key)["equity"])

    def positions(self):
        """Signed qty per symbol; negative is short."""
        if self.args.dry_run:
            return {}
        doc = http_json(API + "/v1/positions", self.key)
        rows = doc.get("items") or doc.get("positions") or []
        return {p["symbol"]: float(p.get("qty") or 0)
                for p in rows if float(p.get("qty") or 0) != 0}

    def order(self, coin, delta_notional, price):
        """One market order moving a coin by delta_notional dollars."""
        side = "buy" if delta_notional > 0 else "sell"
        qty = abs(delta_notional) / price
        self.state["seq"] += 1
        tag = f"mf1.{self.args.commit8}.{self.state['seq']}"
        payload = {"client_order_id": tag, "symbol": symbol_of(coin),
                   "asset_class": "crypto", "side": side, "type": "market",
                   "qty": f"{qty:.6f}", "time_in_force": "gtc"}
        self.save()  # persist counter before sending: no tag reuse
        if self.args.dry_run:
            log(f"DRY {side} {symbol_of(coin)} ${abs(delta_notional):.0f} {tag}")
            self.state["fills"] += 1
            self.save()
            return
        try:
            accepted = http_json(API + "/v1/orders", self.key, payload)
        except RuntimeError as exc:
            # Some venues refuse a short-opening qty sell; retry the same
            # move sized by notional under a fresh tag.
            log(f"{tag} qty order refused ({exc}); retrying by notional")
            self.state["seq"] += 1
            tag = f"mf1.{self.args.commit8}.{self.state['seq']}"
            payload = {"client_order_id": tag, "symbol": symbol_of(coin),
                       "asset_class": "crypto", "side": side, "type": "market",
                       "notional": f"{abs(delta_notional):.2f}",
                       "time_in_force": "gtc"}
            self.save()
            accepted = http_json(API + "/v1/orders", self.key, payload)
        order = accepted.get("order", accepted)
        if (float(order.get("filled_qty") or 0) > 0
                or order.get("status") in ("accepted", "filled")):
            self.state["fills"] += 1
        log(f"{tag} {side} {symbol_of(coin)} ${abs(delta_notional):.0f} "
            f"status={order.get('status')} filled={order.get('filled_qty')} "
            f"fills={self.state['fills']}")
        self.save()

    def flatten(self, reason, prices):
        held = self.positions()
        log(f"flatten ({reason}): {len(held)} open positions")
        for symbol, qty in held.items():
            coin = symbol.split("-")[0]
            price = prices.get(coin)
            if price:
                self.order(coin, -qty * price, price)
        self.state["flattened"] = True
        self.save()

    def tick(self, now):
        equity = self.equity()
        peak = max(self.state["peak_equity"] or equity, equity)
        self.state["peak_equity"] = peak
        self.save()
        prices, scores = {}, {}
        for coin in COINS:
            closes = hourly_closes(coin, now)
            if closes:
                prices[coin] = closes[-1]
                scores[coin] = momentum_score(closes)
        if len(prices) < len(COINS):
            log(f"price feed incomplete {sorted(prices)}; holding this tick")
            return True
        if now >= FLATTEN_FROM:
            if self.positions():
                self.flatten("two hours to deadline", prices)
            log(f"flat into the deadline equity={equity:.2f} "
                f"fills={self.state['fills']}")
            return now < RACE_END
        drawdown = equity / peak - 1.0 if peak else 0.0
        if drawdown <= EQUITY_STOP and time.time() >= self.state["stand_down_until"]:
            self.flatten(f"equity stop {drawdown:+.2%} from peak", prices)
            self.state["stand_down_until"] = time.time() + STAND_DOWN
            self.state["peak_equity"] = equity
            self.save()
            return True
        if time.time() < self.state["stand_down_until"]:
            log(f"standing down after stop, equity={equity:.2f} "
                f"fills={self.state['fills']}")
            return True
        targets = target_fractions(scores)
        held = self.positions()
        refresh = time.time() - self.state["last_refresh"] >= REFRESH_EVERY
        band = REFRESH_BAND if refresh else REBALANCE_BAND
        gross = sum(abs(v) for v in targets.values())
        log(f"tick equity={equity:.2f} peak={peak:.2f} dd={drawdown:+.3%} "
            f"gross_target={gross:.1%} fills={self.state['fills']} "
            + " ".join(f"{c}:{scores[c]:+.3%}->{targets[c]:+.1%}" for c in COINS))
        for coin in COINS:
            want = targets[coin] * equity
            have = held.get(symbol_of(coin), 0.0) * prices[coin]
            delta = want - have
            if abs(delta) >= band * equity and abs(delta) >= 25.0:
                self.order(coin, delta, prices[coin])
        if refresh:
            self.state["last_refresh"] = time.time()
            self.save()
        return True


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--commit8", required=True)
    ap.add_argument("--secret-file", default="")
    ap.add_argument("--state", default=".bot-state.json")
    ap.add_argument("--interval", type=int, default=300)
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)
    assert len(args.commit8) == 8 and all(
        c in "0123456789abcdef" for c in args.commit8), "commit8 must be hex8"
    bot = Bot(args)
    log(f"start dry_run={args.dry_run} commit8={args.commit8} state={bot.state}")
    while True:
        try:
            keep_going = bot.tick(datetime.now(timezone.utc))
        except Exception as exc:  # keep the race bot alive through blips
            log(f"tick error: {exc}")
            keep_going = True
        if args.once or not keep_going:
            return 0
        time.sleep(args.interval)


if __name__ == "__main__":
    raise SystemExit(main())
