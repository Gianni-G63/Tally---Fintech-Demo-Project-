"""The pieces of an audit page that every audit shares: the number boxes, the tables and the risk-and-streaks tab.

The Edge Audit (app.py) and Joint Markets (joint_page.py) both draw them.
"""
import pandas as pd
import streamlit as st

from audit import MIN_TRADES_PER_BAND
from charts import result_colour, slump_chart
from detect import read_upload
from platforms import Platform
from report import money, signed_money
from risk import MIN_TRADES, SHUFFLES, Risk

# The name of the third choice in the Edge Audit's platform switch, after Kalshi and Polymarket.
JOINT = "Joint Markets"
# The example file offered for download under "What the file needs", one per platform (in the data folder).
EXAMPLE_FILES = {"kalshi": "demo_kalshi_sports_maker.csv", "polymarket": "demo_polymarket_sports_pro.csv"}


def checked_upload(uploaded, platform: Platform, section: str = "section") -> pd.DataFrame | None:
    """Reads an uploaded file for a platform. A file from the other platform is an error in red; doubts are a warning in yellow."""
    upload = read_upload(uploaded, platform, section)
    if upload.wrong_file:
        st.error(upload.wrong_file)
    elif upload.problems:
        st.error("This file cannot be audited yet:\n\n" + "\n".join(f"- {problem}" for problem in upload.problems))
    for warning in upload.warnings:
        st.warning(warning)
    return upload.trades



BAND_TABLE_DECIMALS = [
    "Average price paid (cents)", "Won (%)", "Win rate minus price (points)",
    "Luck range (plus or minus)", "Public data (points)",
]


BREAKDOWN_TABLE_DOLLARS = ["Stake ($)", "Fees ($)", "Profit after fees ($)"]


BREAKDOWN_TABLE_DECIMALS = [
    "Stake share (%)", "Fee rate (%)", "Win rate minus price (pts)", "Luck range (+/- pts)", "Public data (pts)",
]


# The tab names are the way around the audit, so they are set larger than Streamlit's small default.
TAB_STYLE = '<style>[data-testid="stTab"] p { font-size: 1rem; font-weight: 600; }</style>'


# Sized like the boxes Streamlit draws for st.metric, which cannot colour its number.
RESULT_TILE = (
    '<div style="font-size:0.875rem;padding-bottom:0.2rem">{label}</div>'
    '<div style="font-size:2.25rem;line-height:1.2;padding-bottom:1.25rem;color:{colour}">{value}</div>'
)


def markdown(text: str) -> str:
    """Streamlit reads a pair of dollar signs as a formula, so escape them."""
    return text.replace("$", "\\$")


def tile_row(tiles: list[tuple[str, str, str]]) -> None:
    """A row of boxes, each with a label, a big number and a short note."""
    for column, (label, value, note) in zip(st.columns(len(tiles)), tiles):
        with column.container(border=True):
            st.metric(label, value)
            st.caption(markdown(note))


def result_tile_row(tiles: list[tuple[str, float, str, str]]) -> None:
    """Like tile_row, with each number coloured by the amount it stands for."""
    for column, (label, amount, value, note) in zip(st.columns(len(tiles)), tiles):
        with column.container(border=True):
            st.markdown(
                RESULT_TILE.format(label=label, colour=result_colour(amount), value=value.replace("$", "&#36;")),
                unsafe_allow_html=True,
            )
            st.caption(markdown(note))


def risk_and_streaks(risk: Risk | None) -> None:
    if risk is None:
        st.info("None of these trades are in markets that have settled, so there are no slumps or streaks to show yet.")
        return
    st.caption(
        f"Counts the {risk.trades} settled trades in the order they filled, after fees. A slump is a stretch where the "
        "running total sits below its previous high; its depth is how far below at the worst point."
    )
    luck_slump = luck_streak = ""
    if risk.shuffled_slump:
        low, _, high = risk.shuffled_slump
        low_run, _, high_run = risk.shuffled_losing
        luck_slump = f"Same trades in random order: {money(low)} to {money(high)} (9 in 10)"
        luck_streak = f"Same trades in random order: {low_run:.0f} to {high_run:.0f} (9 in 10)"
    tile_row([
        ("Deepest slump", money(risk.deepest), f"{risk.deepest_pct:.1f}% of the money staked. {luck_slump}"),
        ("Longest losing streak", f"{risk.longest_losing} trade{'' if risk.longest_losing == 1 else 's'}",
         f"costing {money(-risk.longest_losing_cost)}. {luck_streak}"),
        ("Worst day", signed_money(risk.worst_day), f"{risk.worst_day_date:%b} {risk.worst_day_date.day}, {risk.worst_day_date.year}. Best day {signed_money(risk.best_day)}"),
        ("Winners against losers", "no losses" if risk.profit_factor is None else f"{risk.profit_factor:.2f}",
         "dollars won for every dollar lost, after fees"),
    ])
    st.caption(
        "How far the running total sat below its highest point after each trade. Zero means the total was at a new high. "
        "Point at the chart to see the amounts."
    )
    st.plotly_chart(slump_chart(risk.curve), theme=None, width="stretch", config={"displayModeBar": False})
    if len(risk.slumps):
        with st.expander("See the deepest slumps"):
            st.dataframe(
                slump_table(risk.slumps), hide_index=True, width="stretch",
                column_config={"Depth ($)": st.column_config.NumberColumn(format="%.2f")},
            )
    with st.expander("See the other numbers"):
        st.dataframe(risk_table(risk), hide_index=True, width="stretch")
    st.caption(
        "A slump or a streak in a short history says more about the order the trades came in than about the trader. "
        f"The luck ranges come from shuffling the same trades into random order {SHUFFLES:,} times; with fewer than "
        f"{MIN_TRADES} settled trades no range is shown. This describes past trades only."
    )


def slump_table(slumps: pd.DataFrame) -> pd.DataFrame:
    def day(when) -> str:
        return "not yet" if pd.isna(when) else f"{when:%Y-%m-%d}"

    return pd.DataFrame({
        "From": slumps["from"].map(day), "Bottom": slumps["bottom"].map(day), "Back at the old high": slumps["back"].map(day),
        "Depth ($)": slumps["depth"], "Trades down": slumps["trades"], "Days down": slumps["days"],
    })


def risk_table(risk: Risk) -> pd.DataFrame:
    rows = [
        ("Trades that ended in a profit", f"{risk.win_rate:.0f}%"),
        ("Average win", money(risk.avg_win)), ("Average loss", money(risk.avg_loss)),
        ("Average return per trade", f"{risk.avg_return_pct:+.1f}% of the stake"),
        ("Typical swing in a trade's return", f"{risk.swing_pct:.1f} points (standard deviation)"),
        ("Longest winning streak", f"{risk.longest_winning} trade{'' if risk.longest_winning == 1 else 's'}"),
        ("Best day", f"{signed_money(risk.best_day)} on {risk.best_day_date:%Y-%m-%d}"),
        ("Worst day", f"{signed_money(risk.worst_day)} on {risk.worst_day_date:%Y-%m-%d}"),
    ]
    return pd.DataFrame(rows, columns=["Measure", "Value"])


def breakdown_table(table: pd.DataFrame, heading: str) -> pd.DataFrame:
    return pd.DataFrame({
        heading: table["group"],
        "Trades": table["orders"],
        "Stake ($)": table["stake"],
        "Stake share (%)": table["stake_pct"],
        "Fees ($)": table["fees"],
        "Fee rate (%)": table["fees_pct_of_stake"],
        "Settled": table["trades"],
        "Profit after fees ($)": table["profit_after_fees"],
        "Win rate minus price (pts)": table["excess_return_pp"],
        "Luck range (+/- pts)": table["margin_pp"],
        "Public data (pts)": table["benchmark_pp"],
    })


def band_table(by_band: pd.DataFrame) -> pd.DataFrame:
    return pd.DataFrame({
        "Price band": by_band["band"].astype(str),
        "Settled trades": by_band["trades"],
        "Average price paid (cents)": by_band["avg_price_cents"].round(1),
        "Won (%)": by_band["win_pct"].round(1),
        "Win rate minus price (points)": by_band["excess_return_pp"].round(1),
        "Luck range (plus or minus)": by_band["margin_pp"].round(1),
        "Public data (points)": by_band["benchmark_pp"].round(1),
        f"At least {MIN_TRADES_PER_BAND} trades": by_band["enough_data"].map({True: "yes", False: "no"}),
    })
