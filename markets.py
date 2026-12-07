"""Which league a market belongs to and what kind of bet it is, read from its ticker.

A Kalshi ticker starts with its series, for example KXNFLGAME-25NOV09ATLIND-IND.
The series names the league (NFL) and the kind of bet (GAME, SPREAD, TOTAL).
The league list was checked against every series in the public data, the bet types against the largest ones.
"""
import re

import pandas as pd

OTHER_LEAGUE = "Other markets"
OTHER_BET = "Other bets"
# Series that name a league but are not bets on the sport itself (what an announcer says, who buys an ad).
NOT_SPORTS = "MENTION|ADS$"
# A league's code counts only at the start of the series, after KX and at most one of these lead-ins (MVE marks a
# combo, ESPY an award). Anywhere else the letters turn up by accident: NFL in ARGINFLATION, NBA in COINBASE.
LEAD_INS = "MVE|ESPY|LEADER|NEXTCOACHOUT|COACHOUT|TRADEOFF|NEXTTEAM|RECORD"
# (name, the codes a series of that league starts with). Checked in order, so college baseball (NCAAMBACHAMP) is
# looked for before college basketball (NCAAMB). A (?!...) leaves out a look-alike: NFLX is Netflix, WTAX a wealth tax.
LEAGUES = [
    ("Mixed sports", "MVESPORTS"),
    ("College football", "NCAAF|CFB|HEISMAN"),
    ("College baseball", "NCAAMBACHAMP|NCAABASEBALL"),
    ("Women's college basketball", "WMARMAD|NCAAWB"),
    ("College basketball", "NCAAM|NCAAB|NCAANIT|MARMAD|MAKEMARMAD|CBB|(BIG10|BIG12|BIGEAST|ACC|SEC|WCC|MW|AAC|A10)REG$"),
    ("NFL", "NFL(?!X)|SB$|SUPERBOWL$|AFC|NFC"),
    ("WNBA", "WNBA"),
    ("NBA", "NBA"),
    ("EuroLeague basketball", "EUROLEAGUE"),
    ("World Baseball Classic", "MLBWORLD"),
    ("MLB", "MLB|WORLDSERIES"),
    ("NHL", "NHL|STANLEYCUP"),
    ("Soccer", "EPL|UCL(?!A)|UEL|UECL|MLS|EFL|FIFA|UEFA|SOCCER|CLUBWC|MENWORLDCUP|PREMIERLEAGUE|LALIGA|SERIEA|BUNDESLIGA"
               "|LIGUE1|BRASILEIRO|SUPERLIG|EREDIVISIE|LIGAPORTUGAL|ALEAGUE|BELGIANPL|SAUDIPL|KLEAGUE|JLEAGUE|LIGAMX"),
    ("Tennis", r"ATP|WTA(?!X$)|FOMEN|FOWOMEN|TENNIS|WIMBLEDON|DAVISCUP|SIXKINGSSLAM|\w*(SINGLES|DOUBLES)"),
    ("Golf", "PGA|LPGA|LIVTOUR|GOLF|MASTERS|RYDER|THEOPEN|USOPEN$|FIRSTUSOPEN|INTERNETINVITATIONAL"),
    ("UFC and boxing", "UFC|BOXING"),
    ("Motor racing", "NASCAR|INDY500|F1"),
    ("Cricket", r"IPL|\w*CRICKET"),
    ("Esports", "ESPORTS|EWC|VALORANT|VCCHAMPIONS|DOTA|LEAGUEWORLDS|LOL(?!LA)|CS2|CSGO|IEM|CALLOFDUTY|TORONTOULTRA"),
    ("Chess", "CHESS|NORWAYCHESS|FIDE"),
    ("Pickleball", "PICKLEBALL"),
    ("Padel", "PPLGAMES"),
    ("Cycling", "TOURDEFRANCE"),
    ("Marathon running", "MARATHON"),
    ("UFL", "UFL"),
]
# Combos come first: a combo series can end in GAME too (KXMVENFLSINGLEGAME).
BET_TYPES = [
    ("Combos", "^KXMVE"),
    ("Game winners", "(GAMES?|MATCH|FIGHT|RACE)$"),
    ("Point spreads", "SPREAD$"),
    ("Total points", "TOTAL$"),
    ("Player props", "(TD|YDS|NFLREC|NBAPTS|NBAREB|NBAAST)$"),
]


def league_of(tickers: pd.Series) -> pd.Series:
    """The league of each market, or "Other markets" when the series names none of them."""
    leagues = [(name, f"^(KX)?({LEAD_INS})?({codes})") for name, codes in LEAGUES]
    return _sort(tickers, [(OTHER_LEAGUE, NOT_SPORTS)] + leagues, OTHER_LEAGUE)


def bet_type_of(tickers: pd.Series) -> pd.Series:
    """The kind of bet each market is: a game winner, a point spread, a total, a combo, a player prop or another."""
    return _sort(tickers, BET_TYPES, OTHER_BET)


def _sort(tickers: pd.Series, rules: list[tuple[str, str]], other: str) -> pd.Series:
    series = tickers.astype(str).str.upper().str.split("-", n=1).str[0]
    names = {
        one: next((name for name, pattern in rules if re.search(pattern, one)), other) for one in series.unique()
    }
    return series.map(names)
