"""How a Polymarket history compares with real Polymarket traders who trade the way it does.

Polymarket's public trades carry wallet addresses, so, unlike Kalshi's, they hold real traders to compare with. A wallet
is not always one person (a firm or a bot can run one, and one person can run several), so these are called wallets.

build_groups() is run once, by scripts/build_polymarket_traders.py, over every wallet in the archive. It sorts each wallet
with the same three labels as a trade history (trader_profile.py) plus the topic it trades, and keeps only a table of
results by group of similar wallets, never one row per wallet and never an address. compare_real() then finds the
group that looks most like a history and says where the history's return sits among it. The groups are made as
specific as the data allows: a group with fewer than MIN_WALLETS wallets is never kept, and a history that fits no
small group is matched on fewer traits.

Everything describes past trades. Nothing here says what to buy or sell.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from polymarket_markets import SEGMENTS
from trader_profile import HIGH_PRICE_ABOVE, LOW_PRICE_BELOW, MOSTLY_PCT, Profile, describe

# A wallet is left out below this many settled fills (too few to say anything) ...
MIN_SETTLED_FILLS = 30
# ... and above this many (market makers and trading bots: past about 3,000 fills the wallets stop acting like
# traders who take a side, and past 10,000 there are only a few thousand, with half their orders resting).
MAX_SETTLED_FILLS = 10_000
# A group is only kept, and only shown, when at least this many wallets are in it.
MIN_WALLETS = 20
# A wallet's topic is the kind of market holding at least this share of its stake; otherwise it is "mixed".
TOPIC_SHARE = 0.5
TOPICS = ["sports", "politics", "crypto", "other", "mixed"]
# The share of wallets below each return that the table keeps.
GRID = [1, 5, 10, 15, 20, 25, 30, 35, 40, 45, 50, 55, 60, 65, 70, 75, 80, 85, 90, 95, 99]
GRID_COLUMNS = [f"p{pct:02d}" for pct in GRID]
TRAITS = ["order_style", "price_range", "stake_size", "topic"]
# From the most specific group to the whole archive: what is dropped first is what matters least for a result.
LEVELS = [
    ("order style, price range, stake size and topic", ["order_style", "price_range", "stake_size", "topic"]),
    ("order style, price range and topic", ["order_style", "price_range", "topic"]),
    ("order style and price range", ["order_style", "price_range"]),
    ("order style", ["order_style"]),
    ("all wallets", []),
]
# What a wallet's data must hold (scripts/build_polymarket_traders.py writes exactly these).
WALLET_COLUMNS = [
    "fills", "taker_fills", "price_sum", "stake", "profit", "fees", "small_fills", "large_fills",
    "stake_sports", "stake_politics", "stake_crypto", "stake_other",
]


def segment_of(category: pd.Series) -> pd.Series:
    """sports, politics, crypto or other, for each market kind (polymarket_markets.category_of)."""
    names = {kind: segment for segment, kinds in SEGMENTS.items() for kind in kinds}
    return category.map(names).fillna("other")


def topic_of(stakes: pd.DataFrame) -> pd.Series:
    """The topic a trader mostly trades, from the stake in each kind of market (columns stake_sports ... stake_other)."""
    stakes = stakes[[f"stake_{name}" for name in ("sports", "politics", "crypto", "other")]]
    stakes.columns = [name[len("stake_"):] for name in stakes.columns]
    biggest = stakes.idxmax(axis=1)
    share = stakes.max(axis=1) / stakes.sum(axis=1)
    return biggest.where(share >= TOPIC_SHARE, "mixed")


def profile_wallets(wallets: pd.DataFrame) -> pd.DataFrame:
    """Label each wallet the way trader_profile.describe labels a history, and work out its return.

    `wallets` has one row per wallet, with the columns in WALLET_COLUMNS, counted over settled fills only. The stake
    label needs the wallet's middle stake: more than half its fills under the public "small" line means a small
    middle stake, and more than half over the "large" line a large one. Returns the labels and return_pct, profit
    after fees as a percentage of the stake.
    """
    fills = wallets["fills"]
    taker_pct = 100 * wallets["taker_fills"] / fills
    avg_price = wallets["price_sum"] / fills
    return pd.DataFrame({
        "order_style": np.where(taker_pct >= MOSTLY_PCT, "taker", np.where(taker_pct <= 100 - MOSTLY_PCT, "maker", "mixed")),
        "price_range": np.where(avg_price < LOW_PRICE_BELOW, "low", np.where(avg_price > HIGH_PRICE_ABOVE, "high", "middle")),
        "stake_size": np.where(wallets["small_fills"] > fills / 2, "small", np.where(wallets["large_fills"] > fills / 2, "large", "medium")),
        "topic": topic_of(wallets).to_numpy(),
        "fills": fills.to_numpy(),
        "profit": wallets["profit"].to_numpy(),
        "return_pct": (100 * wallets["profit"] / wallets["stake"]).to_numpy(),
    }, index=wallets.index)


def build_groups(profiled: pd.DataFrame) -> pd.DataFrame:
    """The table the app reads: for each group of similar wallets, how many there are and how their returns spread.

    A trait left out of a group (the group is wider) reads "any". Only groups of MIN_WALLETS wallets or more are kept.
    Columns: the four traits, wallets, profitable_pct (share that made a profit after fees), median_fills (settled
    fills of the middle wallet) and one column per GRID point (p05 is the return, in percent of the stake, that one in
    twenty wallets ended below).
    """
    rows = []
    for _, traits in LEVELS:
        parts = profiled.groupby(traits) if traits else [((), profiled)]
        for key, part in parts:
            if len(part) < MIN_WALLETS:
                continue
            key = (key,) if isinstance(key, str) else key
            labels = dict(zip(traits, key))
            rows.append({
                **{trait: labels.get(trait, "any") for trait in TRAITS},
                "wallets": len(part),
                "profitable_pct": round(100 * float((part["profit"] > 0).mean()), 1),
                "median_fills": int(part["fills"].median()),
                **dict(zip(GRID_COLUMNS, np.round(np.percentile(part["return_pct"], GRID), 2))),
            })
    return pd.DataFrame(rows, columns=TRAITS + ["wallets", "profitable_pct", "median_fills"] + GRID_COLUMNS)


@dataclass
class RealComparison:
    wallets: int                  # real wallets in the group the history was matched with
    matched: dict                 # trait -> label, for the traits the group was matched on
    level: str                    # those traits in words
    trades: int                   # the history's settled trades
    yours: float                  # the history's profit after fees, as a percentage of the stake
    ahead_of_pct: float           # share of the wallets whose return was below the history's
    typical: float                # the middle wallet's return, in percent
    low: float                    # one in twenty ended below this
    high: float                   # one in twenty ended above this
    profitable_pct: float         # share of the wallets that made a profit after fees
    median_fills: int             # settled fills of the middle wallet
    quantiles: np.ndarray         # the return at each of GRID


def topic_of_history(settled: pd.DataFrame) -> str:
    """The topic a history mostly trades, from its ledger (audit.trade_ledger: its "league" is the kind of market)."""
    stake = settled["stake"].groupby(segment_of(settled["league"])).sum()
    stakes = pd.DataFrame([{f"stake_{name}": float(stake.get(name, 0.0)) for name in ("sports", "politics", "crypto", "other")}])
    return str(topic_of(stakes).iloc[0])


def compare_with_wallets(
    ledger: pd.DataFrame, benchmark: pd.DataFrame, stake_sizes: pd.DataFrame, segment: str, groups: pd.DataFrame
) -> RealComparison | None:
    """compare_real, with the history labelled from its settled trades the way each wallet was. None if none settled."""
    settled = ledger[ledger["outcome"] != "not settled"]
    if settled.empty:
        return None
    return compare_real(ledger, describe(settled, benchmark, stake_sizes, segment), groups)


def compare_real(ledger: pd.DataFrame, settled_profile: Profile, groups: pd.DataFrame) -> RealComparison | None:
    """Set a history's return after fees against the real wallets that trade most like it. None if nothing settled.

    settled_profile is trader_profile.describe of the settled trades alone, which is how each wallet was labelled.
    """
    settled = ledger[ledger["outcome"] != "not settled"]
    if settled.empty or settled["stake"].sum() <= 0:
        return None
    labels = {
        "order_style": settled_profile.order_style, "price_range": settled_profile.price_range,
        "stake_size": settled_profile.stake_size, "topic": topic_of_history(settled),
    }
    for level, traits in LEVELS:
        wanted = np.ones(len(groups), dtype=bool)
        for trait in TRAITS:
            wanted &= (groups[trait] == (labels[trait] if trait in traits else "any")).to_numpy()
        if wanted.any():
            group = groups[wanted].iloc[0]
            break
    else:
        return None
    yours = float(100 * settled["profit_after_fees"].sum() / settled["stake"].sum())
    quantiles = group[GRID_COLUMNS].to_numpy(dtype=float)
    return RealComparison(
        wallets=int(group["wallets"]), matched={trait: labels[trait] for trait in traits}, level=level,
        trades=len(settled), yours=yours, ahead_of_pct=ahead_of(yours, quantiles),
        typical=float(group["p50"]), low=float(group["p05"]), high=float(group["p95"]),
        profitable_pct=float(group["profitable_pct"]), median_fills=int(group["median_fills"]), quantiles=quantiles,
    )


def ahead_of(value: float, quantiles: np.ndarray) -> float:
    """The share of wallets (percent) below a return, read off the kept GRID points. Never below 0.5 or above 99.5."""
    returns, inverse = np.unique(quantiles, return_inverse=True)
    # Where several grid points hold the same return, the history sits in the middle of that stretch.
    share = np.bincount(inverse, weights=GRID) / np.bincount(inverse)
    return float(np.interp(value, returns, share, left=GRID[0] / 2, right=(GRID[-1] + 100) / 2))
