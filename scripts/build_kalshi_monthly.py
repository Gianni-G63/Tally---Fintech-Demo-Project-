"""Build data/kalshi_monthly.csv: Kalshi trading by month, for the Market Information tool.

Usage: python build_kalshi_monthly.py <extracted_dir> <data_dir>

One row per month and segment (sports or other): how many trades and how many dollars changed hands. Every trade in the
public data counts, settled or not. Dollars are contracts times the price the taker paid, which is what the position
cost. Sports is the same ticker keyword rule the benchmark uses (build_benchmark.py).
"""
import os
import sys

import duckdb

from build_benchmark import NOT_SPORTS_PATTERN, SPORTS_PATTERN


def main():
    root, data_dir = sys.argv[1].replace("\\", "/"), sys.argv[2]
    trades = f"read_parquet('{root}/data/kalshi/trades/*.parquet')"
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    table = con.sql(f"""
        SELECT left(created_time::VARCHAR, 7) AS month,
               CASE WHEN regexp_matches(split_part(ticker, '-', 1), '{SPORTS_PATTERN}')
                         AND NOT regexp_matches(split_part(ticker, '-', 1), '{NOT_SPORTS_PATTERN}')
                    THEN 'sports' ELSE 'other' END AS segment,
               count(*) AS fills,
               round(sum(count * CASE WHEN taker_side = 'yes' THEN yes_price ELSE no_price END) / 100.0) AS volume_usd
        FROM {trades} WHERE yes_price + no_price = 100 AND taker_side IN ('yes', 'no')
        GROUP BY ALL ORDER BY month, segment
    """).df()
    table.to_csv(os.path.join(data_dir, "kalshi_monthly.csv"), index=False)
    print(table.groupby("segment")[["fills", "volume_usd"]].sum())
    print(table.tail(6))


if __name__ == "__main__":
    main()
