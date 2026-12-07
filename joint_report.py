"""Plain-language wording for a Joint Markets audit: the scorecard, the paragraphs and the text download.

Every sentence describes trades that already happened. Nothing here says what to buy, sell or change.
"""
import pandas as pd

from audit import MIN_TRADES_PER_BAND
from joint import Joint
from joint_events import OPPOSITE, SAME, UNCLEAR
from report import _profit_or_loss, money, points, risk_summary, signed_money
from risk import Risk

# A platform-and-topic pair needs this many settled trades before it is called the best or worst place.
MIN_ARENA_TRADES = 10
# A return this close to zero reads as break-even.
EVEN_RETURN_PCT = 0.5


def settled_arenas(joint: Joint) -> pd.DataFrame:
    return joint.by_arena[joint.by_arena["settled"] >= MIN_ARENA_TRADES]


def best_and_worst(joint: Joint) -> tuple[pd.Series | None, pd.Series | None]:
    """The platform-and-topic pairs with the most and the least profit after fees (None if fewer than two pairs qualify)."""
    arenas = settled_arenas(joint)
    if len(arenas) < 2:
        return None, None
    return arenas.loc[arenas["profit_after_fees"].idxmax()], arenas.loc[arenas["profit_after_fees"].idxmin()]


def _result(joint: Joint) -> tuple[str, str]:
    if joint.settled_orders == 0:
        return "Nothing settled yet", "None of these trades are in markets that have settled."
    ret = 100 * joint.profit_after_fees / joint.settled_stake
    reading = "About even" if abs(ret) < EVEN_RETURN_PCT else "Ahead" if ret > 0 else "Behind"
    return reading, (
        f"{signed_money(joint.profit_after_fees)} after fees on {money(joint.settled_stake)} staked "
        f"({ret:+.1f}%), over {joint.settled_orders} settled trades."
    )


def _price_reading(joint: Joint) -> tuple[str, str]:
    overall = joint.overall
    settled = int(overall["trades"])
    if settled == 0:
        return "Nothing settled yet", "No settled trades to compare with the prices paid."
    detail = (
        f"Won {overall['win_pct']:.1f}% at an average {overall['avg_price_cents']:.1f} cents: {points(overall['excess_return_pp'])} "
        f"points against price (luck range +/- {overall['margin_pp']:.1f}; public data {points(overall['benchmark_pp'])})."
    )
    if settled < MIN_TRADES_PER_BAND:
        return "Too few trades to say", detail
    gap = overall["excess_return_pp"] - overall["benchmark_pp"]
    if abs(gap) <= overall["margin_pp"]:
        return "In line with the public data (within luck)", detail
    return ("Above the public data" if gap > 0 else "Below the public data"), detail


def _fees(joint: Joint) -> tuple[str, str]:
    detail = f"{money(joint.fees)} in fees on {money(joint.stake)} staked."
    if joint.profit_before_fees > 0 and joint.settled_fees > 0:
        detail += f" Fees took {100 * joint.settled_fees / joint.profit_before_fees:.0f}% of the profit before fees."
    elif joint.settled_orders:
        detail += " The settled trades were behind before fees, so fees added to the loss."
    return f"{joint.fees_pct_of_stake:.2f}% of stake", detail


def _fills(joint: Joint) -> tuple[str, str]:
    taker = joint.taker_pct_of_orders
    reading = "Mostly fills right away" if taker >= 67 else "Mostly resting orders" if taker <= 33 else "A mix of both"
    detail = f"{taker:.0f}% of all orders filled right away"
    if len(joint.by_platform) == 2:
        detail += ": " + ", ".join(f"{row.platform} {row.taker_pct:.0f}%" for row in joint.by_platform.itertuples())
    return reading, detail + "."


def _ups_and_downs(risk: Risk | None) -> tuple[str, str]:
    if risk is None:
        return "Nothing settled yet", "No settled trades to build a slump or a streak from."
    return f"Deepest slump {money(risk.deepest)}", (
        f"{risk.deepest_pct:.1f}% of the money staked. Longest losing streak: {risk.longest_losing} "
        f"trade{'' if risk.longest_losing == 1 else 's'}, costing {money(-risk.longest_losing_cost)}."
    )


def _spread(joint: Joint) -> tuple[str, str]:
    by_platform = joint.by_platform.set_index("platform")["stake"]
    top = joint.by_topic.iloc[0]
    reading = f"{top['stake_pct']:.0f}% in {top['group']}"
    detail = ", ".join(f"{money(stake)} on {name} ({100 * stake / joint.stake:.0f}%)" for name, stake in by_platform.items())
    return reading, f"Stake: {detail}. The topic with the most stake was {top['group']}."


def joint_headline(joint: Joint) -> list[tuple[str, str, str]]:
    """The four numbers at the top of a joint audit, each as (label, number, short note)."""
    overall = joint.overall
    taker_orders = round(joint.orders * joint.taker_pct_of_orders / 100)
    if overall["trades"] > 0:
        gap, gap_note = f"{points(overall['excess_return_pp'])} pts", f"luck range: +/- {overall['margin_pp']:.1f} pts"
    else:
        gap, gap_note = "n/a", "no settled trades yet"
    return [
        ("Fees paid", money(joint.fees), f"{joint.fees_pct_of_stake:.2f}% of the {money(joint.stake)} staked"),
        ("Filled right away", f"{joint.taker_pct_of_orders:.0f}%", f"{taker_orders} of {joint.orders} orders were taker orders"),
        ("Stake in longshots", f"{joint.longshot_pct_of_stake:.0f}%", "contracts priced under 15 cents"),
        ("Win rate minus price", gap, gap_note),
    ]


def scorecard(joint: Joint, risk: Risk | None) -> list[tuple[str, str, str]]:
    """(measure, reading, detail) rows: where the whole history stands, in words. It describes the past only."""
    rows = [
        ("Result after fees", *_result(joint)),
        ("Prices against the public data", *_price_reading(joint)),
        ("Fee drag", *_fees(joint)),
        ("How orders fill", *_fills(joint)),
        ("Ups and downs", *_ups_and_downs(risk)),
        ("Where the stake went", *_spread(joint)),
    ]
    best, worst = best_and_worst(joint)
    if best is not None:
        rows.append(("Strongest place so far", best["group"], f"{signed_money(best['profit_after_fees'])} after fees over {best['settled']} settled trades."))
        rows.append(("Weakest place so far", worst["group"], f"{signed_money(worst['profit_after_fees'])} after fees over {worst['settled']} settled trades."))
    return rows


def match_summary(joint: Joint) -> str:
    matches = joint.matches
    if len(joint.audits) < 2:
        return "Only one platform was uploaded, so there are no events to set side by side."
    if matches.empty:
        return (
            "No event in these two histories was traded on both platforms (Tally matches game winners by league, date and "
            "teams, and other markets by similar wording)."
        )
    count = lambda stance: int((matches["stance"] == stance).sum())
    text = (
        f"{len(matches)} event{'' if len(matches) == 1 else 's'} {'was' if len(matches) == 1 else 'were'} traded on both "
        f"platforms: {count(SAME)} on the same side, {count(OPPOSITE)} on opposite sides"
        + (f" and {count(UNCLEAR)} where the side could not be read" if count(UNCLEAR) else "")
        + "."
    )
    same = matches[matches["stance"] == SAME]
    if len(same):
        gap = same["price_gap"].mean()
        text += (
            f" In the same-side events, the average price paid for the same outcome was {abs(gap):.1f} cents "
            f"{'lower' if gap < 0 else 'higher'} on Kalshi than on Polymarket"
            if abs(gap) >= 0.05 else " In the same-side events, the average price paid for the same outcome was the same on both"
        ) + "."
    profit = matches["combined_profit"].sum(min_count=1)
    if pd.notna(profit):
        text += f" Together those events ended with {_profit_or_loss(profit)} after fees."
    return text


def joint_summary(joint: Joint, risk: Risk | None) -> list[tuple[str, str]]:
    """The plain-words paragraphs of the Explanation tab and the text download."""
    both = len(joint.audits) == 2
    sources = " and ".join(audit.platform.name for audit in joint.audits.values())
    paragraphs = [(
        "Overall",
        f"These histories hold {joint.orders} orders on {sources}, with {money(joint.stake)} staked and {money(joint.fees)} paid "
        f"in fees ({joint.fees_pct_of_stake:.2f}% of the stake). "
        + (
            "None of the trades are in markets that have settled, so there is no profit or loss yet."
            if joint.settled_orders == 0 else
            f"The {joint.settled_orders} settled trades cost {money(joint.settled_stake)} and paid back {money(joint.payout)}: "
            f"{_profit_or_loss(joint.profit_before_fees)} before fees and {_profit_or_loss(joint.profit_after_fees)} after the "
            f"{money(joint.settled_fees)} in fees."
        ),
    )]
    if joint.settled_orders:
        reading, detail = _price_reading(joint)
        paragraphs.append(("Prices against the public data", f"{reading}. {detail} Each platform is compared with its own public data."))
    if both:
        rows = joint.by_platform.set_index("platform")
        ahead = rows["return_pct"].dropna()
        text = "; ".join(
            f"{name}: {money(row['stake'])} staked, {money(row['fees'])} in fees ({row['fees_pct_of_stake']:.2f}% of stake), "
            f"{row['taker_pct']:.0f}% filled right away, result after fees "
            + (signed_money(row["profit_after_fees"]) if row["settled"] else "none settled")
            for name, row in rows.iterrows()
        )
        text += "."
        if len(ahead) == 2 and ahead.iloc[0] != ahead.iloc[1]:
            top, bottom = ahead.idxmax(), ahead.idxmin()
            text += (
                f" Return on stake after fees was higher on {top} ({ahead[top]:+.1f}%) than on {bottom} ({ahead[bottom]:+.1f}%). "
                "Fees follow each platform's own schedule, so the two are not charged the same way."
            )
        paragraphs.append(("Platform by platform", text))
    topics = joint.by_topic
    paragraphs.append((
        "Topics",
        "The stake went to "
        + ", ".join(f"{row.group} ({row.stake_pct:.0f}%)" for row in topics.itertuples())
        + ". Both platforms' markets are sorted into the same few topics, by league for Kalshi sports and by keywords "
        "in the title for everything else, so a topic can be wrong for a market with an unusual name.",
    ))
    best, worst = best_and_worst(joint)
    if best is not None:
        paragraphs.append((
            "Strongest and weakest places",
            f"Counting only a platform-and-topic pair with at least {MIN_ARENA_TRADES} settled trades, the strongest result after fees was "
            f"{best['group']} ({signed_money(best['profit_after_fees'])}) and the weakest was {worst['group']} "
            f"({signed_money(worst['profit_after_fees'])}). A gap between two places can come down to luck.",
        ))
    if both:
        paragraphs.append(("Events traded on both platforms", match_summary(joint)))
    return paragraphs + risk_summary(risk)


def as_joint_text(sources: str, joint: Joint, risk: Risk | None, paragraphs: list[tuple[str, str]]) -> str:
    """The joint audit as a plain text file the user can keep."""
    lines = ["TALLY JOINT MARKETS AUDIT", sources, f"{joint.orders} orders, {money(joint.stake)} staked", ""]
    lines += ["SCORECARD"] + [f"  {measure}: {reading}. {detail}" for measure, reading, detail in scorecard(joint, risk)] + [""]
    for heading, paragraph in paragraphs:
        lines += [heading.upper(), paragraph, ""]
    lines += ["BY PLATFORM"]
    for row in joint.by_platform.itertuples():
        lines.append(
            f"  {row.platform}: {row.orders} orders, {money(row.stake)} staked, {money(row.fees)} fees, "
            f"{money(row.profit_after_fees)} after fees on {row.settled} settled trades"
        )
    lines += ["", "BY TOPIC (result after fees, on settled trades)"]
    for row in joint.by_topic.itertuples():
        result = f"{row.trades} settled, result {signed_money(row.profit_after_fees)}" if row.trades else "none settled"
        lines.append(f"  {row.group}: {row.orders} trades, {money(row.stake)} staked ({row.stake_pct:.0f}% of stake), {money(row.fees)} fees, {result}")
    lines += ["", "Each platform's figures follow its own disclaimer:"]
    lines += [f"{audit.platform.name}: {audit.platform.disclaimer}" for audit in joint.audits.values()]
    return "\n".join(lines) + "\n"

