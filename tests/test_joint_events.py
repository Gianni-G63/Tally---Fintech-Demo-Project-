import pandas as pd

from joint_events import MATCH_COLUMNS, OPPOSITE, SAME, UNCLEAR, find_matches


def row(platform, ticker, title, side, price, contracts, result="", time="2025-05-12 18:00:00"):
    stake = contracts * price / 100
    won = side == result
    profit = (contracts * won - stake) if result else None
    return {
        "platform": platform, "trade_time": pd.Timestamp(time), "ticker": ticker, "market_title": title, "side": side,
        "price_cents": price, "contracts": contracts, "stake": stake, "profit_after_fees": profit,
    }


def ledger(*rows):
    return pd.DataFrame(rows)


KALSHI_TITLE = "St. Louis vs Philadelphia Winner? (Yes: Philadelphia)"


def test_the_same_game_is_matched_across_platforms_and_the_side_is_read():
    trades = ledger(
        row("Kalshi", "KXMLBGAME-25MAY12STLPHI-PHI", KALSHI_TITLE, "yes", 40, 100, "yes"),           # backs Philadelphia
        row("Polymarket", "mlb-stl-phi-2025-05-12", "Cardinals vs. Phillies", "Phillies", 44, 50, "Phillies"),
    )
    # the title order is the slug order, so Cardinals is stl and Phillies is phi
    matches = find_matches(trades)
    assert list(matches.columns) == MATCH_COLUMNS and len(matches) == 1
    event = matches.iloc[0]
    assert event["stance"] == SAME and event["how"].startswith("Same game")
    assert round(event["kalshi_price"], 1) == 40 and round(event["polymarket_price"], 1) == 44
    assert round(event["price_gap"], 1) == -4                  # Kalshi was 4 cents cheaper for the same team
    assert round(event["combined_profit"], 2) == round(60 + 28, 2)


def test_a_no_on_kalshi_backs_the_other_team():
    trades = ledger(
        row("Kalshi", "KXMLBGAME-25MAY12STLPHI-PHI", KALSHI_TITLE, "no", 55, 100, "yes"),            # backs St. Louis, loses
        row("Polymarket", "mlb-stl-phi-2025-05-12", "Cardinals vs. Phillies", "Phillies", 44, 100, "Phillies"),
    )
    assert find_matches(trades).iloc[0]["stance"] == OPPOSITE


def test_the_teams_can_come_in_either_order_and_a_different_date_is_not_a_match():
    kalshi = row("Kalshi", "KXMLBGAME-25MAY12STLPHI-PHI", KALSHI_TITLE, "yes", 40, 10, "yes")
    flipped = row("Polymarket", "mlb-phi-stl-2025-05-12", "Phillies vs. Cardinals", "Phillies", 44, 10, "Phillies")
    assert len(find_matches(ledger(kalshi, flipped))) == 1
    other_day = row("Polymarket", "mlb-phi-stl-2025-05-13", "Phillies vs. Cardinals", "Phillies", 44, 10, "Phillies")
    assert find_matches(ledger(kalshi, other_day)).empty


def test_a_game_traded_on_one_platform_only_is_not_a_match():
    trades = ledger(
        row("Kalshi", "KXMLBGAME-25MAY12STLPHI-PHI", KALSHI_TITLE, "yes", 40, 10, "yes"),
        row("Polymarket", "mlb-tor-cin-2025-05-12", "Blue Jays vs. Reds", "Reds", 44, 10, "Reds"),
    )
    assert find_matches(trades).empty


def test_college_league_codes_are_translated():
    trades = ledger(
        row("Kalshi", "KXNCAAFGAME-25AUG29GTCOLO-COLO", "Georgia Tech vs Colorado Winner? (Yes: Colorado)", "yes", 30, 10, "no"),
        row("Polymarket", "cfb-gt-colo-2025-08-29", "Georgia Tech vs. Colorado", "Georgia Tech", 66, 10, "Georgia Tech"),
    )
    # the Kalshi teams string is GTCOLO; the Polymarket codes are gt and colo
    event = find_matches(trades).iloc[0]
    assert event["stance"] == OPPOSITE


def test_similar_wording_is_a_possible_match_with_yes_no_sides():
    trades = ledger(
        row("Kalshi", "KXPRES-24", "Will Kamala Harris win the 2024 US presidential election?", "yes", 45, 100, "no"),
        row("Polymarket", "will-kamala-harris-win-the-2024-us-presidential-election",
            "Will Kamala Harris win the 2024 US Presidential Election?", "no", 52, 100, "no"),
    )
    event = find_matches(trades).iloc[0]
    assert event["how"].startswith("Possible match") and event["stance"] == OPPOSITE


def test_different_questions_are_not_matched_by_wording():
    trades = ledger(
        row("Kalshi", "KXFED-25DEC", "Will the Fed cut rates in December?", "yes", 45, 10, "no"),
        row("Polymarket", "will-bitcoin-hit-100k", "Will Bitcoin reach $100,000 in December?", "yes", 30, 10, "no"),
    )
    assert find_matches(trades).empty


def test_a_team_name_that_cannot_be_read_gives_an_unclear_stance():
    trades = ledger(
        row("Kalshi", "KXMLBGAME-25MAY12STLPHI-PHI", KALSHI_TITLE, "yes", 40, 10, "yes"),
        row("Polymarket", "mlb-stl-phi-2025-05-12", "Cardinals vs. Phillies", "Redbirds", 44, 10, "Phillies"),
    )
    assert find_matches(trades).iloc[0]["stance"] == UNCLEAR
    assert pd.isna(find_matches(trades).iloc[0]["price_gap"])


def test_an_empty_ledger_gives_an_empty_table():
    assert list(find_matches(ledger(row("Kalshi", "KXA-1", "x", "yes", 40, 1))).columns) == MATCH_COLUMNS


def test_unsettled_trades_leave_the_profit_blank():
    trades = ledger(
        row("Kalshi", "KXMLBGAME-25MAY12STLPHI-PHI", KALSHI_TITLE, "yes", 40, 10),
        row("Polymarket", "mlb-stl-phi-2025-05-12", "Cardinals vs. Phillies", "Phillies", 44, 10),
    )
    assert pd.isna(find_matches(trades).iloc[0]["combined_profit"])
