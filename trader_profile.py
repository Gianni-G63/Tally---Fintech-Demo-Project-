"""What kind of trader a history shows, and how its result compares with similar traders.

The public data does not say who made each trade, so it holds no real accounts
to compare with. The similar traders are simulated instead: each one makes
trades like the history's, and each of those trades wins as often as trades
like it did in the public dataset for the platform (Kalshi or Polymarket).

Everything describes past trades. Nothing here says what to buy or sell.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from audit import LONGSHOT_BELOW_CENTS, price_level
from platforms import KALSHI, Platform

# Order style: at least this share of orders one way for the history to be called that way.
MOSTLY_PCT = 67
# Price range, by the average price paid, in cents.
LOW_PRICE_BELOW = 40
HIGH_PRICE_ABOVE = 60
# Stake size: under the bottom third of public trades is small, over the top third is large.
SMALL_STAKE_PERCENTILE = 33
LARGE_STAKE_PERCENTILE = 67

SIMULATED_TRADERS = 10_000
SEED = 2026                      # fixed, so the same history always gets the same answer
DRAWS_AT_ONCE = 2_000_000        # keeps memory small for long histories
# Nine in ten simulated traders end between these two percentiles.
LOW_PERCENTILE, HIGH_PERCENTILE = 5, 95


@dataclass
class Profile:
    orders: int
    order_style: str              # taker (mostly fills right away), maker (mostly rests) or mixed
    taker_pct: float              # share of orders that filled right away
    price_range: str              # low, middle or high
    avg_price_cents: float
    public_avg_price_cents: float
    longshot_pct: float           # share of orders priced under 15 cents
    public_longshot_pct: float
    stake_size: str               # small, medium or large
    median_stake: float           # dollars
    public_median_stake: float
    public_small_below: float     # a third of public trades staked less than this
    public_large_above: float     # a third of public trades staked more than this


@dataclass
class Comparison:
    group: str                    # similar (trades like the history's) or everyone (trades like the whole market's)
    traders: int                  # how many traders were simulated
    trades: int                   # settled trades each of them made
    results: np.ndarray           # each simulated trader's profit after fees, in dollars
    yours: float                  # the history's own profit after fees
    ahead_of_pct: float           # share of simulated traders who ended below the history
    typical: float                # the middle simulated trader
    low: float                    # one in twenty ended below this
    high: float                   # one in twenty ended above this


def describe(ledger: pd.DataFrame, benchmark: pd.DataFrame, stake_sizes: pd.DataFrame, segment: str) -> Profile:
    """Sort a trade history (audit.trade_ledger) by order style, price range and stake size."""
    public = benchmark[benchmark["segment"] == segment]
    sizes = stake_sizes[stake_sizes["segment"] == segment].set_index("percentile")["stake_dollars"]
    taker_pct = float(100 * (ledger["role"] == "taker").mean())
    avg_price = float(ledger["price_cents"].mean())
    median_stake = float(ledger["stake"].median())
    return Profile(
        orders=len(ledger),
        order_style="taker" if taker_pct >= MOSTLY_PCT else "maker" if taker_pct <= 100 - MOSTLY_PCT else "mixed",
        taker_pct=taker_pct,
        price_range="low" if avg_price < LOW_PRICE_BELOW else "high" if avg_price > HIGH_PRICE_ABOVE else "middle",
        avg_price_cents=avg_price,
        public_avg_price_cents=float((public["price"] * public["trades"]).sum() / public["trades"].sum()),
        longshot_pct=float(100 * (ledger["price_cents"] < LONGSHOT_BELOW_CENTS).mean()),
        public_longshot_pct=float(
            100 * public.loc[public["price"] < LONGSHOT_BELOW_CENTS, "trades"].sum() / public["trades"].sum()
        ),
        stake_size=(
            "small" if median_stake < sizes[SMALL_STAKE_PERCENTILE]
            else "large" if median_stake > sizes[LARGE_STAKE_PERCENTILE] else "medium"
        ),
        median_stake=median_stake,
        public_median_stake=float(sizes[50]),
        public_small_below=float(sizes[SMALL_STAKE_PERCENTILE]),
        public_large_above=float(sizes[LARGE_STAKE_PERCENTILE]),
    )


def compare(
    ledger: pd.DataFrame, benchmark: pd.DataFrame, segment: str, group: str = "similar",
    traders: int = SIMULATED_TRADERS, platform: Platform = KALSHI,
) -> Comparison | None:
    """Set the history's profit after fees against simulated traders. None if no trade has settled.

    similar:  each simulated trader makes the history's settled trades over again,
              with the same order type, price, size and fees.
    everyone: each simulated trader puts the same stakes into the same markets, but
              with the order type and price drawn from all the public trades.
    Either way, a trade wins as often as public trades of that order type at that price did.
    """
    settled = ledger[ledger["outcome"] != "not settled"]
    if settled.empty:
        return None
    public = benchmark[benchmark["segment"] == segment]
    simulate = _same_trades if group == "similar" else lambda *args: _market_trades(*args, platform)
    rng = np.random.default_rng(SEED)
    batch = max(1, DRAWS_AT_ONCE // len(settled))
    results = np.concatenate(
        [simulate(settled, public, rng, min(batch, traders - done)) for done in range(0, traders, batch)]
    )
    yours = float(settled["profit_after_fees"].sum())
    low, typical, high = np.percentile(results, [LOW_PERCENTILE, 50, HIGH_PERCENTILE])
    return Comparison(
        group=group, traders=traders, trades=len(settled), results=results, yours=yours,
        # A simulated trader who ended exactly level counts as half ahead, half behind.
        ahead_of_pct=float(100 * ((results < yours).mean() + (results == yours).mean() / 2)),
        typical=float(typical), low=float(low), high=float(high),
    )


def _same_trades(settled: pd.DataFrame, public: pd.DataFrame, rng: np.random.Generator, count: int) -> np.ndarray:
    """Profit after fees for `count` traders who each make the settled trades over again."""
    win_rate = public.set_index(["role", "price"])["win_rate"]
    level = pd.Series(price_level(settled["price_cents"]), index=settled.index, name="price")
    chance = win_rate.reindex(pd.MultiIndex.from_arrays([settled["role"], level])).to_numpy()
    chance = np.where(np.isnan(chance), settled["price_cents"] / 100, chance)    # no public trades at that price
    won = rng.random((count, len(settled))) < chance
    return won @ settled["contracts"].to_numpy(dtype=float) - float(settled["stake"].sum() + settled["fee"].sum())


def _market_trades(
    settled: pd.DataFrame, public: pd.DataFrame, rng: np.random.Generator, count: int, platform: Platform = KALSHI
) -> np.ndarray:
    """Profit after fees for `count` traders who spread the same stakes the way the whole market trades."""
    picks = rng.choice(len(public), size=(count, len(settled)), p=public["trades"] / public["trades"].sum())
    price = public["price"].to_numpy()[picks]
    is_taker = (public["role"] == "taker").to_numpy()[picks]
    won = rng.random(picks.shape) < public["win_rate"].to_numpy()[picks]
    # The same dollars buy more contracts at a low price and fewer at a high one.
    contracts = np.maximum(1, np.rint(settled["stake"].to_numpy() * 100 / price))
    taker_rate, maker_rate = platform.rates(settled)
    rate = np.where(is_taker, taker_rate, maker_rate)
    return (contracts * (won - price / 100) - platform.fee_from_rate(rate, contracts, price)).sum(axis=1)
