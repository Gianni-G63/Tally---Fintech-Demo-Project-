import io
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import trader_profile
from audit import run_audit
from schema import read_trades
from trader_profile import compare, describe

ROOT = Path(__file__).parent.parent


@pytest.fixture(scope="module")
def benchmark():
    return pd.read_csv(ROOT / "data" / "benchmark.csv")


@pytest.fixture(scope="module")
def stake_sizes():
    return pd.read_csv(ROOT / "data" / "stake_sizes.csv")


def ledger_of(name, benchmark, change=None):
    """A sample account's trades with their results. `change` edits the file's rows first."""
    rows = pd.read_csv(ROOT / "data" / f"sample_{name}.csv", dtype=str, keep_default_na=False)
    if change:
        rows = change(rows)
    trades, problems = read_trades(io.StringIO(rows.to_csv(index=False)))
    assert not problems
    return run_audit(trades, benchmark).ledger


def history(taker_orders, maker_orders, price_cents=50, stake=20.0):
    """Just the columns a profile is read from."""
    return pd.DataFrame({
        "role": ["taker"] * taker_orders + ["maker"] * maker_orders,
        "price_cents": price_cents,
        "stake": stake,
    })


@pytest.mark.parametrize("name, segment, expected", [
    ("beginner", "sports", ("taker", "low", "medium")),
    ("careful", "sports", ("maker", "middle", "medium")),
    ("careful", "all", ("maker", "middle", "large")),       # trades across all markets run smaller
])
def test_sample_accounts_get_the_profile_they_were_built_for(name, segment, expected, benchmark, stake_sizes):
    profile = describe(ledger_of(name, benchmark), benchmark, stake_sizes, segment)
    assert (profile.order_style, profile.price_range, profile.stake_size) == expected


def test_profile_carries_the_numbers_behind_each_label(benchmark, stake_sizes):
    profile = describe(ledger_of("beginner", benchmark), benchmark, stake_sizes, "sports")
    assert profile.orders == 150
    assert profile.taker_pct == pytest.approx(100 * 134 / 150)
    assert profile.avg_price_cents == pytest.approx(30.77, abs=0.01)
    assert profile.longshot_pct == pytest.approx(100 * 53 / 150)
    assert profile.median_stake == pytest.approx(9.19)
    assert (profile.public_small_below, profile.public_median_stake, profile.public_large_above) == (7.74, 19.04, 47.94)


def test_public_data_is_centred_on_fifty_cents(benchmark, stake_sizes):
    """Every public trade is counted from both sides, so the two prices always add up to a dollar."""
    for segment in ("sports", "all"):
        assert describe(history(1, 1), benchmark, stake_sizes, segment).public_avg_price_cents == pytest.approx(50)


@pytest.mark.parametrize("taker_orders, maker_orders, expected", [
    (67, 33, "taker"), (66, 34, "mixed"), (50, 50, "mixed"), (34, 66, "mixed"), (33, 67, "maker"),
])
def test_order_style_needs_two_thirds_of_orders_one_way(taker_orders, maker_orders, expected, benchmark, stake_sizes):
    assert describe(history(taker_orders, maker_orders), benchmark, stake_sizes, "sports").order_style == expected


@pytest.mark.parametrize("price_cents, expected", [(39, "low"), (40, "middle"), (60, "middle"), (61, "high")])
def test_price_range_follows_the_average_price_paid(price_cents, expected, benchmark, stake_sizes):
    assert describe(history(5, 5, price_cents), benchmark, stake_sizes, "sports").price_range == expected


@pytest.mark.parametrize("stake, expected", [(7.73, "small"), (7.74, "medium"), (47.94, "medium"), (47.95, "large")])
def test_stake_size_is_set_by_thirds_of_the_public_trades(stake, expected, benchmark, stake_sizes):
    assert describe(history(5, 5, stake=stake), benchmark, stake_sizes, "sports").stake_size == expected


@pytest.mark.parametrize("group", ["similar", "everyone"])
def test_same_history_always_gets_the_same_comparison(group, benchmark):
    ledger = ledger_of("beginner", benchmark)
    first, second = (compare(ledger, benchmark, "sports", group, traders=400) for _ in range(2))
    assert first.traders == len(first.results) == 400
    assert first.trades == 150
    assert np.array_equal(first.results, second.results)
    assert first.yours == pytest.approx(-634.94)
    assert first.low <= first.typical <= first.high


def test_traders_like_you_average_what_the_public_win_rates_predict(benchmark):
    ledger = ledger_of("beginner", benchmark)
    win_rate = benchmark[benchmark["segment"] == "sports"].set_index(["role", "price"])["win_rate"]
    chance = win_rate.reindex(pd.MultiIndex.from_frame(ledger[["role", "price_cents"]])).to_numpy()
    expected = (ledger["contracts"] * chance).sum() - ledger["stake"].sum() - ledger["fee"].sum()
    comparison = compare(ledger, benchmark, "sports", "similar")
    # 10,000 traders pin the average down to a few dollars.
    assert comparison.results.mean() == pytest.approx(expected, abs=5 * comparison.results.std() / 100)


def test_traders_like_you_can_only_end_where_the_history_could(benchmark):
    ledger = ledger_of("careful", benchmark)
    comparison = compare(ledger, benchmark, "sports", "similar", traders=400)
    cost = ledger["stake"].sum() + ledger["fee"].sum()
    assert comparison.results.min() >= -cost - 0.005                       # every trade lost
    assert comparison.results.max() <= ledger["contracts"].sum() - cost + 0.005    # every trade won


def test_all_traders_pay_fees_too(benchmark):
    """Before fees the whole market breaks even, so its simulated traders end below zero on average."""
    comparison = compare(ledger_of("careful", benchmark), benchmark, "sports", "everyone")
    assert comparison.results.mean() < 0


def test_winning_every_trade_beats_almost_every_simulated_trader(benchmark):
    ledger = ledger_of("beginner", benchmark, lambda rows: rows.assign(result=rows["side"]))
    for group in ("similar", "everyone"):
        assert compare(ledger, benchmark, "sports", group, traders=2_000).ahead_of_pct > 99


def test_losing_every_trade_beats_almost_none(benchmark):
    ledger = ledger_of("beginner", benchmark, lambda rows: rows.assign(result=rows["side"].map({"yes": "no", "no": "yes"})))
    for group in ("similar", "everyone"):
        assert compare(ledger, benchmark, "sports", group, traders=2_000).ahead_of_pct < 1


def test_unsettled_trades_are_left_out_of_the_comparison(benchmark):
    def leave_first_fifty_open(rows):
        rows.loc[rows.index[:50], "result"] = ""
        return rows

    comparison = compare(ledger_of("beginner", benchmark, leave_first_fifty_open), benchmark, "sports", traders=200)
    assert comparison.trades == 100


def test_nothing_to_compare_until_a_trade_settles(benchmark):
    ledger = ledger_of("beginner", benchmark, lambda rows: rows.assign(result=""))
    assert compare(ledger, benchmark, "sports") is None


def test_long_histories_are_simulated_in_batches(benchmark, monkeypatch):
    monkeypatch.setattr(trader_profile, "DRAWS_AT_ONCE", 150 * 70)        # 70 traders at a time
    comparison = compare(ledger_of("beginner", benchmark), benchmark, "sports", "similar", traders=400)
    assert len(comparison.results) == 400
