"""Everything that differs between the platforms Tally audits, in one place.

A Platform says which columns its trade-history file has, how its fees are worked out, how its markets are grouped,
and which public data its trades are compared with. The audit, the trader comparison and the reports read these
from the platform, so a new tool written once works on every platform.
"""
from dataclasses import dataclass
from typing import Callable

import numpy as np
import pandas as pd

import polymarket_markets
from fees import fee_at_rate, fee_rate
from markets import bet_type_of, league_of
from schema import COLUMNS, ROLES, SIDES

KALSHI_DISCLAIMER = (
    "Tally describes trades that already happened. It is not investment, trading, legal or tax advice, "
    "and it does not recommend any trade. Tally is a class prototype and is not affiliated with Kalshi. "
    "Fees are worked out from Kalshi's published fee schedule (effective July 7, 2026) and can differ from "
    "what was actually charged, especially on older trades. The comparison figures come from Jonathan "
    "Becker's public dataset of Kalshi trades (July 2021 to November 2025) and describe all traders together, "
    "not any one person. They are before fees, except for the simulated traders, whose results are after fees "
    "like yours. The simulated traders are worked out from that dataset and are not real accounts."
)
POLYMARKET_DISCLAIMER = (
    "Tally describes trades that already happened. It is not investment, trading, legal or tax advice, "
    "and it does not recommend any trade. Tally is a class prototype and is not affiliated with Polymarket. "
    "Fees are worked out from Polymarket's published fee schedule (a fee paid by takers only, at a rate that "
    "depends on the kind of market) and applied to every trade whatever its date. Most older Polymarket trades "
    "were fee-free, so the fees shown can be higher than what was actually charged. Tally guesses the kind of "
    "market from its title, so a fee rate can be wrong. The comparison figures come from Jonathan Becker's public "
    "dataset of Polymarket trades (August 2023 to January 2026) and describe all traders together, not any one "
    "person. They are before fees, except for the simulated traders, whose results are after fees like yours. "
    "The simulated traders are worked out from that dataset and are not real accounts. The comparison with real "
    "wallets reads wallet addresses only to tell wallets apart: no address is stored or shown, a wallet is not always "
    "one person, and a wallet that sells before a market settles is only approximated."
)
POLYMARKET_COLUMNS = {
    "trade_time": "when the order filled, as YYYY-MM-DD HH:MM:SS (UTC)",
    "ticker": "the market's slug, e.g. will-the-panthers-win-super-bowl-2026",
    "market_title": "plain-language name of the market (the question)",
    "side": "the outcome bought, as it is named in the market: Yes, No, or a team or candidate",
    "price_cents": "price paid per share in cents, from 0.1 to 99.9",
    "contracts": "number of shares bought",
    "role": "taker (the order filled right away) or maker (a resting limit order)",
    "result": "the outcome that won; blank if the market has not settled (or was voided)",
}


@dataclass(frozen=True)
class Platform:
    key: str
    name: str
    columns: dict                               # the trade-history file's columns and what goes in each
    sides: frozenset | None                     # the values side may take; None when any outcome name is allowed
    whole_cent_prices: bool                     # Kalshi prices are whole cents; Polymarket's can have decimals
    benchmark_file: str                         # public data, in the data folder
    stake_file: str
    segment: str                                # the public data every audit is compared with
    groupings: tuple                            # two ways to split a history: (label, one, many)
    group_one: Callable                         # trades -> the first grouping of each trade
    group_two: Callable
    rates: Callable                             # trades -> (taker rate, maker rate) of each trade
    fee_from_rate: Callable                     # (rate, contracts, price in cents) -> dollars
    disclaimer: str
    unit: str = "contract"                      # what one unit of a position is called
    traders_file: str | None = None             # table of real traders to compare with (real_traders.py); None: no real accounts
    closing_file: str | None = None             # closing price of every market (closing.py); None: no price-against-close report
    closing_benchmark_file: str | None = None   # how far the close sat from the price paid, for every role and price


KALSHI = Platform(
    key="kalshi", name="Kalshi", columns=COLUMNS, sides=frozenset(SIDES), whole_cent_prices=True,
    benchmark_file="benchmark.csv", stake_file="stake_sizes.csv", segment="sports",
    groupings=(("League", "league", "leagues"), ("Bet type", "bet type", "bet types")),
    group_one=lambda trades: league_of(trades["ticker"]),
    group_two=lambda trades: bet_type_of(trades["ticker"]),
    rates=lambda trades: (
        fee_rate(np.full(len(trades), "taker"), trades["ticker"]), fee_rate(np.full(len(trades), "maker"), trades["ticker"])
    ),
    fee_from_rate=fee_at_rate, disclaimer=KALSHI_DISCLAIMER,
    closing_file="kalshi_closing.parquet", closing_benchmark_file="kalshi_closing_benchmark.csv",
)
POLYMARKET = Platform(
    key="polymarket", name="Polymarket", columns=POLYMARKET_COLUMNS, sides=None, whole_cent_prices=False,
    benchmark_file="polymarket_benchmark.csv", stake_file="polymarket_stake_sizes.csv", segment="all",
    groupings=(("Topic", "topic", "topics"), ("Bet type", "bet type", "bet types")),
    group_one=lambda trades: polymarket_markets.category_of(trades["market_title"], trades["ticker"]),
    group_two=lambda trades: polymarket_markets.bet_type_of(trades["market_title"], trades["ticker"]),
    rates=polymarket_markets.taker_fee_rates, fee_from_rate=polymarket_markets.fee_from_rate,
    disclaimer=POLYMARKET_DISCLAIMER, unit="share", traders_file="polymarket_traders.csv",
    closing_file="polymarket_closing.parquet", closing_benchmark_file="polymarket_closing_benchmark.csv",
)
PLATFORMS = {platform.key: platform for platform in (KALSHI, POLYMARKET)}