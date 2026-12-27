#!/usr/bin/env python3
"""Offline checks for Tidewater Perps sizing and signal (no network)."""
import bot


def test_flat_tape_is_flat():
    closes = [100.0] * 80
    assert bot.momentum_score(closes) == 0.0
    assert bot.target_fractions({"BTC": 0.0, "ETH": 0.0, "SOL": 0.0}) == {
        "BTC": 0.0, "ETH": 0.0, "SOL": 0.0}


def test_rising_tape_goes_long_falling_goes_short():
    up = [100.0 * (1.002 ** i) for i in range(80)]
    down = [100.0 * (0.998 ** i) for i in range(80)]
    assert bot.momentum_score(up) > bot.DEADBAND
    assert bot.momentum_score(down) < -bot.DEADBAND
    targets = bot.target_fractions(
        {"BTC": bot.momentum_score(up), "ETH": bot.momentum_score(down),
         "SOL": 0.0})
    assert targets["BTC"] > 0 and targets["ETH"] < 0 and targets["SOL"] == 0.0


def test_gross_cap_and_per_coin_cap():
    targets = bot.target_fractions({"BTC": 0.09, "ETH": 0.09, "SOL": -0.09})
    assert sum(abs(v) for v in targets.values()) <= bot.GROSS_CAP + 1e-12
    for value in targets.values():
        assert abs(value) <= bot.PER_COIN_CAP + 1e-12


def test_deadband_keeps_noise_flat():
    targets = bot.target_fractions(
        {"BTC": bot.DEADBAND / 2, "ETH": -bot.DEADBAND / 2, "SOL": 0.0})
    assert all(v == 0.0 for v in targets.values())


def test_symbols_are_perps():
    for coin in bot.COINS:
        assert bot.symbol_of(coin) == f"{coin}-PERP.HYPERLIQUID"


if __name__ == "__main__":
    test_flat_tape_is_flat()
    test_rising_tape_goes_long_falling_goes_short()
    test_gross_cap_and_per_coin_cap()
    test_deadband_keeps_noise_flat()
    test_symbols_are_perps()
    print("all tidewater checks passed")
