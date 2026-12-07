"""Joint Markets: one audit of a Kalshi history and a Polymarket history together.

Each file is audited on its own platform's terms (its fees, its public data to compare with), and the two ledgers are then
put side by side and stacked into one. The combined figures read that stacked ledger, so a joint total is always the sum
of the two single-platform audits. Either file can be left out; the joint audit then covers one platform.

Everything describes past trades. Nothing here says what to buy or sell.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from audit import Audit, _breakdown, _excess_return, _settled_trades, run_audit
from joint_events import MATCH_COLUMNS, find_matches
from markets import OTHER_LEAGUE
from platforms import KALSHI, POLYMARKET, Platform
from polymarket_markets import category_of

# Polymarket's finer kinds of market, folded into the few topics both platforms share.
TOPICS = {
    "Sports": "Sports", "Combos": "Sports",
    "Politics - elections": "Politics", "Politics - other": "Politics", "Geopolitics": "Politics",
    "Crypto - BTC 5 and 15 minute": "Crypto", "Crypto - other": "Crypto",
    "Economics": "Economy and finance", "Finance": "Economy and finance",
}
OTHER_TOPIC = "Other"


@dataclass
class Joint:
    audits: dict[str, Audit]          # platform key -> its own audit; only the platforms that were uploaded
    ledger: pd.DataFrame              # every trade of both files in time order, with `platform` and `topic` columns
    orders: int
    stake: float
    fees: float
    fees_pct_of_stake: float
    taker_pct_of_orders: float
    longshot_pct_of_stake: float
    settled_orders: int
    settled_stake: float
    payout: float
    profit_before_fees: float
    settled_fees: float
    profit_after_fees: float
    by_band: pd.DataFrame             # win rate minus price, by price band, both platforms together (see audit._excess_return)
    overall: pd.Series
    by_platform: pd.DataFrame         # one row per platform, see _platform_table
    by_topic: pd.DataFrame            # one row per topic, both platforms together (the columns of audit._breakdown)
    by_arena: pd.DataFrame            # one row per platform and topic
    matches: pd.DataFrame             # events traded on both platforms (joint_events.MATCH_COLUMNS)


def topic_of(frame: pd.DataFrame, platform: Platform) -> pd.Series:
    """Sports, Politics, Crypto, Economy and finance or Other, for each trade of one platform's ledger."""
    if platform is POLYMARKET:
        kinds = category_of(frame["market_title"], frame["ticker"])
    else:
        # Kalshi's tickers name the league, so a sports market is known; any other market is read from its title.
        kinds = category_of(frame["market_title"], pd.Series("", index=frame.index))
        kinds = kinds.where(frame["league"] == OTHER_LEAGUE, "Sports")
    return kinds.map(TOPICS).fillna(OTHER_TOPIC)


def run_joint(trades: dict[str, pd.DataFrame], benchmarks: dict[str, pd.DataFrame], platforms: dict[str, Platform]) -> Joint:
    """Audit every uploaded history (platform key -> trades) and combine them. `trades` must hold at least one."""
    audits, ledgers, settled = {}, [], []
    for key, frame in trades.items():
        platform = platforms[key]
        audit = run_audit(frame, benchmarks[key], platform.segment, platform)
        audits[key] = audit
        ledgers.append(audit.ledger.assign(platform=platform.name, topic=lambda f, p=platform: topic_of(f, p)))
        one = _settled_trades(frame, benchmarks[key], platform.segment, platform)
        settled.append(one.assign(platform=platform.name, topic=topic_of(one, platform) if len(one) else pd.Series(dtype=str)))
    ledger = pd.concat(ledgers).sort_values("trade_time", kind="stable").reset_index(drop=True)
    settled = pd.concat(settled).reset_index(drop=True)

    stake, fees = ledger["stake"], ledger["fee"]
    taker = ledger["role"] == "taker"
    is_settled = ledger["outcome"] != "not settled"
    return Joint(
        audits=audits, ledger=ledger,
        orders=len(ledger), stake=float(stake.sum()), fees=float(fees.sum()),
        fees_pct_of_stake=float(100 * fees.sum() / stake.sum()),
        taker_pct_of_orders=float(100 * taker.mean()),
        longshot_pct_of_stake=float(100 * stake[ledger["price_cents"] < 15].sum() / stake.sum()),
        settled_orders=int(is_settled.sum()), settled_stake=float(stake[is_settled].sum()),
        payout=float(ledger["payout"].sum()), profit_before_fees=float(ledger["profit_before_fees"].sum()),
        settled_fees=float(fees[is_settled].sum()), profit_after_fees=float(ledger["profit_after_fees"].sum()),
        by_band=_excess_return(settled, "band"),
        overall=_excess_return(settled.assign(band="all"), "band").iloc[0],
        by_platform=_platform_table(audits),
        by_topic=_breakdown(ledger, settled, "topic"),
        by_arena=_arena_table(ledger),
        matches=find_matches(ledger) if len(audits) == 2 else pd.DataFrame(columns=MATCH_COLUMNS),
    )


def _platform_table(audits: dict[str, Audit]) -> pd.DataFrame:
    """One row per platform: what it cost, how the orders filled, what it earned and how the win rate compared with price."""
    rows = []
    for audit in audits.values():
        overall = audit.overall
        rows.append({
            "platform": audit.platform.name, "orders": audit.orders, "stake": audit.stake, "fees": audit.fees,
            "fees_pct_of_stake": audit.fees_pct_of_stake, "taker_pct": audit.taker_pct_of_orders,
            "longshot_pct": audit.longshot_pct_of_stake, "settled": audit.settled_orders,
            "profit_before_fees": audit.profit_before_fees, "profit_after_fees": audit.profit_after_fees,
            "return_pct": 100 * audit.profit_after_fees / audit.settled_stake if audit.settled_stake else np.nan,
            "excess_return_pp": overall["excess_return_pp"], "margin_pp": overall["margin_pp"],
            "benchmark_pp": overall["benchmark_pp"],
        })
    table = pd.DataFrame(rows)
    table.insert(0, "group", table["platform"])
    table["trades"] = table["settled"]                   # the names charts.breakdown_chart reads
    table["stake_pct"] = 100 * table["stake"] / table["stake"].sum()
    return table


def _arena_table(ledger: pd.DataFrame) -> pd.DataFrame:
    """Each platform-and-topic pair a trade was in: orders, stake, fees, settled trades and profit after fees."""
    settled = ledger["outcome"] != "not settled"
    arena = ledger.assign(settled_stake=ledger["stake"].where(settled, 0.0)).groupby(["platform", "topic"]).agg(
        orders=("stake", "size"), stake=("stake", "sum"), fees=("fee", "sum"), settled_stake=("settled_stake", "sum"),
        settled=("outcome", lambda outcome: int((outcome != "not settled").sum())),
        profit_after_fees=("profit_after_fees", lambda profit: profit.sum(min_count=1)),
    )
    arena["return_pct"] = 100 * arena["profit_after_fees"] / arena["settled_stake"].where(arena["settled_stake"] > 0)
    arena["trades"] = arena["settled"]                   # the name charts.breakdown_chart reads
    arena["stake_pct"] = 100 * arena["stake"] / arena["stake"].sum()
    arena = arena.reset_index()
    arena.insert(0, "group", arena["platform"] + " - " + arena["topic"])
    return arena.sort_values("stake", ascending=False, kind="stable").reset_index(drop=True)
