import pandas as pd
import pytest

from closing import MIN_WINDOW_TRADES, closing_report, load_closing


def trades(rows):
    frame = pd.DataFrame(rows, columns=["trade_time", "ticker", "side", "price_cents", "contracts", "role"])
    frame["trade_time"] = pd.to_datetime(frame["trade_time"])
    frame["league"] = "NFL"
    return frame


def closing_frame(rows):
    return pd.DataFrame(rows, columns=["ticker", "side", "close_side", "live_end", "window_trades", "window_contracts"]).assign(
        live_end=lambda frame: pd.to_datetime(frame["live_end"])
    )


def public(price, role, move, share_up=0.5):
    return {"segment": "sports", "role": role, "price": price, "avg_move_cents": move, "sd_move_cents": 5.0, "share_up": share_up}


def test_the_move_is_the_close_of_your_side_minus_your_price_and_is_set_against_the_public_data():
    ledger = trades([
        ("2025-11-01 10:00", "A", "yes", 40, 10, "taker"),    # close 50: moved +10; public move at 40c for takers is -2
        ("2025-11-01 11:00", "B", "no", 70, 20, "maker"),     # close 60: moved -10; public move at 70c for makers is +3
    ])
    closing = closing_frame([
        ("A", "yes", 50.0, "2025-11-01 20:00", 10, 500), ("B", "no", 60.0, "2025-11-01 20:00", 10, 500),
    ])
    benchmark = pd.DataFrame([public(40, "taker", -2.0, 0.4), public(70, "maker", 3.0, 0.6)])
    report = closing_report(ledger, closing, benchmark, "sports")
    assert (report.used, report.unmatched, report.thin, report.late) == (2, 0, 0, 0)
    assert report.avg_move == pytest.approx(0.0)                  # (+10 - 10) / 2
    assert report.avg_public_move == pytest.approx(0.5)           # (-2 + 3) / 2
    assert report.excess == pytest.approx(((10 - -2) + (-10 - 3)) / 2)
    assert report.share_up == pytest.approx(50) and report.share_up_public == pytest.approx(50)
    assert report.dollars == pytest.approx((10 * 12 + 20 * -13) / 100)
    assert set(report.by_role["role"]) == {"taker", "maker"}


def test_trades_without_a_usable_close_are_counted_but_left_out():
    ledger = trades([
        ("2025-11-01 10:00", "A", "yes", 40, 10, "taker"),    # fine
        ("2025-11-01 10:00", "NOPE", "yes", 40, 10, "taker"),  # no closing price for this market
        ("2025-11-01 10:00", "THIN", "yes", 40, 10, "taker"),  # market closed on too few trades
        ("2025-11-01 22:00", "A", "yes", 97, 10, "taker"),    # after the market was nearly settled
    ])
    closing = closing_frame([
        ("A", "yes", 50.0, "2025-11-01 20:00", 10, 500),
        ("THIN", "yes", 50.0, "2025-11-01 20:00", MIN_WINDOW_TRADES - 1, 5),
    ])
    benchmark = pd.DataFrame([public(40, "taker", -2.0), public(97, "taker", -5.0)])
    report = closing_report(ledger, closing, benchmark, "sports")
    assert (report.trades, report.used, report.unmatched, report.thin, report.late) == (4, 1, 1, 1, 1)


def test_no_closing_price_at_all_gives_no_report():
    ledger = trades([("2025-11-01 10:00", "NOPE", "yes", 40, 10, "taker")])
    assert closing_report(ledger, closing_frame([]), pd.DataFrame([public(40, "taker", 0.0)]), "sports") is None


def test_bands_keep_price_order_and_show_empty_ones():
    ledger = trades([("2025-11-01 10:00", "A", "yes", 40, 10, "taker")])
    closing = closing_frame([("A", "yes", 50.0, "2025-11-01 20:00", 10, 500)])
    report = closing_report(ledger, closing, pd.DataFrame([public(40, "taker", 0.0)]), "sports")
    assert list(report.by_band["band"]) == ["1-14c", "15-39c", "40-60c", "61-99c"]
    assert list(report.by_band["trades"]) == [0, 0, 1, 0]
    assert not report.by_band["enough_data"].any()


def test_load_closing_gives_kalshi_both_sides_and_polymarket_lower_case_outcomes(tmp_path):
    kalshi = tmp_path / "k.parquet"
    pd.DataFrame({
        "ticker": ["A", "B"], "close_yes": [70.0, 20.0], "live_end": pd.to_datetime(["2025-11-01"] * 2),
        "window_trades": [5, 5], "window_contracts": [50, 50],
    }).to_parquet(kalshi)
    loaded = load_closing(kalshi, ["A"], kalshi_style=True).set_index("side")
    assert loaded.loc["yes", "close_side"] == 70.0 and loaded.loc["no", "close_side"] == 30.0

    poly = tmp_path / "p.parquet"
    pd.DataFrame({
        "slug": ["g1", "g1"], "outcome": ["Reds", "Blue Jays"], "close_cents": [35.5, 64.5],
        "live_end": pd.to_datetime(["2025-11-01"] * 2), "window_trades": [5, 5], "window_contracts": [50, 50],
    }).to_parquet(poly)
    loaded = load_closing(poly, ["g1"], kalshi_style=False).set_index("side")
    assert loaded.loc["reds", "close_side"] == 35.5 and loaded.loc["blue jays", "close_side"] == 64.5
