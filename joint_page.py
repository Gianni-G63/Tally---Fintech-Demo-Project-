"""The Joint Markets page: a Kalshi history and a Polymarket history audited together."""
from pathlib import Path

import pandas as pd
import streamlit as st

from audit import MIN_TRADES_PER_BAND
from audit_widgets import (
    BAND_TABLE_DECIMALS, BREAKDOWN_TABLE_DECIMALS, BREAKDOWN_TABLE_DOLLARS, EXAMPLE_FILES, TAB_STYLE, band_table,
    breakdown_table, checked_upload, markdown, result_tile_row, risk_and_streaks, tile_row,
)
from charts import band_chart, breakdown_chart, result_colour
from joint import Joint, run_joint
from joint_charts import joint_profit_chart
from joint_events import SAME
from joint_report import as_joint_text, joint_headline, joint_summary, match_summary, scorecard
from platforms import KALSHI, PLATFORMS, POLYMARKET
from report import money, signed_money
from risk import risk_report

DATA = Path(__file__).parent / "data"
TABS = [
    "Scorecard", "Platform comparison", "Profit and loss", "Win rate by price", "Topics", "Risk and streaks",
    "Same events", "Explanation",
]
ARENA_DOLLARS = ["Stake ($)", "Fees ($)", "Profit after fees ($)"]
MATCH_DOLLARS = ["Kalshi profit ($)", "Polymarket profit ($)", "Both ($)"]
MATCH_CENTS = ["Kalshi price (cents)", "Polymarket price (cents)", "Kalshi minus Polymarket (cents)"]


@st.cache_data
def load_benchmarks() -> dict[str, pd.DataFrame]:
    return {key: pd.read_csv(DATA / platform.benchmark_file) for key, platform in PLATFORMS.items()}


def choose_histories() -> dict[str, pd.DataFrame]:
    """The two upload boxes. Returns the trades of each file that passed its checks, by platform key."""
    st.subheader("1. Choose your trade histories")
    st.write(
        "Upload a CSV from Kalshi, a CSV from Polymarket, or both. Tally checks that each file is in the right box, works "
        "out each platform's fees its own way, and then puts the two histories together."
    )
    trades = {}
    for column, platform in zip(st.columns(2), (KALSHI, POLYMARKET)):
        with column:
            uploaded = st.file_uploader(f"{platform.name} trade history (a CSV file)", type="csv", key=f"joint_upload_{platform.key}")
            with st.expander(f"What the {platform.name} file needs"):
                st.write(f"One row per filled order, with these {len(platform.columns)} columns:")
                st.dataframe(
                    pd.DataFrame({"Column": list(platform.columns), "What goes in it": list(platform.columns.values())}),
                    hide_index=True, width="stretch",
                )
                st.download_button(
                    "Download an example file", (DATA / EXAMPLE_FILES[platform.key]).read_bytes(),
                    file_name=f"tally_example_{platform.key}.csv", mime="text/csv", key=f"joint_example_{platform.key}",
                )
            if uploaded is not None:
                frame = checked_upload(uploaded, platform, "box")
                if frame is not None:
                    trades[platform.key] = frame
                    st.caption(f"{uploaded.name}: {len(frame)} orders")
    return trades


def scorecard_tab(joint: Joint, risk) -> None:
    st.caption(
        "Where the whole history stands, in words, with both platforms counted together. It describes past trades only and "
        "never says what to do next."
    )
    if joint.settled_orders:
        result_tile_row([
            ("After fees", joint.profit_after_fees, signed_money(joint.profit_after_fees), f"on {joint.settled_orders} settled trades"),
            ("Return on stake, after fees", joint.profit_after_fees, f"{100 * joint.profit_after_fees / joint.settled_stake:+.1f}%",
             "profit or loss for every 100 dollars staked"),
            ("Fees", 0, money(joint.fees), f"{joint.fees_pct_of_stake:.2f}% of everything staked"),
        ])
    st.dataframe(
        pd.DataFrame(scorecard(joint, risk), columns=["Measure", "Reading", "Detail"]), hide_index=True, width="stretch",
    )


def platform_comparison(joint: Joint) -> None:
    table = joint.by_platform
    if len(table) < 2:
        st.info("Upload both files to set Kalshi and Polymarket side by side. The figures for the one platform are below.")
    st.caption(
        "Each platform's own numbers. Fees follow each platform's own schedule, and each platform's trades are compared with "
        "its own public data, so the two columns are not charged or measured the same way."
    )
    rows = {
        "Orders": [f"{row.orders}" for row in table.itertuples()],
        "Money staked": [money(row.stake) for row in table.itertuples()],
        "Fees paid": [money(row.fees) for row in table.itertuples()],
        "Fees as a share of the stake": [f"{row.fees_pct_of_stake:.2f}%" for row in table.itertuples()],
        "Orders filled right away": [f"{row.taker_pct:.0f}%" for row in table.itertuples()],
        "Stake in longshots (under 15 cents)": [f"{row.longshot_pct:.0f}%" for row in table.itertuples()],
        "Settled trades": [f"{row.settled}" for row in table.itertuples()],
        "Profit or loss after fees": [signed_money(row.profit_after_fees) if row.settled else "-" for row in table.itertuples()],
        "Return on stake, after fees": [f"{row.return_pct:+.1f}%" if row.settled else "-" for row in table.itertuples()],
        "Win rate minus price (points)": [
            f"{row.excess_return_pp:+.1f} (luck +/- {row.margin_pp:.1f}; public data {row.benchmark_pp:+.1f})" if row.settled else "-"
            for row in table.itertuples()
        ],
    }
    st.dataframe(pd.DataFrame(rows, index=table["platform"]).T.rename_axis("Measure").reset_index(), hide_index=True, width="stretch")
    if joint.settled_orders:
        st.caption("Profit or loss after fees on settled trades, by platform. Point at a bar to see its trades, stake and fees.")
        st.plotly_chart(breakdown_chart(table), theme=None, width="stretch", config={"displayModeBar": False})


def trade_table(ledger: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "Time": ledger["trade_time"].dt.strftime("%Y-%m-%d %H:%M"),
        "Platform": ledger["platform"],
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


def profit_and_loss(joint: Joint) -> None:
    if joint.settled_orders == 0:
        st.info("None of these trades are in markets that have settled, so there is no profit or loss to show yet.")
        return
    waiting = joint.orders - joint.settled_orders
    st.caption(
        f"Counts the {joint.settled_orders} trades in markets that have settled. A winning contract or share pays one dollar."
        + (f" Trades in markets that have not settled are left out ({waiting} here)." if waiting else "")
    )
    result_tile_row([
        ("Before fees", joint.profit_before_fees, signed_money(joint.profit_before_fees),
         f"{money(joint.settled_stake)} staked, {money(joint.payout)} paid back"),
        ("After fees", joint.profit_after_fees, signed_money(joint.profit_after_fees), f"after {money(joint.settled_fees)} in fees"),
        ("Return on stake, after fees", joint.profit_after_fees, f"{100 * joint.profit_after_fees / joint.settled_stake:+.1f}%",
         "profit or loss for every 100 dollars staked"),
    ])
    st.caption(
        "Running total after fees, counting each trade when the order filled: both platforms together in blue, and each "
        "platform on its own. Point at the chart to see the amounts."
    )
    st.plotly_chart(joint_profit_chart(joint.ledger), theme=None, width="stretch", config={"displayModeBar": False})
    with st.expander("See every trade"):
        st.dataframe(
            trade_table(joint.ledger).style.map(lambda amount: f"color: {result_colour(amount)}", ["Profit after fees ($)", "Running total ($)"]),
            hide_index=True, width="stretch",
            column_config={name: st.column_config.NumberColumn(format="%.2f") for name in ["Stake ($)", "Fee ($)", "Profit after fees ($)", "Running total ($)"]},
        )


def win_rate_by_price(joint: Joint) -> None:
    st.markdown("#### Win rate minus price paid, by price band")
    st.caption(
        "Both platforms' settled trades together. A dot above zero means those trades won more often than their price implied; "
        "below zero, less. The line through each dot is how far luck alone could move it. All figures are before fees, and each "
        "platform is set against its own public data."
    )
    if joint.overall["trades"] == 0:
        st.info("None of these trades are in markets that have settled, so there is nothing to chart yet.")
        return
    st.plotly_chart(band_chart(joint.by_band), theme=None, width="stretch", config={"displayModeBar": False})
    one_decimal = st.column_config.NumberColumn(format="%.1f")
    st.dataframe(
        band_table(joint.by_band), hide_index=True, width="stretch", column_config={name: one_decimal for name in BAND_TABLE_DECIMALS},
    )
    for audit in joint.audits.values():
        if len(joint.audits) == 2 and audit.overall["trades"]:
            with st.expander(f"See {audit.platform.name} on its own"):
                st.dataframe(
                    band_table(audit.by_band), hide_index=True, width="stretch",
                    column_config={name: one_decimal for name in BAND_TABLE_DECIMALS},
                )


def topics(joint: Joint) -> None:
    choice = st.radio("Break down by", ["Topic", "Platform and topic"], horizontal=True)
    table = joint.by_topic if choice == "Topic" else joint.by_arena
    st.caption(
        "Both platforms' markets are sorted into the same few topics: Kalshi sports markets by league, every other market by "
        "keywords in its title. The topic with the most money staked comes first."
    )
    if joint.settled_orders:
        st.caption("Profit or loss after fees on settled trades. Point at a bar to see its trades, stake and fees.")
        st.plotly_chart(breakdown_chart(table), theme=None, width="stretch", config={"displayModeBar": False})
    else:
        st.info("None of these trades are in markets that have settled, so there is no profit or loss to chart yet.")
    if choice == "Topic":
        formats = {name: st.column_config.NumberColumn(format="%.2f") for name in BREAKDOWN_TABLE_DOLLARS}
        formats |= {name: st.column_config.NumberColumn(format="%.1f") for name in BREAKDOWN_TABLE_DECIMALS}
        shown = breakdown_table(table, "Topic")
    else:
        formats = {name: st.column_config.NumberColumn(format="%.2f") for name in ARENA_DOLLARS}
        formats["Return on stake (%)"] = st.column_config.NumberColumn(format="%.1f")
        shown = pd.DataFrame({
            "Platform": table["platform"], "Topic": table["topic"], "Trades": table["orders"], "Stake ($)": table["stake"],
            "Fees ($)": table["fees"], "Settled": table["settled"], "Profit after fees ($)": table["profit_after_fees"],
            "Return on stake (%)": table["return_pct"],
        })
    st.dataframe(
        shown.style.map(lambda amount: f"color: {result_colour(amount)}", ["Profit after fees ($)"]),
        hide_index=True, width="stretch", column_config=formats,
    )
    st.caption(
        f"With fewer than {MIN_TRADES_PER_BAND} settled trades, a topic's result says more about luck than about the topic. "
        "Fee rate is fees as a percentage of the stake."
    )


def match_table(matches: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "Event": matches["event"], "First trade": pd.to_datetime(matches["date"]).dt.strftime("%Y-%m-%d"),
        "How it was matched": matches["how"],
        "Sides": matches["stance"],
        "Kalshi orders": matches["kalshi_orders"], "Kalshi price (cents)": matches["kalshi_price"],
        "Kalshi profit ($)": matches["kalshi_profit"],
        "Polymarket orders": matches["polymarket_orders"], "Polymarket price (cents)": matches["polymarket_price"],
        "Polymarket profit ($)": matches["polymarket_profit"],
        "Kalshi minus Polymarket (cents)": matches["price_gap"], "Both ($)": matches["combined_profit"],
    })


def same_events(joint: Joint) -> None:
    st.caption(
        "Events you traded on both platforms. A game winner is matched by league, date and teams; any other market only when "
        "the two titles share most of their words, and those are marked as possible matches to check by eye. The price is what "
        "you paid on average for the side you backed. When both sides backed the same outcome, the last column of prices shows "
        "which platform charged less for it."
    )
    st.markdown(markdown(match_summary(joint)))
    if joint.matches.empty:
        return
    matches = joint.matches
    same = matches[matches["stance"] == SAME]
    tile_row([
        ("Events on both platforms", f"{len(matches)}", f"{len(same)} on the same side"),
        ("Opposite sides", f"{int((matches['stance'] == 'Opposite sides').sum())}", "one platform for each outcome"),
        ("Average price gap, same side", f"{same['price_gap'].mean():+.1f} cents" if len(same) else "-",
         "Kalshi price minus Polymarket price for the same outcome"),
    ])
    formats = {name: st.column_config.NumberColumn(format="%.2f") for name in MATCH_DOLLARS}
    formats |= {name: st.column_config.NumberColumn(format="%.1f") for name in MATCH_CENTS}
    st.dataframe(
        match_table(matches).style.map(lambda amount: f"color: {result_colour(amount)}", MATCH_DOLLARS),
        hide_index=True, width="stretch", column_config=formats,
    )
    st.caption(
        "A wording match can pair two markets that only read alike (a different date or a different question), and a game "
        "match depends on both platforms using the same team abbreviations. The two prices were paid at different moments, "
        "and a game's price moves while it is played, so a gap can come from the game rather than from one platform being "
        "cheaper. Profit is after fees on settled trades. This describes past trades only."
    )


def show_audit(joint: Joint, sources: str) -> None:
    st.subheader("2. Your Joint Markets audit")
    st.caption(markdown(f"{sources} - {joint.orders} orders, {money(joint.stake)} staked"))
    tile_row(joint_headline(joint))
    risk = risk_report(joint.ledger)
    paragraphs = joint_summary(joint, risk)
    st.html(TAB_STYLE)
    tabs = st.tabs(TABS)
    with tabs[0]:
        scorecard_tab(joint, risk)
    with tabs[1]:
        platform_comparison(joint)
    with tabs[2]:
        profit_and_loss(joint)
    with tabs[3]:
        win_rate_by_price(joint)
    with tabs[4]:
        topics(joint)
    with tabs[5]:
        risk_and_streaks(risk)
    with tabs[6]:
        same_events(joint)
    with tabs[7]:
        st.caption("Everything in the other tabs, in plain words.")
        for heading, paragraph in paragraphs:
            st.markdown(markdown(f"**{heading}.** {paragraph}"))
    st.download_button(
        "Download this audit (text file)", as_joint_text(sources, joint, risk, paragraphs),
        file_name="tally_joint_markets_audit.txt", mime="text/plain",
    )


def show_joint() -> None:
    trades = choose_histories()
    if trades:
        joint = run_joint(trades, load_benchmarks(), PLATFORMS)
        show_audit(joint, " and ".join(f"{PLATFORMS[key].name} file" for key in trades))
    st.divider()
    for platform in PLATFORMS.values():
        st.caption(markdown(platform.disclaimer))
