"""The Market Information tool: its table functions on the real tables in data/, and the page run without a browser."""
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import market_info
from market_info import BAND_NAMES, price_profile, wallet_mix

DATA = Path(__file__).parent.parent / "data"
APP = str(Path(__file__).parent.parent / "app.py")
KALSHI_BENCH = pd.read_csv(DATA / "benchmark.csv")
POLY_BENCH = pd.read_csv(DATA / "polymarket_benchmark.csv")
TRADERS = pd.read_csv(DATA / "polymarket_traders.csv")


def test_monthly_volume_adds_the_segments_for_all_and_picks_one_otherwise():
    monthly = pd.DataFrame({
        "month": ["2025-01", "2025-01", "2025-02"], "segment": ["sports", "other", "sports"],
        "fills": [10, 5, 7], "volume_usd": [100.0, 50.0, 70.0],
    })
    everything = market_info.monthly_volume(monthly, "all")
    assert list(everything["fills"]) == [15, 7] and list(everything["volume_usd"]) == [150.0, 70.0]
    sports = market_info.monthly_volume(monthly, "sports")
    assert list(sports["volume_usd"]) == [100.0, 70.0]
    assert sports["month"].is_monotonic_increasing


def test_the_kalshi_monthly_file_covers_2021_to_november_2025_and_adds_up():
    rows = market_info.monthly_volume(pd.read_csv(DATA / "kalshi_monthly.csv"), "all")
    assert rows["month"].min() == pd.Timestamp("2021-06-01") and rows["month"].max() == pd.Timestamp("2025-11-01")
    assert rows["fills"].sum() == 71_867_450          # every Kalshi trade with whole-cent prices, in the 72.1 million
    assert rows["month"].is_unique


@pytest.mark.parametrize("bench,segment", [(KALSHI_BENCH, "all"), (KALSHI_BENCH, "sports"), (POLY_BENCH, "politics"), (POLY_BENCH, "crypto")])
def test_the_price_profile_has_every_band_and_takers_lose_to_the_price_before_fees(bench, segment):
    takers = price_profile(bench, segment, "taker", 0.07)
    assert list(takers["band"]) == BAND_NAMES
    assert takers["share_pct"].sum() == pytest.approx(100)
    assert market_info.overall_gap(takers) < 0
    assert (takers["after_fee_cents"] <= takers["gap_cents"]).all()


def test_the_price_profile_trade_weights_a_band_and_works_out_the_fee():
    bench = pd.DataFrame({
        "segment": ["x"] * 4, "role": ["taker"] * 2 + ["maker"] * 2, "price": [10, 20, 10, 20],
        "trades": [100, 300, 1, 1], "win_rate": [0.10, 0.25, 0.1, 0.2],
    })
    taker = price_profile(bench, "x", "taker", 0.07)
    assert list(taker["band"]) == [BAND_NAMES[1]]          # 10 and 20 cents are both in 10-29c; empty bands are dropped
    row = taker.iloc[0]
    assert row["average_price"] == pytest.approx(0.25 * 10 + 0.75 * 20)
    assert row["won_pct"] == pytest.approx(100 * (0.25 * 0.10 + 0.75 * 0.25))
    assert row["fee_cents"] == pytest.approx(0.07 * 0.175 * 0.825 * 100)
    maker = price_profile(bench, "x", "maker", 0.07)
    assert maker.iloc[0]["fee_cents"] == 0 and maker.iloc[0]["after_fee_cents"] == maker.iloc[0]["gap_cents"]


def test_the_wallet_mix_counts_each_wallet_once_and_names_no_one():
    mix = wallet_mix(TRADERS, "all")
    assert set(mix) == {"order_style", "price_range", "stake_size", "topic"}
    totals = {trait: table["wallets"].sum() for trait, table in mix.items()}
    assert len(set(totals.values())) == 1 and 800_000 < totals["topic"] < 842_000
    for table in mix.values():
        assert table["share_pct"].sum() == pytest.approx(100)
        assert table["profitable_pct"].between(0, 100).all()
    crypto = wallet_mix(TRADERS, "crypto")
    assert list(crypto["topic"]["group"]) == ["Crypto"]
    assert crypto["topic"]["wallets"].sum() < totals["topic"]


def test_the_wallet_mix_is_none_when_too_few_wallets_remain():
    tiny = TRADERS.assign(wallets=1)
    assert wallet_mix(tiny.head(5), "all") is None


def test_stake_sizes_come_back_in_order():
    stakes = market_info.stake_sizes(pd.read_csv(DATA / "stake_sizes.csv"), "sports")
    assert list(stakes["percentile"]) == market_info.STAKE_PERCENTILES
    assert stakes["stake"].is_monotonic_increasing


def open_page(link: bool = False):
    app = AppTest.from_file(APP, default_timeout=120)
    if link:
        app.query_params["tool"] = "market"
    app.run()
    assert not app.exception
    if not link:
        app.segmented_control(key="tool").set_value("Market Information").run()
        assert not app.exception
    return app


def test_a_tool_link_opens_on_the_market_information_page():
    app = open_page(link=True)
    assert app.subheader[0].value == "Market Information"


def test_the_market_page_has_its_choices_tabs_and_disclaimer():
    app = open_page()
    assert [tab.label for tab in app.tabs] == market_info_tabs()
    assert app.radio(key="mi_platform").options == ["Kalshi", "Polymarket"]
    assert app.radio(key="mi_segment_kalshi").options == ["All markets", "Sports"]
    assert "not investment, trading, legal or tax advice" in app.caption[-1].value


def market_info_tabs():
    return ["Trading over time", "Prices and results", "Who trades", "Next to Reddit", "How it works"]


def test_every_platform_and_kind_of_market_draws_without_error():
    app = open_page()
    for key, segments in market_info.SEGMENTS.items():
        app.radio(key="mi_platform").set_value(key).run()
        assert not app.exception
        for segment in segments:
            app.radio(key=f"mi_segment_{key}").set_value(segment).run()
            assert not app.exception, (key, segment)
            assert app.markdown, (key, segment)


def test_the_reddit_tab_of_polymarket_politics_has_a_topic_and_kalshi_all_has_none():
    app = open_page()
    app.radio(key="mi_platform").set_value("polymarket").run()
    app.radio(key="mi_segment_polymarket").set_value("politics").run()
    assert not app.exception
    assert app.selectbox(key="mi_topic").options == ["President and elections", "Congress"]
    app.radio(key="mi_platform").set_value("kalshi").run()
    assert not app.exception
    assert not [s for s in app.selectbox if s.key == "mi_topic"]


