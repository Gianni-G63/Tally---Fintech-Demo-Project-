"""The Rule Lab: test a trading rule against every settled Kalshi market in the public data.

A rule says which markets to enter (a kind of market, an entry point in the market's life, a side, a price range), and
the lab replays it: one flat stake per matching market, held to settlement, with Kalshi's fee. It reports what the rule
would have made after fees, how deep its worst slump was, and how much of the result luck alone could explain.

The luck test assumes the market is fair (a side priced at 40 cents wins 40% of the time) and asks how often a rule with
these trades would still have done this well. Trying many rules makes a lucky one very likely, so the page also counts
the rules tried.

Everything describes the past. Nothing here says what to buy or sell.
"""
import math
from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from fees import fee_dollars
from markets import bet_type_of, league_of
from polymarket_markets import fee_from_rate
from risk import Risk, risk_report

KALSHI, POLYMARKET = "kalshi", "polymarket"
GROUP_LABELS = {KALSHI: "League", POLYMARKET: "Topic"}

STAKE = 100.0                   # dollars put on every matching market
# The entry points of scripts/build_rule_lab.py: what each means, and the seconds from the first (or last) trade to the
# moment the price is known, which is when the trade is dated.
ENTRY_POINTS = {
    "open": "Right after it opened (the first hour of trading)",
    "day1": "One day after it opened",
    "week1": "One week after it opened",
    "end24": "One day before its last trade",
    "end1": "One hour before its last trade",
}
ENTRY_KNOWN_IN_ADVANCE = {"open": True, "day1": True, "week1": True, "end24": False, "end1": False}
HOUR = 3600
ENTRY_MOMENT = {
    "open": ("first_time", HOUR), "day1": ("first_time", 25 * HOUR), "week1": ("first_time", 7 * 24 * HOUR + HOUR),
    "end24": ("last_time", -24 * HOUR), "end1": ("last_time", -HOUR),
}
SIDES = {
    "yes": "Yes", "no": "No",
    "favorite": "The favorite (whichever side costs more than 50 cents)",
    "underdog": "The underdog (whichever side costs less than 50 cents)",
}
FEES = {"taker": "Order fills right away (taker fee)", "maker": "Resting order (maker fee, where Kalshi charges one)", "none": "No fee"}
ALL_MARKETS, SPORTS, LEAGUE, BET_TYPE = "all", "sports", "league", "bet_type"
TOPIC_KINDS = {ALL_MARKETS: "All markets", SPORTS: "All sports", LEAGUE: "One league", BET_TYPE: "One bet type"}
# A rule that fired on fewer markets than this has too few trades for any figure to mean much.
MIN_MARKETS = 30
# Tiers of the dollars traded in a market over its life.
SIZE_EDGES = [0, 1_000, 10_000, 100_000, float("inf")]
SIZE_LABELS = ["under $1,000", "$1,000 to $10,000", "$10,000 to $100,000", "$100,000 and over"]
CALENDAR_STARTS = pd.Timestamp("2021-07-01")


@dataclass(frozen=True)
class Rule:
    entry: str = "open"
    side: str = "favorite"
    price_min: float = 1
    price_max: float = 99
    topic_kind: str = ALL_MARKETS
    topic: str | None = None                   # the league or bet type when topic_kind says so
    start: date | None = None                  # markets that opened on or after this date
    end: date | None = None                    # ... and on or before this one
    fillable: bool = True                      # only markets where the entry hour traded at least as many contracts as the stake buys
    min_market_dollars: float = 1000           # dollars traded in the market over its whole life
    fee: str = "taker"
    platform: str = KALSHI


@dataclass
class RuleResult:
    rule: Rule
    group_label: str                   # what by_group is split by: "League" (Kalshi) or "Topic" (Polymarket)
    ledger: pd.DataFrame               # one row per market entered (see run_rule)
    markets: int
    stake: float
    profit_before: float
    fees: float
    profit_after: float
    roi_after: float                   # % of stake
    roi_before: float
    fee_drag: float                    # % of stake taken by fees
    win_rate: float                    # % of markets won
    avg_price: float                   # average price paid, cents: the win rate a fair market would give
    luck_range: tuple[float, float]    # 95% range of roi_before if the market is fair, % of stake
    chance_by_luck: float              # chance (0-1) a fair market gives a before-fee result at least this good
    first_half: float                  # roi_after of the earlier half of the markets, %
    second_half: float
    by_year: pd.DataFrame
    by_band: pd.DataFrame
    by_group: pd.DataFrame
    by_size: pd.DataFrame
    risk: Risk | None = None


def load_markets(path, platform: str = KALSHI) -> pd.DataFrame:
    """The market table. Kalshi: each market's league and bet type are read from its ticker. Polymarket: the file has the
    market's kind and bet type already; the kind goes in the "league" column, which the engine uses for both platforms."""
    table = pd.read_parquet(path)
    if platform == KALSHI:
        table["league"] = league_of(table["ticker"])
        table["bet_type"] = bet_type_of(table["ticker"])
    else:
        table["league"] = table["category"]
    return table


def topic_choices(markets: pd.DataFrame) -> dict:
    """For each kind of topic that needs a choice, the names to choose from, biggest first."""
    return {
        LEAGUE: markets.groupby("league")["dollars"].sum().sort_values(ascending=False).index.tolist(),
        BET_TYPE: markets.groupby("bet_type")["dollars"].sum().sort_values(ascending=False).index.tolist(),
    }


def sports_mask(markets: pd.DataFrame, platform: str = KALSHI) -> pd.Series:
    """Sports markets. Kalshi: markets in a league (not 'Other markets', which holds politics, economics, weather and the rest)."""
    if platform == POLYMARKET:
        return markets["league"] == "Sports"
    return markets["league"] != "Other markets"


def run_rule(markets: pd.DataFrame, rule: Rule) -> pd.DataFrame:
    """The trades the rule makes: one row per market entered, with the result of each after fees.

    Columns: ticker, league, trade_time, side, price_cents (of the side bought), contracts, stake, won,
    profit_before_fees, fee, profit_after_fees, outcome (always "won" or "lost": every market here has settled).
    """
    price_column, contracts_column = f"p_{rule.entry}", f"c_{rule.entry}"
    frame = markets[markets[price_column].notna()]
    frame = frame[frame["dollars"] >= rule.min_market_dollars]
    if rule.topic_kind == SPORTS:
        frame = frame[sports_mask(frame, rule.platform)]
    elif rule.topic_kind == LEAGUE:
        frame = frame[frame["league"] == rule.topic]
    elif rule.topic_kind == BET_TYPE:
        frame = frame[frame["bet_type"] == rule.topic]
    if rule.start is not None:
        frame = frame[frame["first_time"] >= pd.Timestamp(rule.start)]
    if rule.end is not None:
        frame = frame[frame["first_time"] < pd.Timestamp(rule.end) + pd.Timedelta(days=1)]

    yes_price = frame[price_column].to_numpy(dtype=float)
    buys_yes = {"yes": np.ones(len(frame), bool), "no": np.zeros(len(frame), bool),
                "favorite": yes_price >= 50, "underdog": yes_price < 50}[rule.side]
    price = np.where(buys_yes, yes_price, 100 - yes_price)
    keep = (price >= rule.price_min) & (price <= rule.price_max)
    frame, price, buys_yes = frame[keep], price[keep], buys_yes[keep]
    contracts = np.floor(STAKE * 100 / price)
    if rule.fillable:
        # A 1 cent price is only real if $100 of it (10,000 contracts) could have been bought in that hour.
        keep = frame[contracts_column].to_numpy(dtype=float) >= contracts
        frame, price, buys_yes, contracts = frame[keep], price[keep], buys_yes[keep], contracts[keep]

    won = np.where(buys_yes, frame["yes_won"].to_numpy(bool), ~frame["yes_won"].to_numpy(bool))
    stake = contracts * price / 100
    before = np.where(won, contracts * (100 - price) / 100, -stake)
    if rule.fee == "none" or len(frame) == 0:
        fee = np.zeros(len(frame))
    elif rule.platform == POLYMARKET:
        # Makers never pay on Polymarket; a taker pays the market kind's rate.
        fee = fee_from_rate(frame["taker_rate"].to_numpy(dtype=float), contracts, price) if rule.fee == "taker" else np.zeros(len(frame))
    else:
        fee = np.asarray(fee_dollars(contracts, price, rule.fee, frame["ticker"].to_numpy()), dtype=float)
    moment, seconds = ENTRY_MOMENT[rule.entry]
    ledger = pd.DataFrame({
        "ticker": frame["ticker"].to_numpy(), "league": frame["league"].to_numpy(),
        "trade_time": frame[moment].to_numpy() + np.timedelta64(seconds, "s"),
        "side": np.where(buys_yes, "yes", "no"), "price_cents": price, "contracts": contracts, "stake": stake,
        "won": won, "profit_before_fees": before, "fee": fee, "profit_after_fees": before - fee,
    })
    ledger["outcome"] = np.where(ledger["won"], "won", "lost")
    return ledger.sort_values("trade_time", kind="stable").reset_index(drop=True)


def luck_test(ledger: pd.DataFrame) -> tuple[tuple[float, float], float]:
    """If every side won as often as its price says, the rule's before-fee result would still wobble.

    Returns the 95% range of the before-fee return (% of stake) and the chance that a fair market gives a result at
    least as good as this rule's. One trade's profit has mean zero and variance contracts squared x p x (1 - p).
    """
    stake = ledger["stake"].sum()
    p = ledger["price_cents"].to_numpy() / 100
    spread = math.sqrt(float((ledger["contracts"].to_numpy() ** 2 * p * (1 - p)).sum()))
    z = ledger["profit_before_fees"].sum() / spread
    chance = 0.5 * math.erfc(z / math.sqrt(2))
    margin = 100 * 1.96 * spread / stake
    return (-margin, margin), chance


def rule_report(markets: pd.DataFrame, rule: Rule) -> RuleResult | None:
    """None when the rule enters no market."""
    ledger = run_rule(markets, rule)
    if ledger.empty:
        return None
    stake = float(ledger["stake"].sum())
    before, fees, after = (float(ledger[c].sum()) for c in ("profit_before_fees", "fee", "profit_after_fees"))
    luck_range, chance = luck_test(ledger)
    middle = len(ledger) // 2
    half = lambda part: 100 * part["profit_after_fees"].sum() / part["stake"].sum() if len(part) else float("nan")
    return RuleResult(
        rule=rule, group_label=GROUP_LABELS[rule.platform], ledger=ledger, markets=len(ledger), stake=stake, profit_before=before, fees=fees, profit_after=after,
        roi_after=100 * after / stake, roi_before=100 * before / stake, fee_drag=100 * fees / stake,
        win_rate=100 * float(ledger["won"].mean()), avg_price=float(np.average(ledger["price_cents"], weights=ledger["stake"])),
        luck_range=luck_range, chance_by_luck=chance,
        first_half=half(ledger.iloc[:middle]), second_half=half(ledger.iloc[middle:]),
        by_year=_by(ledger.assign(group=ledger["trade_time"].dt.year.astype(str)), "Year"),
        by_band=_by(ledger.assign(group=_band(ledger["price_cents"])), "Price paid"),
        by_group=_by(ledger.assign(group=ledger["league"]), GROUP_LABELS[rule.platform]),
        by_size=_by(ledger.assign(group=_size_tier(ledger["ticker"], markets)), "Market size"),
        risk=risk_report(ledger.assign(trade_time=ledger["trade_time"])) if len(ledger) >= 2 else None,
    )


def _size_tier(tickers: pd.Series, markets: pd.DataFrame) -> pd.Series:
    dollars = tickers.map(markets.set_index("ticker")["dollars"])
    return pd.cut(dollars, SIZE_EDGES, labels=SIZE_LABELS, right=False).astype(str)


def _band(price: pd.Series) -> pd.Series:
    edges = list(range(0, 101, 10))
    labels = [f"{low + 1}-{low + 10}c" for low in edges[:-1]]
    return pd.cut(price, edges, labels=labels, right=True).astype(str)


def _by(ledger: pd.DataFrame, name: str) -> pd.DataFrame:
    rows = ledger.groupby("group").agg(
        markets=("won", "size"), stake=("stake", "sum"), profit_after=("profit_after_fees", "sum"),
        win_rate=("won", lambda w: 100 * w.mean()),
    )
    rows["roi_after"] = 100 * rows["profit_after"] / rows["stake"]
    rows = rows.reset_index().rename(columns={"group": name})
    # Years and price bands read in order; leagues, topics and market sizes are listed biggest stake first.
    by_stake = name in ("League", "Topic", "Market size")
    return rows.sort_values("stake" if by_stake else name, ascending=not by_stake, kind="stable").reset_index(drop=True)


def lucky_find_chance(tries: int, level: float = 0.05) -> float:
    """The chance that at least one of this many useless rules looks good at the given luck level."""
    return 1 - (1 - level) ** tries


def verdict(result: RuleResult) -> str:
    """One plain sentence on whether the result stands out from luck. Describes the past only."""
    if result.markets < MIN_MARKETS:
        return f"Only {result.markets} markets matched, too few to say anything about this rule."
    if result.profit_after <= 0:
        if result.profit_before > 0:
            return "Before fees the rule made money, but fees took all of it."
        return "The rule lost money, before and after fees."
    if result.chance_by_luck > 0.05:
        return "The rule made money after fees, but a fair market gives a result this good more than 1 time in 20, so luck can explain it."
    steady = result.first_half > 0 and result.second_half > 0
    return (
        "The rule made money after fees and a fair market would rarely do this well: 1 time in 20 or less."
        + ("" if steady else " But it made money in only one half of the period, which is a warning that it may not be steady.")
    )


def describe(rule: Rule) -> str:
    """The rule in words."""
    platform = "Kalshi" if rule.platform == KALSHI else "Polymarket"
    kind = {ALL_MARKETS: f"any {platform} market", SPORTS: "any sports market",
            LEAGUE: f"a {rule.topic} market", BET_TYPE: f"a {rule.topic} market (bet type)"}[rule.topic_kind]
    when = ""
    if rule.start or rule.end:
        when = f", opened {'from ' + rule.start.isoformat() if rule.start else ''}{' ' if rule.start and rule.end else ''}{'to ' + rule.end.isoformat() if rule.end else ''}"
    first, second = ("Yes", "No") if rule.platform == KALSHI else ("the first-listed outcome", "the second-listed outcome")
    side = {"yes": first, "no": second, "favorite": "the favorite", "underdog": "the underdog"}[rule.side]
    return (
        f"Buy {side} in {kind}{when}, {ENTRY_POINTS[rule.entry].lower()}, if it costs {rule.price_min:g} to {rule.price_max:g} cents; "
        f"hold to settlement; ${STAKE:,.0f} on each."
    )
