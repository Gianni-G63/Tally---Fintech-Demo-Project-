"""The Market Information tool: how much trades on Kalshi and Polymarket, how prices compared with results, who trades, and
how trading sits beside Reddit talk, for one kind of market. All of it describes the past, from the tables in the data folder."""
import pandas as pd
import streamlit as st

import market_info
import sentiment
from market_info_charts import price_gap_chart, volume_chart
from platforms import PLATFORMS
from sentiment_charts import overlay_chart
from sentiment_page import choose_window, load_tables

DATA = sentiment.DATA
TABS = ["Trading over time", "Prices and results", "Who trades", "Next to Reddit", "How it works"]
CHART_CONFIG = {"displayModeBar": False}
CHART_START_SHARE = 0.01
DISCLAIMER = (
    "Tally describes trading that already happened. It is not investment, trading, legal or tax advice, and it does not "
    "recommend any trade. Past prices and results do not predict future ones. Tally is a class prototype and is not "
    "affiliated with Kalshi, Polymarket or Reddit. The figures describe all traders together, not any one person. Kalshi "
    "figures come from Jonathan Becker's public dataset (July 2021 to November 25, 2025); Polymarket figures from the "
    "same author's dataset (March 2023 to January 2026). Wallet addresses are used only to tell wallets apart; none is stored or shown."
)
MONTHLY_FILES = {"kalshi": "kalshi_monthly.csv", "polymarket": "polymarket_monthly.csv"}
LAST_MONTH_NOTE = {
    "kalshi": "The last month, November 2025, is partial: the data stops on November 25.",
    "polymarket": "The last month, January 2026, may be partial: the data ends early in February 2026.",
}


@st.cache_data
def load(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / name)


def markdown(text: str) -> str:
    return text.replace("$", "\\$")


def big_dollars(amount: float) -> str:
    """A dollar total in words a person reads: $5.7 million, $7.50 billion."""
    if amount >= 1e9:
        return f"${amount / 1e9:,.2f} billion"
    return f"${amount / 1e6:,.1f} million"


def trading_over_time(key: str, segment: str, label: str) -> None:
    rows = market_info.monthly_volume(load(MONTHLY_FILES[key]), segment)
    platform = PLATFORMS[key].name
    st.markdown(markdown(market_info.volume_in_words(rows, platform, label)))
    # The first months are a sliver of the busiest, so the chart starts where trading reaches 1% of the peak.
    visible = rows[rows["volume_usd"] >= CHART_START_SHARE * rows["volume_usd"].max()]
    st.plotly_chart(volume_chart(visible, platform), theme=None, width="stretch", config=CHART_CONFIG)
    left_out = (
        f" The chart starts in {visible['month'].min():%B %Y}, when trading first reached 1% of the busiest month; "
        "the earlier months are in the table." if len(visible) < len(rows) else ""
    )
    st.caption(
        f"Dollars are what the position cost the taker (contracts times the price paid), summed over every trade in the public "
        f"data, settled or not. {LAST_MONTH_NOTE[key]}{left_out}"
    )
    years = market_info.yearly_volume(rows)
    st.dataframe(
        pd.DataFrame({
            "Year": years["year"].astype(str), "Trades": years["fills"], "Dollars traded": years["volume_usd"].map(big_dollars),
            "Months in the data": years["months"],
        }),
        hide_index=True, width="stretch",
        column_config={"Trades": st.column_config.NumberColumn(format="localized")},
    )
    st.download_button(
        "Download the monthly numbers (CSV)", rows.assign(month=rows["month"].dt.strftime("%Y-%m")).to_csv(index=False).encode(),
        file_name=f"tally_{key}_{segment}_monthly.csv", mime="text/csv", key="mi_download_monthly",
    )


def prices_and_results(key: str, segment: str, label: str) -> None:
    platform = PLATFORMS[key]
    benchmark = load(platform.benchmark_file)
    rate = market_info.TOP_TAKER_RATE[key]
    takers = market_info.price_profile(benchmark, segment, "taker", rate)
    makers = market_info.price_profile(benchmark, segment, "maker", rate)
    st.markdown(markdown(market_info.pricing_in_words(takers, makers, platform.name, label)))
    st.plotly_chart(price_gap_chart(takers, makers), theme=None, width="stretch", config=CHART_CONFIG)
    st.caption(
        "A contract priced at 30 cents pays $1 if it wins, so it breaks even if it wins 30% of the time. The bars show how far "
        "the actual win rate was from the price, in cents per contract: below zero means those positions lost money on average. "
        f"The fee shown is the taker fee at {platform.name}'s top rate ({rate:.0%} x price x (1 - price)); some markets pay "
        "less and makers pay none."
    )
    table = takers.merge(makers, on="band", suffixes=("_taker", "_maker"), how="outer")
    shown = pd.DataFrame({
        "Price band": table["band"], "Taker trades": table["trades_taker"], "Share of taker trades (%)": table["share_pct_taker"],
        "Taker won (%)": table["won_pct_taker"], "Taker average price (cents)": table["average_price_taker"],
        "Taker gap (cents)": table["gap_cents_taker"], "Taker fee at top rate (cents)": table["fee_cents_taker"],
        "Taker gap after fee (cents)": table["after_fee_cents_taker"], "Maker gap (cents)": table["gap_cents_maker"],
    })
    st.dataframe(
        shown, hide_index=True, width="stretch",
        column_config={name: st.column_config.NumberColumn(format="%.2f") for name in shown.columns[2:]}
        | {"Taker trades": st.column_config.NumberColumn(format="localized")},
    )
    st.download_button(
        "Download this table (CSV)", shown.to_csv(index=False).encode(), file_name=f"tally_{key}_{segment}_prices.csv",
        mime="text/csv", key="mi_download_prices",
    )


def who_trades(key: str, segment: str, label: str) -> None:
    platform = PLATFORMS[key]
    st.markdown("#### How big the trades are")
    stakes = market_info.stake_sizes(load(platform.stake_file), segment)
    st.caption(
        "The dollar amount put into a single trade (a fill), at chosen points of the ranking of all trades: 50 is the middle "
        "trade, 90 means 9 in 10 trades were smaller."
    )
    st.dataframe(
        pd.DataFrame({"Percentile": stakes["percentile"], "Stake per trade ($)": stakes["stake"]}), hide_index=True, width="stretch",
        column_config={"Percentile": st.column_config.NumberColumn(format="%d"), "Stake per trade ($)": st.column_config.NumberColumn(format="%.2f")},
    )
    st.markdown("#### What kind of traders")
    if platform.traders_file is None:
        st.info(
            "Kalshi's public data has no trader IDs, so Tally cannot say who the traders are or how many there are. "
            "Polymarket's does, which is why this section has numbers for Polymarket only."
        )
        return
    mix = market_info.wallet_mix(load(platform.traders_file), segment)
    if mix is None:
        st.info("Too few real wallets in this kind of market to describe them.")
        return
    total = int(mix["order_style"]["wallets"].sum())
    profitable = float((mix["order_style"]["wallets"] * mix["order_style"]["profitable_pct"]).sum() / total)
    st.markdown(markdown(
        f"Among {total:,} real Polymarket wallets with 30 to 10,000 settled trades "
        f"({'all markets' if segment == 'all' else 'main topic: ' + label.lower()}), {profitable:.0f}% made a profit after fees. "
        "A wallet is not always one person."
    ))
    left, right = st.columns(2)
    for column, trait, title in [(left, "order_style", "Order style"), (right, "price_range", "Prices they pay")] + \
                                [(left, "stake_size", "Stake size"), (right, "topic", "Main topic")]:
        column.markdown(f"**{title}**")
        table = mix[trait]
        column.dataframe(
            pd.DataFrame({"Group": table["group"], "Wallets": table["wallets"], "Share (%)": table["share_pct"],
                          "Made a profit (%)": table["profitable_pct"]}),
            hide_index=True, width="stretch",
            column_config={"Share (%)": st.column_config.NumberColumn(format="%.1f"), "Made a profit (%)": st.column_config.NumberColumn(format="%.1f"),
                           "Wallets": st.column_config.NumberColumn(format="localized")},
        )
    st.caption(
        "Wallets with under 30 or over 10,000 settled trades are left out (too few to judge, or bots). Groups are the wallets' "
        "most common way of trading; a wallet that sells before a market settles is only approximated. Each profile group "
        f"holds at least {market_info.MIN_WALLETS} wallets, and no address is shown."
    )


def next_to_reddit(key: str, segment: str, label: str) -> None:
    platform = PLATFORMS[key]
    topics = [topic for topic, seg in sentiment.TOPIC_SEGMENT.items() if seg == segment]
    # Kalshi's monthly file splits only into sports and other, so only sports topics have something to be set beside.
    if key == "kalshi" and segment != "sports":
        topics = []
    if not topics:
        st.info("Choose a kind of market that has a matching Reddit topic: sports, or (on Polymarket) politics or crypto.")
        return
    weekly, totals, _, _ = load_tables()
    topic = st.selectbox("Reddit topic", topics, key="mi_topic")
    window = choose_window("mi", slider=False)
    if window is None:
        return
    subs = sentiment.subs_in(totals, window, prediction_markets=False)       # the large communities, as for Polymarket sports and politics
    overlay = sentiment.polymarket_overlay(weekly, topic, subs, window, load(MONTHLY_FILES[key]))
    if overlay is None:
        st.info(f"Fewer than {sentiment.MIN_OVERLAY_MONTHS} months of {platform.name} data fall in this window, so there is nothing to set side by side.")
        return
    st.caption(
        f"Reddit posts on this topic a week, and money traded a week on all {platform.name} {segment} markets (not only this topic), "
        "by month. Each is an index, 100 being its own average over the months shown, so the shapes can be compared. Two lines "
        f"moving together does not mean one causes the other. {LAST_MONTH_NOTE[key]}"
    )
    st.plotly_chart(overlay_chart(overlay, topic, segment, platform.name), theme=None, width="stretch", config=CHART_CONFIG)
    st.download_button(
        "Download these numbers (CSV)", overlay.assign(month=overlay["month"].dt.strftime("%Y-%m")).to_csv(index=False).encode(),
        file_name=f"tally_{key}_{segment}_reddit.csv", mime="text/csv", key="mi_download_overlay",
    )


def how_it_works() -> None:
    st.markdown(
        """
**Where the numbers come from.** Jonathan Becker's public datasets of Kalshi and Polymarket trades. Tally keeps only small
summary tables, never the raw trades, and no trader is named.

**Trading over time.** Every trade in the data, by month. Dollars are contracts times the price the taker paid. The data ends
in late November 2025 (Kalshi) and early 2026 (Polymarket), so the last month of each is partial.

**Prices and results.** For every price from 1 to 99 cents, and for takers (orders that fill right away) and makers (resting
orders) separately, how often the position actually won, compared with the price paid. Only markets that settled yes or no are
counted. The gap is win rate minus price, in cents per contract, before fees. The fee is the taker fee at the platform's top
rate and is an upper estimate of what the average taker paid.

**Kinds of market.** Kalshi markets are sorted by ticker and Polymarket markets by the words of their question, so some will
land in the wrong group. Kalshi's tables have only "all" and "sports"; Polymarket's also have politics and crypto.

**Who trades.** Trade sizes come from the same data. Only Polymarket's data names wallets, so only Polymarket has the trader
mix: it counts wallets, never shows an address, and keeps groups of at least 20.

**Next to Reddit.** Reddit posts on a topic beside trading volume of the same kind of market, as indexes. This is a look at
two things that happened together, not a signal.

**Limits.** This is a look back at past trading and all traders together. It does not say what any market will do, what any
trader should do, or whether an edge exists for you.
"""
    )


def show_market_information() -> None:
    st.subheader("Market Information")
    st.write(
        "How much has been traded on Kalshi and Polymarket, how the prices people paid compared with how often they won, who the "
        "traders are, and how trading sat beside Reddit talk. Pick a platform and a kind of market."
    )
    left, right = st.columns(2)
    key = left.radio("Platform", list(PLATFORMS), format_func=lambda k: PLATFORMS[k].name, horizontal=True, key="mi_platform")
    segments = market_info.SEGMENTS[key]
    segment = right.radio("Kind of market", list(segments), format_func=segments.get, horizontal=True, key=f"mi_segment_{key}")
    label = segments[segment]

    trading_tab, prices_tab, who_tab, reddit_tab, method_tab = st.tabs(TABS)
    with trading_tab:
        trading_over_time(key, segment, label)
    with prices_tab:
        prices_and_results(key, segment, label)
    with who_tab:
        who_trades(key, segment, label)
    with reddit_tab:
        next_to_reddit(key, segment, label)
    with method_tab:
        how_it_works()
    st.divider()
    st.caption(markdown(DISCLAIMER))
