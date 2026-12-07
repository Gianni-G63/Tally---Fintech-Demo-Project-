"""Reddit topics and tone: which topics a post or comment is about and whether its wording is positive or negative.

Used when the Reddit data is built (scripts/build_sentiment.py). The app reads only the tables that build writes.

Tone is the VADER word-list score (compound, -1 to +1) with a few changes for sports talk, betting talk and market
talk. It measures how positive or negative the wording is. It does not say who the writer thinks will win.
"""
import html
import re

import pandas as pd

# A score of at least +0.05 counts as positive and at most -0.05 as negative; the VADER authors' own cut-offs.
TONE_CUTOFF = 0.05
# Subreddits whose chatter is about sports. Sports topics are looked for only here, and politics, economy and
# crypto topics only elsewhere, so the team name "Patriots" in r/Conservative is not a football post.
SPORTS_SUBS = {"nfl", "nba", "CFB", "baseball", "sportsbook", "sportsbetting"}
# The small communities about prediction markets, where every topic is looked for.
PREDICTION_SUBS = {"Kalshi", "Polymarket", "PredictionMarkets"}
# Every community that is read, spelled as the archive spells it (the build stops on any other spelling).
ALL_SUBS = SPORTS_SUBS | PREDICTION_SUBS | {"politics", "Conservative", "wallstreetbets", "Economics", "Bitcoin"}
# A sub that is about one topic: everything in it counts for that topic, whatever the words.
HOME_TOPIC = {
    "nfl": "NFL", "nba": "NBA", "CFB": "College football", "baseball": "MLB", "Bitcoin": "Bitcoin and crypto",
    "Economics": "Economy and markets", "sportsbook": "Sports betting", "sportsbetting": "Sports betting",
    "Kalshi": "Prediction markets", "Polymarket": "Prediction markets", "PredictionMarkets": "Prediction markets",
}
# (topic, where it is looked for, words). Words are matched whole and in lower case. A word that is also an everyday
# one (kings, heat, giants, jets, cardinals, panthers) is left out; the sport's name or its stars stand in for it.
SPORTS = "sports"
OTHER = "other"
EVERYWHERE = "everywhere"
TOPICS = [
    ("NFL", SPORTS,
     r"nfl|super ?bowl|chiefs|ravens|bengals|browns|steelers|bills|dolphins|patriots|colts|texans|jaguars|titans|broncos"
     r"|raiders|chargers|cowboys|eagles|commanders|packers|bears|lions|vikings|saints|falcons|buccaneers|bucs"
     r"|seahawks|49ers|niners|rams|mahomes|touchdowns?|quarterbacks?|\bqbs?\b"),
    ("College football", SPORTS,
     r"cfb|college football|ncaaf|heisman|cfp|college football playoff|bowl games?|ohio state|notre dame|alabama|clemson"
     r"|\blsu\b|buckeyes|longhorns|crimson tide|nittany lions|big ten|\bsec\b|\bacc\b|big 12"),
    ("NBA", SPORTS,
     r"nba|lebron|celtics|lakers|knicks|sixers|76ers|raptors|pistons|pacers|cavaliers|cavs|nuggets|timberwolves"
     r"|clippers|mavericks|mavs|grizzlies|pelicans|blazers|wembanyama|wemby|jokic|doncic|giannis|tatum|steph curry"
     r"|\bsga\b|embiid|durant"),
    ("MLB", SPORTS,
     r"mlb|world series|dodgers|yankees|red sox|mets|astros|phillies|padres|orioles|blue jays|guardians|mariners"
     r"|brewers|cubs|white sox|rockies|marlins|nationals|diamondbacks|ohtani|home runs?|strikeouts?|pitchers?|bullpen"),
    ("President and elections", OTHER,
     r"trump|harris|biden|vance|walz|white house|presidents?|presidential|elections?|electoral|swing states?|ballots?"
     r"|votes?|voters?|voting|republicans?|democrats?|democratic|gop|dnc|campaigns?|polls?|polling|kamala|maga|midterms?"
     r"|primary|primaries|newsom|obama|debates?"),
    ("Congress", OTHER,
     r"congress|congressional|senate|senators?|representatives|house republicans|house democrats|speaker|filibuster"
     r"|shutdown|appropriations|reconciliation|big beautiful bill|debt ceiling|house of representatives"),
    ("Economy and markets", OTHER,
     r"economy|economic|economists?|inflation|recession|fed|federal reserve|powell|interest rates?|rate cuts?|jobs report"
     r"|unemployment|tariffs?|gdp|cpi|stock market|stocks?|treasury|yields?|mortgage rates?|layoffs?|housing market"
     r"|deficit|s&p|nasdaq|dow jones|wall street|earnings|bonds?"),
    ("Bitcoin and crypto", OTHER,
     r"bitcoin|btc|ethereum|eth|crypto|cryptocurrency|cryptocurrencies|solana|dogecoin|coinbase|stablecoins?|altcoins?"
     r"|xrp|blockchain|microstrategy|halving"),
    ("Prediction markets", EVERYWHERE, r"kalshi|polymarket|prediction markets?|predictit"),
    ("Sports betting", SPORTS,
     r"parlays?|moneyline|sportsbooks?|draftkings|fanduel|bankroll|point spreads?|over/under|prop bets?|betting|bettors?"),
]
RULES = [(name, where, re.compile(rf"(?<![a-z0-9])(?:{words})(?![a-z0-9])")) for name, where, words in TOPICS]
TOPIC_NAMES = [name for name, _, _ in TOPICS]

# Text that is a bot's or a moderator's, not a person's.
BOT_TEXT = re.compile(
    r"i am a bot|i'm a bot|this action was performed automatically|this is an automated|automoderator"
    r"|^your (post|comment|submission) (has been|was) (removed|automatically)|please (read|review) the (rules|sidebar)"
    r"|^\*\*reminder\*\*|beep boop|contact the moderators of this subreddit",
    re.I,
)
REMOVED = re.compile(r"^(\[\s*(removed|deleted)( by (moderator|user|reddit))?\s*\]|nan|none)?$", re.I)

# Words VADER scores that mean something else in sports talk (a team "destroys" or "kills" another, a QB "attacks" a
# defence). Set to zero for items from sports subs only.
SPORTS_NEUTRAL = (
    "kill killed kills killing destroy destroyed destroys crush crushed crushes attack attacks attacked fight fights "
    "fighting shoot steal dead death war beaten hit fire"
).split()
# Slang VADER does not know, or scores the wrong way, in betting and market talk. Used for every item.
SLANG = {
    "bullish": 2.0, "bearish": -2.0, "moon": 2.0, "mooning": 2.0, "rally": 1.5, "rallying": 1.5, "lock": 1.5,
    "cashed": 2.0, "clutch": 2.0, "underrated": 1.0, "rekt": -2.5, "bagholder": -2.5, "bagholders": -2.5,
    "rugpull": -2.5, "rugged": -2.5, "tank": -1.5, "tanked": -1.5, "tanking": -1.5, "bust": -1.5, "busted": -1.5,
    "bleed": -1.5, "bleeding": -1.5, "robbed": -2.0, "garbage": -2.0, "trash": -1.8, "cooked": -1.5, "yikes": -1.5,
    "rip": -1.0, "overrated": -1.0, "crashed": -1.7, "plummet": -2.0, "plummets": -2.0, "surges": 1.5, "surge": 1.5,
}

_analyzers = {}


def analyzer(sports: bool):
    """The VADER scorer with the slang changes, and for sports subs the sports changes too. Built once."""
    if sports not in _analyzers:
        from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer
        scorer = SentimentIntensityAnalyzer()
        scorer.lexicon.update(SLANG)
        if sports:
            scorer.lexicon.update({word: 0.0 for word in SPORTS_NEUTRAL})
        _analyzers[sports] = scorer
    return _analyzers[sports]


def clean(text) -> str:
    """The words a person wrote: no links, markdown, quoted lines or html codes."""
    # The archive turned curly quotes and apostrophes in some old titles into a replacement character.
    text = html.unescape(str(text)).replace("�", "'")
    text = re.sub(r"^\s*>.*$", " ", text, flags=re.M)                # a quoted reply repeats someone else's words
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)             # [words](link) keeps the words
    text = re.sub(r"https?://\S+|www\.\S+", " ", text)
    text = re.sub(r"[*_~`#^]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def is_text(text: str) -> bool:
    """Whether there are real words to score: not removed, deleted, empty or a bot's."""
    return not REMOVED.match(text) and not BOT_TEXT.search(text)


def topics_of(text: str, sub: str) -> set[str]:
    """The topics a piece of text is about, from its words and from the sub it was written in."""
    lowered = text.lower()
    sports_sub, prediction_sub = sub in SPORTS_SUBS, sub in PREDICTION_SUBS
    found = set()
    for name, where, pattern in RULES:
        if where == SPORTS and not (sports_sub or prediction_sub):
            continue
        if where == OTHER and sports_sub:
            continue
        if pattern.search(lowered):
            found.add(name)
    if sub in HOME_TOPIC:
        found.add(HOME_TOPIC[sub])
    return found


def tone_of(text: str, sub: str) -> float:
    """The tone of a piece of text, from -1 (all negative words) to +1 (all positive words)."""
    return analyzer(sub in SPORTS_SUBS).polarity_scores(text)["compound"]


def label_of(score: float) -> str:
    return "positive" if score >= TONE_CUTOFF else "negative" if score <= -TONE_CUTOFF else "neutral"


def score_frame(frame: pd.DataFrame, text_column: str) -> pd.DataFrame:
    """Adds `text` (cleaned), `tone` and `topics` columns to items that have a `subreddit`, and drops items with no words."""
    frame = frame.copy()
    frame["text"] = frame[text_column].map(clean)
    frame = frame[frame["text"].map(is_text)].copy()
    frame["tone"] = [tone_of(text, sub) for text, sub in zip(frame["text"], frame["subreddit"])]
    return frame
