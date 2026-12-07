from datetime import date
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import rule_lab
from fees import fee_dollars
from rule_lab import Rule, lucky_find_chance, rule_report, run_rule, verdict

APP = str(Path(__file__).parent.parent / "app.py")


def market_table(rows):
    """rows: (ticker, first_time, yes_won, p_open, c_open, dollars). The other entry points are left empty."""
    table = pd.DataFrame(rows, columns=["ticker", "first_time", "yes_won", "p_open", "c_open", "dollars"])
    table["first_time"] = pd.to_datetime(table["first_time"])
    table["last_time"] = table["first_time"] + pd.Timedelta(days=1)
    for name in rule_lab.ENTRY_POINTS:
        if name != "open":
            table[f"p_{name}"], table[f"c_{name}"] = float("nan"), float("nan")
    table["league"] = rule_lab.league_of(table["ticker"])
    table["bet_type"] = rule_lab.bet_type_of(table["ticker"])
    return table


MARKETS = market_table([
    ("KXNFLGAME-25NOV02KCBUF-KC", "2025-11-01 10:00", True, 80.0, 5000, 20000),    # favorite is yes at 80, wins
    ("KXNFLGAME-25NOV02KCBUF-BUF", "2025-11-01 10:00", False, 20.0, 5000, 20000),   # underdog yes at 20, loses
    ("KXNBAGAME-25NOV03LALBOS-BOS", "2025-11-02 10:00", False, 60.0, 5000, 20000),  # favorite yes at 60, loses
    ("KXHIGHNY-25NOV03-T60", "2025-11-03 10:00", False, 30.0, 5000, 20000),         # favorite is no at 70, wins
    ("KXHIGHNY-25NOV04-T50", "2025-11-04 10:00", True, 2.0, 50, 20000),             # 2 cents: 5,000 contracts, only 50 traded
])


def test_the_favorite_is_the_side_that_costs_more_and_each_trade_is_worked_out_from_its_price():
    ledger = run_rule(MARKETS, Rule(side="favorite", min_market_dollars=100, fee="none"))
    by_ticker = ledger.set_index("ticker")
    kc = by_ticker.loc["KXNFLGAME-25NOV02KCBUF-KC"]
    assert (kc["side"], kc["price_cents"], kc["contracts"], kc["won"]) == ("yes", 80.0, 125.0, True)
    assert kc["stake"] == pytest.approx(100) and kc["profit_after_fees"] == pytest.approx(25)       # 125 contracts win 20 cents each
    assert by_ticker.loc["KXNFLGAME-25NOV02KCBUF-BUF", "side"] == "no"                             # the favorite there is no at 80
    assert by_ticker.loc["KXNFLGAME-25NOV02KCBUF-BUF", "profit_after_fees"] == pytest.approx(25)
    assert by_ticker.loc["KXNBAGAME-25NOV03LALBOS-BOS", "profit_after_fees"] == pytest.approx(-by_ticker.loc["KXNBAGAME-25NOV03LALBOS-BOS", "stake"])
    assert by_ticker.loc["KXHIGHNY-25NOV03-T60", "side"] == "no" and by_ticker.loc["KXHIGHNY-25NOV03-T60", "price_cents"] == 70.0


def test_fees_follow_the_fee_schedule_and_come_off_every_trade():
    ledger = run_rule(MARKETS, Rule(side="yes", price_min=80, price_max=80, min_market_dollars=100))
    expected = fee_dollars(125, 80.0, "taker", "KXNFLGAME-25NOV02KCBUF-KC")
    assert ledger.loc[0, "fee"] == pytest.approx(expected) and expected > 0
    assert ledger.loc[0, "profit_after_fees"] == pytest.approx(25 - expected)
    free = run_rule(MARKETS, Rule(side="yes", price_min=80, price_max=80, min_market_dollars=100, fee="none"))
    assert free.loc[0, "fee"] == 0


def test_a_price_only_counts_if_enough_traded_to_fill_the_stake():
    longshots = Rule(side="yes", price_min=1, price_max=5, min_market_dollars=100)
    assert run_rule(MARKETS, longshots).empty                                   # 5,000 contracts wanted, 50 traded
    assert len(run_rule(MARKETS, Rule(side="yes", price_min=1, price_max=5, min_market_dollars=100, fillable=False))) == 1


def test_filters_pick_the_league_the_dates_and_the_size_of_market():
    nfl = run_rule(MARKETS, Rule(topic_kind=rule_lab.LEAGUE, topic="NFL", min_market_dollars=100))
    assert set(nfl["league"]) == {"NFL"} and len(nfl) == 2
    november_2 = run_rule(MARKETS, Rule(start=date(2025, 11, 2), end=date(2025, 11, 3), min_market_dollars=100))
    assert set(november_2["ticker"]) == {"KXNBAGAME-25NOV03LALBOS-BOS", "KXHIGHNY-25NOV03-T60"}
    assert run_rule(MARKETS, Rule(min_market_dollars=1_000_000)).empty
    assert rule_report(MARKETS, Rule(min_market_dollars=1_000_000)) is None


def test_the_report_adds_up_and_the_luck_test_is_centred_on_a_fair_market():
    result = rule_report(MARKETS, Rule(side="favorite", min_market_dollars=100, fee="none"))
    assert result.markets == 4 and result.stake == pytest.approx(sum(result.ledger["stake"]))
    assert result.profit_after == pytest.approx(result.profit_before) and result.fees == 0
    assert result.win_rate == 75.0
    low, high = result.luck_range
    assert low == pytest.approx(-high) and high > 0
    assert 0 <= result.chance_by_luck <= 1
    # A fair market of sure things: winning at the price it asks is no better than luck.
    fair = market_table([(f"KXNFLGAME-25NOV0{i}A-A", "2025-11-01", i % 2 == 0, 50.0, 5000, 20000) for i in range(1, 9)])
    fair_result = rule_report(fair, Rule(side="yes", fee="none", min_market_dollars=100))
    assert fair_result.chance_by_luck > 0.2


def test_a_good_result_in_many_markets_is_not_put_down_to_luck_but_a_few_markets_are_flagged_too_few():
    many = market_table([(f"KXNFLGAME-25NOV{i}-A", "2025-11-01", True, 50.0, 5000, 20000) for i in range(100)])
    won_all = rule_report(many, Rule(side="yes", fee="none", min_market_dollars=100))
    assert won_all.chance_by_luck < 0.001 and "rarely" in verdict(won_all)
    assert "too few" in verdict(rule_report(MARKETS, Rule(min_market_dollars=100)))


def test_the_tables_cut_the_trades_by_year_price_league_and_market_size():
    result = rule_report(MARKETS, Rule(side="favorite", min_market_dollars=100))
    assert list(result.by_year["Year"]) == ["2025"] and result.by_year["markets"].sum() == result.markets
    assert result.by_band["markets"].sum() == result.markets and result.by_group["markets"].sum() == result.markets
    assert list(result.by_size["Market size"]) == ["$10,000 to $100,000"]


def test_trying_many_rules_makes_a_lucky_one_likely():
    assert lucky_find_chance(1) == pytest.approx(0.05)
    assert lucky_find_chance(20) == pytest.approx(0.6415, abs=1e-3)


def test_the_page_opens_from_a_link_and_tests_a_rule():
    app = AppTest.from_file(APP, default_timeout=180)
    app.query_params["tool"] = "rules"
    app.run()
    assert not app.exception
    assert app.subheader[0].value == "Rule Lab"
    app.button[0].click().run()
    assert not app.exception
    assert [tab.label for tab in app.tabs] == ["Profit over time", "Risk", "Where it worked", "The trades", "How it works"]
    assert any("Markets entered" in metric.label for metric in app.metric)


def test_an_example_fills_in_the_settings_and_a_narrow_rule_that_matches_nothing_says_so():
    app = AppTest.from_file(APP, default_timeout=180)
    app.query_params["tool"] = "rules"
    app.run()
    app.selectbox(key="rl_example").set_value("Longshots right after a market opens").run()
    assert app.session_state["rl_side"] == "underdog" and app.session_state["rl_price"] == (1, 15)
    app.selectbox(key="rl_size").set_value(100_000).run()
    app.selectbox(key="rl_kind").set_value("bet_type").run()
    app.button[0].click().run()
    assert not app.exception



def polymarket_table(rows):
    """rows: (slug, first_time, first_outcome_won, p_open, c_open, dollars, category, taker_rate)."""
    table = market_table([(slug, time, won, price, contracts, dollars) for slug, time, won, price, contracts, dollars, _, _ in rows])
    table["category"] = [row[6] for row in rows]
    table["taker_rate"] = [row[7] for row in rows]
    table["league"] = table["category"]
    table["bet_type"] = "Other events"
    return table


POLY = polymarket_table([
    ("will-a-win", "2025-01-01 10:00", True, 80.0, 5000, 20000, "Sports", 0.05),
    ("will-b-win", "2025-01-02 10:00", False, 80.0, 5000, 20000, "Politics - other", 0.01),
])


def test_polymarket_fees_use_the_markets_kind_and_makers_pay_nothing():
    ledger = run_rule(POLY, Rule(platform="polymarket", side="yes", min_market_dollars=100))
    by_slug = ledger.set_index("ticker")
    assert by_slug.loc["will-a-win", "fee"] == pytest.approx(125 * 0.05 * 0.8 * 0.2)
    assert by_slug.loc["will-b-win", "fee"] == pytest.approx(125 * 0.01 * 0.8 * 0.2)
    maker = run_rule(POLY, Rule(platform="polymarket", side="yes", min_market_dollars=100, fee="maker"))
    assert (maker["fee"] == 0).all()
    assert rule_lab.sports_mask(POLY, "polymarket").tolist() == [True, False]
    assert len(run_rule(POLY, Rule(platform="polymarket", topic_kind=rule_lab.SPORTS, min_market_dollars=100))) == 1
    result = rule_report(POLY, Rule(platform="polymarket", min_market_dollars=100))
    assert result.group_label == "Topic" and set(result.by_group["Topic"]) == {"Sports", "Politics - other"}
    assert "Polymarket" in rule_lab.describe(Rule(platform="polymarket")) and "first-listed" in rule_lab.describe(Rule(platform="polymarket", side="yes"))


def test_the_chart_explanations_follow_the_rule():
    from rule_lab_words import profit_caption, risk_caption, slice_caption
    many = market_table([(f"KXNFLGAME-25NOV{i:02d}-A", f"2025-11-{1 + i % 28:02d}", i % 10 != 0, 75.0 if i % 2 else 60.0, 5000, 20000) for i in range(120)])
    winning = rule_report(many, Rule(side="yes", fee="none", min_market_dollars=100))
    losing = rule_report(many, Rule(side="no", fee="none", min_market_dollars=100))
    assert "120 markets" in profit_caption(winning) and "ended at +$" in profit_caption(winning)
    assert "ended at -$" in profit_caption(losing)
    assert "deepest point" in risk_caption(winning)
    text = slice_caption(winning, winning.by_band, "Price paid", "price band the side was bought in")
    assert "price band" in text and "Every one of them made money" in text
    assert "Every one of them lost money" in slice_caption(losing, losing.by_band, "Price paid", "price band")


def test_the_page_switches_to_polymarket(monkeypatch):
    app = AppTest.from_file(APP, default_timeout=180)
    app.query_params["tool"] = "rules"
    app.query_params["platform"] = "polymarket"
    app.query_params["example"] = "3"
    app.run()
    assert not app.exception
    assert app.radio(key="rl_platform").value == "polymarket"
    assert any("Polymarket" in str(markdown.value) for markdown in app.markdown)


