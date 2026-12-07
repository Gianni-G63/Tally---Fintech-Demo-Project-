"""Build the market table behind the Rule Lab tool for Polymarket.

Usage: python build_rule_lab_polymarket.py <extracted_dir> <private_dir> <data_dir>

Reads the private fills made by build_polymarket_closing.py (step "fills": real fills of cleanly settled two-outcome markets,
outcome tokens as hashes, no wallet addresses) and writes <data_dir>/rulelab_polymarket.parquet, one row per settled market
that traded at least $100:
  ticker (the slug), question, category, bet_type, taker_rate (Polymarket's fee rate for the market's kind),
  outcome_a, outcome_b (the first and second outcome listed), yes_won (True when outcome_a won), dollars,
  first_time, last_time (UTC), and for each entry point p_<name> (cents, the price of outcome_a: the volume-weighted price of
  the fills in a one-hour window) and c_<name> (shares traded in that window).
The entry points are the same as for Kalshi (build_rule_lab.py); an hour is 1,700 Polygon blocks.
"""
import json
import os
import sys

import duckdb
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import polymarket_markets  # noqa: E402

BLOCKS_PER_HOUR = 1700
HOUR = BLOCKS_PER_HOUR
ENTRY_POINTS = {
    "open": ("first", 0),
    "day1": ("first", 24 * HOUR),
    "week1": ("first", 7 * 24 * HOUR),
    "end24": ("last", -(24 * HOUR + HOUR)),
    "end1": ("last", -(2 * HOUR)),
}
MIN_MARKET_DOLLARS = 100


def market_table(extracted: str) -> pd.DataFrame:
    """One row per market that closed cleanly with two outcomes: slug, question, outcomes, which won, the two token ids."""
    markets = duckdb.sql(
        f"SELECT question, slug, closed, outcomes, outcome_prices, clob_token_ids "
        f"FROM read_parquet('{extracted}/data/polymarket/markets/*.parquet')"
    ).df()
    rows = []
    for question, slug, closed, names, prices, tokens in zip(
        markets["question"], markets["slug"], markets["closed"], markets["outcomes"], markets["outcome_prices"], markets["clob_token_ids"]
    ):
        try:
            names, prices, tokens = json.loads(names), [float(p) for p in json.loads(prices)], json.loads(tokens)
        except (TypeError, ValueError):
            continue
        if not closed or len(names) != 2 or len(prices) != 2 or len(tokens) != 2 or sorted(prices) != [0.0, 1.0]:
            continue
        rows.append((slug, question, names[0], names[1], prices[0] == 1.0, tokens[0], tokens[1]))
    table = pd.DataFrame(rows, columns=["slug", "question", "outcome_a", "outcome_b", "a_won", "token_a", "token_b"])
    table = table.drop_duplicates("slug").drop_duplicates("token_a")
    category = polymarket_markets.category_of(table["question"], table["slug"])
    table["category"] = category
    table["bet_type"] = polymarket_markets.bet_type_of(table["question"], table["slug"])
    table["taker_rate"] = polymarket_markets.taker_fee_rate(category)
    return table


def window(anchor, offset):
    start = f"m.{anchor}_block + {offset}"
    return f"(f.block >= {start} AND f.block < {start} + {HOUR})"


def main():
    extracted, private_dir, data_dir = (os.path.abspath(a).replace("\\", "/") for a in sys.argv[1:4])
    fills = os.path.join(private_dir, "fills", "*.parquet").replace("\\", "/")
    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    con.execute("SET threads TO 4")
    con.execute(f"SET temp_directory = '{private_dir}/duckdb_temp'")
    markets = market_table(extracted)
    con.register("market_df", markets)
    # One row per outcome token, saying whether it is the market's first-listed outcome.
    con.execute("""
        CREATE TABLE tok AS
        SELECT hash(token_a) AS th, slug, TRUE AS is_a FROM market_df
        UNION ALL SELECT hash(token_b), slug, FALSE FROM market_df
    """)
    print(len(markets), "settled two-outcome markets", flush=True)

    print("each market's first and last fill, and what traded", flush=True)
    con.execute(f"""
        CREATE TABLE m AS
        SELECT t.slug, min(f.block) AS first_block, max(f.block) AS last_block, sum(f.tokens * f.price) / 100.0 AS dollars
        FROM read_parquet('{fills}') f JOIN tok t USING (th)
        WHERE f.price BETWEEN 0.1 AND 99.9
        GROUP BY t.slug HAVING dollars >= {MIN_MARKET_DOLLARS}
    """)
    print(con.sql("SELECT count(*) FROM m").fetchall(), flush=True)

    print("the price of the first outcome at each entry point", flush=True)
    pieces = []
    for name, (anchor, offset) in ENTRY_POINTS.items():
        inside = window(anchor, offset)
        pieces.append(
            f"round(sum(CASE WHEN {inside} THEN f.price_a * f.tokens END) / nullif(sum(CASE WHEN {inside} THEN f.tokens END), 0), 2) AS p_{name}, "
            f"round(sum(CASE WHEN {inside} THEN f.tokens END)) AS c_{name}"
        )
    con.execute(f"""
        CREATE TABLE entries AS
        SELECT m.slug, m.first_block, m.last_block, m.dollars, {", ".join(pieces)}
        FROM (SELECT t.slug, f.block, f.tokens, CASE WHEN t.is_a THEN f.price ELSE 100 - f.price END AS price_a
              FROM read_parquet('{fills}') f JOIN tok t USING (th) WHERE f.price BETWEEN 0.1 AND 99.9) f
        JOIN m ON m.slug = f.slug
        GROUP BY m.slug, m.first_block, m.last_block, m.dollars
    """)
    blocks = f"read_parquet('{extracted}/data/polymarket/blocks/*.parquet')"
    out = os.path.join(data_dir, "rulelab_polymarket.parquet").replace("\\", "/")
    columns = ", ".join(f"e.p_{name}, e.c_{name}" for name in ENTRY_POINTS)
    con.execute(f"""
        COPY (
            SELECT d.slug AS ticker, d.question, d.category, d.bet_type, d.taker_rate, d.outcome_a, d.outcome_b,
                   d.a_won AS yes_won, e.dollars,
                   CAST(b1.timestamp AS TIMESTAMP) AS first_time, CAST(b2.timestamp AS TIMESTAMP) AS last_time, {columns}
            FROM entries e JOIN market_df d ON d.slug = e.slug
            JOIN (SELECT block_number, timestamp FROM {blocks}) b1 ON b1.block_number = e.first_block
            JOIN (SELECT block_number, timestamp FROM {blocks}) b2 ON b2.block_number = e.last_block
            ORDER BY d.slug
        ) TO '{out}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 50000)
    """)
    counts = ", ".join(f"count(p_{name}) AS {name}" for name in ENTRY_POINTS)
    print(con.sql(f"SELECT count(*) AS markets, {counts} FROM read_parquet('{out}')").fetchall(), flush=True)


if __name__ == "__main__":
    main()

