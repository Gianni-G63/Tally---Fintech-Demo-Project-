"""Runs the real app (without a browser) on the Joint Markets page and on the wrong-file checks."""
from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

APP = str(Path(__file__).parent.parent / "app.py")
DATA = Path(APP).parent / "data"
KALSHI_FILE, POLYMARKET_FILE = "demo_kalshi_sports_maker.csv", "demo_polymarket_sports_pro.csv"
ERROR = "Error: This file type is not supported"


def open_audit(platform):
    app = AppTest.from_file(APP, default_timeout=120).run()
    app.segmented_control(key="tool").set_value("Edge Audit").run()
    app.segmented_control(key="platform").set_value(platform).run()
    assert not app.exception
    return app


def upload(app, index, name):
    app.file_uploader[index].upload(name, (DATA / name).read_bytes(), "text/csv").run()
    assert not app.exception


def test_the_platform_switch_has_joint_markets_after_the_two_platforms():
    app = open_audit("Kalshi")
    assert app.segmented_control(key="platform").options == ["Kalshi", "Polymarket", "Joint Markets"]


@pytest.mark.parametrize("platform, wrong_file, other", [
    ("Kalshi", POLYMARKET_FILE, "Polymarket"), ("Polymarket", KALSHI_FILE, "Kalshi"),
])
def test_a_file_in_the_wrong_section_is_a_red_error_and_shows_no_audit(platform, wrong_file, other):
    app = open_audit(platform)
    upload(app, 0, wrong_file)
    assert len(app.error) == 1 and app.error[0].value.startswith(ERROR)
    assert f"looks like a {other} trade history" in app.error[0].value
    assert "right market drop-down menu" in app.error[0].value
    assert len(app.metric) == 0


def test_the_right_file_in_its_own_section_has_no_error_or_warning():
    for platform, name in (("Kalshi", KALSHI_FILE), ("Polymarket", POLYMARKET_FILE)):
        app = open_audit(platform)
        upload(app, 0, name)
        assert len(app.error) == 0 and len(app.warning) == 0
        assert len(app.metric) > 0


def test_joint_markets_opens_with_two_upload_boxes_and_no_audit():
    app = open_audit("Joint Markets")
    assert len(app.file_uploader) == 2
    assert len(app.metric) == 0 and len(app.tabs) == 0


def test_joint_markets_audits_both_files_together():
    app = open_audit("Joint Markets")
    upload(app, 0, KALSHI_FILE)
    upload(app, 1, POLYMARKET_FILE)
    assert len(app.error) == 0
    assert [tab.label for tab in app.tabs] == [
        "Scorecard", "Platform comparison", "Profit and loss", "Win rate by price", "Topics", "Risk and streaks",
        "Same events", "Explanation",
    ]
    assert app.metric[0].label == "Fees paid"
    text = " ".join(m.value for m in app.markdown)
    assert "Platform by platform" in text and "Overall" in text


def test_joint_markets_works_with_one_file():
    app = open_audit("Joint Markets")
    upload(app, 1, POLYMARKET_FILE)
    assert len(app.error) == 0 and len(app.tabs) == 8
    assert any("Upload both files" in info.value for info in app.info)


def test_a_file_in_the_wrong_joint_box_is_refused_with_a_message_that_names_the_box():
    app = open_audit("Joint Markets")
    upload(app, 0, POLYMARKET_FILE)
    assert len(app.error) == 1 and app.error[0].value.startswith(ERROR)
    assert app.error[0].value.endswith("Please put it in the Polymarket box.")
    assert len(app.tabs) == 0
    upload(app, 1, KALSHI_FILE)
    assert len(app.error) == 2
    assert len(app.tabs) == 0


def test_one_good_file_and_one_wrong_file_still_audits_the_good_one():
    app = open_audit("Joint Markets")
    upload(app, 0, KALSHI_FILE)
    upload(app, 1, KALSHI_FILE)
    assert len(app.error) == 1 and "Kalshi trade history" in app.error[0].value
    assert len(app.tabs) == 8


def test_the_same_events_tab_shows_a_game_traded_on_both_platforms():
    header = "trade_time,ticker,market_title,side,price_cents,contracts,role,result\n"
    kalshi = header + "2025-05-12 18:00:00,KXMLBGAME-25MAY12STLPHI-PHI,St. Louis vs Philadelphia Winner? (Yes: Philadelphia),yes,40,100,taker,yes\n"
    polymarket = header + "2025-05-12 19:00:00,mlb-stl-phi-2025-05-12,Cardinals vs. Phillies,Phillies,44.0,50.0,taker,Phillies\n"
    app = open_audit("Joint Markets")
    app.file_uploader[0].upload("k.csv", kalshi.encode(), "text/csv").run()
    app.file_uploader[1].upload("p.csv", polymarket.encode(), "text/csv").run()
    assert not app.exception and len(app.error) == 0
    text = " ".join(m.value for m in app.markdown)
    assert "1 event was traded on both platforms: 1 on the same side" in text
    assert [m.label for m in app.metric][-3] == "Events on both platforms"


def test_the_joint_demo_pair_uploads_cleanly_and_shares_thirty_games():
    folder = Path(APP).parent / "test_files"
    app = open_audit("Joint Markets")
    for index, name in enumerate(("demo_joint_kalshi.csv", "demo_joint_polymarket.csv")):
        app.file_uploader[index].upload(name, (folder / name).read_bytes(), "text/csv").run()
    assert not app.exception and len(app.error) == 0 and len(app.warning) == 0
    text = " ".join(m.value for m in app.markdown)
    assert "30 events were traded on both platforms: 23 on the same side, 7 on opposite sides" in text


def test_the_joint_demo_files_belong_in_their_own_sections_only():
    folder = Path(APP).parent / "test_files"
    for platform, name in (("Kalshi", "demo_joint_polymarket.csv"), ("Polymarket", "demo_joint_kalshi.csv")):
        app = open_audit(platform)
        app.file_uploader[0].upload(name, (folder / name).read_bytes(), "text/csv").run()
        assert len(app.error) == 1 and app.error[0].value.startswith(ERROR)
