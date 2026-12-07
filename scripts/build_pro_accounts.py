"""Build the demo accounts: four simulated professional traders, two on Kalshi and two on Polymarket.

Usage: python build_pro_accounts.py <extracted_dir> <polymarket_extracted_dir> <out_dir>

Like the earlier sample accounts, each account is a set of real public fills: the price, size, time and market result
are what happened, and no wallet address is read or written. What differs is how the fills are picked. A professional
is selective, so these accounts are NOT picked blind to the results:

  * stakes are large and varied, between a few hundred and a few thousand dollars, with the odd big position;
  * prices are mostly middle and high, with a few longshots;
  * picks are tilted slightly toward fills that won (see EDGE), so the account beats the price a little overall,
    the way a good trader's judgment does, while still losing a lot of trades. No trader wins all the time.

That tilt is the simulation. These are demo files, not anyone's real record, and the app says so.
"""
import os
import sys

import duckdb
import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from build_polymarket_sample_accounts import EXCHANGES, load_markets  # noqa: E402

SEED = 2026
EDGE = 0.12          # default log-odds boost for fills that won; each account may set its own "edge"
MAX_PER_MARKET = 3
LEAGUES_PATTERN = "^KX(NFL|NBA|NCAAF|NCAAMB|MLB|NHL)(GAME|SPREAD|TOTAL)$"
FOOTBALL_BASKETBALL = "^KX(NFL|NBA|NCAAF|NCAAMB)(GAME|SPREAD|TOTAL)$"
ELECTIONS = ["Politics - elections", "Politics - other"]
BAND_SQL = ("CASE WHEN price_cents < 15 THEN '01-14' WHEN price_cents < 40 THEN '15-39' "
            "WHEN price_cents <= 60 THEN '40-60' ELSE '61-99' END")

KALSHI = {
    # Mostly resting orders across the big US leagues all year, favourites and middle prices, a few longshots.
    "kalshi_sports_maker": {
        "taker_pct": 30, "edge": 0.06, "stake_dollars": (40, 2500), "window": ("2025-01-15", "2025-11-21"), "league": LEAGUES_PATTERN,
        "trades_per_band": {"01-14": 12, "15-39": 70, "40-60": 120, "61-99": 118},
    },
    # Football and basketball in the fall, about half buying at the market, bigger positions.
    "kalshi_fall_specialist": {
        "taker_pct": 55, "edge": 0.25, "stake_dollars": (50, 3000), "window": ("2025-08-25", "2025-11-21"), "league": FOOTBALL_BASKETBALL,
        "trades_per_band": {"01-14": 15, "15-39": 60, "40-60": 95, "61-99": 90},
    },
}
POLYMARKET = {
    # Election and politics markets before the 2024 US election, a mix of resting and market orders.
    "polymarket_election_pro": {
        "categories": ELECTIONS, "taker_pct": 40, "edge": 0.05, "stake_dollars": (50, 5000), "window": ("2024-08-01", "2024-11-10"),
        "trades_per_band": {"01-14": 10, "15-39": 60, "40-60": 100, "61-99": 110},
    },
    # Sports markets through the 2025 football season, about half buying at the market.
    "polymarket_sports_pro": {
        "categories": ["Sports"], "taker_pct": 50, "edge": 0.08, "stake_dollars": (30, 2000), "window": ("2025-09-01", "2026-01-25"),
        "trades_per_band": {"01-14": 12, "15-39": 65, "40-60": 110, "61-99": 113},
    },
}


def kalshi_candidates(con, trades, name, profile):
    low, high = profile["stake_dollars"]
    start, end = profile["window"]
    return con.sql(f"""
        WITH positions AS (
            SELECT t.ticker, t.count AS contracts, t.taker_side,
                   CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END AS taker_price,
                   substr(CAST(t.created_time AS VARCHAR), 1, 19) AS trade_time,
                   CASE WHEN md5_number_lower(t.trade_id || ':{name}:{SEED}:role') % 100 < {profile['taker_pct']}
                        THEN 'taker' ELSE 'maker' END AS role
            FROM {trades} t SEMI JOIN sample_markets USING (ticker)
            WHERE t.yes_price + t.no_price = 100 AND t.yes_price BETWEEN 1 AND 99
        ),
        priced AS (
            SELECT *,
                   CASE WHEN role = 'taker' THEN taker_side WHEN taker_side = 'yes' THEN 'no' ELSE 'yes' END AS side,
                   CASE WHEN role = 'taker' THEN taker_price ELSE 100 - taker_price END AS price_cents
            FROM positions WHERE trade_time >= '{start}' AND trade_time < '{end}'
              AND regexp_matches(split_part(ticker, '-', 1), '{profile["league"]}')
        )
        SELECT p.trade_time, p.ticker, m.market_title, p.side, p.price_cents, p.contracts, p.role, m.result
        FROM priced p JOIN sample_markets m USING (ticker)
        WHERE p.contracts * p.price_cents / 100.0 BETWEEN {low} AND {high}
    """).df()


def polymarket_candidates(con, name, profile):
    low, high = profile["stake_dollars"]
    start, end = profile["window"]
    cats = "TRUE" if profile["categories"] is None else "category IN (" + ", ".join(f"'{c}'" for c in profile["categories"]) + ")"
    return con.sql(f"""
        WITH positions AS (
            SELECT t.ts, t.transaction_hash, t.log_index, tok.slug, tok.question, tok.winner,
                   CASE WHEN md5_number_lower(t.transaction_hash || ':' || t.log_index || ':{name}:{SEED}:role') % 100
                             < {profile['taker_pct']} THEN 'taker' ELSE 'maker' END AS role,
                   t.maker_buys, tok.own, tok.other, t.usdc, t.tokens
            FROM fills t JOIN tok USING (token)
            WHERE t.ts >= TIMESTAMP '{start}' AND t.ts < TIMESTAMP '{end}' AND {cats}
        )
        SELECT strftime(ts, '%Y-%m-%d %H:%M:%S') AS trade_time, slug AS ticker, question AS market_title,
               CASE WHEN (role = 'taker') = maker_buys THEN other ELSE own END AS side,
               round(CASE WHEN (role = 'taker') = maker_buys THEN 100 * (1 - usdc / tokens) ELSE 100 * usdc / tokens END, 2)
                   AS price_cents,
               round(tokens, 2) AS contracts, role, winner AS result
        FROM positions
        WHERE tokens > 0 AND tokens * (CASE WHEN (role = 'taker') = maker_buys THEN 1 - usdc / tokens ELSE usdc / tokens END)
              BETWEEN {low} AND {high}
          AND (CASE WHEN (role = 'taker') = maker_buys THEN 100 * (1 - usdc / tokens) ELSE 100 * usdc / tokens END) BETWEEN 1 AND 99
        ORDER BY md5(transaction_hash || ':' || log_index || ':{name}:{SEED}:pool')
        LIMIT 60000
    """).df()


def pick(candidates, name, profile):
    """Choose the account's trades from the pool: quotas by price band, at most MAX_PER_MARKET per market, with winners
    weighted a little heavier. The weights are the only place the results are looked at."""
    rng = np.random.default_rng(abs(hash_seed(name)))
    pool = candidates.sort_values(["trade_time", "ticker", "side", "price_cents", "contracts", "role"]).reset_index(drop=True)
    pool["band"] = np.select(
        [pool.price_cents < 15, pool.price_cents < 40, pool.price_cents <= 60], ["01-14", "15-39", "40-60"], "61-99"
    )
    # A stake nearer the top of the range is rarer in the public data; thin the small ones so big positions show up.
    stake = pool.contracts * pool.price_cents / 100
    won = (pool.side == pool.result).to_numpy()
    weight = np.exp(profile.get("edge", EDGE) * won) * np.sqrt(stake / stake.min())
    # Efraimidis-Spirakis weighted sampling without replacement: draw by the largest u ** (1 / weight).
    pool["key"] = rng.random(len(pool)) ** (1 / weight)
    pool = pool.sort_values("key", ascending=False)
    pool = pool.groupby("ticker").head(MAX_PER_MARKET)
    chosen = [pool[pool.band == band].head(n) for band, n in profile["trades_per_band"].items()]
    account = pd.concat(chosen)
    expected = sum(profile["trades_per_band"].values())
    if len(account) != expected:
        raise SystemExit(f"{name}: expected {expected} trades, got {len(account)}")
    return account.sort_values(["trade_time", "ticker"]).drop(columns=["band", "key"])


def hash_seed(name):
    return sum(ord(c) * 31 ** i for i, c in enumerate(name)) + SEED


def describe(name, account):
    stake = account.contracts * account.price_cents / 100
    won = account.side == account.result
    pnl = account.contracts.where(won, 0) - stake
    print(f"\n=== {name}: {len(account)} trades in {account.ticker.nunique()} markets, "
          f"{account.trade_time.min()[:10]} to {account.trade_time.max()[:10]}")
    print(f"staked ${stake.sum():,.0f} | median ${stake.median():,.0f} | biggest ${stake.max():,.0f} | "
          f"taker share {100 * (account.role == 'taker').mean():.0f}%")
    print(f"won {100 * won.mean():.0f}% of trades vs {account.price_cents.mean():.0f}% average price | "
          f"profit before fees ${pnl.sum():+,.0f} | best ${pnl.max():+,.0f} | worst ${pnl.min():+,.0f}")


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
    for name, profile in KALSHI.items():
        account = pick(kalshi_candidates(con, trades, name, profile), name, profile)
        account.to_csv(os.path.join(out_dir, f"demo_{name}.csv"), index=False)
        describe(name, account)

    load_markets(con, poly_root)
    a, b = EXCHANGES
    con.execute(f"""
        CREATE TABLE fills AS
        SELECT f.transaction_hash, f.log_index, CAST(b.timestamp AS TIMESTAMP) AS ts, f.maker_asset_id = '0' AS maker_buys,
               CASE WHEN f.maker_asset_id = '0' THEN f.taker_asset_id ELSE f.maker_asset_id END AS token,
               CAST(CASE WHEN f.maker_asset_id = '0' THEN f.maker_amount ELSE f.taker_amount END AS DOUBLE) / 1e6 AS usdc,
               CAST(CASE WHEN f.maker_asset_id = '0' THEN f.taker_amount ELSE f.maker_amount END AS DOUBLE) / 1e6 AS tokens
        FROM read_parquet('{poly_root}/data/polymarket/trades/*.parquet') f
        JOIN read_parquet('{poly_root}/data/polymarket/blocks/*.parquet') b USING (block_number)
        WHERE f.taker NOT IN ('{a}', '{b}') AND f.maker_amount > 0 AND f.taker_amount > 0
    """)
    for name, profile in POLYMARKET.items():
        account = pick(polymarket_candidates(con, name, profile), name, profile)
        account.to_csv(os.path.join(out_dir, f"demo_{name}.csv"), index=False)
        describe(name, account)


if __name__ == "__main__":
    main()


