"""Tally: the web app. Start it with `streamlit run app.py` (or double-click "Run Tally.bat")."""
from pathlib import Path

import pandas as pd
import streamlit as st

from audit import LONGSHOT_BELOW_CENTS, MIN_TRADES_PER_BAND, Audit, run_audit
from audit_widgets import (
    BAND_TABLE_DECIMALS, BREAKDOWN_TABLE_DECIMALS, BREAKDOWN_TABLE_DOLLARS, EXAMPLE_FILES, JOINT, RESULT_TILE, TAB_STYLE,
    band_table, breakdown_table, checked_upload, markdown, result_tile_row, risk_and_streaks, tile_row,
)
from charts import band_chart, breakdown_chart, closing_chart, comparison_chart, profit_chart, real_traders_chart, result_colour
from closing import MIN_WINDOW_TRADES, Closing, closing_report, load_closing
from home_page import show_home
from pdf_report import as_pdf
from platforms import KALSHI, PLATFORMS, Platform
from market_info_page import show_market_information
from real_traders import GRID, MIN_SETTLED_FILLS, MIN_WALLETS, RealComparison, compare_with_wallets
from report import (
    ORDER_STYLES, PRICE_RANGES, SEGMENT_NAMES, STAKE_SIZES, as_text, breakdown_summary, headline, match_in_words, money,
    closing_summary, profile_headline, profile_summary, risk_summary, share_of_traders, signed_money, signed_percent, summary,
)
from risk import MIN_TRADES, SHUFFLES, Risk, risk_report
from joint_page import show_joint
from rule_lab_page import show_rule_lab
from sentiment_page import show_sentiment
from trader_profile import Comparison, Profile, compare, describe

DATA = Path(__file__).parent / "data"
HOME = "Home"
EDGE_AUDIT = "Edge Audit"
SENTIMENT = "Reddit Sentiment"
MARKET_INFO = "Market Information"
RULE_LAB = "Rule Lab"
TOOLS = [HOME, EDGE_AUDIT, SENTIMENT, MARKET_INFO, RULE_LAB]
# The public data every audit is compared against comes from the platform (platforms.py). For Kalshi it is sports markets:
# the data files also hold all Kalshi markets, but the two give nearly the same figures, so the app does not offer the choice.
# The parts of the audit, one tab each. The fourth is named after the platform's way of grouping markets.
TABS = [
    "Profit and loss", "Win rate by price", "Trader comparison", "{groups} and bet types", "Risk and streaks", "Price vs close", "Explanation",
]
# label: (group to simulate, who is in it)
COMPARISON_GROUPS = {
    "Traders like you": (
        "similar",
        "{traders:,} simulated traders who each made your {trades} settled trades over again: the same order type, "
        "price, size and fees. Every trade won as often as public trades of that order type at that price did. "
        "Where you sit in this group comes down to which markets you picked and to luck.",
    ),
    "All traders": (
        "everyone",
        "{traders:,} simulated traders who each put the same stakes into the same markets as your {trades} settled "
        "trades, but at the mix of prices and order types found across the public data for {segment}.",
    ),
}
# The simulated traders listed under the comparison chart, from the worst results to the best.
COMPARISON_ROWS = [
    (5, "1 in 20 ended below"), (25, "1 in 4 ended below"), (50, "The middle trader ended at"),
    (75, "1 in 4 ended above"), (95, "1 in 20 ended above"),
]
TRADE_TABLE_DOLLARS = ["Stake ($)", "Fee ($)", "Profit after fees ($)", "Running total ($)"]
TRADE_TABLE_RESULTS = ["Profit after fees ($)", "Running total ($)"]


@st.cache_data
def load_benchmark(platform_key: str) -> pd.DataFrame:
    return pd.read_csv(DATA / PLATFORMS[platform_key].benchmark_file)


@st.cache_data
def load_stake_sizes(platform_key: str) -> pd.DataFrame:
    return pd.read_csv(DATA / PLATFORMS[platform_key].stake_file)


@st.cache_data
def load_traders(platform_key: str) -> pd.DataFrame:
    return pd.read_csv(DATA / PLATFORMS[platform_key].traders_file)


@st.cache_data(show_spinner="Simulating traders to compare with...")
def simulated_traders(ledger: pd.DataFrame, group: str, platform_key: str) -> Comparison | None:
    platform = PLATFORMS[platform_key]
    return compare(ledger, load_benchmark(platform_key), platform.segment, group, platform=platform)


@st.cache_data(show_spinner="Looking up closing prices...")
def price_against_close(ledger: pd.DataFrame, platform_key: str) -> Closing | None:
    platform = PLATFORMS[platform_key]
    closing = load_closing(DATA / platform.closing_file, ledger["ticker"], kalshi_style=platform.key == "kalshi")
    benchmark = pd.read_csv(DATA / platform.closing_benchmark_file)
    return closing_report(ledger, closing, benchmark, platform.segment)


def choose_platform() -> Platform | None:
    """The switch at the top of the page: Kalshi, Polymarket or Joint Markets (None). Everything below reads what it picks."""
    names = {platform.name: platform for platform in PLATFORMS.values()}
    choice = st.segmented_control("Platform", [*names, JOINT], default=KALSHI.name, key="platform", label_visibility="collapsed")
    return None if choice == JOINT else names.get(choice, KALSHI)


def choose_trades(platform: Platform) -> tuple[pd.DataFrame | None, str]:
    """The upload box. Returns the trades to audit and where they came from."""
    st.subheader("1. Choose a trade history")
    uploaded = st.file_uploader("Upload your trade history (a CSV file)", type="csv", key=f"upload_{platform.key}")
    with st.expander("What the file needs"):
        st.write(f"One row per filled order, with these {len(platform.columns)} columns:")
        st.dataframe(
            pd.DataFrame({"Column": list(platform.columns), "What goes in it": list(platform.columns.values())}),
            hide_index=True, width="stretch",
        )
        st.download_button(
            "Download an example file", (DATA / EXAMPLE_FILES[platform.key]).read_bytes(),
            file_name=f"tally_example_{platform.key}.csv", mime="text/csv",
        )
    if uploaded is None:
        return None, ""
    trades = checked_upload(uploaded, platform)
    if trades is None:
        return None, ""
    return trades, f"Uploaded file: {uploaded.name}"


def profit_and_loss(audit: Audit) -> None:
    if audit.settled_orders == 0:
        st.info("None of these trades are in markets that have settled, so there is no profit or loss to show yet.")
        return
    waiting = audit.orders - audit.settled_orders
    st.caption(
        f"Counts the {audit.settled_orders} trades in markets that have settled. A winning contract pays one dollar."
        + (f" Trades in markets that have not settled are left out ({waiting} here)." if waiting else "")
    )
    result_tile_row([
        ("Before fees", audit.profit_before_fees, signed_money(audit.profit_before_fees),
         f"{money(audit.settled_stake)} staked, {money(audit.payout)} paid back"),
        ("After fees", audit.profit_after_fees, signed_money(audit.profit_after_fees),
         f"after {money(audit.settled_fees)} in fees"),
        ("Return on stake, after fees", audit.profit_after_fees,
         f"{100 * audit.profit_after_fees / audit.settled_stake:+.1f}%", "profit or loss for every 100 dollars staked"),
    ])
    st.caption(
        "Running total over time, counting each trade on the day the order filled. "
        "The gap between the two lines is what fees took. Point at the chart to see the amounts on any day."
    )
    st.plotly_chart(profit_chart(audit.ledger), theme=None, width="stretch", config={"displayModeBar": False})
    with st.expander("See every trade"):
        st.dataframe(
            trade_table(audit.ledger).style.map(lambda amount: f"color: {result_colour(amount)}", TRADE_TABLE_RESULTS),
            hide_index=True, width="stretch",
            column_config={name: st.column_config.NumberColumn(format="%.2f") for name in TRADE_TABLE_DOLLARS},
        )


def win_rate_by_price(audit: Audit) -> None:
    st.markdown("#### Win rate minus price paid, by price band")
    st.caption(
        "A dot above zero means those trades won more often than their price implied; below zero, less often. "
        "The line through each dot is how far luck alone could move it. All figures are before fees."
    )
    if audit.overall["trades"] == 0:
        st.info("None of these trades are in markets that have settled, so there is nothing to chart yet.")
        return
    st.caption(
        "(Double-click an item in the legend below to show it on its own. Double-click it again to bring the others back.)"
    )
    st.plotly_chart(band_chart(audit.by_band), theme=None, width="stretch", config={"displayModeBar": False})
    one_decimal = st.column_config.NumberColumn(format="%.1f")
    st.dataframe(
        band_table(audit.by_band), hide_index=True, width="stretch",
        column_config={name: one_decimal for name in BAND_TABLE_DECIMALS},
    )


def trader_profile(profile: Profile, platform: Platform) -> None:
    st.markdown("#### Trader profile")
    st.caption(
        f"What kind of trader this history shows, next to the public {platform.name} data for {SEGMENT_NAMES[platform.segment]}. "
        "It describes past trades only."
    )
    tile_row([
        ("Order style", ORDER_STYLES[profile.order_style][0],
         f"{profile.taker_pct:.0f}% of your orders filled right away. The public data is split 50/50, "
         "because every trade there has one order of each kind."),
        ("Price range", PRICE_RANGES[profile.price_range][0],
         f"Your average price paid was {profile.avg_price_cents:.1f} cents (public data: "
         f"{profile.public_avg_price_cents:.1f}). {profile.longshot_pct:.0f}% of your trades were under "
         f"{LONGSHOT_BELOW_CENTS} cents (public data: {profile.public_longshot_pct:.0f}%)."),
        ("Stake size", STAKE_SIZES[profile.stake_size][0],
         f"Your middle trade staked {money(profile.median_stake)}. A third of the public trades staked less "
         f"than {money(profile.public_small_below)} and a third staked more than {money(profile.public_large_above)}."),
    ])
    st.markdown(markdown(profile_headline(profile)))


def compared_with_similar_traders(audit: Audit) -> tuple[Comparison | None, Comparison | None]:
    """Shows the comparison the user picks and returns both, for the explanation and the download."""
    st.markdown("#### Compared with similar traders")
    platform = audit.platform
    similar, everyone = (simulated_traders(audit.ledger, group, platform.key) for group in ("similar", "everyone"))
    if similar is None:
        st.info("None of these trades are in markets that have settled, so there is no result to compare yet.")
        return None, None
    choice = st.radio("Compare your result with", list(COMPARISON_GROUPS), horizontal=True)
    group, who = COMPARISON_GROUPS[choice]
    comparison = similar if group == "similar" else everyone
    st.caption(
        who.format(traders=comparison.traders, trades=comparison.trades, segment=SEGMENT_NAMES[platform.segment])
        + (
            " The public data does not show who made each trade, so these are simulated traders, not real accounts."
            if platform.traders_file is None else
            " These are simulated traders, not real accounts. The comparison with real wallets is further down."
        )
    )
    result_tile_row([
        ("Your result, after fees", comparison.yours, signed_money(comparison.yours),
         f"on your {comparison.trades} settled trades"),
        ("The middle simulated trader", comparison.typical, signed_money(comparison.typical),
         "half of them ended above this and half below"),
        ("You finished ahead of", 0, share_of_traders(comparison.ahead_of_pct).replace("fewer than", "under").replace("more than", "over"),
         f"of the {comparison.traders:,} simulated traders"),
    ])
    st.caption(markdown(
        "Each bar is the share of simulated traders who ended in that range; the bar at each end also holds the "
        f"few who ended beyond it. The blue line is your result. Nine in ten simulated traders ended between "
        f"{signed_money(comparison.low)} and {signed_money(comparison.high)}. Point at a bar to see its range."
    ))
    st.plotly_chart(comparison_chart(comparison), theme=None, width="stretch", config={"displayModeBar": False})
    with st.expander("See the numbers"):
        st.dataframe(
            comparison_table(comparison).style.map(lambda amount: f"color: {result_colour(amount)}", ["Result after fees ($)"]),
            hide_index=True, width="stretch",
            column_config={"Result after fees ($)": st.column_config.NumberColumn(format="%.2f")},
        )
    return similar, everyone


def compared_with_real_traders(audit: Audit, benchmark: pd.DataFrame, stake_sizes: pd.DataFrame) -> RealComparison | None:
    """Shows where the history sits among real wallets that trade like it. Only on platforms whose public data has them."""
    platform = audit.platform
    if platform.traders_file is None:          # Kalshi's public data has no trader identities, so only simulated traders
        return None
    st.markdown(f"#### Compared with real {platform.name} traders")
    real = compare_with_wallets(audit.ledger, benchmark, stake_sizes, platform.segment, load_traders(platform.key))
    if real is None:
        st.info("None of these trades are in markets that have settled, so there is no result to compare yet.")
        return None
    looser = (
        "" if len(real.matched) == 4 else
        f" Fewer than {MIN_WALLETS} wallets match you on all four traits, so the match is looser: {real.level}."
    )
    st.caption(
        f"{real.wallets:,} real wallets that trade like you: {match_in_words(real.matched)}.{looser} Each made at least "
        f"{MIN_SETTLED_FILLS} settled trades in the public {platform.name} data, and is counted the way Tally counts your "
        f"history: every fill held until its market settled, with {platform.name}'s fees taken off (today's schedule on every trade, as for yours). Wallets are compared "
        "by return, profit after fees as a percentage of the money staked, so a big account and a small one can be "
        f"compared. The middle wallet made about {real.median_fills:,} settled trades."
    )
    result_tile_row([
        ("Your return, after fees", real.yours, signed_percent(real.yours), f"on the money staked in your {real.trades} settled trades"),
        ("The middle real wallet", real.typical, signed_percent(real.typical), f"{real.profitable_pct:.0f}% of these wallets made a profit"),
        ("You finished ahead of", 0, share_of_traders(real.ahead_of_pct).replace("fewer than", "under").replace("more than", "over"),
         f"of the {real.wallets:,} real wallets"),
    ])
    st.caption(
        "The light bar covers nine in ten of the wallets and the darker bar the middle half; the black tick is the middle "
        "wallet. The blue line is your return. Point at a bar to see its range."
    )
    st.plotly_chart(real_traders_chart(real), theme=None, width="stretch", config={"displayModeBar": False})
    with st.expander("See the numbers"):
        st.dataframe(
            real_table(real).style.map(lambda amount: f"color: {result_colour(amount)}", ["Return after fees (%)"]),
            hide_index=True, width="stretch",
            column_config={"Return after fees (%)": st.column_config.NumberColumn(format="%.1f")},
        )
    st.caption(
        "Limits: the return of a short history is mostly luck, and so is much of a wallet's. A wallet is not always one person (a firm, a bot or one person with several wallets can look like one). "
        "Wallets with a very large number of trades, which are market makers and bots, are left out. The data shows single "
        "fills, not whole orders. A wallet that sold before a market settled is counted as opposite bets held to the end, "
        "which gets its profit right but counts the money staked on both sides. Wallets are compared by return, not by "
        "dollars, and how a wallet did in the past does not say how any trader will do next."
    )
    return real


def real_table(real: RealComparison) -> pd.DataFrame:
    quantile = dict(zip(GRID, real.quantiles))
    rows = [(label, float(quantile[pct])) for pct, label in COMPARISON_ROWS]
    rows.append((f"Your return (ahead of {share_of_traders(real.ahead_of_pct)})", real.yours))
    return pd.DataFrame(rows, columns=["Real wallets", "Return after fees (%)"])


def comparison_table(comparison: Comparison) -> pd.DataFrame:
    rows = [(label, float(pd.Series(comparison.results).quantile(pct / 100))) for pct, label in COMPARISON_ROWS]
    rows.append((f"Your result (ahead of {share_of_traders(comparison.ahead_of_pct)})", comparison.yours))
    return pd.DataFrame(rows, columns=["Simulated traders", "Result after fees ($)"])








def price_vs_close(closing: Closing | None, platform: Platform) -> None:
    st.caption(
        "After you bought, did the market's price move toward your side? For each settled trade, the move is the closing price "
        "of the side you bought minus the price you paid, in cents. A positive move means the market came to agree with you. "
        "Prices drift in ways that have nothing to do with skill, so each move is set against the average move for all "
        f"traders on {platform.name} with the same order type at the same price: that gap is the move beyond the public data."
    )
    if closing is None:
        st.info(
            "None of these trades has a closing price to compare with yet. Tally has closing prices for settled markets in "
            f"its public {platform.name} data, so a history of open trades, or of other markets, has nothing to show here."
        )
        return
    result_tile_row([
        ("Move beyond the public data", closing.excess, f"{closing.excess:+.1f} cents",
         f"on average, plus or minus {closing.margin:.1f} (luck range)"),
        ("Average move after you bought", 0, f"{closing.avg_move:+.1f} cents",
         f"public data at the same prices: {closing.avg_public_move:+.1f}"),
        ("Price moved your way", 0, f"{closing.share_up:.0f}%", f"of your trades (public data: {closing.share_up_public:.0f}%)"),
        ("Beyond the public data, in dollars", closing.dollars, signed_money(closing.dollars),
         "contracts times the move beyond the public data, before fees"),
    ])
    left_out = [
        f"{count} {reason}" for count, reason in [
            (closing.unmatched, "in markets Tally has no closing price for (not settled, too small, or not in the public data)"),
            (closing.thin, f"in markets with fewer than {MIN_WINDOW_TRADES} trades near the close"),
            (closing.late, "made after the result was nearly settled (the price was already past 94 cents or under 6)"),
        ] if count
    ]
    st.caption(
        f"Counts {closing.used} of your {closing.trades} trades."
        + (f" Left out: {'; '.join(left_out)}." if left_out else "")
    )
    st.markdown("#### Move beyond the public data, by price band")
    st.caption(
        "A dot above zero means the market moved toward your side more than it did for other traders at those prices; below "
        "zero, less. The line through each dot is how far luck alone could move it. All figures are before fees."
    )
    st.plotly_chart(closing_chart(closing.by_band), theme=None, width="stretch", config={"displayModeBar": False})
    one_decimal = st.column_config.NumberColumn(format="%.1f")
    with st.expander("See the numbers by price band, order type and " + platform.groupings[0][1]):
        for heading, table, name in [
            ("Price band", closing.by_band, "band"), ("Order type", closing.by_role, "role"),
            (platform.groupings[0][1].capitalize(), closing.by_group, "league"),
        ]:
            st.markdown(f"###### {heading}")
            st.dataframe(
                closing_table(table, name, heading), hide_index=True, width="stretch",
                column_config={column: one_decimal for column in CLOSING_TABLE_DECIMALS},
            )
    st.caption(
        "The closing price is the volume-weighted price of the last hour of trading before the market's result was nearly "
        "settled, meaning the last trade at a price between 6 and 94 cents. For a market that trades while the event is "
        "played (a game, a count of votes) that is not the price at the start of the event, which the public data does not "
        f"give, so a move can come from play on the field. With fewer than {MIN_TRADES_PER_BAND} trades, a group's figure "
        "says more about luck than about the trader. This describes past trades only."
    )


CLOSING_TABLE_DECIMALS = [
    "Average price paid (cents)", "Move after you bought (cents)", "Public data (cents)", "Beyond the public data (cents)",
    "Luck range (+/- cents)",
]


def closing_table(table: pd.DataFrame, by: str, heading: str) -> pd.DataFrame:
    return pd.DataFrame({
        heading: table[by].astype(str),
        "Trades": table["trades"],
        "Average price paid (cents)": table["avg_price_cents"],
        "Move after you bought (cents)": table["avg_move_cents"],
        "Public data (cents)": table["public_move_cents"],
        "Beyond the public data (cents)": table["excess_cents"],
        "Luck range (+/- cents)": table["margin_cents"],
        "Beyond the public data ($)": table["dollars"],
        f"At least {MIN_TRADES_PER_BAND} trades": table["enough_data"].map({True: "yes", False: "no"}),
    })


def leagues_and_bet_types(audit: Audit) -> None:
    breakdowns = {label: (attr, one) for (label, one, _), attr in zip(audit.platform.groupings, ("by_league", "by_bet_type"))}
    choice = st.radio("Break down by", list(breakdowns), horizontal=True)
    table, kind = getattr(audit, breakdowns[choice][0]), breakdowns[choice][1]
    reads = "ticker" if audit.platform is KALSHI else "title"
    st.caption(
        f"Your trades split by {kind}, which Tally reads from each market's {reads}. "
        f"The {kind} with the most money staked comes first."
    )
    if audit.settled_orders:
        st.caption(
            f"Profit or loss after fees on settled trades, for each {kind}. Point at a bar to see its trades, "
            "stake and fees."
        )
        st.plotly_chart(breakdown_chart(table), theme=None, width="stretch", config={"displayModeBar": False})
    else:
        st.info(
            "None of these trades are in markets that have settled, so there is no profit or loss to chart yet. "
            "The table shows where the stake and the fees went."
        )
    formats = {name: st.column_config.NumberColumn(format="%.2f") for name in BREAKDOWN_TABLE_DOLLARS}
    formats |= {name: st.column_config.NumberColumn(format="%.1f") for name in BREAKDOWN_TABLE_DECIMALS}
    st.dataframe(
        breakdown_table(table, choice).style.map(lambda amount: f"color: {result_colour(amount)}", ["Profit after fees ($)"]),
        hide_index=True, width="stretch", column_config=formats,
    )
    st.caption(
        f"With fewer than {MIN_TRADES_PER_BAND} settled trades, a {kind}'s result says more about luck than about "
        f"the {kind}. Fee rate is fees as a percentage of the stake. The last three columns are in percentage "
        "points and before fees. The public data column is for all traders in the same role at the same prices, "
        f"not for that {kind} alone."
    )




def trade_table(ledger: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "Time": ledger["trade_time"].dt.strftime("%Y-%m-%d %H:%M"),
        "Market": ledger["market_title"],
        "Bought": ledger["side"],
        "Price (cents)": ledger["price_cents"],
        "Contracts": ledger["contracts"],
        "Order": ledger["role"],
        "Stake ($)": ledger["stake"],
        "Fee ($)": ledger["fee"],
        "Outcome": ledger["outcome"],
        "Profit after fees ($)": ledger["profit_after_fees"],
        "Running total ($)": ledger["profit_after_fees"].cumsum(),
    })




def show_audit(trades: pd.DataFrame, source: str, platform: Platform) -> None:
    st.subheader("2. Your Edge Audit")
    benchmark, segment = load_benchmark(platform.key), platform.segment
    audit = run_audit(trades, benchmark, segment, platform)
    profile = describe(audit.ledger, benchmark, load_stake_sizes(platform.key), segment)

    st.caption(markdown(f"{source} - {audit.orders} orders, {money(audit.stake)} staked"))
    tile_row(headline(audit))

    # The four numbers above stay in view; every other part of the audit has a tab of its own.
    st.html(TAB_STYLE)
    names = [name.format(groups=platform.groupings[0][2].capitalize()) for name in TABS]
    profit_tab, price_tab, traders_tab, leagues_tab, risk_tab, close_tab, explanation_tab = st.tabs(names)
    risk = risk_report(audit.ledger)
    closing = price_against_close(audit.ledger, platform.key)
    with profit_tab:
        profit_and_loss(audit)
    with price_tab:
        win_rate_by_price(audit)
    with traders_tab:
        trader_profile(profile, platform)
        similar, everyone = compared_with_similar_traders(audit)
        real = compared_with_real_traders(audit, benchmark, load_stake_sizes(platform.key))
    with leagues_tab:
        leagues_and_bet_types(audit)
    with risk_tab:
        risk_and_streaks(risk)
    with close_tab:
        price_vs_close(closing, platform)
    words = summary(audit, benchmark, segment)
    paragraphs = (
        words + risk_summary(risk) + closing_summary(closing) + profile_summary(profile, similar, everyone, segment, platform, real) + breakdown_summary(audit)
    )
    with explanation_tab:
        st.caption("Everything in the other tabs, in plain words.")
        for heading, paragraph in paragraphs:
            st.markdown(markdown(f"**{heading}.** {paragraph}"))

    # The PDF is the audit on one page; the text file has every paragraph and every number.
    pdf_column, text_column, _ = st.columns([1, 1, 2])
    pdf_column.download_button(
        "Download this audit (one-page PDF)", as_pdf(source, audit, profile, similar, words, real),
        file_name="tally_edge_audit.pdf", mime="application/pdf", width="stretch",
    )
    text_column.download_button(
        "Download this audit (text file)", as_text(source, audit, paragraphs),
        file_name="tally_edge_audit.txt", mime="text/plain", width="stretch",
    )


def edge_audit() -> None:
    st.write(
        "A fee-and-edge audit of your own prediction-market history on Kalshi or Polymarket, or on both together. Choose a "
        "platform (or Joint Markets) and a trade history to see what you paid in fees, how your orders filled, your profit "
        "and loss, how your win rate compares with the prices you paid, and how you rank against similar traders and by "
        "league or bet type."
    )
    platform = choose_platform()
    if platform is None:
        show_joint()
        return
    trades, source = choose_trades(platform)
    if trades is not None:
        show_audit(trades, source, platform)
    st.divider()
    st.caption(markdown(platform.disclaimer))


st.set_page_config(page_title="Tally", layout="wide")
# The Home screen is a full-width page of its own: no title bar, no side margins, and the tool switch hidden (the page's own
# links press it). Every other tool keeps the title, the tagline and the switch.
HOME_STYLE = (
    "<style>"
    '[data-testid="stApp"], [data-testid="stAppViewContainer"], [data-testid="stMain"] { background: #F4F1EA; }'
    '[data-testid="stHeader"] { display: none; }'
    '[data-testid="stMainBlockContainer"] { padding: 0; max-width: none; }'
    '[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] { gap: 0; }'
    '[data-testid="stButtonGroup"] { display: none; }'
    "</style>"
)
# Each tool is one page; the switch sits under the title. Clearing the switch shows Home, and a link ending in ?tool=audit,
# ?tool=sentiment, ?tool=market or ?tool=rules opens straight on that tool.
OPENINGS = {"audit": EDGE_AUDIT, "sentiment": SENTIMENT, "market": MARKET_INFO, "rules": RULE_LAB}
opening = OPENINGS.get(st.query_params.get("tool"), HOME)
heading = st.container()
tool = st.segmented_control("Tool", TOOLS, default=opening, key="tool", label_visibility="collapsed") or HOME
if tool == HOME:
    st.html(HOME_STYLE)
    show_home()
else:
    with heading:
        st.title("Tally")
        st.caption(
            "Analytics for prediction-market traders: audit your own edge, read what Reddit is saying, and see where the money "
            "trades on Kalshi and Polymarket, and test a trading rule against history. It describes the past and never recommends a trade."
        )
    if tool == SENTIMENT:
        show_sentiment()
    elif tool == MARKET_INFO:
        show_market_information()
    elif tool == RULE_LAB:
        show_rule_lab()
    else:
        edge_audit()


