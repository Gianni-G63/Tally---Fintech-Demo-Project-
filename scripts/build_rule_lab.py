"""Build the market table behind the Rule Lab tool, from the Becker Kalshi dataset.

Usage: python build_rule_lab.py <extracted_dir> <data_dir>

Writes <data_dir>/rulelab_kalshi.parquet, one row per settled market (not a combo, at least $100 traded):
  ticker, first_time, last_time (UTC, first and last trade), yes_won, dollars (traded in the market),
  and for each entry point in ENTRY_POINTS: p_<name> (volume-weighted yes price in cents of the trades in a one-hour
  window, null when nothing traded then) and c_<name> (contracts traded in that window).

The entry points are chosen so a trader could have known the price at that moment: shortly after the market opened, a day
or a week in. The two "before the end" points use the time of the market's last trade, which a trader would not have known
in advance (the page says so). No entry point looks at who won, so the table is not tilted toward either side: markets that
were lopsided from the start are kept.
"""
import os
import sys

import duckdb

from build_benchmark import MIN_MARKET_DOLLARS

HOUR = 3600
# name: (what the window starts from, offset in seconds from first trade (+) or from last trade (-))
ENTRY_POINTS = {
    "open": ("first", 0),
    "day1": ("first", 24 * HOUR),
    "week1": ("first", 7 * 24 * HOUR),
    "end24": ("last", -(24 * HOUR + HOUR)),     # the hour that ended 24 hours before the last trade
    "end1": ("last", -(2 * HOUR)),              # the hour that ended 1 hour before the last trade
}
CLEAN = (
    "t.yes_price + t.no_price = 100 AND t.yes_price BETWEEN 1 AND 99 AND t.taker_side IN ('yes', 'no') "
    "AND t.ticker NOT LIKE 'KXMVE%'"
)


def window(anchor, offset):
    """SQL condition: the trade's time (seconds) is inside the one-hour window of this entry point."""
    start = f"m.{anchor}_s + {offset}"
    return f"(s >= {start} AND s < {start} + {HOUR})"


def main():
    root, data_dir = sys.argv[1].replace("\\", "/"), sys.argv[2]
    trades = f"read_parquet('{root}/data/kalshi/trades/*.parquet')"
    markets = f"read_parquet('{root}/data/kalshi/markets/*.parquet')"
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    con.execute("SET memory_limit = '6GB'")
    con.execute(f"SET temp_directory = '{root}/_duckdb_tmp'")
    con.execute("SET TimeZone = 'UTC'")

    print("pass 1: every settled market and its first and last trade")
    con.execute(f"""
        CREATE TEMP TABLE m AS
        SELECT t.ticker, min(epoch(t.created_time::TIMESTAMPTZ)) AS first_s, max(epoch(t.created_time::TIMESTAMPTZ)) AS last_s,
               any_value(r.result) = 'yes' AS yes_won,
               sum(t.count * CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END) / 100.0 AS dollars
        FROM {trades} t JOIN (SELECT ticker, result FROM {markets} WHERE result IN ('yes', 'no')) r USING (ticker)
        WHERE {CLEAN}
        GROUP BY t.ticker
        HAVING dollars >= {MIN_MARKET_DOLLARS}
    """)
    print(con.sql("SELECT count(*) AS markets, round(avg(yes_won::INT), 3) AS yes_share FROM m").fetchall())

    print("pass 2: the price at each entry point")
    pieces = []
    for name, (anchor, offset) in ENTRY_POINTS.items():
        inside = window(anchor, offset)
        pieces.append(
            f"round(sum(CASE WHEN {inside} THEN t.yes_price * t.count END) / nullif(sum(CASE WHEN {inside} THEN t.count END), 0), 2) AS p_{name}, "
            f"sum(CASE WHEN {inside} THEN t.count END) AS c_{name}"
        )
    con.execute(f"""
        CREATE TEMP TABLE entries AS
        SELECT m.ticker, to_timestamp(m.first_s)::TIMESTAMP AS first_time, to_timestamp(m.last_s)::TIMESTAMP AS last_time,
               m.yes_won, m.dollars, {", ".join(pieces)}
        FROM (SELECT t.ticker, t.yes_price, t.count, epoch(t.created_time::TIMESTAMPTZ) AS s FROM {trades} t WHERE {CLEAN}) t
        JOIN m USING (ticker)
        GROUP BY m.ticker, m.first_s, m.last_s, m.yes_won, m.dollars
    """)
    out = os.path.join(data_dir, "rulelab_kalshi.parquet").replace("\\", "/")
    con.execute(f"COPY (SELECT * FROM entries ORDER BY ticker) TO '{out}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 50000)")
    counts = ", ".join(f"count(p_{name}) AS {name}" for name in ENTRY_POINTS)
    print(con.sql(f"SELECT count(*) AS markets, {counts} FROM entries").fetchall())


if __name__ == "__main__":
    main()
