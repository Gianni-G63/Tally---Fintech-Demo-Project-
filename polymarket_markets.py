"""What kind of market a Polymarket market is, read from its title and slug, and the taker fee that kind pays.

Polymarket gives its markets no category in the public data, so this sorts them by keywords, the way markets.py sorts
Kalshi markets by ticker. The fee rates are Polymarket's current schedule (docs.polymarket.com/trading/fees):
fee = shares x rate x price x (1 - price), paid by takers only; makers never pay.
"""
import re

import numpy as np
import pandas as pd

# (category, taker fee rate). Order matters in RULES below, not here.
FEE_RATES = {
    "Crypto - BTC 5 and 15 minute": 0.05,
    "Sports": 0.05,
    "Finance": 0.05,
    "Tech": 0.05,
    "Politics - elections": 0.05,
    "Combos": 0.05,
    "Other": 0.05,
    "Crypto - other": 0.01,
    "Politics - other": 0.01,
    "Economics": 0.01,
    "Culture": 0.01,
    "Weather": 0.01,
    "Mentions": 0.01,
    "Geopolitics": 0.0,
}
# The groups the public-data comparison is offered for. "all" is every market.
SEGMENTS = {
    "sports": ["Sports"],
    "politics": ["Politics - elections", "Politics - other", "Geopolitics"],
    "crypto": ["Crypto - BTC 5 and 15 minute", "Crypto - other"],
}
SEGMENT_NAMES = {
    "all": "all markets", "sports": "sports markets", "politics": "politics markets", "crypto": "crypto markets",
}
LEAGUE_SLUGS = (
    "nfl|nba|wnba|mlb|nhl|ncaa[a-z]*|cfb|cbb|epl|ucl|uel|mls|ufc|atp|wta|f1|lol|cs2|dota2?|valorant|fifa|la-liga|serie-a"
    "|bundesliga|ligue-1|nascar|pga|lpga|boxing|cricket|ipl|rugby|tennis|golf|mma|wwe|olympics"
)
# Checked in this order: the first rule that matches wins.
RULES = [
    ("Mentions", r"\b(say|says|said|mention|mentions)\b.*\b(during|in|on|at)\b|what will .* say"),
    ("Crypto - BTC 5 and 15 minute", r"^(bitcoin|btc) up or down"),
    ("Sports", rf"^({LEAGUE_SLUGS})-|\bvs\.? |\bo/u\b|\bspread:|moneyline|super bowl|world series|stanley cup|nba finals|"
              r"premier league|champions league|touchdown|\bufc\b|\bnfl\b|\bnba\b|\bmlb\b|\bnhl\b|\bncaa|march madness|"
              r"world cup|wimbledon|us open|french open|australian open|masters tournament|grand slam|heisman|"
              r"playoffs|\bmvp\b|rookie of the year|relegat|\bf1\b|formula 1|grand prix|ryder cup|olympic|la liga|serie a|"
              r"bundesliga|ligue 1|eastern conference|western conference|boxing|poker|ballon d|golden boot|"
              r"win the .*(league|cup|title|championship)"),
    ("Crypto - other", r"bitcoin|\bbtc\b|ethereum|\beth\b|solana|\bsol\b|\bxrp\b|dogecoin|crypto|coinbase|binance|"
                       r"airdrop|\bfdv\b|\bnft\b|stablecoin|\btoken\b|megaeth|metamask|polymarket"),
    ("Geopolitics", r"\b(ukraine|russia|putin|zelensky|israel|gaza|hamas|hezbollah|iran|taiwan|ceasefire|nato|"
                    r"north korea|war|invade|invasion|nuclear|military|syria|venezuela|maduro|"
                    r"greenland|china|xi jinping|peace deal|sanctions)\b|strikes? (on|against)"),
    ("Politics - elections", r"election|elected|win the .*(primary|nomination|presidency|senate|governor|mayor|seat)|"
                             r"presidential|nominee|nomination|\bprimary\b|\bsenate race\b|governor|mayor|"
                             r"prime minister|parliament|popular vote|electoral|runoff|ballot|\bpoll\b|vice president|"
                             r"(next )?president of|democratic candidate|republican candidate|closest state|swing state|"
                             r"out as president"),
    ("Politics - other", r"trump|biden|harris|vance|musk|congress|senators?|senate|house of representatives|democrat|republican|"
                         r"supreme court|executive order|tariff|shutdown|impeach|cabinet|speaker|filibuster|"
                         r"attorney general|\bdoge\b|white house|\bgop\b|government|bill\b|resign|pardon|ban\b"),
    ("Economics", r"\bfed\b|federal reserve|interest rate|rate cut|rate hike|inflation|\bcpi\b|\bgdp\b|recession|"
                  r"unemployment|jobs report|payroll|treasury|powell|fomc|gas price|oil price|price of oil|"
                  r"economy|debt ceiling"),
    ("Finance", r"s&p|nasdaq|dow jones|\bstock|\bipo\b|earnings|market cap|close (above|below)|\btsla\b|\bnvda\b|"
                r"\baapl\b|nvidia|apple|microsoft|amazon|google|meta\b|gold|silver|\bspy\b|largest company|"
                r"acquire|merger|bankrupt"),
    ("Tech", r"openai|\bgpt|chatgpt|\bai\b|anthropic|claude|gemini|grok|deepseek|spacex|starship|tesla|"
             r"best ai model|launch|iphone|robotaxi|waymo|nvidia gpu|llm"),
    ("Weather", r"temperature|hurricane|snow|rainfall|\brain\b|weather|degrees|tornado|storm|heat wave|wildfire|"
                r"hottest|earthquake"),
    ("Culture", r"oscar|grammy|emmy|golden globe|movie|film|box office|album|song|spotify|taylor swift|netflix|"
                r"youtube|tweet|\bposts?\b|elon musk|mrbeast|tiktok|twitch|celebrity|billboard|eurovision|"
                r"season \d|rotten tomatoes|released|trailer|gta|nobel|time person|pope"),
]
_COMPILED = [(name, re.compile(pattern)) for name, pattern in RULES]


def category_of(titles: pd.Series, slugs: pd.Series | None = None) -> pd.Series:
    """The kind of each market, from its title and (when there is one) its slug."""
    text = titles.astype(str).str.lower()
    slug = slugs.astype(str).str.lower() if slugs is not None else pd.Series("", index=titles.index)
    # A slug starts with its league (nfl-...), so the slug is checked from its start and the title anywhere.
    text = slug + " | " + text
    unique = pd.unique(text)
    names = {one: _first_match(one) for one in unique}
    return text.map(names)


def _first_match(text: str) -> str:
    slug, _, title = text.partition(" | ")
    for name, pattern in _COMPILED:
        if pattern.search(slug) or pattern.search(title):
            return name
    return "Other"


def segment_of(category: pd.Series, segment: str) -> pd.Series:
    """True for the markets that belong to a segment; every market belongs to "all"."""
    if segment == "all":
        return pd.Series(True, index=category.index)
    return category.isin(SEGMENTS[segment])


def taker_fee_rate(category) -> np.ndarray:
    """The taker fee rate for each market kind (makers pay nothing)."""
    return np.array([FEE_RATES[c] for c in np.asarray(category)], dtype=float)

# What kind of bet a market is, inside its topic. The first rule that matches wins.
GAME_TITLE = re.compile(r" vs\.? |\bo/u\b|\bspread:|moneyline|\bwin on \d{4}-\d\d-\d\d|\bdraw\b|\bend in a draw\b|\bgame \d\b")


def bet_type_of(titles: pd.Series, slugs: pd.Series | None = None) -> pd.Series:
    """Single games, season and tournament winners, elections, short-term crypto, or other events."""
    category = category_of(titles, slugs)
    title = titles.astype(str).str.lower()
    game = title.str.contains(GAME_TITLE)
    return pd.Series(np.select(
        [category.eq("Crypto - BTC 5 and 15 minute") | title.str.contains("up or down"),
         category.eq("Sports") & game, category.eq("Sports"),
         category.eq("Politics - elections")],
        ["Short-term crypto", "Single games", "Season and tournament winners", "Elections"],
        default="Other events",
    ), index=titles.index)


def taker_fee_rates(trades: pd.DataFrame) -> tuple[np.ndarray, np.ndarray]:
    """The fee rate each trade pays as a taker and as a maker (makers never pay), from its market's kind."""
    category = category_of(trades["market_title"], trades["ticker"])
    return taker_fee_rate(category), np.zeros(len(trades))


def fee_from_rate(rate, shares, price_cents) -> np.ndarray:
    """Fee in dollars: shares x rate x price x (1 - price), rounded to 5 decimal places as Polymarket does."""
    price = np.asarray(price_cents, dtype=float) / 100
    return np.round(np.asarray(rate) * np.asarray(shares, dtype=float) * price * (1 - price), 5)
