from pathlib import Path

import pandas as pd
import pytest

from schema import COLUMNS, find_problems, read_trades

DATA = Path(__file__).parent.parent / "data"


def good_trades():
    return pd.DataFrame({
        "trade_time": ["2025-11-09 18:02:11", "2025-11-10 01:15:40"],
        "ticker": ["KXNFLGAME-25NOV09ATLIND-IND", "KXNBAGAME-25NOV09MIALAC-LAC"],
        "market_title": ["Atlanta at Indianapolis Winner? (Yes: Indianapolis)", "Miami vs LA Winner? (Yes: LA)"],
        "side": ["yes", "no"],
        "price_cents": [12, 55],
        "contracts": [40, 10],
        "role": ["taker", "maker"],
        "result": ["no", ""],
    })


def test_good_file_has_no_problems():
    assert find_problems(good_trades()) == []


def test_result_can_be_blank_for_unsettled_markets():
    trades = good_trades()
    trades["result"] = ""
    assert find_problems(trades) == []


@pytest.mark.parametrize("column", list(COLUMNS))
def test_every_column_is_required(column):
    problems = find_problems(good_trades().drop(columns=[column]))
    assert problems == [f"Missing column(s): {column}"]


def test_empty_file():
    assert find_problems(good_trades().iloc[0:0]) == ["The file has no trades."]


@pytest.mark.parametrize("column, bad_value, expected", [
    ("price_cents", 0, "price_cents"),
    ("price_cents", 100, "price_cents"),
    ("price_cents", 12.5, "price_cents"),
    ("contracts", 0, "contracts"),
    ("side", "maybe", "side"),
    ("role", "limit", "role"),
    ("result", "void", "result"),
    ("trade_time", "last Tuesday", "trade_time"),
    ("market_title", "", "market_title"),
])
def test_bad_value_is_reported_with_its_line(column, bad_value, expected):
    trades = good_trades()
    trades[column] = trades[column].astype(object)
    trades.loc[1, column] = bad_value
    problems = find_problems(trades)
    assert len(problems) == 1
    assert expected in problems[0] and "line 3" in problems[0]


@pytest.mark.parametrize("name", ["sample_beginner.csv", "sample_careful.csv"])
def test_sample_accounts_are_valid(name):
    trades = pd.read_csv(DATA / name, keep_default_na=False)
    assert find_problems(trades) == []
    assert list(trades.columns) == list(COLUMNS)
    assert len(trades) == 150
    assert trades["result"].isin(["yes", "no"]).all()


def test_read_trades_accepts_the_sample_files():
    for name in ("sample_beginner.csv", "sample_careful.csv"):
        trades, problems = read_trades(DATA / name)
        assert problems == []
        assert list(trades.columns) == list(COLUMNS)
        assert len(trades) == 150


def test_read_trades_tidies_capitals_and_spaces(tmp_path):
    file = tmp_path / "trades.csv"
    file.write_text(
        "Trade_Time, Ticker, Market_Title, Side, Price_Cents, Contracts, Role, Result\n"
        "2025-11-09 18:02:11, KXNFLGAME-25NOV09ATLIND-IND, Atlanta at Indianapolis, YES, 12, 40, Taker, No\n"
    )
    trades, problems = read_trades(file)
    assert problems == []
    assert trades.loc[0, ["side", "role", "result"]].tolist() == ["yes", "taker", "no"]
    assert trades.loc[0, "price_cents"] == 12


def test_read_trades_reports_problems_instead_of_trades(tmp_path):
    file = tmp_path / "trades.csv"
    file.write_text("trade_time,ticker,side\n2025-11-09 18:02:11,KXNFLGAME-25NOV09ATLIND-IND,yes\n")
    trades, problems = read_trades(file)
    assert trades is None
    assert problems == ["Missing column(s): market_title, price_cents, contracts, role, result"]


def test_read_trades_handles_a_file_that_is_not_a_csv(tmp_path):
    file = tmp_path / "trades.csv"
    file.write_bytes(b"")
    trades, problems = read_trades(file)
    assert trades is None
    assert problems == ["The file could not be read as a CSV."]
