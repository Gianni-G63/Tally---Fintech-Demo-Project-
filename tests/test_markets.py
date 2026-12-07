import pandas as pd
import pytest

from markets import bet_type_of, league_of


def one(sort, ticker):
    return sort(pd.Series([ticker]))[0]


@pytest.mark.parametrize("ticker, league, bet_type", [
    ("KXNFLGAME-25NOV09ATLIND-IND", "NFL", "Game winners"),
    ("KXNFLSPREAD-25NOV09ATLIND-IND7", "NFL", "Point spreads"),
    ("KXNFLTOTAL-25NOV09ATLIND-45", "NFL", "Total points"),
    ("KXNCAAFGAME-25NOV08OSUMICH-OSU", "College football", "Game winners"),
    ("KXNCAAFSPREAD-25NOV08OSUMICH-OSU3", "College football", "Point spreads"),
    ("KXNCAAMBGAME-25NOV12INDMARQ-IND", "College basketball", "Game winners"),
    ("KXNCAAMBTOTAL-25NOV12INDMARQ-140", "College basketball", "Total points"),
    ("KXMARMAD-26-DUKE", "College basketball", "Other bets"),
    ("KXNBAGAME-25NOV09LALBOS-LAL", "NBA", "Game winners"),
    ("KXWNBAGAME-25SEP09LVPHX-LV", "WNBA", "Game winners"),         # not counted as NBA
    ("KXMLBGAME-25JUL04NYYBOS-NYY", "MLB", "Game winners"),
    ("KXNHLGAME-25NOV09UTASJ-SJ", "NHL", "Game winners"),
    ("KXEPLGAME-25NOV09LEEAVL-LEE", "Soccer", "Game winners"),
    ("KXATPMATCH-25NOV09SINZVE-SIN", "Tennis", "Game winners"),
    ("KXUSOMENSINGLES-25-SIN", "Tennis", "Other bets"),             # the tennis US Open
    ("KXUSOPEN-25-YOUNG", "Golf", "Other bets"),                    # the golf US Open
    ("KXUFCFIGHT-25NOV09SALMED-SAL", "UFC and boxing", "Game winners"),
    ("KXF1RACE-25SAOPAULO-VER", "Motor racing", "Game winners"),
    ("KXNFLANYTD-25NOV09NYJNE-TAYLOR", "NFL", "Player props"),
    ("KXNBAPTS-25NOV09UTA-MARKKANEN35", "NBA", "Player props"),
    ("KXNBAEAST-26-BOS", "NBA", "Other bets"),                      # a conference winner, not an assists prop
    ("KXSB-26-KC", "NFL", "Other bets"),
    ("KXMVENFLSINGLEGAME-S2025-ABC", "NFL", "Combos"),              # a combo, although the series ends in GAME
    ("KXMVESPORTSMULTIGAMEEXTENDED-S2025-ABC", "Mixed sports", "Combos"),
    ("KXNFLMENTION-25NOV09DALLV-BLITZ", "Other markets", "Other bets"),    # what an announcer says
    ("KXFEDDECISION-25DEC-H0", "Other markets", "Other bets"),
    ("kxnflgame-25nov09atlind-ind", "NFL", "Game winners"),         # capitals do not matter
    ("NFLGAME", "NFL", "Game winners"),                             # nor does a missing dash
])
def test_league_and_bet_type_are_read_from_the_series(ticker, league, bet_type):
    assert (one(league_of, ticker), one(bet_type_of, ticker)) == (league, bet_type)


@pytest.mark.parametrize("ticker, league", [
    ("KXNCAAMBACHAMP-25-LSU", "College baseball"),                  # not men's basketball (NCAAMB)
    ("KXWMARMAD-26-USC", "Women's college basketball"),
    ("KXNCAAWBGAME-25NOV12APPWVU-WVU", "Women's college basketball"),
    ("KXNCAAMBIGTEN-25-ILL", "College basketball"),
    ("KXBIG10REG-26-WIS", "College basketball"),                    # a conference's regular-season title
    ("KXEUROLEAGUEGAME-25NOV12VIRMTA-VIR", "EuroLeague basketball"),
    ("KXMLBWORLD-26-JPN", "World Baseball Classic"),
    ("KXBRASILEIROGAME-25NOV12FLUMIR-FLU", "Soccer"),
    ("KXMENWORLDCUP-26-TUN", "Soccer"),
    ("KXSIXKINGSSLAMMATCH-25OCT16TSISIN-SIN", "Tennis"),
    ("KXLIVTOUR-25ANDALUCIA-WOLFF", "Golf"),
    ("KXVALORANTMASTERSFINALS-25-WOL", "Esports"),                  # not golf's Masters
    ("KXEWCCHESS2025-25-ESIPENKO", "Esports"),                      # chess at the Esports World Cup
    ("KXNORWAYCHESS-25-WEI", "Chess"),
    ("KXIPLGAME-25APR29DCKKR-DC", "Cricket"),
    ("KXASIACUPCRICKET-25-IND", "Cricket"),
    ("KXPICKLEBALL-25VABEACH-HARVEY", "Pickleball"),
    ("KXPPLGAMES-25OCT17ARKMIA-ARK", "Padel"),
    ("KXTOURDEFRANCE-25-POGACAR", "Cycling"),
    ("KXMARATHON-25NYC-HASSAN", "Marathon running"),
    ("KXUFLCHAMP-25-DC", "UFL"),
    ("KXESPYNFL-25-BARKLEY", "NFL"),                                # an award for the league's players
    ("KXNEXTCOACHOUTNBA-25-THIBODEAU", "NBA"),
    ("KXLEADERNFLSACKS-25-GARY", "NFL"),
])
def test_smaller_sports_and_leagues_are_groups_of_their_own(ticker, league):
    assert one(league_of, ticker) == league


@pytest.mark.parametrize("ticker", [
    "KXARGINFLATIONM-25JUL-75",       # Argentina inflation, not the NFL
    "KXNFLXINCREASE-25",              # Netflix
    "KXSBUDGETRES-25MAR07",           # a Senate budget resolution, not the Super Bowl
    "KXACQUIRECOINBASE-25",           # Coinbase, not the NBA
    "KXZYNBAN-25",
    "CAPGAIN-25DEC31",                # capital gains, not the PGA
    "KXTRUMPGAZA-25OCT19",
    "WTAX-26",                        # a wealth tax, not the WTA
    "KXUNDOTARIFF-25",                # a tariff vote, not Dota
    "KXLOLLA-25-SCOTT",               # Lollapalooza, not League of Legends
    "KXUCLACOACH-25-KIFFIN",          # UCLA, not the Champions League
    "KXLLMCHESS-26",
    "KXSBPERFORM-25-DOECHII",         # the halftime show
    "KXSUPERBOWLHEADLINE-26-SWIFT",
    "KXTRUMPUFC322-25",               # who attends a fight
    "KXUSOPENATTEND-25-SWIFT",
])
def test_a_series_that_only_looks_like_a_league_has_none(ticker):
    assert one(league_of, ticker) == "Other markets"


def test_a_whole_column_is_sorted_at_once_and_an_empty_one_is_fine():
    tickers = pd.Series(["KXNBAGAME-A", "KXNFLTOTAL-B", "KXNBAGAME-C"])
    assert list(league_of(tickers)) == ["NBA", "NFL", "NBA"]
    assert list(bet_type_of(tickers)) == ["Game winners", "Total points", "Game winners"]
    assert league_of(pd.Series([], dtype=str)).empty
