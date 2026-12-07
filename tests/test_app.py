"""Runs the real app (without a browser) and clicks through the demo accounts and the older sample files."""
import re
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "app.py")


def open_app():
    """The app opens on Home; this goes on to the Edge Audit."""
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    app.segmented_control(key="tool").set_value("Edge Audit").run()
    assert not app.exception
    return app


def load_sample(app, file):
    """Audit one of the data files by uploading it (the demo accounts in the drop-down are different files)."""
    path = Path(APP).parent / "data" / file
    app.file_uploader[0].upload(file, path.read_bytes(), "text/csv").run()

def test_the_app_opens_on_the_home_page():
    app = AppTest.from_file(APP, default_timeout=60).run()
    assert not app.exception
    assert app.segmented_control(key="tool").options == ["Home", "Edge Audit", "Reddit Sentiment", "Market Information", "Rule Lab"]
    assert app.segmented_control(key="tool").value == "Home"
    assert len(app.title) == 0 and len(app.subheader) == 0       # the page has its own title bar and no tool is shown
    assert len(app.get("iframe")) == 1                            # the landing page, drawn in a frame


def test_the_home_page_has_no_leftovers_from_the_old_landing_page():
    from home_page import LANDING
    page = LANDING.read_text(encoding="utf-8")
    assert "Leo Morales" not in page and "localhost" not in page
    assert "{{ASSET}}" in page                                    # the picture and font addresses are filled in when it is shown
    for link in ("Edge Audit", "Reddit Sentiment", "Market Information"):
        assert f'data-go="{link}"' in page                        # each button presses a tool in the app's own switch


def test_the_home_pages_pictures_and_fonts_exist():
    import re
    from home_page import LANDING
    static = Path(APP).parent / "static" / "landing"
    files = re.findall(r"\{\{ASSET\}\}/([\w./-]+)", LANDING.read_text(encoding="utf-8"))
    assert files and all((static / name).exists() for name in files)


def test_the_home_page_switch_goes_to_a_tool_and_back():
    app = AppTest.from_file(APP, default_timeout=60).run()
    app.segmented_control(key="tool").set_value("Reddit Sentiment").run()
    assert app.subheader[0].value == "Reddit Sentiment"
    assert app.title[0].value == "Tally"
    app.segmented_control(key="tool").set_value("Home").run()
    assert not app.exception and len(app.title) == 0 and len(app.get("iframe")) == 1


def test_an_audit_link_opens_on_the_edge_audit():
    app = AppTest.from_file(APP, default_timeout=60)
    app.query_params["tool"] = "audit"
    app.run()
    assert not app.exception
    assert app.segmented_control(key="tool").value == "Edge Audit"


def result_tiles(app):
    """The coloured boxes (profit and loss, then the comparison), as (label, colour, number)."""
    tile = re.compile(r'<div style="[^"]*">(.*?)</div><div style="[^"]*color:(#\w+)">(.*?)</div>')
    return [tile.fullmatch(m.value).groups() for m in app.markdown if tile.fullmatch(m.value)]


def test_start_page_shows_no_audit_until_a_history_is_chosen():
    app = open_app()
    assert app.title[0].value == "Tally"
    assert len(app.metric) == 0
    assert "not investment, trading, legal or tax advice" in app.caption[-1].value


@pytest.mark.parametrize("sample, fees, taker, longshot, gap", [
    ("beginner", "$75.50", "89%", "31%", "-6.1 pts"),
    ("careful", "$76.94", "21%", "1%", "+2.5 pts"),
])
def test_sample_account_shows_the_four_numbers(sample, fees, taker, longshot, gap):
    app = open_app()
    load_sample(app, f"sample_{sample}.csv")
    assert not app.exception
    assert [m.value for m in app.metric[:4]] == [fees, taker, longshot, gap]
    assert [m.label for m in app.metric[:4]] == ["Fees paid", "Filled right away", "Stake in longshots", "Win rate minus price"]


@pytest.mark.parametrize("sample, before, after, on_stake, colour", [
    ("beginner", "-&#36;559.44", "-&#36;634.94", "-35.3%", "#d03b3b"),       # a loss is red
    ("careful", "+&#36;1,086.71", "+&#36;1,009.77", "+13.5%", "#006300"),    # a gain is green
])
def test_sample_account_shows_profit_and_loss_in_colour(sample, before, after, on_stake, colour):
    app = open_app()
    load_sample(app, f"sample_{sample}.csv")
    assert not app.exception
    assert result_tiles(app)[:3] == [
        ("Before fees", colour, before), ("After fees", colour, after), ("Return on stake, after fees", colour, on_stake),
    ]


def test_no_settled_trades_shows_a_note_instead_of_profit_and_loss():
    app = open_app()
    content = (Path(APP).parent / "data" / "sample_beginner.csv").read_text().replace(",yes\n", ",\n").replace(",no\n", ",\n")
    app.file_uploader[0].upload("open_trades.csv", content.encode(), "text/csv").run()
    assert not app.exception
    assert [label for label, *_ in result_tiles(app)] == [
        "Move beyond the public data", "Average move after you bought", "Price moved your way", "Beyond the public data, in dollars",
    ]                                                              # no profit tiles; the closing prices do not depend on the file's results
    assert any("no profit or loss to show yet" in note.value for note in app.info)
    assert any("no result to compare yet" in note.value for note in app.info)
    assert [m.value for m in app.metric[4:7]] == ["Fills right away", "Low prices", "Medium stakes"]    # still shown
    assert any("no profit or loss to chart yet" in note.value for note in app.info)
    assert [radio.label for radio in app.radio] == ["Break down by"]    # no traders to compare with
    assert list(app.tabs[3].dataframe[-1].value["Settled"]) == [0] * 6       # the leagues are still listed


@pytest.mark.parametrize("sample, order_style, price_range, stake_size", [
    ("beginner", "Fills right away", "Low prices", "Medium stakes"),
    ("careful", "Rests and waits", "Middle prices", "Medium stakes"),
])
def test_sample_account_shows_its_trader_profile(sample, order_style, price_range, stake_size):
    app = open_app()
    load_sample(app, f"sample_{sample}.csv")
    assert not app.exception
    assert [m.label for m in app.metric[4:7]] == ["Order style", "Price range", "Stake size"]
    assert [m.value for m in app.metric[4:7]] == [order_style, price_range, stake_size]


def test_the_public_data_is_always_sports_markets():
    app = open_app()
    load_sample(app, "sample_careful.csv")
    assert not app.exception
    assert [radio.label for radio in app.radio] == ["Compare your result with", "Break down by"]    # no choice of public data
    assert any("next to the public Kalshi data for sports markets" in caption.value for caption in app.caption)
    assert app.metric[6].value == "Medium stakes"             # against all markets, where trades run smaller, it would be large


def test_sample_account_is_compared_with_simulated_traders():
    app = open_app()
    load_sample(app, "sample_beginner.csv")
    assert not app.exception
    assert app.radio[0].value == "Traders like you"
    assert result_tiles(app)[3:6] == [
        ("Your result, after fees", "#d03b3b", "-&#36;634.94"),
        ("The middle simulated trader", "#d03b3b", "-&#36;242.94"),
        ("You finished ahead of", "#0b0b0b", "10%"),
    ]
    assert any("simulated traders, not real accounts" in caption.value for caption in app.caption)

    app.radio[0].set_value("All traders").run()
    assert not app.exception
    assert result_tiles(app)[3:6] == [
        ("Your result, after fees", "#d03b3b", "-&#36;634.94"),
        ("The middle simulated trader", "#d03b3b", "-&#36;98.53"),
        ("You finished ahead of", "#0b0b0b", "under 1%"),
    ]


def test_explanation_covers_the_profile_and_the_comparison():
    app = open_app()
    load_sample(app, "sample_careful.csv")
    assert not app.exception
    explanation = [m.value for m in app.markdown if m.value.startswith("**")]
    assert [text.split(".**")[0].strip("*") for text in explanation] == [
        "Profit and loss", "Fees", "How your orders filled", "Longshots", "Results against the price you paid",
        "Risk and streaks", "Price against the close", "Trader profile", "Compared with similar traders", "Leagues and bet types",
    ]


def test_each_part_of_the_audit_has_its_own_tab():
    app = open_app()
    assert len(app.tabs) == 0                                 # nothing to show until a history is chosen
    load_sample(app, "sample_beginner.csv")
    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Profit and loss", "Win rate by price", "Trader comparison", "Leagues and bet types", "Risk and streaks", "Price vs close",
        "Explanation",
    ]
    profit, price, traders, leagues, risk, close, explanation = app.tabs
    assert len(app.metric) == 11 and len(traders.metric) == 3 and len(risk.metric) == 4   # the four headline numbers sit above the tabs
    assert [len(tab.radio) for tab in app.tabs] == [0, 0, 1, 1, 0, 0, 0]
    assert any("Running total over time" in caption.value for caption in profit.caption)
    assert price.markdown[0].value == "#### Win rate minus price paid, by price band"
    assert [m.value for m in traders.markdown if m.value.startswith("####")] == ["#### Trader profile", "#### Compared with similar traders"]
    assert len(explanation.markdown) == 10
    assert [button.label for button in app.download_button[-2:]] == [
        "Download this audit (one-page PDF)", "Download this audit (text file)",
    ]


def test_risk_and_price_against_close_tabs_show_their_numbers():
    app = open_app()
    load_sample(app, "sample_beginner.csv")
    assert not app.exception
    risk, close = app.tabs[4], app.tabs[5]
    assert [m.label for m in risk.metric] == ["Deepest slump", "Longest losing streak", "Worst day", "Winners against losers"]
    assert [m.value for m in risk.metric][1] == "11 trades"                    # worked out from the sample file
    assert any("Counts the 150 settled trades" in caption.value for caption in risk.caption)
    tiles = [m.value for m in close.markdown if m.value.startswith("<div")]
    assert any("Move beyond the public data" in tile for tile in tiles)
    assert any("Counts 142 of your 150 trades" in caption.value for caption in close.caption)


def test_sample_account_is_broken_down_by_league_and_bet_type():
    app = open_app()
    load_sample(app, "sample_beginner.csv")
    assert not app.exception
    assert app.radio[1].label == "Break down by" and app.radio[1].value == "League"
    table = app.tabs[3].dataframe[-1].value
    assert list(table["League"]) == ["NFL", "College football", "NBA", "MLB", "NHL", "College basketball"]
    assert list(table["Trades"]) == [57, 43, 23, 13, 8, 6]
    assert table["Profit after fees ($)"].round(2).tolist() == [-216.41, -303.79, -109.96, 36.52, -93.39, 52.09]

    app.radio[1].set_value("Bet type").run()
    assert not app.exception
    table = app.tabs[3].dataframe[-1].value
    assert list(table["Bet type"]) == ["Game winners", "Point spreads", "Total points"]
    assert list(table["Trades"]) == [140, 6, 4]
    assert app.radio[0].value == "Traders like you"           # the other choice is left alone


def test_switching_the_comparison_keeps_the_fee_numbers():
    app = open_app()
    load_sample(app, "sample_beginner.csv")
    app.radio[0].set_value("All traders").run()
    assert not app.exception
    assert app.metric[0].value == "$75.50"


def test_uploading_a_good_file_shows_its_audit():
    app = open_app()
    content = (Path(APP).parent / "data" / "sample_careful.csv").read_bytes()
    app.file_uploader[0].upload("my_trades.csv", content, "text/csv").run()
    assert not app.exception
    assert app.metric[0].value == "$76.94"
    assert any("Uploaded file: my_trades.csv" in caption.value for caption in app.caption)


def test_uploading_a_bad_file_explains_the_problem_and_shows_no_audit():
    app = open_app()
    app.file_uploader[0].upload("wrong.csv", b"trade_time,ticker,side\n2025-11-09 18:02:11,KXNFLGAME-A,yes\n", "text/csv").run()
    assert not app.exception
    assert "Missing column(s): market_title, price_cents, contracts, role, result" in app.error[0].value
    assert len(app.metric) == 0


def test_there_is_no_demo_trader_menu_and_the_old_sample_buttons_are_gone():
    app = open_app()
    assert [button.key for button in app.button if (button.key or "").startswith("sample_")] == []
    assert len(app.selectbox) == 0
    assert len(app.metric) == 0                                # nothing is shown until a file is uploaded


@pytest.mark.parametrize("platform, key, trades", [
    ("Kalshi", "sports_maker", 320), ("Kalshi", "fall_specialist", 260),
    ("Polymarket", "election_pro", 280), ("Polymarket", "sports_pro", 300),
])
def test_each_demo_file_in_test_files_uploads_and_looks_like_a_professional(platform, key, trades):
    file = Path(APP).parent / "test_files" / f"demo_{platform.lower()}_{key}.csv"
    assert file.read_bytes() == (Path(APP).parent / "data" / file.name).read_bytes()
    app = open_app()
    app.segmented_control(key="platform").set_value(platform).run()
    app.file_uploader[0].upload(file.name, file.read_bytes(), "text/csv").run()
    assert not app.exception
    tiles = result_tiles(app)[:3]
    assert tiles[1][1] == "#006300"                           # ahead after fees
    ledger = pd.read_csv(file)
    assert len(ledger) == trades
    won = ledger["side"] == ledger["result"]
    stake = ledger["contracts"] * ledger["price_cents"] / 100
    assert 0.4 < won.mean() < 0.7 and (~won).sum() > 80       # plenty of losses: nobody wins all the time
    assert stake.median() > 100 and stake.max() > 1000        # large, varied positions


def test_the_test_trader_file_uploads_and_shares_no_trade_with_the_samples():
    import pandas as pd

    folder = Path(APP).parent
    test_file = folder / "tests" / "fixtures" / "summer_trader.csv"
    app = open_app()
    app.file_uploader[0].upload(test_file.name, test_file.read_bytes(), "text/csv").run()
    assert not app.exception
    assert [number for _, _, number in result_tiles(app)[:2]] == ["-&#36;89.19", "-&#36;158.79"]

    test_trades = pd.read_csv(test_file)
    assert test_trades["trade_time"].max() < "2025-09-01"      # the samples start on 1 Sep 2025
    for sample in ("sample_beginner.csv", "sample_careful.csv"):
        assert pd.read_csv(folder / "data" / sample)["trade_time"].min() >= "2025-09-01"

