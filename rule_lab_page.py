"""The Rule Lab tool: describe a trading rule, and see what it would have made on every settled Kalshi or Polymarket market in the
public data. All of it describes the past. Nothing here says what to buy or sell."""
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

import rule_lab
from charts import profit_chart, slump_chart
from report import money, signed_money
from rule_lab import (
    ALL_MARKETS, BET_TYPE, ENTRY_KNOWN_IN_ADVANCE, ENTRY_POINTS, KALSHI, LEAGUE, MIN_MARKETS, POLYMARKET, SPORTS, STAKE, TOPIC_KINDS,
    Rule, RuleResult,
)
from rule_lab_charts import roi_chart
from rule_lab_words import profit_caption, risk_caption, slice_caption

DATA = Path(__file__).parent / "data"
FILES = {KALSHI: "rulelab_kalshi.parquet", POLYMARKET: "rulelab_polymarket.parquet"}
NAMES = {KALSHI: "Kalshi", POLYMARKET: "Polymarket"}
CHART_CONFIG = {"displayModeBar": False}
MARKET_SIZES = {100: "$100 or more", 1_000: "$1,000 or more", 10_000: "$10,000 or more", 100_000: "$100,000 or more"}
TABS = ["Profit over time", "Risk", "Where it worked", "The trades", "How it works"]
SOURCES = {
    KALSHI: "Kalshi figures come from Jonathan Becker's public dataset (July 2021 to November 25, 2025); fees are worked out from "
            "Kalshi's fee schedule (effective July 7, 2026) and applied to every market whatever its date. Tally is not affiliated with Kalshi.",
    POLYMARKET: "Polymarket figures come from Jonathan Becker's public dataset (March 2023 to January 2026), for markets that settled cleanly "
                "to one of two outcomes; a market's kind is guessed from its title, so some are sorted wrongly. Fees are worked out from "
                "Polymarket's published fee schedule (takers only, at a rate that depends on the kind of market) and applied to every market "
                "whatever its date, although most older Polymarket trades were fee-free. Tally is not affiliated with Polymarket.",
}
DISCLAIMER = (
    "Tally describes trading that already happened. It is not investment, trading, legal or tax advice, and it does not "
    "recommend any trade or any rule. A rule that would have made money in the past may lose money in the future, and the "
    "tests here cannot tell a real edge from a lucky one with certainty. Tally is a class prototype. "
)
# Examples to start from, for each platform: name -> the rule's settings, as the page's widgets hold them.
EXAMPLES = {
    KALSHI: {
        "Heavy favorites right after a market opens": dict(entry="open", side="favorite", price=(85, 99), kind=ALL_MARKETS),
        "Longshots right after a market opens": dict(entry="open", side="underdog", price=(1, 15), kind=ALL_MARKETS),
        "NFL favorites right after a market opens": dict(entry="open", side="favorite", price=(1, 99), kind=LEAGUE, topic="NFL"),
        "Sports favorites an hour before the last trade": dict(entry="end1", side="favorite", price=(85, 95), kind=SPORTS),
    },
    POLYMARKET: {
        "Heavy favorites right after a market opens": dict(entry="open", side="favorite", price=(85, 99), kind=ALL_MARKETS),
        "Longshots right after a market opens": dict(entry="open", side="underdog", price=(1, 15), kind=ALL_MARKETS),
        "Sports favorites right after a market opens": dict(entry="open", side="favorite", price=(1, 99), kind=SPORTS),
        "Election favorites a day before the last trade": dict(entry="end24", side="favorite", price=(1, 99), kind=LEAGUE, topic="Politics - elections"),
    },
}
DEFAULTS = dict(entry="open", side="favorite", price=(1, 99), fee="taker", kind=ALL_MARKETS, topic=None, size=1_000, fill=True)


def markdown(text: str) -> str:
    return text.replace("$", "\\$")


def side_names(platform: str) -> dict:
    first, second = ("Yes", "No") if platform == KALSHI else ("The first-listed outcome", "The second-listed outcome")
    return {
        "yes": first, "no": second,
        "favorite": "The favorite (whichever side costs more than 50 cents)",
        "underdog": "The underdog (whichever side costs less than 50 cents)",
    }


def fee_names(platform: str) -> dict:
    maker = "Resting order (maker fee, where Kalshi charges one)" if platform == KALSHI else "Resting order (makers pay nothing on Polymarket)"
    return {"taker": "Order fills right away (taker fee)", "maker": maker, "none": "No fee"}


def kind_names(platform: str) -> dict:
    return TOPIC_KINDS | {LEAGUE: "One league" if platform == KALSHI else "One topic"}


@st.cache_resource
def load_markets(platform: str) -> pd.DataFrame:
    return rule_lab.load_markets(DATA / FILES[platform], platform)


@st.cache_data(max_entries=30, show_spinner=False)
def test_rule(rule: Rule) -> RuleResult | None:
    return rule_lab.rule_report(load_markets(rule.platform), rule)


def date_limits(markets: pd.DataFrame) -> tuple[date, date]:
    return markets["first_time"].min().date(), markets["first_time"].max().date()


def use_example() -> None:
    examples = EXAMPLES[st.session_state["rl_platform"]]
    name = st.session_state["rl_example"]
    if name in examples:
        for key, value in (DEFAULTS | examples[name]).items():
            st.session_state[f"rl_{key}"] = value
    st.session_state["rl_tested"] = None


def change_platform() -> None:
    """Every choice that depends on the platform goes back to its start."""
    for key, value in DEFAULTS.items():
        st.session_state[f"rl_{key}"] = value
    st.session_state["rl_dates"] = date_limits(load_markets(st.session_state["rl_platform"]))
    st.session_state["rl_example"] = "Build my own"
    st.session_state["rl_tested"] = None


def rule_from_widgets(low_date: date, high_date: date) -> Rule:
    start, end = st.session_state["rl_dates"] if len(st.session_state["rl_dates"]) == 2 else (low_date, high_date)
    kind = st.session_state["rl_kind"]
    return Rule(
        entry=st.session_state["rl_entry"], side=st.session_state["rl_side"], price_min=st.session_state["rl_price"][0],
        price_max=st.session_state["rl_price"][1], topic_kind=kind, topic=st.session_state.get("rl_topic") if kind in (LEAGUE, BET_TYPE) else None,
        start=start if start > low_date else None, end=end if end < high_date else None, fillable=st.session_state["rl_fill"],
        min_market_dollars=st.session_state["rl_size"], fee=st.session_state["rl_fee"], platform=st.session_state["rl_platform"],
    )


def rule_form(markets: pd.DataFrame, platform: str) -> Rule | None:
    """The rule's settings. Returns the rule when 'Test this rule' is pressed."""
    low_date, high_date = date_limits(markets)
    choices = rule_lab.topic_choices(markets)
    sides, fees, kinds = side_names(platform), fee_names(platform), kind_names(platform)

    st.selectbox("Start from an example", ["Build my own"] + list(EXAMPLES[platform]), key="rl_example", on_change=use_example)
    one, two = st.columns(2)
    one.selectbox("Enter", list(ENTRY_POINTS), format_func=lambda key: ENTRY_POINTS[key], key="rl_entry",
                  help="The moment the price is taken. The last two use the time of a market's final trade, which a trader would not know in advance.")
    two.selectbox("Buy", list(sides), format_func=lambda key: sides[key], key="rl_side")
    one, two = st.columns(2)
    one.slider("Only if the side bought costs (cents)", 1, 99, key="rl_price")
    two.selectbox("Fee", list(fees), format_func=lambda key: fees[key], key="rl_fee")
    one, two = st.columns(2)
    one.selectbox("Kind of market", list(kinds), format_func=lambda key: kinds[key], key="rl_kind")
    kind = st.session_state["rl_kind"]
    if kind in (LEAGUE, BET_TYPE):
        names = choices[kind]
        if st.session_state.get("rl_topic") not in names:
            st.session_state["rl_topic"] = names[0]
        two.selectbox("Which one", names, key="rl_topic")
    one, two = st.columns(2)
    one.date_input("Markets that opened between", min_value=low_date, max_value=high_date, key="rl_dates")
    two.selectbox("Market must have traded", list(MARKET_SIZES), format_func=lambda key: MARKET_SIZES[key], key="rl_size")
    st.checkbox(
        f"Only count markets where the entry hour traded enough to fill ${STAKE:,.0f}", key="rl_fill",
        help="A 1 cent price looks wonderful on paper, but ${:,.0f} of it is 10,000 contracts. Turn this off to see how much of a "
             "rule's result comes from prices nobody could buy in size.".format(STAKE),
    )
    if st.button("Test this rule", type="primary"):
        return rule_from_widgets(low_date, high_date)
    return None


def tile_row(tiles: list[tuple[str, str, str]]) -> None:
    for column, (label, value, note) in zip(st.columns(len(tiles)), tiles):
        with column.container(border=True):
            st.metric(label, value)
            st.caption(markdown(note))


def percent(value: float) -> str:
    return f"{value:+.1f}%"


def chance_in_words(chance: float) -> str:
    if chance < 0.001:
        return "under 0.1%"
    return f"{100 * chance:.1f}%" if chance < 0.1 else f"{100 * chance:.0f}%"


def result_tiles(result: RuleResult) -> None:
    low, high = result.luck_range
    tile_row([
        ("Markets entered", f"{result.markets:,}", f"${result.stake:,.0f} staked in all, ${STAKE:,.0f} on each"),
        ("Profit after fees", signed_money(result.profit_after), f"{percent(result.roi_after)} of the money staked. Before fees {percent(result.roi_before)}, fees took {result.fee_drag:.1f}%"),
        ("Won", f"{result.win_rate:.1f}%", f"of the markets. The prices paid averaged {result.avg_price:.1f} cents, which a fair market turns into about that many wins in 100"),
        ("Chance of luck alone", chance_in_words(result.chance_by_luck),
         f"How often a fair market would give a before-fee return this good. Luck alone moves it by about {high:.1f} points either way"),
    ])


def tried_note(rule: Rule) -> None:
    tried = st.session_state.setdefault("rl_tries", [])
    if rule not in tried:
        tried.append(rule)
    if len(tried) >= 2:
        st.caption(
            f"You have tested {len(tried)} rules this visit. If every one were useless, the chance that at least one looks "
            f"good by luck at the 1-in-20 level is {100 * rule_lab.lucky_find_chance(len(tried)):.0f}%. The more rules tried, the less a single good-looking one proves."
        )


def profit_over_time(result: RuleResult) -> None:
    daily = result.ledger.assign(day=result.ledger["trade_time"].dt.normalize()).groupby("day").agg(
        profit_before_fees=("profit_before_fees", "sum"), profit_after_fees=("profit_after_fees", "sum"), fee=("fee", "sum"),
    ).reset_index().rename(columns={"day": "trade_time"}).assign(outcome="won")
    st.plotly_chart(profit_chart(daily), theme=None, width="stretch", config=CHART_CONFIG)
    st.caption(markdown(profit_caption(result)))


def risk_tab(result: RuleResult) -> None:
    risk = result.risk
    if risk is None:
        st.info("Too few markets for a risk report.")
        return
    tile_row([
        ("Deepest slump", money(risk.deepest), f"{risk.deepest_pct:.1f}% of the money staked"),
        ("Longest losing streak", f"{risk.longest_losing:,} markets", f"costing {money(-risk.longest_losing_cost)}"),
        ("Worst day", signed_money(risk.worst_day), f"{risk.worst_day_date:%b} {risk.worst_day_date.day}, {risk.worst_day_date.year}. Best day {signed_money(risk.best_day)}"),
        ("Winners against losers", "no losses" if risk.profit_factor is None else f"{risk.profit_factor:.2f}", "dollars won for every dollar lost, after fees"),
    ])
    curve = risk.curve
    if len(curve) > 3000:
        curve = curve.iloc[:: -(-len(curve) // 3000)]
    st.plotly_chart(slump_chart(curve), theme=None, width="stretch", config=CHART_CONFIG)
    st.caption(markdown(risk_caption(result)))


def where_it_worked(result: RuleResult) -> None:
    st.caption("The same rule cut four ways. A result that holds in every slice is more believable than one that comes from a single slice.")
    group = result.group_label
    for title, table, label, what in [
        ("By how much traded in the market", result.by_size, "Market size", "size of market (dollars traded in it over its life)"),
        ("By price paid", result.by_band, "Price paid", "price band the side was bought in"),
        (f"By {group.lower()}", result.by_group, group, group.lower()),
        ("By year the market opened", result.by_year, "Year", "year the market opened"),
    ]:
        st.markdown(f"**{title}**")
        st.plotly_chart(roi_chart(table.head(12), label), theme=None, width="stretch", config=CHART_CONFIG)
        st.caption(markdown(slice_caption(result, table, label, what)))
        with st.expander("See the table"):
            shown = table.rename(columns={"markets": "Markets", "stake": "Staked ($)", "profit_after": "Profit after fees ($)", "win_rate": "Won (%)", "roi_after": "Return (%)"})
            st.dataframe(shown, hide_index=True, width="stretch")


def the_trades(result: RuleResult) -> None:
    ledger = result.ledger[["trade_time", "ticker", "side", "price_cents", "contracts", "stake", "outcome", "fee", "profit_after_fees"]]
    st.caption(f"The first 500 of {len(ledger):,} markets entered, oldest first. The download has all of them.")
    st.dataframe(ledger.head(500), hide_index=True, width="stretch")
    st.download_button("Download every trade (CSV)", ledger.to_csv(index=False), file_name="rule_lab_trades.csv", mime="text/csv")


def how_it_works() -> None:
    st.markdown(
        """
**What the Rule Lab does.** It takes your rule and replays it over every Kalshi or Polymarket market that settled in the public data and
traded at least $100 (Kalshi combo markets and Polymarket markets with more than two outcomes are left out). For each market the rule
matches it puts a flat $100 on the side you chose at the price of the entry point, holds to settlement, and takes the platform's fee.

**Entry points.** The price is the volume-weighted average of the trades in one hour: the first hour a market traded, one day or
one week in, or the hour that ended one day or one hour before the market's last trade. The first three could be known in advance.
The last two use the market's final trade time, which nobody knows beforehand, so treat them as a look at how prices behave
late in a market, not as something to repeat. Many markets are over within a day, so "one week after" has few of them.

**Sides.** On Kalshi a market has a Yes and a No side. On Polymarket the two outcomes are named in the market (Yes and No, or two
teams or candidates), and "first-listed" is the one the market lists first. "Favorite" and "underdog" are the same on both: the side
that costs more or less than 50 cents.

**Could it be bought?** The "enough traded to fill" box keeps a market only if the entry hour traded at least as many contracts as
your stake buys. Without it, 1 cent prices dominate: a stake there is 10,000 contracts, far more than traded.

**Luck.** The test assumes the market is fair, so a side priced at 40 cents wins 40% of the time, and works out how much a
rule with these exact trades could still win or lose by chance. "Chance of luck alone" is how often a fair market would do at
least as well before fees. It is not the chance the rule works in future. Testing many rules makes a lucky one likely, so the
page counts the rules you tried.

**Limits.** One flat stake in every market, no effect of your own order on the price, no waiting for a fill, thin markets with wide
spreads, and the same fee schedule for every year. Polymarket times come from block numbers (about 2.1 seconds each). Markets in one
event (two teams of one game) are counted separately. Past results do not predict future ones. This is a look back, not advice.
"""
    )


def show_rule_lab() -> None:
    st.subheader("Rule Lab")
    st.write(
        "Describe a trading rule and see what it would have made on every settled Kalshi or Polymarket market in the public data: the "
        "profit after fees, the worst slump, and how much luck alone could explain."
    )
    link_platform = {"kalshi": KALSHI, "polymarket": POLYMARKET}.get(st.query_params.get("platform", ""))
    if "rl_platform" not in st.session_state:
        st.session_state["rl_platform"] = link_platform or KALSHI
        change_platform()
    st.radio("Platform", [KALSHI, POLYMARKET], format_func=NAMES.get, horizontal=True, key="rl_platform", on_change=change_platform)
    platform = st.session_state["rl_platform"]
    markets = load_markets(platform)
    # A link ending in ?tool=rules&example=2 opens with that example already tested.
    link = st.query_params.get("example")
    if link in [str(n) for n in range(1, len(EXAMPLES[platform]) + 1)] and "rl_linked" not in st.session_state:
        st.session_state["rl_linked"] = True
        st.session_state["rl_example"] = list(EXAMPLES[platform])[int(link) - 1]
        use_example()
        st.session_state["rl_tested"] = rule_from_widgets(*date_limits(markets))
    rule = rule_form(markets, platform)
    if rule is not None:
        st.session_state["rl_tested"] = rule
    tested = st.session_state.get("rl_tested")
    if tested is None:
        st.info("Pick a rule above, or start from an example, and press Test this rule.")
    else:
        with st.spinner("Replaying the rule over the markets..."):
            result = test_rule(tested)
        st.markdown(f"**The rule:** {markdown(rule_lab.describe(tested))}")
        if result is None:
            st.warning("No market matched this rule. Widen the price range or the dates, or turn the fill test off.")
        else:
            result_tiles(result)
            st.markdown(f"**{markdown(rule_lab.verdict(result))}**")
            if not ENTRY_KNOWN_IN_ADVANCE[tested.entry]:
                st.caption("This entry point uses the time of each market's last trade, which a trader could not have known in advance.")
            tried_note(tested)
            profit_tab, risk_panel, worked_tab, trades_tab, method_tab = st.tabs(TABS)
            with profit_tab:
                profit_over_time(result)
            with risk_panel:
                risk_tab(result)
            with worked_tab:
                where_it_worked(result)
            with trades_tab:
                the_trades(result)
            with method_tab:
                how_it_works()
    st.divider()
    st.caption(markdown(DISCLAIMER + SOURCES[platform]))
