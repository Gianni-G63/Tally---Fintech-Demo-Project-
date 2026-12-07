from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest

from detect import check_platform, id_shares, read_upload
from platforms import KALSHI, POLYMARKET

DATA = Path(__file__).parent.parent / "data"
DEMOS = {
    "kalshi": ["demo_kalshi_sports_maker.csv", "demo_kalshi_fall_specialist.csv", "sample_beginner.csv", "sample_careful.csv"],
    "polymarket": ["demo_polymarket_sports_pro.csv", "demo_polymarket_election_pro.csv"] + [
        f"polymarket_sample_{name}.csv" for name in ("sports_bettor", "politics_bettor", "crypto_scalper", "longshot_hunter", "patient_maker")
    ],
}
PLATFORM = {"kalshi": KALSHI, "polymarket": POLYMARKET}


def frame(ticker, side="yes", price=40):
    return pd.DataFrame({"ticker": [ticker] * 3, "side": [side] * 3, "price_cents": [price] * 3})


@pytest.mark.parametrize("key", ["kalshi", "polymarket"])
def test_every_demo_and_sample_file_is_recognised_as_its_own_platform(key):
    for name in DEMOS[key]:
        trades = pd.read_csv(DATA / name, keep_default_na=False)
        shares = id_shares(trades["ticker"])
        assert shares[key] == 1.0, name
        other = "polymarket" if key == "kalshi" else "kalshi"
        assert shares[other] == 0.0, name


@pytest.mark.parametrize("key", ["kalshi", "polymarket"])
def test_every_demo_and_sample_file_is_refused_by_the_other_platforms_section(key):
    other = POLYMARKET if key == "kalshi" else KALSHI
    for name in DEMOS[key]:
        upload = read_upload(BytesIO((DATA / name).read_bytes()), other)
        assert upload.trades is None and upload.wrong_file.startswith("Error: This file type is not supported")
        assert f"looks like a {PLATFORM[key].name} trade history" in upload.wrong_file


@pytest.mark.parametrize("key", ["kalshi", "polymarket"])
def test_every_demo_and_sample_file_goes_through_its_own_section_with_no_warning(key):
    for name in DEMOS[key]:
        upload = read_upload(BytesIO((DATA / name).read_bytes()), PLATFORM[key])
        assert upload.wrong_file is None and upload.problems == [] and upload.warnings == [], name
        assert len(upload.trades) > 0


def test_a_file_that_mixes_both_platforms_is_refused_by_either_section():
    mixed = pd.concat([frame("KXNFLGAME-25NOV09ATLIND-IND"), frame("will-the-panthers-win-super-bowl-2026", "Panthers")])
    for platform in (KALSHI, POLYMARKET):
        error, _ = check_platform(mixed, platform)
        assert error.startswith("Error:") and "mixes Kalshi and Polymarket" in error


def test_ids_that_look_like_neither_give_a_warning_and_go_ahead():
    error, warnings = check_platform(frame("Bitcoin_100k"), POLYMARKET)
    assert error is None and len(warnings) == 1 and warnings[0].startswith("Warning:")
    error, warnings = check_platform(frame("bitcoin"), KALSHI)
    assert error is None and len(warnings) == 1 and "Kalshi" in warnings[0]


def test_a_polymarket_file_that_reads_like_kalshi_numbers_gets_a_warning():
    error, warnings = check_platform(frame("will-it-rain-tomorrow", "yes", 40), POLYMARKET)
    assert error is None and len(warnings) == 1 and "belongs in the Kalshi section" in warnings[0]
    assert check_platform(frame("will-it-rain-tomorrow", "yes", 40.5), POLYMARKET) == (None, [])


def test_lowercase_kalshi_tickers_are_still_kalshi():
    assert id_shares(pd.Series(["kxnflgame-25nov09atlind-ind"]))["kalshi"] == 1.0


def test_the_joint_boxes_get_wording_that_names_the_box():
    error, _ = check_platform(frame("will-it-rain-tomorrow"), KALSHI, "box")
    assert error.endswith("Please put it in the Polymarket box.")


def test_a_file_with_no_rows_or_no_ticker_column_goes_on_to_the_usual_checks():
    upload = read_upload(BytesIO(b"trade_time,side\n2025-11-09 18:02:11,yes\n"), KALSHI)
    assert upload.wrong_file is None and "Missing column(s)" in upload.problems[0]
    assert read_upload(BytesIO(b""), KALSHI).problems == ["The file could not be read as a CSV."]
