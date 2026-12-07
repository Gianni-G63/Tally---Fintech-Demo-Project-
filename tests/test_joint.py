from pathlib import Path

import pandas as pd
import pytest

from audit import run_audit
from joint import run_joint
from platforms import KALSHI, PLATFORMS, POLYMARKET
from schema import read_trades

DATA = Path(__file__).parent.parent / "data"
KALSHI_FILE, POLYMARKET_FILE = "demo_kalshi_sports_maker.csv", "demo_polymarket_election_pro.csv"
BENCHMARKS = {p.key: pd.read_csv(DATA / p.benchmark_file) for p in PLATFORMS.values()}


def trades(name, platform):
    frame, problems = read_trades(DATA / name, platform)
    assert problems == []
    return frame


@pytest.fixture(scope="module")
def both():
    return run_joint(
        {"kalshi": trades(KALSHI_FILE, KALSHI), "polymarket": trades(POLYMARKET_FILE, POLYMARKET)}, BENCHMARKS, PLATFORMS,
    )


def test_the_joint_totals_are_the_sums_of_the_two_audits(both):
    audits = list(both.audits.values())
    assert both.orders == sum(a.orders for a in audits)
    for field in ("stake", "fees", "payout", "profit_before_fees", "profit_after_fees", "settled_stake", "settled_fees"):
        assert getattr(both, field) == pytest.approx(sum(getattr(a, field) for a in audits)), field
    assert both.settled_orders == sum(a.settled_orders for a in audits)
    assert len(both.ledger) == both.orders


def test_the_combined_win_rate_table_counts_every_settled_trade_once(both):
    assert both.by_band["trades"].sum() == both.settled_orders == both.overall["trades"]


def test_each_platform_keeps_its_own_fees(both):
    table = both.by_platform.set_index("platform")
    assert list(table.index) == ["Kalshi", "Polymarket"]
    assert table.loc["Kalshi", "fees"] == pytest.approx(both.audits["kalshi"].fees)
    assert table.loc["Polymarket", "profit_after_fees"] == pytest.approx(both.audits["polymarket"].profit_after_fees)


def test_every_trade_has_a_platform_and_a_shared_topic(both):
    assert set(both.ledger["platform"]) == {"Kalshi", "Polymarket"}
    assert set(both.ledger["topic"]) <= {"Sports", "Politics", "Crypto", "Economy and finance", "Other"}
    kalshi_topics = set(both.ledger.loc[both.ledger["platform"] == "Kalshi", "topic"])
    assert kalshi_topics == {"Sports"}                         # that file is all sports
    assert "Politics" in set(both.ledger.loc[both.ledger["platform"] == "Polymarket", "topic"])
    assert both.by_topic["orders"].sum() == both.orders
    assert both.by_arena["orders"].sum() == both.orders
    assert both.by_arena["profit_after_fees"].sum() == pytest.approx(both.profit_after_fees)


def test_the_ledger_is_in_time_order(both):
    assert both.ledger["trade_time"].is_monotonic_increasing


def test_one_file_alone_gives_a_joint_audit_of_that_platform():
    only = run_joint({"polymarket": trades(POLYMARKET_FILE, POLYMARKET)}, BENCHMARKS, PLATFORMS)
    alone = run_audit(trades(POLYMARKET_FILE, POLYMARKET), BENCHMARKS["polymarket"], "all", POLYMARKET)
    assert list(only.audits) == ["polymarket"] and only.matches.empty
    assert only.profit_after_fees == pytest.approx(alone.profit_after_fees)
    assert only.fees == pytest.approx(alone.fees)
    assert list(only.by_platform["platform"]) == ["Polymarket"]


def test_a_kalshi_game_and_a_polymarket_game_on_the_same_day_are_matched():
    kalshi = pd.DataFrame({
        "trade_time": ["2025-05-12 18:00:00"], "ticker": ["KXMLBGAME-25MAY12STLPHI-PHI"],
        "market_title": ["St. Louis vs Philadelphia Winner? (Yes: Philadelphia)"], "side": ["yes"], "price_cents": [40],
        "contracts": [100], "role": ["taker"], "result": ["yes"],
    })
    polymarket = pd.DataFrame({
        "trade_time": ["2025-05-12 19:00:00"], "ticker": ["mlb-stl-phi-2025-05-12"], "market_title": ["Cardinals vs. Phillies"],
        "side": ["Cardinals"], "price_cents": [58.0], "contracts": [100.0], "role": ["taker"], "result": ["Phillies"],
    })
    joint = run_joint({"kalshi": kalshi, "polymarket": polymarket}, BENCHMARKS, PLATFORMS)
    assert len(joint.matches) == 1
    event = joint.matches.iloc[0]
    assert event["stance"] == "Opposite sides"
    assert event["combined_profit"] == pytest.approx(joint.profit_after_fees)
    assert joint.profit_after_fees == pytest.approx(60 - joint.fees - 58)


def test_a_history_with_nothing_settled_still_works():
    kalshi = trades(KALSHI_FILE, KALSHI).head(20).assign(result="")
    joint = run_joint({"kalshi": kalshi}, BENCHMARKS, PLATFORMS)
    assert joint.settled_orders == 0 and joint.overall["trades"] == 0
    assert joint.orders == 20
