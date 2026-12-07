"""Print the structure of the extracted Kalshi sample: columns, types, example rows.

Usage: python inspect_kalshi.py <extracted_dir>
"""
import sys

import duckdb

root = sys.argv[1].replace("\\", "/")
trades = f"read_parquet('{root}/data/kalshi/trades/*.parquet')"
markets = f"read_parquet('{root}/data/kalshi/markets/*.parquet')"
con = duckdb.connect()
con.execute("SET threads TO 4")


def show(title, sql):
    print(f"\n=== {title}")
    print(con.sql(sql).df().to_string(max_colwidth=60))


show("trades: columns", f"DESCRIBE SELECT * FROM {trades}")
show("trades: 5 rows", f"SELECT * FROM {trades} LIMIT 5")
show("trades: row count and date range",
     f"SELECT count(*) AS n, min(created_time) AS first, max(created_time) AS last FROM {trades}")
show("markets: columns", f"DESCRIBE SELECT * FROM {markets}")
show("markets: 3 rows", f"SELECT * FROM {markets} LIMIT 3")
show("markets: row count", f"SELECT count(*) AS n, count(DISTINCT ticker) AS tickers FROM {markets}")