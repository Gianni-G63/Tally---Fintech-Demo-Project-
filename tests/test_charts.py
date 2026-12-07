from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from audit import run_audit
from charts import GAIN, LOSS, PUBLIC, YOURS, breakdown_chart, comparison_chart, profit_chart
from schema import read_trades
from trader_profile import Comparison, compare

DATA = Path(__file__).parent.parent / "data"


def test_profit_chart_hover_shows_what_fees_took():
    audit = run_audit(read_trades(DATA / "sample_beginner.csv")[0], pd.read_csv(DATA / "benchmark.csv"))
    before, fees, after = profit_chart(audit.ledger).data
    assert [before.name, fees.name, after.name] == ["Before fees", "Taken by fees so far", "After fees"]
    assert fees.showlegend is False
    # At every trade the fees so far are the gap between the two lines, ending at the total.
    assert list(fees.customdata) == pytest.approx(list(before.y - after.y))
    assert fees.customdata[-1] == pytest.approx(75.50)
    assert before.y[-1] == pytest.approx(-559.44) and after.y[-1] == pytest.approx(-634.94)


def test_comparison_chart_shows_every_simulated_trader_and_marks_your_result():
    root = Path(__file__).parent.parent
    benchmark = pd.read_csv(root / "data" / "benchmark.csv")
    ledger = run_audit(read_trades(root / "data" / "sample_beginner.csv")[0], benchmark).ledger
    for group in ("similar", "everyone"):
        fig = comparison_chart(compare(ledger, benchmark, "sports", group))
        bars, line, label = fig.data[0], fig.layout.shapes[0], fig.layout.annotations[0]
        assert sum(bars.y) == pytest.approx(100)              # the far ends are gathered in, not dropped
        assert 25 <= len(bars.y) <= 60
        assert bars.marker.color == PUBLIC and line.line.color == YOURS
        assert line.x0 == line.x1 == pytest.approx(-634.94)
        assert fig.layout.xaxis.range[0] <= line.x0 <= fig.layout.xaxis.range[1]
        assert label.text == "<b>You: -$634.94</b>"
        assert "or more" in bars.hovertext[-1] and "% of simulated traders" in bars.hovertext[0]


def test_comparison_chart_copes_with_a_result_far_from_the_simulated_traders():
    results = np.linspace(-50, 50, 1001)
    for yours in (-400.0, 0.0, 900.0):
        comparison = Comparison("similar", 1001, 10, results, yours, 50.0, 0.0, -45.0, 45.0)
        fig = comparison_chart(comparison)
        assert fig.layout.xaxis.range[0] <= yours <= fig.layout.xaxis.range[1]
        assert sum(fig.data[0].y) == pytest.approx(100)


def test_comparison_chart_copes_with_every_simulated_trader_ending_level():
    fig = comparison_chart(Comparison("similar", 100, 1, np.full(100, -5.0), -5.0, 50.0, -5.0, -5.0, -5.0))
    assert sum(fig.data[0].y) == pytest.approx(100)


def test_breakdown_chart_has_a_signed_bar_for_every_league():
    root = Path(__file__).parent.parent
    benchmark = pd.read_csv(root / "data" / "benchmark.csv")
    trades = read_trades(root / "data" / "sample_beginner.csv")[0]
    trades["result"] = trades["result"].where(~trades["ticker"].str.startswith("KXNHLGAME"), "")    # NHL still open
    bars = breakdown_chart(run_audit(trades, benchmark).by_league).data[0]
    # Drawn from the bottom up, so the league with the biggest stake ends at the top.
    assert list(bars.y) == ["College basketball", "NHL", "MLB", "NBA", "College football", "NFL"]
    assert list(bars.text) == ["+$52.09", "not settled", "+$36.52", "-$109.96", "-$303.79", "-$216.41"]
    assert list(bars.marker.color) == [GAIN, LOSS, GAIN, LOSS, LOSS, LOSS]
    assert bars.x[1] == 0
    assert "57 trades, $713.50 staked (40% of your stake)" in bars.hovertext[-1]
    assert "57 settled: -$216.41 after fees" in bars.hovertext[-1] and "None settled yet" in bars.hovertext[1]
