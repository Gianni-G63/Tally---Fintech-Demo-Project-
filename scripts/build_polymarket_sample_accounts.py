"""Build the Polymarket sample accounts the demo can audit without a real login.

Usage: python build_polymarket_sample_accounts.py <extracted_dir> <out_dir>

Like build_sample_accounts.py for Kalshi: the public data has no accounts a demo may show, so each sample is a set of
real fills picked to match a trading style. A fill is one resting order filled by one aggressor; the account is given
one side of each fill (the taker's or the maker's), and the price, size, time and market result are what happened.

The fills are drawn at random from the whole market by a fixed hash of the transaction, at most three from one market,
so no single trader (or wallet) is behind a sample, and the results are never looked at when picking. Wallet
addresses are not read at all. They are used only to recognise the exchange contract, which marks a transaction's
duplicate "summary" event, and are never written anywhere.
"""
import json
import os
import sys

import duckdb
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from polymarket_markets import category_of  # noqa: E402

SEED = "2026"
EXCHANGES = ("0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E", "0xC5d563A36AE78145C45a50134d48A1215220f80a")
MAX_PER_MARKET = 3
BANDS = ["01-14", "15-39", "40-60", "61-99"]          # price paid, in cents
ELECTIONS = ["Politics - elections", "Politics - other"]

PROFILES = {
    # Bets on sports games and seasons, mostly buying at the market, medium stakes.
    "sports_bettor": {
        "categories": ["Sports"], "taker_pct": 70, "stake_dollars": (5, 150),
        "window": ("2025-09-01", "2026-01-25"),
        "trades_per_band": {"01-14": 10, "15-39": 30, "40-60": 45, "61-99": 35},
    },
    # Bets on elections and politics around the 2024 US election, larger stakes, a mix of both order types.
    "politics_bettor": {
        "categories": ELECTIONS, "taker_pct": 40, "stake_dollars": (20, 500),
        "window": ("2024-09-01", "2024-11-06"),
        "trades_per_band": {"01-14": 8, "15-39": 25, "40-60": 35, "61-99": 32},
    },
    # Trades the 15-minute Bitcoin up-or-down markets, buying at the market, small stakes, many trades.
    "crypto_scalper": {
        "categories": ["Crypto - BTC 5 and 15 minute"], "taker_pct": 95, "stake_dollars": (5, 100),
        "window": ("2026-01-01", "2026-01-25"),
        "trades_per_band": {"01-14": 3, "15-39": 30, "40-60": 80, "61-99": 37},
    },
    # Buys cheap outcomes in every kind of market, always at the market, small stakes.
    "longshot_hunter": {
        "categories": None, "taker_pct": 90, "stake_dollars": (2, 40),
        "window": ("2025-03-01", "2026-01-25"),
        "trades_per_band": {"01-14": 80, "15-39": 35, "40-60": 15, "61-99": 0},
    },
    # Posts resting orders in every kind of market at middle and high prices, larger stakes.
    "patient_maker": {
        "categories": None, "taker_pct": 15, "stake_dollars": (20, 300),
        "window": ("2025-03-01", "2026-01-25"),
        "trades_per_band": {"01-14": 3, "15-39": 25, "40-60": 55, "61-99": 47},
    },
}


def load_markets(con, extracted):
    """One row per outcome token of every market that settled cleanly with two outcomes."""
    markets = con.sql(
        f"SELECT id, question, slug, closed, outcomes, outcome_prices, clob_token_ids "
        f"FROM read_parquet('{extracted}/data/polymarket/markets/*.parquet')"
    ).df()
    category = category_of(markets["question"], markets["slug"])
    rows = []
    for question, slug, closed, names, prices, tokens, cat in zip(
        markets["question"], markets["slug"], markets["closed"], markets["outcomes"], markets["outcome_prices"],
        markets["clob_token_ids"], category,
    ):
        try:
            names, prices, tokens = json.loads(names), [float(p) for p in json.loads(prices)], json.loads(tokens)
        except (TypeError, ValueError):
            continue
        if not closed or len(names) != 2 or len(prices) != 2 or len(tokens) != 2 or sorted(prices) != [0.0, 1.0]:
            continue
        winner = names[prices.index(1.0)]
        for i in (0, 1):
            rows.append((tokens[i], question, slug, cat, names[i], names[1 - i], winner))
    tok = pd.DataFrame(rows, columns=["token", "question", "slug", "category", "own", "other", "winner"])
    con.register("tok_df", tok.drop_duplicates("token"))
    con.execute("CREATE TABLE tok AS SELECT * FROM tok_df")


def build_account(con, name, profile):
    low, high = profile["stake_dollars"]
    start, end = profile["window"]
    categories = profile["categories"]
    in_category = "TRUE" if categories is None else "category IN (" + ", ".join(f"'{c}'" for c in categories) + ")"
    targets = " UNION ALL ".join(f"SELECT '{band}' AS band, {n} AS n" for band, n in profile["trades_per_band"].items())
    return con.sql(f"""
        WITH positions AS (
            SELECT t.ts, tok.slug, tok.question, tok.winner, tok.category,
                   CASE WHEN md5_number_lower(t.transaction_hash || ':' || t.log_index || ':{name}:{SEED}:role') % 100
                             < {profile['taker_pct']} THEN 'taker' ELSE 'maker' END AS role,
                   t.maker_buys, tok.own, tok.other, t.usdc, t.tokens,
                   md5(t.transaction_hash || ':' || t.log_index || ':{name}:{SEED}:pick') AS pick
            FROM fills t JOIN tok USING (token)
            WHERE t.ts >= TIMESTAMP '{start}' AND t.ts < TIMESTAMP '{end}' AND {in_category}
        ),
        priced AS (
            SELECT *,
                   -- The taker buys the outcome the maker did not; the maker holds the one the taker did not.
                   CASE WHEN (role = 'taker') = maker_buys THEN other ELSE own END AS side,
                   CASE WHEN (role = 'taker') = maker_buys THEN 100 * (1 - usdc / tokens) ELSE 100 * usdc / tokens END AS price
            FROM positions
        ),
        ranked AS (
            SELECT *,
                   CASE WHEN price < 15 THEN '01-14' WHEN price < 40 THEN '15-39' WHEN price <= 60 THEN '40-60'
                        ELSE '61-99' END AS band
            FROM priced
            WHERE price BETWEEN 1 AND 99 AND tokens * price / 100 BETWEEN {low} AND {high}
            QUALIFY row_number() OVER (PARTITION BY slug ORDER BY pick) <= {MAX_PER_MARKET}
        ),
        chosen AS (
            SELECT r.*, n FROM ranked r JOIN ({targets}) USING (band)
            QUALIFY row_number() OVER (PARTITION BY band ORDER BY r.pick) <= n
        )
        SELECT strftime(ts, '%Y-%m-%d %H:%M:%S') AS trade_time, slug AS ticker, question AS market_title, side,
               round(price, 2) AS price_cents, round(tokens, 2) AS contracts, role, winner AS result, category
        FROM chosen ORDER BY ts, slug
    """).df()


def describe(name, account):
    stake = account.contracts * account.price_cents / 100
    won = account.side == account.result
    print(f"\n=== {name}: {len(account)} trades in {account.ticker.nunique()} markets, "
          f"{account.trade_time.min()[:10]} to {account.trade_time.max()[:10]}")
    print(f"total staked ${stake.sum():,.2f} | median stake ${stake.median():.2f}")
    print(f"taker share of orders {100 * (account.role == 'taker').mean():.0f}% | "
          f"longshot share of stake {100 * stake[account.price_cents < 15].sum() / stake.sum():.0f}% | "
          f"won {100 * won.mean():.0f}% of trades | profit before fees ${(account.contracts * won).sum() - stake.sum():+,.2f}")
    print("topics:", account.category.value_counts().to_dict())


def main():
    extracted, out_dir = sys.argv[1].replace("\\", "/"), sys.argv[2]
    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    con.execute("SET threads TO 4")
    load_markets(con, extracted)
    a, b = EXCHANGES
    # Every real fill in the sample files with its time. The taker column is used only to drop the summary events.
    con.execute(f"""
        CREATE TABLE fills AS
        SELECT f.transaction_hash, f.log_index, CAST(b.timestamp AS TIMESTAMP) AS ts, f.maker_asset_id = '0' AS maker_buys,
               CASE WHEN f.maker_asset_id = '0' THEN f.taker_asset_id ELSE f.maker_asset_id END AS token,
               CAST(CASE WHEN f.maker_asset_id = '0' THEN f.maker_amount ELSE f.taker_amount END AS DOUBLE) / 1e6 AS usdc,
               CAST(CASE WHEN f.maker_asset_id = '0' THEN f.taker_amount ELSE f.maker_amount END AS DOUBLE) / 1e6 AS tokens
        FROM read_parquet('{extracted}/data/polymarket/trades/*.parquet') f
        JOIN read_parquet('{extracted}/data/polymarket/blocks/*.parquet') b USING (block_number)
        WHERE f.taker NOT IN ('{a}', '{b}') AND f.maker_amount > 0 AND f.taker_amount > 0
    """)
    for name, profile in PROFILES.items():
        account = build_account(con, name, profile)
        expected = sum(profile["trades_per_band"].values())
        if len(account) != expected:
            raise SystemExit(f"{name}: expected {expected} trades, got {len(account)}")
        describe(name, account)
        account.drop(columns="category").to_csv(os.path.join(out_dir, f"polymarket_sample_{name}.csv"), index=False)


if __name__ == "__main__":
    main()