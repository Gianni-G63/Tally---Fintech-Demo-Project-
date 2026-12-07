import pandas as pd
import pytest

from risk import MIN_TRADES, risk_report


def ledger(profits, stake=100.0):
    """A ledger of settled trades, one a day, each with the given profit after fees."""
    return pd.DataFrame({
        "trade_time": pd.date_range("2025-10-01", periods=len(profits), freq="D"),
        "stake": stake,
        "profit_after_fees": [float(p) for p in profits],
        "outcome": ["won" if p > 0 else "lost" for p in profits],
    })


def test_nothing_settled_gives_no_report():
    open_trades = ledger([1.0]).assign(outcome="not settled", profit_after_fees=float("nan"))
    assert risk_report(open_trades) is None


def test_slump_streaks_and_days_worked_out_by_hand():
    # running total: 10, 5, -15, -25, -10, 10 (back at the old high of 10)
    report = risk_report(ledger([10, -5, -20, -10, 15, 20]))
    assert report.deepest == pytest.approx(35)                  # from the high of 10 down to -25
    assert report.deepest_pct == pytest.approx(100 * 35 / 600)
    assert (report.longest_losing, report.longest_winning) == (3, 2)
    assert report.longest_losing_cost == pytest.approx(-35)
    assert report.longest_losing_from == pd.Timestamp("2025-10-02")
    assert report.worst_day == -20 and report.best_day == 20
    assert report.win_rate == pytest.approx(100 * 3 / 6)
    assert report.profit_factor == pytest.approx(45 / 35)
    worst = report.slumps.iloc[0]
    assert worst["depth"] == pytest.approx(35)
    assert worst["from"] == pd.Timestamp("2025-10-01") and worst["bottom"] == pd.Timestamp("2025-10-04")
    assert worst["back"] == pd.Timestamp("2025-10-06")
    assert worst["trades"] == 3                                  # three trades after the high: -5, -20, -10


def test_a_history_that_starts_with_losses_has_a_slump_from_zero_that_is_not_yet_recovered():
    report = risk_report(ledger([-10, -10, 5]))
    assert report.deepest == pytest.approx(20)
    assert pd.isna(report.slumps.iloc[0]["back"])
    assert report.slumps.iloc[0]["from"] == pd.Timestamp("2025-10-01")


def test_no_losses_means_no_slump_and_no_profit_factor():
    report = risk_report(ledger([5, 5, 5]))
    assert report.deepest == 0 and report.longest_losing == 0
    assert report.profit_factor is None and report.slumps.empty


def test_luck_ranges_need_enough_trades_and_are_the_same_every_time():
    assert risk_report(ledger([1, -1] * (MIN_TRADES // 2 - 1))).shuffled_slump is None
    profits = [30, -20, 10, -10, -30, 40, -5, 25, -15, 5, 20, -25]
    first, again = risk_report(ledger(profits)), risk_report(ledger(profits))
    assert first.shuffled_slump == again.shuffled_slump and first.shuffled_losing == again.shuffled_losing
    low, middle, high = first.shuffled_slump
    assert 0 <= low <= middle <= high
    assert 1 <= first.shuffled_losing[0] <= first.shuffled_losing[2] <= 12


def test_trades_are_taken_in_the_order_they_filled():
    shuffled = ledger([10, -5, -20, -10, 15, 20]).iloc[[4, 1, 5, 0, 3, 2]]
    assert risk_report(shuffled).deepest == pytest.approx(35)
