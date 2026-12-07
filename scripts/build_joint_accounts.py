"""Build the joint demo pair: one Kalshi file and one Polymarket file for the Joint Markets tab.

Usage: python build_joint_accounts.py <extracted_dir> <polymarket_extracted_dir> <out_dir>

Writes demo_joint_kalshi.csv and demo_joint_polymarket.csv. Like the other demo accounts, each file is a set of real public
fills (price, size, time and result are what happened; no wallet address is read or written), picked to look like one
sports trader who uses both platforms. What makes this pair different is the overlap: SHARED_EVENTS games (same league, same
date, same two teams) are traded on both platforms, so the Same events tab has something to show. Roughly a quarter of
them are traded on opposite sides on the two platforms. The rest of each file is sports trading in games the other file does
not have, so the Kalshi and Polymarket parts are not twins.

Like build_pro_accounts.py, the picks are NOT blind to the results: winners are weighted a little heavier (EDGE), which
is the simulation of a trader with a mild edge. These are demo files, not anyone's real record, and the app says so.
"""
import os
import re
import sys

import duckdb
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
sys.path.insert(0, HERE)
from build_pro_accounts import LEAGUES_PATTERN, SEED, kalshi_candidates, pick, polymarket_candidates  # noqa: E402
from build_polymarket_sample_accounts import EXCHANGES, load_markets  # noqa: E402
from joint_events import _poly_backed  # noqa: E402

WINDOW = ("2025-09-01", "2025-11-22")        # Kalshi's public data ends on 25 November 2025
SHARED_EVENTS = 30
OPPOSITE_SHARE = 0.30                        # about this share of the shared games is backed on opposite sides
MAX_HOURS_APART = 3                         # a shared game's two first positions were taken within this time of each other
SECOND_POSITION = 0.35                       # about this share of the shared games gets a second position on a platform
EDGE = 0.12                                   # the default of build_pro_accounts.py
STAKE = {"kalshi": (60, 2000), "polymarket": (40, 1500)}
TAKER_PCT = {"kalshi": 35, "polymarket": 50}
FILLERS = {
    "kalshi": {"01-14": 8, "15-39": 35, "40-60": 55, "61-99": 52},
    "polymarket": {"01-14": 8, "15-39": 30, "40-60": 50, "61-99": 47},
}
KALSHI_GAME = r"^KX([A-Z]+?)GAME-(\d{2})([A-Z]{3})(\d{2})([A-Z0-9]+)-([A-Z0-9]+)$"
POLY_GAME = r"^([a-z0-9]+)-([a-z0-9]+)-([a-z0-9]+)-(\d{4})-(\d{2})-(\d{2})$"
LEAGUE_ALIASES = {"ncaaf": "cfb", "ncaamb": "cbb"}
BIG_LEAGUES = ("NFL", "NBA", "NCAAF", "NCAAMB", "MLB", "NHL")


def overlap_events(con, kalshi_root):
    """Kalshi game-winner markets and the Polymarket game that is the same game (same league, date and teams)."""
    con.execute(f"""
        CREATE TEMP TABLE kgames AS
        SELECT ticker, result, regexp_extract(ticker, '{KALSHI_GAME}', 1) AS lg, regexp_extract(ticker, '{KALSHI_GAME}', 2) AS yy,
               regexp_extract(ticker, '{KALSHI_GAME}', 3) AS mon, regexp_extract(ticker, '{KALSHI_GAME}', 4) AS dd,
               regexp_extract(ticker, '{KALSHI_GAME}', 5) AS teams, regexp_extract(ticker, '{KALSHI_GAME}', 6) AS pick
        FROM read_parquet('{kalshi_root}/data/kalshi/markets/*.parquet')
        WHERE result IN ('yes', 'no') AND regexp_matches(ticker, '{KALSHI_GAME}')
    """)
    con.execute(f"""
        CREATE TEMP TABLE pgames AS
        SELECT DISTINCT slug, regexp_extract(slug, '{POLY_GAME}', 1) AS lg, upper(regexp_extract(slug, '{POLY_GAME}', 2)) AS a,
               upper(regexp_extract(slug, '{POLY_GAME}', 3)) AS b,
               regexp_extract(slug, '{POLY_GAME}', 4) || '-' || regexp_extract(slug, '{POLY_GAME}', 5) || '-' ||
               regexp_extract(slug, '{POLY_GAME}', 6) AS d
        FROM tok WHERE regexp_matches(slug, '{POLY_GAME}')
    """)
    leagues = ", ".join(f"'{l}'" for l in BIG_LEAGUES)
    return con.sql(f"""
        SELECT k.ticker, k.pick, k.teams, p.slug, p.a, p.b, p.d
        FROM (SELECT *, '20' || yy || '-' ||
                lpad(CAST(list_position(['JAN','FEB','MAR','APR','MAY','JUN','JUL','AUG','SEP','OCT','NOV','DEC'], mon) AS VARCHAR), 2, '0')
                || '-' || dd AS d FROM kgames WHERE lg IN ({leagues})) k
        JOIN pgames p ON p.d = k.d AND (k.teams = p.a || p.b OR k.teams = p.b || p.a)
          AND (p.lg = lower(k.lg) OR (p.lg = 'cfb' AND k.lg = 'NCAAF') OR (p.lg = 'cbb' AND k.lg = 'NCAAMB'))
        WHERE k.d >= '{WINDOW[0]}' AND k.d < '{WINDOW[1]}'
    """).df()


def kalshi_positions(con, trades, events):
    """Every Kalshi position on a shared game, as the account would have held it, with the team it backed."""
    low, high = STAKE["kalshi"]
    con.register("kev", events[["ticker", "slug", "pick", "teams"]].drop_duplicates("ticker"))
    frame = con.sql(f"""
        WITH positions AS (
            SELECT t.ticker, t.count AS contracts, t.taker_side,
                   CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END AS taker_price,
                   substr(CAST(t.created_time AS VARCHAR), 1, 19) AS trade_time,
                   CASE WHEN md5_number_lower(t.trade_id || ':joint_kalshi:{SEED}:role') % 100 < {TAKER_PCT['kalshi']}
                        THEN 'taker' ELSE 'maker' END AS role
            FROM {trades} t SEMI JOIN kev USING (ticker)
            WHERE t.yes_price + t.no_price = 100 AND t.yes_price BETWEEN 1 AND 99
        ),
        priced AS (
            SELECT *, CASE WHEN role = 'taker' THEN taker_side WHEN taker_side = 'yes' THEN 'no' ELSE 'yes' END AS side,
                   CASE WHEN role = 'taker' THEN taker_price ELSE 100 - taker_price END AS price_cents
            FROM positions WHERE trade_time >= '{WINDOW[0]}' AND trade_time < '{WINDOW[1]}'
        )
        SELECT p.trade_time, p.ticker, m.market_title, p.side, p.price_cents, p.contracts, p.role, m.result,
               e.slug AS event, e.pick, e.teams
        FROM priced p JOIN sample_markets m USING (ticker) JOIN kev e USING (ticker)
        WHERE p.contracts * p.price_cents / 100.0 BETWEEN {low} AND {high}
    """).df()
    other = [t[len(p):] if t.startswith(p) else t[:-len(p)] for t, p in zip(frame["teams"], frame["pick"])]
    frame["backed"] = np.where(frame["side"] == "yes", frame["pick"], other)
    return frame.drop(columns=["pick", "teams"])


def polymarket_positions(con, events):
    """Every Polymarket position on a shared game, with the team it backed."""
    low, high = STAKE["polymarket"]
    con.register("pev", events[["slug"]].drop_duplicates())
    frame = con.sql(f"""
        WITH positions AS (
            SELECT t.ts, t.transaction_hash, t.log_index, tok.slug, tok.question, tok.winner,
                   CASE WHEN md5_number_lower(t.transaction_hash || ':' || t.log_index || ':joint_polymarket:{SEED}:role') % 100
                             < {TAKER_PCT['polymarket']} THEN 'taker' ELSE 'maker' END AS role,
                   t.maker_buys, tok.own, tok.other, t.usdc, t.tokens
            FROM fills t JOIN tok USING (token) SEMI JOIN pev ON pev.slug = tok.slug
            WHERE t.ts >= TIMESTAMP '{WINDOW[0]}' AND t.ts < TIMESTAMP '{WINDOW[1]}'
        )
        SELECT strftime(ts, '%Y-%m-%d %H:%M:%S') AS trade_time, slug AS ticker, question AS market_title,
               CASE WHEN (role = 'taker') = maker_buys THEN other ELSE own END AS side,
               round(CASE WHEN (role = 'taker') = maker_buys THEN 100 * (1 - usdc / tokens) ELSE 100 * usdc / tokens END, 2)
                   AS price_cents,
               round(tokens, 2) AS contracts, role, winner AS result, slug AS event
        FROM positions
        WHERE tokens > 0 AND tokens * (CASE WHEN (role = 'taker') = maker_buys THEN 1 - usdc / tokens ELSE usdc / tokens END)
              BETWEEN {low} AND {high}
          AND (CASE WHEN (role = 'taker') = maker_buys THEN 100 * (1 - usdc / tokens) ELSE 100 * usdc / tokens END) BETWEEN 1 AND 99
    """).df()
    codes = frame["event"].str.extract(POLY_GAME)
    frame["backed"] = [
        _poly_backed(side, title, a.upper(), b.upper())
        for side, title, a, b in zip(frame["side"], frame["market_title"], codes[1], codes[2])
    ]
    return frame.dropna(subset=["backed"])


def choose_shared(kalshi, polymarket):
    """Pick SHARED_EVENTS games with a position on both platforms, about OPPOSITE_SHARE of them on opposite sides."""
    rng = np.random.default_rng(SEED)
    games = sorted(set(kalshi["event"]) & set(polymarket["event"]))
    rng.shuffle(games)
    picked_k, picked_p, opposite = [], [], 0
    for game in games:
        if len(picked_k) >= SHARED_EVENTS:            # one entry per game (a second position is added inside positions_on_game)
            break
        k_rows = kalshi[kalshi["event"] == game].copy()
        p_rows = polymarket[polymarket["event"] == game].copy()
        want_opposite = rng.random() < OPPOSITE_SHARE
        k_first = weighted_one(rng, k_rows)
        candidates = p_rows[(p_rows["backed"] != k_first["backed"]) == want_opposite]
        # The two platforms are only comparable if the positions were taken at about the same time.
        gap = (pd.to_datetime(candidates["trade_time"]) - pd.Timestamp(k_first["trade_time"])).abs()
        candidates = candidates[gap <= pd.Timedelta(hours=MAX_HOURS_APART)]
        if candidates.empty:
            continue
        p_first = weighted_one(rng, candidates)
        opposite += want_opposite
        picked_k.append(positions_on_game(rng, k_rows, k_first))
        picked_p.append(positions_on_game(rng, p_rows, p_first))
    print(f"shared games: {len(picked_k)} ({opposite} on opposite sides)")
    return pd.concat(picked_k), pd.concat(picked_p)


def weighted_one(rng, rows):
    """One position of the rows, winners weighted a little heavier (the demo traders' mild edge)."""
    won = (rows["side"] == rows["result"]).to_numpy()
    weight = np.exp(EDGE * won)
    return rows.iloc[int(rng.choice(len(rows), p=weight / weight.sum()))]


def positions_on_game(rng, rows, first):
    """The first position, and sometimes a second one on the same team shortly after (a file backs one team in a game)."""
    chosen = [first]
    near = (pd.to_datetime(rows["trade_time"]) - pd.Timestamp(first["trade_time"])).abs() <= pd.Timedelta(hours=MAX_HOURS_APART)
    rest = rows[(rows["backed"] == first["backed"]) & (rows.index != first.name) & near]
    if len(rest) and rng.random() < SECOND_POSITION:
        chosen.append(weighted_one(rng, rest))
    return pd.DataFrame(chosen)


def main():
    kalshi_root, poly_root, out_dir = (a.replace("\\", "/") for a in sys.argv[1:4])
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    con.execute("SET memory_limit = '6GB'")
    con.execute("SET TimeZone = 'UTC'")
    con.execute(f"SET temp_directory = '{kalshi_root}/_duckdb_tmp'")
    trades = f"read_parquet('{kalshi_root}/data/kalshi/trades/*.parquet')"
    markets = f"read_parquet('{kalshi_root}/data/kalshi/markets/*.parquet')"
    con.execute(f"""
        CREATE TEMP TABLE sample_markets AS
        SELECT ticker, result,
               CASE WHEN lower(rtrim(title, '?')) = lower(yes_sub_title) THEN title
                    ELSE title || ' (Yes: ' || yes_sub_title || ')' END AS market_title
        FROM {markets}
        WHERE result IN ('yes', 'no') AND regexp_matches(split_part(ticker, '-', 1), '{LEAGUES_PATTERN}')
    """)
    load_markets(con, poly_root)
    a, b = EXCHANGES
    con.execute(f"""
        CREATE TABLE fills AS
        SELECT f.transaction_hash, f.log_index, CAST(bl.timestamp AS TIMESTAMP) AS ts, f.maker_asset_id = '0' AS maker_buys,
               CASE WHEN f.maker_asset_id = '0' THEN f.taker_asset_id ELSE f.maker_asset_id END AS token,
               CAST(CASE WHEN f.maker_asset_id = '0' THEN f.maker_amount ELSE f.taker_amount END AS DOUBLE) / 1e6 AS usdc,
               CAST(CASE WHEN f.maker_asset_id = '0' THEN f.taker_amount ELSE f.maker_amount END AS DOUBLE) / 1e6 AS tokens
        FROM read_parquet('{poly_root}/data/polymarket/trades/*.parquet') f
        JOIN read_parquet('{poly_root}/data/polymarket/blocks/*.parquet') bl USING (block_number)
        WHERE f.taker NOT IN ('{a}', '{b}') AND f.maker_amount > 0 AND f.taker_amount > 0
          AND CAST(bl.timestamp AS TIMESTAMP) >= TIMESTAMP '{WINDOW[0]}' AND CAST(bl.timestamp AS TIMESTAMP) < TIMESTAMP '{WINDOW[1]}'
    """)

    events = overlap_events(con, kalshi_root)
    print(f"games on both platforms in the window: {events['slug'].nunique()}")
    k_pos, p_pos = kalshi_positions(con, trades, events), polymarket_positions(con, events)
    print(f"positions on those games: Kalshi {len(k_pos)} in {k_pos['event'].nunique()}, Polymarket {len(p_pos)} in {p_pos['event'].nunique()}")
    k_shared, p_shared = choose_shared(k_pos, p_pos)

    # The rest of each file: sports trades in games the other platform's file does not have, none in any shared-capable game.
    shared_tickers = set(events["ticker"])
    shared_slugs = set(events["slug"])
    k_profile = {"taker_pct": TAKER_PCT["kalshi"], "edge": EDGE, "stake_dollars": STAKE["kalshi"], "window": WINDOW,
                 "league": LEAGUES_PATTERN, "trades_per_band": FILLERS["kalshi"]}
    p_profile = {"categories": ["Sports"], "taker_pct": TAKER_PCT["polymarket"], "edge": EDGE, "stake_dollars": STAKE["polymarket"],
                 "window": WINDOW, "trades_per_band": FILLERS["polymarket"]}
    k_pool = kalshi_candidates(con, trades, "joint_kalshi", k_profile)
    p_pool = polymarket_candidates(con, "joint_polymarket", p_profile)
    k_pool = k_pool[~k_pool["ticker"].isin(shared_tickers)]
    p_pool = p_pool[~p_pool["ticker"].isin(shared_slugs)]
    k_fill = pick(k_pool, "joint_kalshi", k_profile)
    p_fill = pick(p_pool, "joint_polymarket", p_profile)

    columns = ["trade_time", "ticker", "market_title", "side", "price_cents", "contracts", "role", "result"]
    kalshi = pd.concat([k_shared[columns], k_fill[columns]]).sort_values(["trade_time", "ticker"])
    polymarket = pd.concat([p_shared[columns], p_fill[columns]]).sort_values(["trade_time", "ticker"])
    kalshi.to_csv(os.path.join(out_dir, "demo_joint_kalshi.csv"), index=False)
    polymarket.to_csv(os.path.join(out_dir, "demo_joint_polymarket.csv"), index=False)
    for name, account in (("joint_kalshi", kalshi), ("joint_polymarket", polymarket)):
        stake = account.contracts * account.price_cents / 100
        won = account.side == account.result
        print(f"{name}: {len(account)} trades, {account.trade_time.min()[:10]} to {account.trade_time.max()[:10]}, "
              f"staked ${stake.sum():,.0f}, taker {100 * (account.role == 'taker').mean():.0f}%, "
              f"won {100 * won.mean():.0f}% at avg {account.price_cents.mean():.0f}c, "
              f"profit before fees ${(account.contracts.where(won, 0) - stake).sum():+,.0f}")


if __name__ == "__main__":
    main()
