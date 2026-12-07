"""Build the two sample accounts that the demo can audit without a real Kalshi login.

Usage: python build_sample_accounts.py <extracted_dir> <out_dir> [test_dir]

With test_dir, also build the test traders: files for trying the upload box, made the same way
(the summer trader from a period the sample accounts do not touch, plus the demo traders in other stretches of 2025).

The Becker data has no user IDs, so there are no real accounts in it. Each
account is a set of real trades (150 in each sample), picked to match a trading style:
the account is given one side of each trade (the taker's or the maker's), and
the price, size, time, and market result are exactly what happened.

Trades are picked by a fixed hash of the trade id, so the script always
produces the same files. Results are not looked at when picking.
"""
import os
import sys

import duckdb
import pandas as pd

SEED = "2026"
SAMPLE_WINDOW = ("2025-09-01", "2025-11-21")   # first day included, last day excluded
# Game winner, point spread, and total points markets in the big US leagues.
LEAGUES_PATTERN = "^KX(NFL|NBA|NCAAF|NCAAMB|MLB|NHL)(GAME|SPREAD|TOTAL)$"
BANDS = ["01-14", "15-39", "40-60", "61-99"]   # price paid, in cents; under 15 is a longshot

PROFILES = {
    # New trader: almost always hits the buy button (taker), small stakes, likes longshots.
    "beginner": {
        "taker_pct": 90,
        "stake_dollars": (2, 40),
        "trades_per_band": {"01-14": 53, "15-39": 45, "40-60": 37, "61-99": 15},
    },
    # Careful trader: mostly posts limit orders and waits (maker), mid-range prices, larger stakes.
    "careful": {
        "taker_pct": 20,
        "stake_dollars": (10, 150),
        "trades_per_band": {"01-14": 5, "15-39": 40, "40-60": 68, "61-99": 37},
    },
}
TEST_PROFILES = {
    # In-between trader over the summer before the sample accounts start: a bit more
    # buying than posting, mid-sized stakes, a few longshots, fewer trades overall.
    "summer": {
        "taker_pct": 60,
        "stake_dollars": (5, 75),
        "trades_per_band": {"01-14": 12, "15-39": 33, "40-60": 45, "61-99": 20},
        "window": ("2025-05-01", "2025-09-01"),
    },
}
# Demo traders, picked by trading style only (how they place orders, at what prices, in what size). Their results are
# never looked at, so some come out ahead and some behind, as real traders do; the fees are what differ most.
# All use the same big US leagues, in different stretches of 2025.
TEST_PROFILES |= {
    # Fills right away at long odds with small stakes: the pattern the audit is built to flag.
    "longshot_newbie": {
        "taker_pct": 95, "stake_dollars": (2, 25), "window": ("2025-09-01", "2025-11-21"),
        "trades_per_band": {"01-14": 60, "15-39": 40, "40-60": 25, "61-99": 10},
    },
    # Also all buy-button, but bigger stakes on favourites and coin flips: the fees add up faster.
    "big_stakes_taker": {
        "taker_pct": 90, "stake_dollars": (50, 300), "window": ("2025-01-15", "2025-05-01"),
        "trades_per_band": {"01-14": 5, "15-39": 15, "40-60": 35, "61-99": 25},
    },
    # Weekend bettor: mostly buy-button, a few longshots, small to medium stakes, a short season.
    "casual_fan": {
        "taker_pct": 75, "stake_dollars": (3, 50), "window": ("2025-10-01", "2025-11-21"),
        "trades_per_band": {"01-14": 15, "15-39": 25, "40-60": 25, "61-99": 15},
    },
    # Mixes both kinds of order evenly, with a spread of prices.
    "mixed_style": {
        "taker_pct": 50, "stake_dollars": (5, 80), "window": ("2025-06-01", "2025-09-01"),
        "trades_per_band": {"01-14": 8, "15-39": 25, "40-60": 40, "61-99": 27},
    },
    # Mostly resting limit orders, mid-range prices, few longshots.
    "patient_limit_orders": {
        "taker_pct": 15, "stake_dollars": (20, 200), "window": ("2025-02-01", "2025-05-01"),
        "trades_per_band": {"01-14": 2, "15-39": 15, "40-60": 55, "61-99": 38},
    },
    # No longshots at all, resting orders, steady mid-sized stakes, a long period.
    "disciplined": {
        "taker_pct": 25, "stake_dollars": (10, 100), "window": ("2025-03-01", "2025-09-01"),
        "trades_per_band": {"01-14": 0, "15-39": 25, "40-60": 55, "61-99": 40},
    },
    # Buys favourites only, mostly with resting orders.
    "favorites_only": {
        "taker_pct": 30, "stake_dollars": (15, 120), "window": ("2025-09-01", "2025-11-21"),
        "trades_per_band": {"01-14": 0, "15-39": 0, "40-60": 30, "61-99": 70},
    },
    # Many small resting orders over a long stretch.
    "high_volume_limit": {
        "taker_pct": 10, "stake_dollars": (5, 60), "window": ("2025-01-15", "2025-11-21"),
        "trades_per_band": {"01-14": 5, "15-39": 45, "40-60": 80, "61-99": 70},
    },
}


def build_account(con, trades, name, profile):
    low, high = profile["stake_dollars"]
    start, end = profile.get("window", SAMPLE_WINDOW)
    targets = " UNION ALL ".join(
        f"SELECT '{band}' AS band, {n} AS n" for band, n in profile["trades_per_band"].items()
    )
    return con.sql(f"""
        WITH candidates AS (
            SELECT t.trade_id, t.ticker, t.count AS contracts, t.taker_side,
                   CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END AS taker_price,
                   substr(CAST(t.created_time AS VARCHAR), 1, 19) AS trade_time,
                   md5_number_lower(t.trade_id || ':{name}:{SEED}:role') % 100 AS role_draw,
                   md5(t.trade_id || ':{name}:{SEED}:pick') AS pick_order
            FROM {trades} t SEMI JOIN sample_markets USING (ticker)
            WHERE t.yes_price + t.no_price = 100 AND t.yes_price BETWEEN 1 AND 99
        ),
        positions AS (
            SELECT *,
                   CASE WHEN role_draw < {profile['taker_pct']} THEN 'taker' ELSE 'maker' END AS role
            FROM candidates WHERE trade_time >= '{start}' AND trade_time < '{end}'
        ),
        priced AS (
            SELECT *,
                   CASE WHEN role = 'taker' THEN taker_side
                        WHEN taker_side = 'yes' THEN 'no' ELSE 'yes' END AS side,
                   CASE WHEN role = 'taker' THEN taker_price ELSE 100 - taker_price END AS price_cents
            FROM positions
        ),
        ranked AS (
            SELECT *,
                   CASE WHEN price_cents < 15 THEN '01-14' WHEN price_cents < 40 THEN '15-39'
                        WHEN price_cents <= 60 THEN '40-60' ELSE '61-99' END AS band
            FROM priced
            WHERE contracts * price_cents / 100.0 BETWEEN {low} AND {high}
            QUALIFY row_number() OVER (PARTITION BY band ORDER BY pick_order) <= 100
        )
        SELECT r.trade_time, r.ticker, m.market_title, r.side, r.price_cents, r.contracts, r.role, m.result
        FROM ranked r JOIN ({targets}) USING (band) JOIN sample_markets m USING (ticker)
        QUALIFY row_number() OVER (PARTITION BY band ORDER BY r.pick_order) <= n
        ORDER BY r.trade_time, r.ticker
    """).df()


def describe(name, account):
    stake = account.contracts * account.price_cents / 100
    won = account.side == account.result
    payout = account.contracts.where(won, 0)
    longshot = account.price_cents < 15
    league = account.ticker.str.extract(r"^KX(NFL|NBA|NCAAF|NCAAMB|MLB|NHL)")[0]
    print(f"\n=== {name}: {len(account)} trades in {account.ticker.nunique()} markets, "
          f"{account.trade_time.min()[:10]} to {account.trade_time.max()[:10]}")
    print(f"total staked ${stake.sum():,.2f} | median stake ${stake.median():.2f} | "
          f"median contracts {account.contracts.median():.0f}")
    print(f"taker share of orders {100 * (account.role == 'taker').mean():.0f}% | "
          f"longshot share of orders {100 * longshot.mean():.0f}% | "
          f"longshot share of stake {100 * stake[longshot].sum() / stake.sum():.0f}%")
    print(f"won {100 * won.mean():.0f}% of trades | profit before fees ${payout.sum() - stake.sum():+,.2f}")
    print("by league:", league.value_counts().to_dict())


def main():
    root, out_dir = sys.argv[1].replace("\\", "/"), sys.argv[2]
    trades = f"read_parquet('{root}/data/kalshi/trades/*.parquet')"
    markets = f"read_parquet('{root}/data/kalshi/markets/*.parquet')"
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    con.execute("SET memory_limit = '4GB'")
    con.execute("SET TimeZone = 'UTC'")
    con.execute(f"SET temp_directory = '{root}/_duckdb_tmp'")

    # Markets that settled yes or no. The title of a game market does not say which
    # team "yes" means, so that is added in brackets.
    con.execute(f"""
        CREATE TEMP TABLE sample_markets AS
        SELECT ticker, result,
               CASE WHEN lower(rtrim(title, '?')) = lower(yes_sub_title) THEN title
                    ELSE title || ' (Yes: ' || yes_sub_title || ')' END AS market_title
        FROM {markets}
        WHERE result IN ('yes', 'no') AND regexp_matches(split_part(ticker, '-', 1), '{LEAGUES_PATTERN}')
    """)

    outputs = [(out_dir, "sample", PROFILES)]
    if len(sys.argv) > 3:
        outputs.append((sys.argv[3], "test_trader", TEST_PROFILES))
    for folder, prefix, profiles in outputs:
        for name, profile in profiles.items():
            account = build_account(con, trades, name, profile)
            expected = sum(profile["trades_per_band"].values())
            if len(account) != expected:
                raise SystemExit(f"{name}: expected {expected} trades, got {len(account)}")
            account.to_csv(os.path.join(folder, f"{prefix}_{name}.csv"), index=False)
            describe(name, account)


if __name__ == "__main__":
    main()
