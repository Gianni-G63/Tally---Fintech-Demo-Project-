"""Finds the events a history traded on both Kalshi and Polymarket, so the two sides can be set next to each other.

Two kinds of match, strictest first:

  - Same game: a Kalshi game-winner ticker (KXMLBGAME-25MAY12STLPHI-PHI) and a Polymarket game slug (mlb-stl-phi-2025-05-12)
    with the same league, the same date and the same two team codes. Both name the team each trade backed, so Tally can say
    whether the two trades were on the same side or on opposite sides.
  - Similar wording: any other Kalshi and Polymarket yes/no market whose titles share most of their words. This can be wrong
    (a different date or a different question can read alike), so it is labelled as a possible match to check.

A match needs a trade on each platform. Nothing here says what to buy or sell.
"""
import re

import numpy as np
import pandas as pd

KALSHI_GAME = r"^KX([A-Z]+?)GAME-(\d{2})([A-Z]{3})(\d{2})([A-Z0-9]+)-([A-Z0-9]+)$"
POLYMARKET_GAME = r"^([a-z0-9]+)-([a-z0-9]+)-([a-z0-9]+)-(\d{4})-(\d{2})-(\d{2})$"
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), start=1)}
# Kalshi's league code in a ticker (lowercased) to Polymarket's league code in a slug, where they differ.
LEAGUE_ALIASES = {"ncaaf": "cfb", "ncaamb": "cbb", "ncaab": "cbb", "ncaawb": "cbb"}
MIN_SHARED_WORDS = 3
MIN_SIMILARITY = 0.6            # shared words as a share of all the words in either title
STOP_WORDS = {"the", "a", "an", "of", "in", "on", "at", "to", "be", "will", "by", "for", "and", "or", "is", "yes", "no", "win"}
KALSHI, POLYMARKET = "Kalshi", "Polymarket"
SAME, OPPOSITE, UNCLEAR = "Same side", "Opposite sides", "Unclear"
MATCH_COLUMNS = [
    "event", "date", "how", "stance", "kalshi_orders", "kalshi_stake", "kalshi_price", "kalshi_profit", "polymarket_orders",
    "polymarket_stake", "polymarket_price", "polymarket_profit", "price_gap", "combined_profit",
]


def find_matches(ledger: pd.DataFrame) -> pd.DataFrame:
    """One row per event traded on both platforms. The ledger is the combined one, with a `platform` column."""
    trades = ledger.reset_index(drop=True).assign(
        backed=None, event_id=None, event_name=None, how=None,
    )
    trades = _match_games(trades)
    trades = _match_wording(trades)
    matched = trades[trades["event_id"].notna()]
    both = matched.groupby("event_id")["platform"].nunique()
    matched = matched[matched["event_id"].isin(both[both == 2].index)]
    if matched.empty:
        return pd.DataFrame(columns=MATCH_COLUMNS)
    rows = [_event_row(event, group) for event, group in matched.groupby("event_id", sort=False)]
    table = pd.DataFrame(rows, columns=MATCH_COLUMNS)
    return table.sort_values("date", kind="stable").reset_index(drop=True)


def _match_games(trades: pd.DataFrame) -> pd.DataFrame:
    kalshi, polymarket = trades["platform"] == KALSHI, trades["platform"] == POLYMARKET
    k = trades.loc[kalshi, "ticker"].astype(str).str.upper().str.extract(KALSHI_GAME)
    p = trades.loc[polymarket, "ticker"].astype(str).str.lower().str.extract(POLYMARKET_GAME)
    k = k.dropna()
    p = p.dropna()
    if k.empty or p.empty:
        return trades
    # Polymarket games: the id is league, date and the sorted team codes; the Kalshi ticker joins to it by team string.
    p_league = p[0].replace(LEAGUE_ALIASES)
    p_date = p[3] + "-" + p[4] + "-" + p[5]
    ids = {}
    for index in p.index:
        a, b = p.at[index, 1].upper(), p.at[index, 2].upper()
        event = f"game|{p_league[index]}|{p_date[index]}|{'-'.join(sorted([a, b]))}"
        ids[(p_league[index], p_date[index], a + b)] = (event, a, b)
        ids[(p_league[index], p_date[index], b + a)] = (event, a, b)
        trades.at[index, "event_id"] = event
        trades.at[index, "how"] = "Same game (league, date and teams)"
        trades.at[index, "event_name"] = trades.at[index, "market_title"]
        trades.at[index, "backed"] = _poly_backed(trades.at[index, "side"], trades.at[index, "market_title"], a, b)
    for index in k.index:
        league = LEAGUE_ALIASES.get(k.at[index, 0].lower(), k.at[index, 0].lower())
        date = f"20{k.at[index, 1]}-{MONTHS.get(k.at[index, 2], 0):02d}-{k.at[index, 3]}"
        key = (league, date, k.at[index, 4])
        if key not in ids:
            continue
        pick = k.at[index, 5]
        teams = k.at[index, 4]
        other = teams[len(pick):] if teams.startswith(pick) else teams[:-len(pick)] if teams.endswith(pick) else None
        trades.at[index, "event_id"] = ids[key][0]
        trades.at[index, "how"] = "Same game (league, date and teams)"
        trades.at[index, "backed"] = pick if trades.at[index, "side"] == "yes" else other
    # Only the Polymarket games that have a Kalshi trade are matches; the others are dropped by the caller's two-platform test.
    return trades


def _poly_backed(side: str, title: str, a: str, b: str) -> str | None:
    """The team code a Polymarket trade backed, from its outcome name and the 'A vs. B' title (A is the first code)."""
    names = re.split(r"\s+vs\.?\s+", str(title).strip(), maxsplit=1)
    if len(names) != 2:
        return None
    side = str(side).strip().lower()
    first, second = names[0].strip().lower(), re.sub(r"\s*[-:(].*$", "", names[1]).strip().lower()
    return a if side == first else b if side == second else None


def _words(title: str) -> frozenset:
    cleaned = re.sub(r"\((yes|no):[^)]*\)", " ", str(title).lower())
    return frozenset(w for w in re.findall(r"[a-z0-9]+", cleaned) if w not in STOP_WORDS and len(w) > 1)


def _match_wording(trades: pd.DataFrame) -> pd.DataFrame:
    """Pairs of yes/no markets, one per platform, whose titles read alike. Games already matched are left alone."""
    is_game = trades["ticker"].astype(str).str.upper().str.match(KALSHI_GAME)
    open_rows = trades["event_id"].isna() & trades["side"].isin(["yes", "no"]) & ~is_game
    k_markets = trades[open_rows & (trades["platform"] == KALSHI)].drop_duplicates("ticker").set_index("ticker")["market_title"]
    p_markets = trades[open_rows & (trades["platform"] == POLYMARKET)].drop_duplicates("ticker").set_index("ticker")["market_title"]
    if k_markets.empty or p_markets.empty:
        return trades
    k_words, p_words = k_markets.map(_words), p_markets.map(_words)
    index = {}
    for ticker, words in p_words.items():
        for word in words:
            index.setdefault(word, []).append(ticker)
    pairs = {}
    for k_ticker, words in k_words.items():
        shared = {}
        for word in words:
            for p_ticker in index.get(word, []):
                shared[p_ticker] = shared.get(p_ticker, 0) + 1
        best = None
        for p_ticker, count in shared.items():
            union = len(words | p_words[p_ticker])
            similarity = count / union if union else 0
            if count >= MIN_SHARED_WORDS and similarity >= MIN_SIMILARITY and (best is None or similarity > best[0]):
                best = (similarity, p_ticker)
        if best:
            pairs[k_ticker] = best[1]
    # One Polymarket market can pair with only one Kalshi market: the first that claimed it.
    claimed, final = set(), {}
    for k_ticker, p_ticker in pairs.items():
        if p_ticker not in claimed:
            claimed.add(p_ticker)
            final[k_ticker] = p_ticker
    event_of = {}
    for k_ticker, p_ticker in final.items():
        event = f"words|{k_ticker}|{p_ticker}"
        event_of[(KALSHI, k_ticker)] = (event, k_markets[k_ticker])
        event_of[(POLYMARKET, p_ticker)] = (event, k_markets[k_ticker])
    for index_, row in trades[open_rows].iterrows():
        found = event_of.get((row["platform"], row["ticker"]))
        if found:
            trades.at[index_, "event_id"], trades.at[index_, "event_name"] = found
            trades.at[index_, "how"] = "Possible match: similar wording (check it is the same question)"
            trades.at[index_, "backed"] = row["side"]
    return trades


def _event_row(event: str, group: pd.DataFrame) -> list:
    parts = {}
    for platform, rows in group.groupby("platform"):
        stake, contracts = rows["stake"].sum(), rows["contracts"].sum()
        backed = rows.groupby(rows["backed"].fillna("?"))["stake"].sum()
        parts[platform] = {
            "orders": len(rows), "stake": stake, "price": 100 * stake / contracts,
            "profit": rows["profit_after_fees"].sum(min_count=1), "backed": backed.idxmax(),
        }
    kalshi, polymarket = parts[KALSHI], parts[POLYMARKET]
    if "?" in (kalshi["backed"], polymarket["backed"]):
        stance = UNCLEAR
    else:
        stance = SAME if kalshi["backed"] == polymarket["backed"] else OPPOSITE
    profits = [p["profit"] for p in (kalshi, polymarket) if pd.notna(p["profit"])]
    first = group.sort_values("trade_time").iloc[0]
    name = group["event_name"].dropna().iloc[0] if group["event_name"].notna().any() else event
    return [
        name, first["trade_time"], first["how"], stance,
        kalshi["orders"], kalshi["stake"], kalshi["price"], kalshi["profit"],
        polymarket["orders"], polymarket["stake"], polymarket["price"], polymarket["profit"],
        kalshi["price"] - polymarket["price"] if stance == SAME else np.nan,
        float(sum(profits)) if profits else np.nan,
    ]
