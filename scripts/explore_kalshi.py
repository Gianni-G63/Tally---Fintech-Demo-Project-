"""Check data quality before building the benchmark.

Usage: python explore_kalshi.py <extracted_dir>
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
    print(con.sql(sql).df().to_string(max_colwidth=70))


show("markets: status x result",
     f"SELECT status, result, count(*) AS n FROM {markets} GROUP BY ALL ORDER BY n DESC")
show("markets: market_type", f"SELECT market_type, count(*) AS n FROM {markets} GROUP BY ALL")
show("trades: taker_side values, price sanity",
     f"""SELECT taker_side, count(*) AS n, min(yes_price) AS min_yes, max(yes_price) AS max_yes,
                sum(CASE WHEN yes_price + no_price <> 100 THEN 1 ELSE 0 END) AS not_sum_100,
                sum(CASE WHEN count <= 0 THEN 1 ELSE 0 END) AS bad_count
         FROM {trades} GROUP BY ALL""")
show("trades: duplicates", f"SELECT count(*) AS n, count(DISTINCT trade_id) AS distinct_ids FROM {trades}")
show("trades joined to markets: coverage",
     f"""SELECT coalesce(m.result, '(no market row)') AS result, m.status,
                count(*) AS trades, sum(t.count) AS contracts, count(DISTINCT t.ticker) AS markets
         FROM {trades} t LEFT JOIN {markets} m USING (ticker)
         GROUP BY ALL ORDER BY trades DESC""")
show("trades per year",
     f"SELECT substr(CAST(created_time AS VARCHAR), 1, 4) AS yr, count(*) AS trades, sum(count) AS contracts FROM {trades} GROUP BY ALL ORDER BY yr")
show("top 40 ticker prefixes by contracts",
     f"""SELECT split_part(ticker, '-', 1) AS prefix, count(*) AS trades, sum(count) AS contracts,
                any_value(m.title) AS example_title
         FROM {trades} t LEFT JOIN {markets} m USING (ticker)
         GROUP BY ALL ORDER BY contracts DESC LIMIT 40""")
show("trades where yes_price + no_price <> 100: what do they look like",
     f"""SELECT yes_price, no_price, taker_side, count(*) AS n, sum(count) AS contracts,
                min(created_time) AS first, max(created_time) AS last
         FROM {trades} WHERE yes_price + no_price <> 100
         GROUP BY ALL ORDER BY n DESC LIMIT 15""")
show("trades at price 0 or 100",
     f"""SELECT sum(CASE WHEN yes_price IN (0, 100) OR no_price IN (0, 100) THEN 1 ELSE 0 END) AS edge_trades,
                count(*) AS all_trades FROM {trades}""")
