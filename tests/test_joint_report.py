from pathlib import Path

import pandas as pd
import pytest

from joint import run_joint
from joint_report import as_joint_text, best_and_worst, joint_headline, joint_summary, match_summary, scorecard
from platforms import KALSHI, PLATFORMS, POLYMARKET
from risk import risk_report
from schema import read_trades

DATA = Path(__file__).parent.parent / "data"
BENCHMARKS = {p.key: pd.read_csv(DATA / p.benchmark_file) for p in PLATFORMS.values()}


@pytest.fixture(scope="module")
def both():
    kalshi, _ = read_trades(DATA / "demo_kalshi_sports_maker.csv", KALSHI)
    polymarket, _ = read_trades(DATA / "demo_polymarket_election_pro.csv", POLYMARKET)
    return run_joint({"kalshi": kalshi, "polymarket": polymarket}, BENCHMARKS, PLATFORMS)


def test_the_scorecard_reads_the_whole_history(both):
    rows = {measure: (reading, detail) for measure, reading, detail in scorecard(both, risk_report(both.ledger))}
    assert rows["Result after fees"][0] == "Ahead" and "+10.1%" in rows["Result after fees"][1]
    assert rows["Prices against the public data"][0].startswith("In line")
    assert rows["Strongest place so far"][0] == "Polymarket - Politics"
    assert rows["Weakest place so far"][0] == "Kalshi - Sports"


def test_best_and_worst_need_two_places_with_enough_trades(both):
    assert all(place is not None for place in best_and_worst(both))
    one_platform = run_joint({"kalshi": both.ledger[both.ledger["platform"] == "Kalshi"][list(KALSHI.columns)]}, BENCHMARKS, PLATFORMS)
    assert best_and_worst(one_platform) == (None, None)


def test_the_headline_has_four_tiles(both):
    labels = [label for label, _, _ in joint_headline(both)]
    assert labels == ["Fees paid", "Filled right away", "Stake in longshots", "Win rate minus price"]


def test_the_summary_names_both_platforms_and_never_advises(both):
    text = " ".join(f"{heading} {paragraph}" for heading, paragraph in joint_summary(both, risk_report(both.ledger)))
    assert "Kalshi" in text and "Polymarket" in text
    for advice in ("should", "recommend", "you ought"):
        assert advice not in text.lower()


def test_no_shared_event_is_said_plainly(both):
    assert match_summary(both).startswith("No event in these two histories was traded on both platforms")


def test_the_text_download_carries_both_disclaimers(both):
    risk = risk_report(both.ledger)
    text = as_joint_text("test", both, risk, joint_summary(both, risk))
    assert text.startswith("TALLY JOINT MARKETS AUDIT")
    assert KALSHI.disclaimer in text and POLYMARKET.disclaimer in text
    assert "SCORECARD" in text and "BY PLATFORM" in text and "BY TOPIC" in text
