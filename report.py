"""Plain-language wording for an Edge Audit.

Every sentence describes trades that already happened, or the public dataset.
Nothing here says what to buy, sell, or change.
"""
import pandas as pd

from audit import LONGSHOT_BELOW_CENTS, MIN_TRADES_PER_BAND, Audit
from platforms import KALSHI, Platform
from polymarket_markets import SEGMENT_NAMES as POLYMARKET_SEGMENT_NAMES
from closing import Closing
from real_traders import LEVELS, MIN_SETTLED_FILLS, MIN_WALLETS, RealComparison
from risk import Risk
from trader_profile import Comparison, Profile

SEGMENT_NAMES = {"sports": "sports markets", "all": "all markets"} | POLYMARKET_SEGMENT_NAMES
# Each trait of a trader profile: (short name for a box, how it reads inside a sentence)
ORDER_STYLES = {
    "taker": ("Fills right away", "mostly fills orders right away"),
    "maker": ("Rests and waits", "mostly places resting orders and waits"),
    "mixed": ("Mixes both", "mixes orders that fill right away with resting orders"),
}
PRICE_RANGES = {
    "low": ("Low prices", "at low prices"),
    "middle": ("Middle prices", "at middle prices"),
    "high": ("High prices", "at high prices"),
}
STAKE_SIZES = {
    "small": ("Small stakes", "with small stakes"),
    "medium": ("Medium stakes", "with medium-sized stakes"),
    "large": ("Large stakes", "with large stakes"),
}
TOPICS = {
    "sports": ("Sports", "mostly in sports markets"),
    "politics": ("Politics", "mostly in politics markets"),
    "crypto": ("Crypto", "mostly in crypto markets"),
    "other": ("Other markets", "mostly in other kinds of markets"),
    "mixed": ("Mixed", "spread over different kinds of markets"),
}
DISCLAIMER = KALSHI.disclaimer      # each platform has its own, see platforms.py


def money(dollars: float) -> str:
    dollars = round(dollars, 2) + 0.0      # adding 0.0 turns -0.0 into 0.0
    return f"{'-' if dollars < 0 else ''}${abs(dollars):,.2f}"


def signed_money(dollars: float) -> str:
    """A profit or loss with its sign, e.g. +$1,086.71 or -$559.44."""
    return ("+" if round(dollars, 2) > 0 else "") + money(dollars)


def points(value: float) -> str:
    """A gap in percentage points with its sign, e.g. +4.2 or -5.9."""
    return f"{value:+.1f}"


def headline(audit: Audit) -> list[tuple[str, str, str]]:
    """The four numbers at the top of an audit, each as (label, number, short note)."""
    overall = audit.overall
    taker_orders = round(audit.orders * audit.taker_pct_of_orders / 100)
    if overall["trades"] > 0:
        gap = f"{points(overall['excess_return_pp'])} pts"
        gap_note = f"luck range: +/- {overall['margin_pp']:.1f} pts"
    else:
        gap, gap_note = "n/a", "no settled trades yet"
    return [
        ("Fees paid", money(audit.fees), f"{audit.fees_pct_of_stake:.2f}% of the {money(audit.stake)} staked"),
        ("Filled right away", f"{audit.taker_pct_of_orders:.0f}%", f"{taker_orders} of {audit.orders} orders were taker orders"),
        ("Stake in longshots", f"{audit.longshot_pct_of_stake:.0f}%", f"contracts priced under {LONGSHOT_BELOW_CENTS} cents"),
        ("Win rate minus price", gap, gap_note),
    ]


def benchmark_gap(benchmark: pd.DataFrame, segment: str, role: str, below_cents: int = 100) -> float:
    """Win rate minus price for every trade of this kind in the public data, in points."""
    rows = benchmark[
        (benchmark["segment"] == segment) & (benchmark["role"] == role) & (benchmark["price"] < below_cents)
    ]
    return float((rows["excess_return_pp"] * rows["trades"]).sum() / rows["trades"].sum())


def share_of_traders(pct: float) -> str:
    """A share of the simulated traders, never rounded to none of them or all of them."""
    return "fewer than 1%" if pct < 1 else "more than 99%" if pct > 99 else f"{pct:.0f}%"


def _versus_price(gap: float) -> str:
    return f"{abs(gap):.1f} points {'less' if gap < 0 else 'more'} often than the price paid implied"


def summary(audit: Audit, benchmark: pd.DataFrame, segment: str) -> list[tuple[str, str]]:
    """The audit in words, as (heading, paragraph) pairs."""
    public = f"the public {audit.platform.name} data for {SEGMENT_NAMES[segment]}"
    taker_orders = round(audit.orders * audit.taker_pct_of_orders / 100)
    maker_orders = audit.orders - taker_orders

    fees = (
        f"You paid about {money(audit.fees)} in fees on {money(audit.stake)} staked, "
        f"which is {audit.fees_pct_of_stake:.2f}% of your stake. {money(audit.taker_fees)} of that was on "
        f"orders that filled right away and {money(audit.maker_fees)} was on resting orders."
    )
    filled = (
        f"{taker_orders} of your {audit.orders} orders ({audit.taker_pct_of_orders:.0f}%) filled right away "
        f"against someone else's resting order. The other {maker_orders} were resting limit orders that "
        f"someone else filled. In {public}, orders that filled right away won "
        f"{_versus_price(benchmark_gap(benchmark, segment, 'taker'))}, and resting orders won "
        f"{_versus_price(benchmark_gap(benchmark, segment, 'maker'))}, before fees."
    )
    longshots = (
        f"{audit.longshot_pct_of_stake:.0f}% of your stake "
        f"({money(audit.stake * audit.longshot_pct_of_stake / 100)}) went into contracts priced under "
        f"{LONGSHOT_BELOW_CENTS} cents. In {public}, orders that filled right away at those prices won "
        f"{_versus_price(benchmark_gap(benchmark, segment, 'taker', LONGSHOT_BELOW_CENTS))}."
    )
    return [
        ("Profit and loss", _profit_and_loss(audit)),
        ("Fees", fees),
        ("How your orders filled", filled),
        ("Longshots", longshots),
        ("Results against the price you paid", _results(audit)),
    ]


def _profit_or_loss(dollars: float) -> str:
    if round(dollars, 2) == 0:
        return "break-even"
    return f"a {'profit' if dollars > 0 else 'loss'} of {money(abs(dollars))}"


def _profit_and_loss(audit: Audit) -> str:
    if audit.settled_orders == 0:
        return "None of your trades are in markets that have settled, so there is no profit or loss to show yet."
    text = (
        f"Your {audit.settled_orders} settled trades cost {money(audit.settled_stake)} and paid back "
        f"{money(audit.payout)}, which is {_profit_or_loss(audit.profit_before_fees)} before fees. "
        f"Fees on those trades were {money(audit.settled_fees)}, so the result after fees is "
        f"{_profit_or_loss(audit.profit_after_fees)}."
    )
    if audit.orders > audit.settled_orders:
        text += (
            f" {audit.orders - audit.settled_orders} of your trades "
            f"({money(audit.stake - audit.settled_stake)} staked) are in markets that have not settled "
            "and are not counted."
        )
    return text


def _results(audit: Audit) -> str:
    overall = audit.overall
    settled = int(overall["trades"])
    if settled == 0:
        return "None of your trades are in markets that have settled, so there are no results to compare yet."
    text = (
        "A contract bought at 30 cents has to win 30% of the time to break even before fees. "
        f"Across your {settled} settled trades you won {overall['win_pct']:.1f}% of the time at an average "
        f"price of {overall['avg_price_cents']:.1f} cents, a gap of {points(overall['excess_return_pp'])} points. "
        f"Luck alone could move that number by about {overall['margin_pp']:.1f} points either way. "
    )
    if settled < MIN_TRADES_PER_BAND:
        text += f"With only {settled} settled trades, this number is mostly luck. "
    elif abs(overall["excess_return_pp"]) <= overall["margin_pp"]:
        text += "The gap is inside the range luck alone can explain, so it does not show skill or a lack of it. "
    else:
        text += "The gap is outside the range luck alone usually covers. "
    text += (
        f"Traders in the same role at the same prices in the public data had a gap of "
        f"{points(overall['benchmark_pp'])} points."
    )
    if audit.orders > settled:
        text += f" {audit.orders - settled} of your trades are in markets that have not settled and are left out here."
    return text


def breakdown_summary(audit: Audit) -> list[tuple[str, str]]:
    """The paragraph about leagues (or topics) and bet types, in the same form as summary."""
    (first, one, many), (second, kind, kinds) = audit.platform.groupings
    return [(
        f"{many.capitalize()} and bet types",
        f"By {one}: {_split(audit.by_league, one, many)} "
        f"By {kind}: {_split(audit.by_bet_type, kind, kinds)} "
        f"A group with fewer than {MIN_TRADES_PER_BAND} settled trades says more about luck than about the "
        f"{one} or the {kind}.",
    )]


def _split(table: pd.DataFrame, kind: str, kinds: str) -> str:
    """Where the stake went and how the results differed, for audit.by_league or audit.by_bet_type."""
    top = table.iloc[0]
    if len(table) == 1:
        text = f"all of your stake went into one {kind}, {top['group']}."
    else:
        text = (
            f"your stake was spread over {len(table)} {kinds}. {top['group']} took the largest share, "
            f"{money(top['stake'])}, which is {top['stake_pct']:.0f}% of your stake."
        )
    settled = table[table["trades"] > 0]
    if len(settled) == 1:
        only = settled.iloc[0]
        text += (
            f" The {only['trades']} settled trade{'' if only['trades'] == 1 else 's'} in {only['group']} ended "
            f"with {_profit_or_loss(only['profit_after_fees'])} after fees."
        )
    elif len(settled) > 1:
        worst = settled.loc[settled["profit_after_fees"].idxmin()]
        best = settled.loc[settled["profit_after_fees"].idxmax()]
        text += (
            f" After fees, the results ran from {_profit_or_loss(worst['profit_after_fees'])} ({worst['group']}) "
            f"to {_profit_or_loss(best['profit_after_fees'])} ({best['group']})."
        )
    return text


def risk_summary(risk: Risk | None) -> list[tuple[str, str]]:
    """The paragraph about slumps, streaks and swings, in the same form as summary."""
    if risk is None:
        return []

    def day(when) -> str:
        return f"{when:%b} {when.day}, {when.year}"

    worst = risk.slumps.iloc[0] if len(risk.slumps) else None
    if worst is None:
        slump = "The running total never fell below its previous high, so there was no slump."
    else:
        slump = (
            f"The deepest slump took the running total {money(risk.deepest)} below its previous high "
            f"({risk.deepest_pct:.1f}% of the money staked). It ran from {day(worst['from'])} to the bottom on "
            f"{day(worst['bottom'])}, and the total "
            + (f"got back to its old high on {day(worst['back'])}." if pd.notna(worst["back"]) else "had not got back to its old high by the last trade.")
        )
    streak = (
        f" The longest losing streak was {risk.longest_losing} trade{'' if risk.longest_losing == 1 else 's'} in a row"
        + (f", costing {money(-risk.longest_losing_cost)}, starting {day(risk.longest_losing_from)}" if risk.longest_losing else "")
        + f"; the longest winning streak was {risk.longest_winning}."
    )
    days = (
        f" The best day made {signed_money(risk.best_day)} ({day(risk.best_day_date)}) and the worst day "
        f"{signed_money(risk.worst_day)} ({day(risk.worst_day_date)})."
    )
    wins = (
        f" {risk.win_rate:.0f}% of trades ended in a profit after fees. The average win was {money(risk.avg_win)} and the "
        f"average loss {money(risk.avg_loss)}"
        + (f", so winners paid {risk.profit_factor:.2f} dollars for every dollar lost." if risk.profit_factor is not None else ".")
    )
    luck = ""
    if risk.shuffled_slump:
        low, middle, high = risk.shuffled_slump
        low_run, middle_run, high_run = risk.shuffled_losing
        luck = (
            f" Putting the same trades in random order, nine in ten shuffles had a deepest slump between {money(low)} and "
            f"{money(high)} (the middle one {money(middle)}) and a longest losing streak of {low_run:.0f} to {high_run:.0f} "
            f"trades, so a slump or a streak inside those ranges is what the order of the trades alone can produce."
        )
    return [(
        "Risk and streaks",
        f"Counting the {risk.trades} settled trades in the order they filled, after fees. {slump}{streak}{days}{wins}{luck}",
    )]


def closing_summary(closing: Closing | None) -> list[tuple[str, str]]:
    """The paragraph about the price against the close, in the same form as summary."""
    if closing is None:
        return []
    direction = "above" if closing.avg_move >= 0 else "below"
    beyond = "better" if closing.excess >= 0 else "worse"
    roles = "; ".join(
        f"{row.role}s {row.excess_cents:+.1f} cents ({row.trades} trades)" for row in closing.by_role.itertuples()
    )
    left_out = [
        f"{count} {reason}" for count, reason in [
            (closing.unmatched, "in markets Tally has no closing price for"),
            (closing.thin, "in markets that traded too little near the close"),
            (closing.late, "made after the result was nearly settled"),
        ] if count
    ]
    return [(
        "Price against the close",
        f"Tally has a closing price for {closing.used} of your {closing.trades} trades"
        + (f"; left out: {', '.join(left_out)}" if left_out else "")
        + f". The closing price of the side you bought was {abs(closing.avg_move):.1f} cents {direction} the price "
        f"you paid, on average. For all traders with the same order type at the same prices the average was "
        f"{closing.avg_public_move:+.1f} cents, so your trades did {abs(closing.excess):.1f} cents {beyond} than the public data "
        f"(luck range plus or minus {closing.margin:.1f}). The price had moved your way on {closing.share_up:.0f}% of your trades "
        f"(public data: {closing.share_up_public:.0f}%). Beyond the public data, that is {signed_money(closing.dollars)} before fees. "
        f"By order type: {roles}. The closing price is the last price the market traded at while the result was still in doubt, "
        f"which for a market that trades live is not the price at the start of the event.",
    )]


def profile_headline(profile: Profile) -> str:
    """The trader profile in one sentence."""
    text = (
        f"This history looks like a trader who {ORDER_STYLES[profile.order_style][1]}, "
        f"{PRICE_RANGES[profile.price_range][1]}, {STAKE_SIZES[profile.stake_size][1]}."
    )
    if profile.orders < MIN_TRADES_PER_BAND:
        text += f" With only {profile.orders} trades, a few more could change this picture."
    return text


def profile_summary(
    profile: Profile, similar: Comparison | None, everyone: Comparison | None, segment: str,
    platform: Platform = KALSHI, real: RealComparison | None = None,
) -> list[tuple[str, str]]:
    """The trader profile and the comparisons in words, as (heading, paragraph) pairs.

    real is the comparison with real wallets; it has a paragraph of its own when there is one.
    """
    public = f"the public {platform.name} data for {SEGMENT_NAMES[segment]}"
    described = (
        f"{profile_headline(profile)} {profile.taker_pct:.0f}% of your orders filled right away; the public "
        "data is split 50/50, because every trade there has one order that filled right away and one that "
        f"was resting. Your average price paid was {profile.avg_price_cents:.1f} cents, against "
        f"{profile.public_avg_price_cents:.1f} cents in {public}, and {profile.longshot_pct:.0f}% of your "
        f"trades were priced under {LONGSHOT_BELOW_CENTS} cents, against {profile.public_longshot_pct:.0f}% "
        f"there. Your middle trade staked {money(profile.median_stake)}; a third of the public trades staked "
        f"less than {money(profile.public_small_below)} and a third staked more than "
        f"{money(profile.public_large_above)}. The public trades are counted one fill at a time, so they run "
        "a little smaller than whole orders."
    )
    simulated_note = (
        "The public data does not show who made each trade, so the traders in this comparison are simulated, not real accounts."
        if platform.traders_file is None else
        "The traders in these first two comparisons are simulated, not real accounts; the comparison with real wallets follows."
    )
    if similar is None or everyone is None:
        compared = "None of your trades are in markets that have settled, so there is no result to compare yet."
    else:
        compared = (
            f"{simulated_note} First, {similar.traders:,} simulated traders each made your "
            f"{similar.trades} settled trades over again, with every trade winning as often as public trades "
            f"of that order type at that price did. {_against(similar)} Where you sit in this group comes "
            f"down to which markets you picked and to luck, because everything else is the same. Second, "
            f"{everyone.traders:,} simulated traders put the same stakes into the same markets, but at the "
            f"mix of prices and order types found across {public}. {_against(everyone)}"
        )
    summaries = [("Trader profile", described), ("Compared with similar traders", compared)]
    if real is not None:
        summaries.append(("Compared with real traders", _real_traders(real, platform)))
    return summaries


def signed_percent(value: float) -> str:
    """A return with its sign, e.g. +4.2% or -35.3%."""
    return f"{value:+.1f}%"


def match_in_words(matched: dict) -> str:
    """The traits a group of real wallets was matched on, as they read in a sentence."""
    phrases = {"order_style": ORDER_STYLES, "price_range": PRICE_RANGES, "stake_size": STAKE_SIZES, "topic": TOPICS}
    return ", ".join(phrases[trait][label][1] for trait, label in matched.items()) or "of every kind"


def _real_traders(real: RealComparison, platform: Platform) -> str:
    traits = len(LEVELS[0][1])
    looser = (
        "" if len(real.matched) == traits else
        f" Fewer than {MIN_WALLETS} wallets match you on all {traits} traits, so the match is looser: {real.level}."
    )
    inside = real.low <= real.yours <= real.high
    return (
        f"{platform.name}'s public data names the wallet behind every trade, so these are real wallets, not "
        f"simulated ones. {real.wallets:,} wallets with at least {MIN_SETTLED_FILLS} settled trades trade like you: "
        f"{match_in_words(real.matched)}.{looser} The middle wallet had about {real.median_fills:,} settled trades. "
        "Each wallet is counted the way Tally counts your history, with every fill held until its market settled and "
        f"fees taken off (today's schedule on every trade), and compared as a return on the money staked. The middle wallet returned "
        f"{signed_percent(real.typical)}, nine in ten ended between {signed_percent(real.low)} and "
        f"{signed_percent(real.high)}, and {real.profitable_pct:.0f}% made a profit after fees. Your return, "
        f"{signed_percent(real.yours)}, was ahead of {share_of_traders(real.ahead_of_pct)} of them and is "
        f"{'inside' if inside else 'outside'} that range. A wallet is not always one person, a trader who sells "
        "before a market settles is only approximated, and how a wallet did in the past does not say how any "
        "trader will do next."
    )


def _against(comparison: Comparison) -> str:
    inside = comparison.low <= comparison.yours <= comparison.high
    return (
        f"The middle one ended with {_profit_or_loss(comparison.typical)} after fees, and nine in ten ended "
        f"between {signed_money(comparison.low)} and {signed_money(comparison.high)}. Your result, "
        f"{_profit_or_loss(comparison.yours)}, was ahead of {share_of_traders(comparison.ahead_of_pct)} of them "
        f"and is {'inside' if inside else 'outside'} that range."
    )


def as_text(source: str, audit: Audit, paragraphs: list[tuple[str, str]]) -> str:
    """The audit as a plain text file the user can keep."""
    lines = ["TALLY EDGE AUDIT", source, f"{audit.orders} orders, {money(audit.stake)} staked", ""]
    for heading, paragraph in paragraphs:
        lines += [heading.upper(), paragraph, ""]
    lines += ["WIN RATE MINUS PRICE PAID, BY PRICE BAND (points, before fees)"]
    for row in audit.by_band.itertuples():
        if row.trades == 0:
            lines.append(f"  {row.band}: no settled trades")
            continue
        note = "" if row.enough_data else f" (fewer than {MIN_TRADES_PER_BAND} trades: mostly luck)"
        lines.append(
            f"  {row.band}: {row.trades} trades, won {row.win_pct:.1f}% at an average {row.avg_price_cents:.1f}c, "
            f"gap {points(row.excess_return_pp)}, luck range +/- {row.margin_pp:.1f}, "
            f"public data {points(row.benchmark_pp)}{note}"
        )
    groupings = audit.platform.groupings
    for title, table in [(f"BY {groupings[0][1].upper()}", audit.by_league), (f"BY {groupings[1][1].upper()}", audit.by_bet_type)]:
        lines += ["", f"{title} (result after fees, on settled trades)"]
        for row in table.itertuples():
            result = f"{row.trades} settled, result {signed_money(row.profit_after_fees)}" if row.trades else "none settled"
            lines.append(
                f"  {row.group}: {row.orders} trades, {money(row.stake)} staked ({row.stake_pct:.0f}% of stake), "
                f"{money(row.fees)} fees, {result}"
            )
    lines += ["", audit.platform.disclaimer]
    return "\n".join(lines) + "\n"
