"""The short explanations under each Rule Lab chart. They are written from the rule's own result, so they change as the rule does.

Every sentence describes the past. Nothing here says what to buy or sell.
"""
import pandas as pd

from rule_lab import MIN_MARKETS, STAKE, RuleResult
from report import money, signed_money


def _percent(value: float) -> str:
    return f"{value:+.1f}%"


def _day(stamp) -> str:
    return f"{stamp:%b} {stamp.day}, {stamp.year}"


def profit_caption(result: RuleResult) -> str:
    """Under the running-profit chart: what the two lines are, where they ended, the high and low points, and the two halves."""
    daily = result.ledger.assign(day=result.ledger["trade_time"].dt.normalize()).groupby("day")[
        ["profit_before_fees", "profit_after_fees"]
    ].sum().cumsum()
    after = daily["profit_after_fees"]
    high_day, low_day = after.idxmax(), after.idxmin()
    fees_gap = result.profit_before - result.profit_after
    text = (
        f"The blue line is the running total after fees of putting ${STAKE:,.0f} on each of the {result.markets:,} markets this rule entered, "
        f"added up one day at a time; the grey line is the same before fees, so the gap between them ({money(fees_gap)} at the end) is what fees took. "
        f"It ended at {signed_money(result.profit_after)}"
    )
    if after.max() > max(result.profit_after, 0) and after.min() < min(result.profit_after, 0):
        text += f", after a high of {signed_money(after.max())} on {_day(high_day)} and a low of {signed_money(after.min())} on {_day(low_day)}."
    elif after.max() > max(result.profit_after, 0):
        text += f", down from a high of {signed_money(after.max())} on {_day(high_day)}."
    elif after.min() < min(result.profit_after, 0):
        text += f", up from a low of {signed_money(after.min())} on {_day(low_day)}."
    else:
        text += "."
    text += (
        f" The earlier half of the markets returned {_percent(result.first_half)} after fees and the later half {_percent(result.second_half)}."
    )
    if (result.first_half > 0) != (result.second_half > 0):
        text += " A rule that worked in one half and not the other is a warning that it may not be steady."
    elif result.first_half > 0:
        text += " Making money in both halves is what a steady rule looks like, though it does not show the rule will keep working."
    else:
        text += " It lost money in both halves."
    return text


def risk_caption(result: RuleResult) -> str:
    """Under the slump chart: what the chart measures and how deep this rule's worst slump ran."""
    risk = result.risk
    if risk is None:
        return ""
    worst = risk.curve.loc[risk.curve["slump"].idxmax()]
    text = (
        "The chart shows how far below its own highest point the running total sat after each market. Zero means a new high; "
        f"the lower the line goes, the deeper the slump. For this rule the deepest point was {money(risk.deepest)} below the high "
        f"({risk.deepest_pct:.1f}% of all the money staked), reached on {_day(worst['trade_time'])}. "
        f"The longest run of losing markets in a row was {risk.longest_losing:,}."
    )
    if risk.shuffled_slump is not None:
        low, _, high = risk.shuffled_slump
        text += (
            f" Shuffling the same markets into random order gives a deepest slump of {money(low)} to {money(high)} in 9 shuffles out of 10, "
            "so a slump in that range comes from the order alone."
        )
    return text


def slice_caption(result: RuleResult, table: pd.DataFrame, label: str, what: str) -> str:
    """Under one bar chart of results by slice. `what` completes the sentence: 'the markets in each {what}'."""
    rows = table.copy()
    big = rows[rows["markets"] >= MIN_MARKETS]
    text = (
        f"Each bar is this rule's profit after fees, as a % of the money staked, for the markets in each {what}. "
        "Bars to the right of zero (green) made money and bars to the left (red) lost it."
    )
    if len(rows) > 12:
        text += " Only the 12 with the most money staked are drawn."
    if len(big) == 0:
        return text + f" No {label.lower()} has {MIN_MARKETS} markets, so none is large enough to read."
    best, worst = big.loc[big["roi_after"].idxmax()], big.loc[big["roi_after"].idxmin()]
    if len(big) == 1:
        text += f" Only {best[label]} has enough markets to read ({int(best['markets']):,} markets, {_percent(best['roi_after'])})."
    else:
        text += (
            f" The best was {best[label]} at {_percent(best['roi_after'])} ({int(best['markets']):,} markets) and the worst "
            f"{worst[label]} at {_percent(worst['roi_after'])} ({int(worst['markets']):,})."
        )
        if (big["roi_after"] > 0).all():
            text += " Every one of them made money, which is what a rule that holds up looks like."
        elif (big["roi_after"] <= 0).all():
            text += " Every one of them lost money."
        else:
            text += " Some made money and some lost, so the overall result comes from part of the markets, not all of them."
    small = len(rows) - len(big)
    if small:
        text += f" {small} {'has' if small == 1 else 'have'} fewer than {MIN_MARKETS} markets, too few to trust."
    return text
