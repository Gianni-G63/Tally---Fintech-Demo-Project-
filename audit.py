"""The Edge Audit: four numbers computed from a trade history.

  1. Total fees, and fees as a share of the money staked.
  2. Share of orders that were taker orders rather than resting limit orders.
  3. Share of the stake that went into longshots (contracts under 15 cents).
  4. Realized excess return by price band, next to the benchmark for the same
     kind of trades in the public Kalshi dataset.

It also works out profit and loss in dollars, before and after fees, and
splits the history by league and by kind of bet (on Polymarket, by topic and by kind of bet).

Everything describes past trades. Nothing here says what to buy or sell.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from platforms import KALSHI, Platform

LONGSHOT_BELOW_CENTS = 15
BAND_EDGES = [0, 14, 39, 60, 99]
BAND_LABELS = ["1-14c", "15-39c", "40-60c", "61-99c"]
# Below this many settled trades, a result says more about luck than about the trader.
MIN_TRADES_PER_BAND = 30


@dataclass
class Audit:
    orders: int
    stake: float                  # dollars paid for contracts, before fees
    fees: float                   # dollars
    taker_fees: float             # the part of fees paid on orders that filled right away
    maker_fees: float             # the part of fees paid on resting orders
    fees_pct_of_stake: float
    taker_pct_of_orders: float
    longshot_pct_of_stake: float
    by_band: pd.DataFrame         # one row per price band, see excess_return_by_band
    overall: pd.Series            # the same columns for all settled trades together
    # Profit and loss, in dollars, on trades in markets that have settled.
    settled_orders: int
    settled_stake: float
    payout: float                 # $1 for every winning contract
    profit_before_fees: float     # payout minus settled_stake
    settled_fees: float
    profit_after_fees: float
    ledger: pd.DataFrame          # one row per trade, see trade_ledger
    by_league: pd.DataFrame       # one row per league, see _breakdown
    by_bet_type: pd.DataFrame     # one row per kind of bet, same columns
    platform: Platform = KALSHI   # whose fees and markets the history is read with


def run_audit(
    trades: pd.DataFrame, benchmark: pd.DataFrame, segment: str = "sports", platform: Platform = KALSHI
) -> Audit:
    """Audit a trade history that has already passed schema.find_problems."""
    ledger = trade_ledger(trades, platform)
    stake, fees = ledger["stake"], ledger["fee"]
    taker = ledger["role"] == "taker"
    longshot = ledger["price_cents"] < LONGSHOT_BELOW_CENTS
    is_settled = ledger["outcome"] != "not settled"
    settled = _settled_trades(trades, benchmark, segment, platform)
    return Audit(
        orders=len(ledger),
        stake=float(stake.sum()),
        fees=float(fees.sum()),
        taker_fees=float(fees[taker].sum()),
        maker_fees=float(fees[~taker].sum()),
        fees_pct_of_stake=float(100 * fees.sum() / stake.sum()),
        taker_pct_of_orders=float(100 * taker.mean()),
        longshot_pct_of_stake=float(100 * stake[longshot].sum() / stake.sum()),
        by_band=_excess_return(settled, "band"),
        overall=_excess_return(settled.assign(band="all"), "band").iloc[0],
        settled_orders=int(is_settled.sum()),
        settled_stake=float(stake[is_settled].sum()),
        payout=float(ledger["payout"].sum()),
        profit_before_fees=float(ledger["profit_before_fees"].sum()),
        settled_fees=float(fees[is_settled].sum()),
        profit_after_fees=float(ledger["profit_after_fees"].sum()),
        ledger=ledger,
        by_league=_breakdown(ledger, settled, "league"),
        by_bet_type=_breakdown(ledger, settled, "bet_type"),
        platform=platform,
    )


def trade_ledger(trades: pd.DataFrame, platform: Platform = KALSHI) -> pd.DataFrame:
    """Every trade in time order, with what it cost and what it paid.

    Adds, in dollars: stake, fee, payout ($1 per contract if the trade won),
    profit_before_fees and profit_after_fees. The last three are blank for
    trades in markets that have not settled. outcome is won, lost or not settled.
    league and bet_type say what kind of market each trade was in.
    """
    ledger = trades.copy()
    ledger["league"] = platform.group_one(ledger)
    ledger["bet_type"] = platform.group_two(ledger)
    ledger["trade_time"] = pd.to_datetime(ledger["trade_time"])
    ledger["stake"] = ledger["contracts"] * ledger["price_cents"] / 100
    taker_rate, maker_rate = platform.rates(ledger)
    ledger["fee"] = platform.fee_from_rate(
        np.where(ledger["role"] == "taker", taker_rate, maker_rate),
        ledger["contracts"].to_numpy(dtype=float), ledger["price_cents"].to_numpy(dtype=float),
    )
    settled = _has_result(ledger["result"])
    won = ledger["side"] == ledger["result"]
    ledger["outcome"] = np.select([~settled, won], ["not settled", "won"], "lost")
    ledger["payout"] = (ledger["contracts"] * won).where(settled)
    ledger["profit_before_fees"] = ledger["payout"] - ledger["stake"]
    ledger["profit_after_fees"] = ledger["profit_before_fees"] - ledger["fee"]
    return ledger.sort_values("trade_time", kind="stable").reset_index(drop=True)


def excess_return_by_band(
    trades: pd.DataFrame, benchmark: pd.DataFrame, segment: str, platform: Platform = KALSHI
) -> pd.DataFrame:
    """Win rate minus price paid, per price band, for trades in settled markets.

    Columns, all in percentage points unless noted:
      trades            settled trades in the band (a count)
      avg_price_cents   average price paid
      win_pct           share of those trades that won
      excess_return_pp  win_pct minus avg_price_cents, before fees
      benchmark_pp      the same gap for all traders with the same role at the same prices
      margin_pp         how far luck alone could move excess_return_pp (95% range)
      enough_data       False when the band has too few trades to read anything into
    """
    return _excess_return(_settled_trades(trades, benchmark, segment, platform), "band")


def _has_result(result: pd.Series) -> pd.Series:
    """True for trades whose market has settled: the file names the winning outcome."""
    return result.fillna("").astype(str).str.strip().ne("")


def price_level(price_cents) -> np.ndarray:
    """The whole cent a price falls in, the way the public data is tabulated (a 51.6 cent price is the 52 cent level)."""
    return np.clip(np.rint(np.asarray(price_cents, dtype=float)), 1, 99).astype(int)


def _settled_trades(
    trades: pd.DataFrame, benchmark: pd.DataFrame, segment: str, platform: Platform = KALSHI
) -> pd.DataFrame:
    """Trades in settled markets, with each one's band, outcome and benchmark attached."""
    settled = trades[_has_result(trades["result"])].assign(level=lambda frame: price_level(frame["price_cents"]))
    reference = benchmark.loc[benchmark["segment"] == segment, ["role", "price", "excess_return_pp"]]
    settled = settled.merge(
        reference.rename(columns={"price": "level", "excess_return_pp": "benchmark_pp"}),
        on=["role", "level"], how="left",
    )
    won = settled["side"] == settled["result"]
    chance = settled["price_cents"] / 100
    return settled.assign(
        band=pd.cut(settled["level"], BAND_EDGES, labels=BAND_LABELS),
        league=platform.group_one(settled),
        bet_type=platform.group_two(settled),
        won_pct=100.0 * won,
        variance=chance * (1 - chance),
    )


def _excess_return(settled: pd.DataFrame, by: str) -> pd.DataFrame:
    groups = settled.groupby(by, observed=False).agg(
        trades=("won_pct", "size"),
        avg_price_cents=("price_cents", "mean"),
        win_pct=("won_pct", "mean"),
        benchmark_pp=("benchmark_pp", "mean"),
        variance=("variance", "sum"),
    )
    if groups.empty:      # no settled trades at all: keep one empty row so callers need no special case
        groups.loc["all"] = [0, np.nan, np.nan, np.nan, 0.0]
        groups = groups.rename_axis(by)
    groups["excess_return_pp"] = groups["win_pct"] - groups["avg_price_cents"]
    groups["margin_pp"] = 100 * 1.96 * np.sqrt(groups["variance"]) / groups["trades"].where(groups["trades"] > 0)
    groups["enough_data"] = groups["trades"] >= MIN_TRADES_PER_BAND
    columns = ["trades", "avg_price_cents", "win_pct", "excess_return_pp", "benchmark_pp", "margin_pp", "enough_data"]
    return groups[columns].reset_index()


def _breakdown(ledger: pd.DataFrame, settled: pd.DataFrame, by: str) -> pd.DataFrame:
    """The history split by league or by bet type, biggest stake first.

    Columns: group (the league or bet type), orders, stake, stake_pct (its share of
    all the money staked), fees, fees_pct_of_stake, profit_after_fees (blank until a
    trade in the group settles), then the columns of excess_return_by_band, where
    trades counts the settled trades only.
    """
    groups = ledger.groupby(by).agg(
        orders=("stake", "size"),
        stake=("stake", "sum"),
        fees=("fee", "sum"),
        profit_after_fees=("profit_after_fees", lambda profit: profit.sum(min_count=1)),
    )
    groups["stake_pct"] = 100 * groups["stake"] / groups["stake"].sum()
    groups["fees_pct_of_stake"] = 100 * groups["fees"] / groups["stake"]
    groups = groups.join(_excess_return(settled, by).set_index(by))
    groups["trades"] = groups["trades"].fillna(0).astype(int)
    groups["enough_data"] = groups["enough_data"].eq(True)
    columns = [
        "orders", "stake", "stake_pct", "fees", "fees_pct_of_stake", "profit_after_fees", "trades",
        "avg_price_cents", "win_pct", "excess_return_pp", "benchmark_pp", "margin_pp", "enough_data",
    ]
    return groups[columns].sort_values("stake", ascending=False, kind="stable").rename_axis("group").reset_index()
