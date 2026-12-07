import pandas as pd
import pytest

from fees import MAKER_FEE_SERIES, NO_FEE_SERIES, fee_at_rate, fee_dollars, fee_rate

NBA_GAME = "KXNBAGAME-25NOV01LALBOS-LAL"      # not in the schedule's table: resting orders are free
NFL_GAME = "KXNFLGAME-25NOV02KCBUF-KC"        # in the table: resting orders pay the maker fee


# 100 contracts; expected fees are the "General Trading Fees Table" in Kalshi's fee schedule.
@pytest.mark.parametrize("price_cents, expected", [
    (1, 0.07),
    (5, 0.34),     # 0.3325 rounds up
    (10, 0.63),
    (15, 0.90),
    (25, 1.32),    # 1.3125 rounds up
    (50, 1.75),    # the memo's "1.75 cents on a 50-cent contract"
    (75, 1.32),
    (90, 0.63),
    (99, 0.07),
])
def test_taker_fee_matches_the_fee_schedule(price_cents, expected):
    assert fee_dollars(100, price_cents, "taker", NBA_GAME) == pytest.approx(expected)
    assert fee_dollars(100, price_cents, "taker", NFL_GAME) == pytest.approx(expected)


# 1 contract; the same table's "Fee for 1 contract" column.
@pytest.mark.parametrize("price_cents, expected", [(1, 0.01), (15, 0.01), (20, 0.02), (50, 0.02), (80, 0.02), (85, 0.01)])
def test_taker_fee_on_one_contract_matches_the_fee_schedule(price_cents, expected):
    assert fee_dollars(1, price_cents, "taker", NBA_GAME) == pytest.approx(expected)


def test_fee_always_rounds_up_to_the_next_cent():
    # 0.07 x 3 x 0.05 x 0.95 = 0.9975 cents, charged as 1 cent
    assert fee_dollars(3, 5, "taker", NBA_GAME) == pytest.approx(0.01)
    # 0.0175 x 1 x 0.50 x 0.50 = 0.4375 cents, charged as 1 cent
    assert fee_dollars(1, 50, "maker", NFL_GAME) == pytest.approx(0.01)


def test_exact_cent_amounts_are_not_rounded_up():
    assert fee_dollars(100, 50, "taker", NBA_GAME) * 100 == pytest.approx(175)
    assert fee_dollars(200, 50, "taker", NBA_GAME) * 100 == pytest.approx(350)
    assert fee_dollars(400, 50, "maker", NFL_GAME) * 100 == pytest.approx(175)


def test_resting_orders_pay_the_maker_fee_in_listed_series():
    # 0.0175 x 100 x 0.50 x 0.50 = 43.75 cents, charged as 44 cents
    assert fee_dollars(100, 50, "maker", NFL_GAME) == pytest.approx(0.44)
    # 0.0175 x 100 x 0.10 x 0.90 = 15.75 cents, charged as 16 cents
    assert fee_dollars(100, 10, "maker", "KXMLBGAME-25OCT01NYYBOS-NYY") == pytest.approx(0.16)


def test_resting_orders_are_free_in_every_other_series():
    assert fee_dollars(100, 50, "maker", NBA_GAME) == 0
    assert fee_dollars(100, 50, "maker", "KXNFLSPREAD-25NOV02KCBUF-KC3") == 0


def test_the_series_is_the_whole_text_before_the_first_dash():
    # KXNBA (the championship) is in the table; KXNBAGAME only starts with the same letters.
    assert fee_dollars(100, 50, "maker", "KXNBA-26-BOS") == pytest.approx(0.44)
    assert fee_dollars(100, 50, "maker", "KXNBAGAME-25NOV01LALBOS-LAL") == 0
    assert fee_dollars(100, 50, "maker", "kxnflgame-25nov02kcbuf-kc") == pytest.approx(0.44)


def test_no_fee_series_are_free_for_takers_and_makers():
    assert fee_dollars(100, 50, "taker", "KXBTCY-26DEC31-B100000") == 0
    assert fee_dollars(100, 50, "maker", "KXBTCY-26DEC31-B100000") == 0


def test_combos_pay_double_the_maker_fee_and_the_normal_taker_fee():
    combo = "KXMVENBASINGLEGAME-S20250000D40A5B7-0410039F183"
    # 2 x 0.0175 x 100 x 0.50 x 0.50 = 87.5 cents, charged as 88 cents
    assert fee_dollars(100, 50, "maker", combo) == pytest.approx(0.88)
    assert fee_dollars(100, 50, "taker", combo) == pytest.approx(1.75)


def test_series_lists_match_the_fee_schedule():
    assert len(MAKER_FEE_SERIES) == 76
    assert len(NO_FEE_SERIES) == 10
    assert not MAKER_FEE_SERIES & NO_FEE_SERIES
    assert {"KXNFLGAME", "KXNCAAFGAME", "KXMLBGAME"} <= MAKER_FEE_SERIES
    assert not {"KXNBAGAME", "KXNHLGAME", "KXNCAAMBGAME"} & MAKER_FEE_SERIES


def test_works_on_whole_columns():
    trades = pd.DataFrame({
        "contracts": [100, 1, 100, 100],
        "price_cents": [50, 50, 50, 50],
        "role": ["taker", "taker", "maker", "maker"],
        "ticker": [NBA_GAME, NFL_GAME, NBA_GAME, NFL_GAME],
    })
    fees = fee_dollars(trades["contracts"], trades["price_cents"], trades["role"], trades["ticker"])
    assert list(fees) == pytest.approx([1.75, 0.02, 0.0, 0.44])


def test_rate_and_rounding_can_be_used_separately():
    tickers = ["KXNBAGAME-25NOV09LALBOS-LAL", "KXNFLGAME-25NOV09KCBUF-KC", "KXNBAGAME-25NOV09LALBOS-LAL"]
    rates = fee_rate(["taker", "maker", "maker"], tickers)
    assert list(rates) == [0.07, 0.0175, 0.0]
    assert list(fee_at_rate(rates, 10, 50)) == [0.18, 0.05, 0.0]
    assert list(fee_at_rate(rates, 10, 50)) == list(fee_dollars(10, 50, ["taker", "maker", "maker"], tickers))
