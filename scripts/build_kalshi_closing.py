"""Build the closing-price tables for the Edge Audit's "Price vs close" tab, from the Becker Kalshi dataset.

Usage: python build_kalshi_closing.py <extracted_dir> <data_dir>

A market's closing price is the volume-weighted yes price of its trades in the last 60 minutes before the market was
decided. "Decided" is the last trade at a price between 6 and 94 cents, so the closing price is the last price the market
traded at while the result was still in doubt. For a market that trades live (a game, a vote count) this is not the price
at the start of the event, which the data does not give, so the tab says what it measures.

Writes two files into <data_dir>:
  kalshi_closing.parquet           one row per settled market (not a combo, at least $100 traded):
                                   ticker, close_yes (cents), live_end (UTC), window_trades, window_contracts
  kalshi_closing_benchmark.csv     for every price from 1 to 99 cents, role (taker or maker) and segment (all or sports):
                                   how far the closing price sat from the price paid, in cents, from the side bought
Trades made after live_end (once the result was clear) are left out of both.
"""
import os
import sys

import duckdb

from build_benchmark import MIN_MARKET_DOLLARS, NOT_SPORTS_PATTERN, SPORTS_PATTERN

WINDOW_MINUTES = 60
DECIDED_BELOW, DECIDED_ABOVE = 6, 94      # a yes price outside this range means the result was nearly settled
CLEAN = (
    "t.yes_price + t.no_price = 100 AND t.yes_price BETWEEN 1 AND 99 AND t.taker_side IN ('yes', 'no') "
    "AND t.ticker NOT LIKE 'KXMVE%'"
)


def main():
    root, data_dir = sys.argv[1].replace("\\", "/"), sys.argv[2]
    trades = f"read_parquet('{root}/data/kalshi/trades/*.parquet')"
    markets = f"read_parquet('{root}/data/kalshi/markets/*.parquet')"
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    con.execute("SET memory_limit = '6GB'")
    con.execute(f"SET temp_directory = '{root}/_duckdb_tmp'")
    con.execute("SET TimeZone = 'UTC'")

    print("pass 1: when each market was last in doubt")
    con.execute(f"""
        CREATE TEMP TABLE live AS
        SELECT t.ticker,
               max(CASE WHEN t.yes_price BETWEEN {DECIDED_BELOW} AND {DECIDED_ABOVE} THEN t.created_time::TIMESTAMPTZ END) AS live_end,
               sum(t.count * CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END) / 100.0 AS dollars
        FROM {trades} t SEMI JOIN (SELECT ticker FROM {markets} WHERE result IN ('yes', 'no')) USING (ticker)
        WHERE {CLEAN}
        GROUP BY t.ticker
        HAVING dollars >= {MIN_MARKET_DOLLARS} AND live_end IS NOT NULL
    """)
    print(con.sql("SELECT count(*) AS markets FROM live").fetchall())

    print("pass 2: the closing price")
    con.execute(f"""
        CREATE TEMP TABLE closing AS
        SELECT t.ticker,
               round(sum(t.yes_price * t.count) / sum(t.count), 2) AS close_yes,
               any_value(l.live_end)::TIMESTAMP AS live_end,
               count(*) AS window_trades, sum(t.count) AS window_contracts
        FROM {trades} t JOIN live l USING (ticker)
        WHERE {CLEAN}
          AND t.created_time::TIMESTAMPTZ <= l.live_end
          AND t.created_time::TIMESTAMPTZ > l.live_end - INTERVAL {WINDOW_MINUTES} MINUTE
        GROUP BY t.ticker
    """)
    out = os.path.join(data_dir, "kalshi_closing.parquet").replace("\\", "/")
    con.execute(f"COPY (SELECT * FROM closing ORDER BY ticker) TO '{out}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 20000)")
    print(con.sql("SELECT count(*) AS markets, round(avg(window_trades)) AS avg_trades FROM closing").fetchall())

    print("pass 3: how far the close sat from the price paid, for every price")
    con.execute(f"""
        CREATE TEMP TABLE taker_moves AS
        SELECT CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END AS price,
               CASE WHEN t.taker_side = 'yes' THEN c.close_yes ELSE 100 - c.close_yes END
                   - CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END AS move,
               regexp_matches(split_part(t.ticker, '-', 1), '{SPORTS_PATTERN}')
                   AND NOT regexp_matches(split_part(t.ticker, '-', 1), '{NOT_SPORTS_PATTERN}') AS is_sports
        FROM {trades} t JOIN closing c USING (ticker)
        WHERE {CLEAN} AND t.created_time::TIMESTAMPTZ::TIMESTAMP <= c.live_end
    """)
    # The maker holds the other side: the opposite price, and the close moves the other way.
    con.execute("""
        CREATE TEMP TABLE moves AS
        SELECT 'taker' AS role, price, move, is_sports FROM taker_moves
        UNION ALL
        SELECT 'maker', 100 - price, -move, is_sports FROM taker_moves
    """)
    segment_sql = """
        SELECT '{name}' AS segment, role, price, count(*) AS trades,
               round(avg(move), 4) AS avg_move_cents, round(stddev_samp(move), 4) AS sd_move_cents,
               round(avg((move > 0)::INT), 6) AS share_up
        FROM moves {where} GROUP BY role, price
    """
    table = con.sql(
        segment_sql.format(name="all", where="") + " UNION ALL " + segment_sql.format(name="sports", where="WHERE is_sports")
    ).df().sort_values(["segment", "role", "price"])
    table.to_csv(os.path.join(data_dir, "kalshi_closing_benchmark.csv"), index=False)
    for (segment, role), group in table.groupby(["segment", "role"]):
        print(segment, role, round((group["avg_move_cents"] * group["trades"]).sum() / group["trades"].sum(), 3), "cents on average")


if __name__ == "__main__":
    main()
