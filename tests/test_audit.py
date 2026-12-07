from pathlib import Path

import pandas as pd
import pytest

from audit import BAND_LABELS, run_audit

DATA = Path(__file__).parent.parent / "data"


def four_trades():
    """Small enough to work out every answer by hand (see the comments in each test)."""
    return pd.DataFrame({
        "trade_time": ["2025-11-01 18:00:00", "2025-11-02 18:00:00", "2025-11-03 18:00:00", "2025-11-04 18:00:00"],
        "ticker": ["A", "B", "KXNFLGAME-25NOV03KCBUF-KC", "D"],
        "market_title": ["A", "B", "C", "D"],
        "side": ["yes", "yes", "no", "no"],
        "price_cents": [10, 50, 50, 80],
        "contracts": [100, 100, 20, 50],
        "role": ["taker", "taker", "maker", "taker"],
        "result": ["no", "yes", "yes", ""],       # lost, won, lost, not settled
    })


def small_benchmark():
    return pd.DataFrame({
        "segment": ["sports", "sports", "sports", "sports", "all", "all", "all", "all"],
        "role": ["taker", "taker", "maker", "taker"] * 2,
        "price": [10, 50, 50, 80] * 2,
        "excess_return_pp": [-1.5, -1.4, 1.4, 0.5, -9.0, -9.0, -9.0, -9.0],
    })


def test_totals():
    audit = run_audit(four_trades(), small_benchmark())
    assert audit.orders == 4
    # stakes: 100 x $0.10 = $10, 100 x $0.50 = $50, 20 x $0.50 = $10, 50 x $0.80 = $40
    assert audit.stake == pytest.approx(110)


def test_fees():
    audit = run_audit(four_trades(), small_benchmark())
    # $0.63 + $1.75 + $0.09 (resting order in a maker-fee series: 0.0175 x 20 x 0.50 x 0.50,
    # rounded up) + $0.56 (0.07 x 50 x 0.80 x 0.20)
    assert audit.fees == pytest.approx(3.03)
    assert audit.fees_pct_of_stake == pytest.approx(100 * 3.03 / 110)


def test_a_resting_order_outside_the_maker_fee_series_is_free():
    trades = four_trades()
    trades.loc[2, "ticker"] = "KXNBAGAME-25NOV03LALBOS-LAL"
    assert run_audit(trades, small_benchmark()).fees == pytest.approx(2.94)


def test_taker_share():
    assert run_audit(four_trades(), small_benchmark()).taker_pct_of_orders == pytest.approx(75)


def test_longshot_share_of_stake():
    # only the 10-cent trade is under 15 cents: $10 of $110
    assert run_audit(four_trades(), small_benchmark()).longshot_pct_of_stake == pytest.approx(100 * 10 / 110)


def test_a_14_cent_trade_is_a_longshot_and_a_15_cent_trade_is_not():
    trades = four_trades().iloc[[0, 1]].copy()
    trades["price_cents"] = [14, 15]
    assert run_audit(trades, small_benchmark()).longshot_pct_of_stake == pytest.approx(100 * 14 / 29)


def test_excess_return_by_band():
    bands = run_audit(four_trades(), small_benchmark()).by_band.set_index("band")
    assert list(bands.index) == BAND_LABELS
    # The unsettled 80-cent trade is left out, so the top band is empty.
    assert list(bands["trades"]) == [1, 0, 2, 0]

    low = bands.loc["1-14c"]          # one 10-cent trade that lost
    assert low["win_pct"] == 0
    assert low["excess_return_pp"] == pytest.approx(-10)
    assert low["benchmark_pp"] == pytest.approx(-1.5)
    assert low["margin_pp"] == pytest.approx(100 * 1.96 * (0.10 * 0.90) ** 0.5)

    mid = bands.loc["40-60c"]         # two 50-cent trades, one won
    assert mid["avg_price_cents"] == 50
    assert mid["win_pct"] == 50
    assert mid["excess_return_pp"] == pytest.approx(0)
    assert mid["benchmark_pp"] == pytest.approx(0)       # average of -1.4 (taker) and +1.4 (maker)
    assert mid["margin_pp"] == pytest.approx(100 * 1.96 * (0.25 + 0.25) ** 0.5 / 2)

    assert pd.isna(bands.loc["61-99c", "excess_return_pp"])
    assert not bands["enough_data"].any()


def test_benchmark_segment_is_selectable():
    bands = run_audit(four_trades(), small_benchmark(), segment="all").by_band.set_index("band")
    assert bands.loc["1-14c", "benchmark_pp"] == pytest.approx(-9)


@pytest.mark.parametrize("name, stake, fees, taker_pct, longshot_pct", [
    ("sample_beginner.csv", 1797.44, 75.50, 89, 31),     # stakes printed when the samples were built;
    ("sample_careful.csv", 7480.29, 76.94, 21, 1),       # fees checked against an exact-decimal recalculation
])
def test_sample_accounts(name, stake, fees, taker_pct, longshot_pct):
    trades = pd.read_csv(DATA / name, keep_default_na=False)
    audit = run_audit(trades, pd.read_csv(DATA / "benchmark.csv"))
    assert audit.orders == 150
    assert audit.stake == pytest.approx(stake)
    assert audit.fees == pytest.approx(fees)
    assert round(audit.taker_pct_of_orders) == taker_pct
    assert round(audit.longshot_pct_of_stake) == longshot_pct
    assert audit.by_band["trades"].sum() == 150
    assert audit.by_band["benchmark_pp"].notna().all()


def test_fees_are_split_by_role():
    audit = run_audit(four_trades(), small_benchmark())
    assert audit.taker_fees == pytest.approx(0.63 + 1.75 + 0.56)
    assert audit.maker_fees == pytest.approx(0.09)


def test_overall_excess_return():
    overall = run_audit(four_trades(), small_benchmark()).overall
    # three settled trades at 10, 50 and 50 cents; one of them won
    assert overall["trades"] == 3
    assert overall["avg_price_cents"] == pytest.approx(110 / 3)
    assert overall["win_pct"] == pytest.approx(100 / 3)
    assert overall["excess_return_pp"] == pytest.approx(-10 / 3)
    assert overall["benchmark_pp"] == pytest.approx(-0.5)        # average of -1.5, -1.4 and +1.4
    assert overall["margin_pp"] == pytest.approx(100 * 1.96 * (0.09 + 0.25 + 0.25) ** 0.5 / 3)
    assert not overall["enough_data"]


def test_a_history_with_no_settled_trades_still_audits():
    trades = four_trades()
    trades["result"] = ""
    audit = run_audit(trades, small_benchmark())
    assert audit.fees == pytest.approx(3.03)
    assert list(audit.by_band["trades"]) == [0, 0, 0, 0]
    assert audit.overall["trades"] == 0
    assert pd.isna(audit.overall["excess_return_pp"])


def test_profit_and_loss():
    audit = run_audit(four_trades(), small_benchmark())
    # Settled: 100 x 10c lost (-$10), 100 x 50c won (+$50), 20 x 50c lost (-$10). The 80c trade is not settled.
    assert audit.settled_orders == 3
    assert audit.settled_stake == pytest.approx(70)
    assert audit.payout == pytest.approx(100)                  # 100 winning contracts at $1 each
    assert audit.profit_before_fees == pytest.approx(30)
    assert audit.settled_fees == pytest.approx(0.63 + 1.75 + 0.09)
    assert audit.profit_after_fees == pytest.approx(30 - 2.47)


def test_ledger_lists_every_trade_in_time_order():
    trades = four_trades().iloc[[2, 0, 3, 1]]                   # shuffled on purpose
    ledger = run_audit(trades, small_benchmark()).ledger
    assert list(ledger["ticker"]) == ["A", "B", "KXNFLGAME-25NOV03KCBUF-KC", "D"]
    assert list(ledger["outcome"]) == ["lost", "won", "lost", "not settled"]
    assert list(ledger["profit_after_fees"].round(2))[:3] == [-10.63, 48.25, -10.09]
    assert pd.isna(ledger.loc[3, "profit_after_fees"])
    assert ledger.loc[3, "fee"] == pytest.approx(0.56)


@pytest.mark.parametrize("name, before_fees, after_fees", [
    ("sample_beginner.csv", -559.44, -634.94),     # before-fees figures printed when the samples were built
    ("sample_careful.csv", 1086.71, 1009.77),
])
def test_sample_account_profit_and_loss(name, before_fees, after_fees):
    trades = pd.read_csv(DATA / name, keep_default_na=False)
    audit = run_audit(trades, pd.read_csv(DATA / "benchmark.csv"))
    assert audit.settled_orders == 150
    assert audit.profit_before_fees == pytest.approx(before_fees)
    assert audit.profit_after_fees == pytest.approx(after_fees)
    assert audit.ledger["profit_after_fees"].sum() == pytest.approx(after_fees)


def sample_audit(name="sample_beginner.csv", change=None):
    from pathlib import Path

    from schema import read_trades

    root = Path(__file__).parent.parent
    trades = read_trades(root / "data" / name)[0]
    return run_audit(change(trades) if change else trades, pd.read_csv(root / "data" / "benchmark.csv"))


def test_breakdown_by_league_puts_every_trade_in_one_league():
    audit = sample_audit()
    leagues = audit.by_league.set_index("group")
    assert list(leagues.index) == ["NFL", "College football", "NBA", "MLB", "NHL", "College basketball"]    # biggest stake first
    assert list(leagues["orders"]) == [57, 43, 23, 13, 8, 6]
    assert leagues["orders"].sum() == audit.orders
    assert leagues["stake"].sum() == pytest.approx(audit.stake)
    assert leagues["stake_pct"].sum() == pytest.approx(100)
    assert leagues["fees"].sum() == pytest.approx(audit.fees)
    assert leagues["profit_after_fees"].sum() == pytest.approx(audit.profit_after_fees)
    assert leagues["trades"].sum() == audit.settled_orders
    assert leagues.loc["NFL", "profit_after_fees"] == pytest.approx(-216.41)
    assert list(leagues["enough_data"]) == [True, True, False, False, False, False]


def test_breakdown_by_bet_type_adds_up_to_the_same_totals():
    audit = sample_audit()
    bets = audit.by_bet_type.set_index("group")
    assert list(bets.index) == ["Game winners", "Point spreads", "Total points"]
    assert list(bets["orders"]) == [140, 6, 4]
    assert bets["stake"].sum() == pytest.approx(audit.stake)
    assert bets["profit_after_fees"].sum() == pytest.approx(audit.profit_after_fees)
    # The whole-history gap is the trade-weighted average of the gaps by bet type.
    assert (bets["excess_return_pp"] * bets["trades"]).sum() / bets["trades"].sum() == pytest.approx(audit.overall["excess_return_pp"])


def test_breakdown_leaves_results_blank_for_a_league_with_nothing_settled():
    def nba_still_open(trades):
        return trades.assign(result=trades["result"].where(~trades["ticker"].str.startswith("KXNBAGAME"), ""))

    leagues = sample_audit(change=nba_still_open).by_league.set_index("group")
    assert leagues.loc["NBA", "orders"] == 23 and leagues.loc["NBA", "trades"] == 0
    assert pd.isna(leagues.loc["NBA", "profit_after_fees"]) and pd.isna(leagues.loc["NBA", "excess_return_pp"])
    assert leagues.loc["NBA", "stake"] == pytest.approx(282.05)          # its stake and fees still count
    assert leagues.loc["NFL", "trades"] == 57


def test_breakdown_copes_with_no_settled_trades():
    audit = sample_audit(change=lambda trades: trades.assign(result=""))
    assert list(audit.by_league["orders"]) == [57, 43, 23, 13, 8, 6]
    assert audit.by_league["trades"].sum() == 0
    assert audit.by_league["profit_after_fees"].isna().all()
