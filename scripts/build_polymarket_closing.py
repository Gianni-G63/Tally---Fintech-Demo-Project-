"""Build the Polymarket closing-price tables for the Edge Audit's "Price vs close" tab.

Usage:
  python build_polymarket_closing.py fills <archive.tar.zst> <extracted_dir> <private_dir> [max_files]
  python build_polymarket_closing.py tables <extracted_dir> <private_dir> <data_dir>

Same idea as build_kalshi_closing.py. An outcome's closing price is the volume-weighted price of its fills in the hour
before the outcome was last in doubt, where "in doubt" means its price was between 6 and 94 cents. An hour is counted as
1,700 Polygon blocks (about 2.1 seconds each).

Step 1 (fills) streams every trade file of the archive once and keeps the real fills of outcomes in markets that settled
cleanly to one of two outcomes: a hash of the outcome token, the block, the price, the size and who bought. No wallet
address is read except to drop the exchange's summary events, and nothing with an address is kept. The result goes to the
private folder, outside the project folder.

Step 2 (tables) writes into <data_dir>:
  polymarket_closing.parquet            one row per outcome: slug, outcome, close_cents, live_end (UTC), window_trades,
                                        window_contracts
  polymarket_closing_benchmark.csv      for every price from 1 to 99 cents, role and segment (all, sports, politics, crypto,
                                        other): how far the closing price sat from the price paid, in cents
Fills made after live_end are left out of both.
"""
import io
import json
import os
import sys
import tarfile
import time

import duckdb
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import real_traders  # noqa: E402
from build_polymarket_sample_accounts import EXCHANGES  # noqa: E402
from polymarket_markets import category_of  # noqa: E402

FILES_PER_BATCH = 150
COLUMNS = ["block_number", "taker", "maker_asset_id", "taker_asset_id", "maker_amount", "taker_amount"]
WINDOW_BLOCKS = 1700
DECIDED_BELOW, DECIDED_ABOVE = 6, 94
MIN_TOKEN_DOLLARS = 100


def token_table(markets: pd.DataFrame) -> pd.DataFrame:
    """One row per outcome token of every market that closed cleanly with two outcomes: token, slug, outcome name, segment."""
    segment = real_traders.segment_of(category_of(markets["question"], markets["slug"]))
    rows = []
    for slug, closed, names, prices, tokens, seg in zip(
        markets["slug"], markets["closed"], markets["outcomes"], markets["outcome_prices"], markets["clob_token_ids"], segment
    ):
        try:
            names, prices, tokens = json.loads(names), [float(p) for p in json.loads(prices)], json.loads(tokens)
        except (TypeError, ValueError):
            continue
        if not closed or len(names) != 2 or len(prices) != 2 or len(tokens) != 2 or sorted(prices) != [0.0, 1.0]:
            continue
        for index in (0, 1):
            rows.append((tokens[index], slug, names[index], seg))
    return pd.DataFrame(rows, columns=["token", "slug", "outcome", "seg"]).drop_duplicates("token")


def load_tokens(con, extracted):
    markets = con.sql(
        f"SELECT question, slug, closed, outcomes, outcome_prices, clob_token_ids "
        f"FROM read_parquet('{extracted}/data/polymarket/markets/*.parquet')"
    ).df()
    tokens = token_table(markets)
    con.register("tok_df", tokens)
    con.execute("CREATE TABLE tok AS SELECT hash(token) AS th, slug, outcome, seg FROM tok_df")
    return len(markets), len(tokens)


def write_fills(con, batch, path):
    """The real fills of a batch of trade files, one row each, with the token as a hash."""
    a, b = EXCHANGES
    con.register("batch", batch)
    con.execute(f"""
        COPY (
            SELECT hash(CASE WHEN maker_asset_id = '0' THEN taker_asset_id ELSE maker_asset_id END) AS th,
                   block_number::UINTEGER AS block, maker_asset_id = '0' AS maker_buys,
                   (100 * CAST(CASE WHEN maker_asset_id = '0' THEN maker_amount ELSE taker_amount END AS DOUBLE)
                        / CAST(CASE WHEN maker_asset_id = '0' THEN taker_amount ELSE maker_amount END AS DOUBLE))::FLOAT AS price,
                   (CAST(CASE WHEN maker_asset_id = '0' THEN taker_amount ELSE maker_amount END AS DOUBLE) / 1e6)::FLOAT AS tokens
            FROM batch
            WHERE taker NOT IN ('{a}', '{b}') AND maker_amount > 0 AND taker_amount > 0
              AND hash(CASE WHEN maker_asset_id = '0' THEN taker_asset_id ELSE maker_asset_id END) IN (SELECT th FROM keep)
        ) TO '{path}' (FORMAT parquet, COMPRESSION zstd)
    """)
    con.unregister("batch")


def build_fills(archive, extracted, private_dir, max_files):
    folder = os.path.join(private_dir, "fills")
    os.makedirs(folder, exist_ok=True)
    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    con.execute("SET threads TO 4")
    markets, tokens = load_tokens(con, extracted)
    print(f"{markets} markets, {tokens} outcomes in cleanly settled two-outcome markets", flush=True)
    # Only fills of those outcomes are kept, so the token hashes go in a table the batches are filtered against.
    con.execute("CREATE TABLE keep AS SELECT th FROM tok")
    start, files, rows_seen, batches, pending = time.time(), 0, 0, 0, []

    def flush():
        nonlocal pending, batches
        if not pending:
            return
        path = os.path.join(folder, f"fills_{batches:05d}.parquet").replace("\\", "/")
        write_fills(con, pa.concat_tables(pending), path)
        pending, batches = [], batches + 1
        print(f"{files} trade files | {rows_seen / 1e6:.0f}M rows | {time.time() - start:.0f}s", flush=True)

    with open(archive, "rb") as raw:
        stream = zstandard.ZstdDecompressor().stream_reader(raw, read_size=4 * 1024**2)
        with tarfile.open(fileobj=stream, mode="r|") as tar:
            for member in tar:
                name = member.name
                if not (member.isfile() and name.startswith("data/polymarket/trades/") and name.endswith(".parquet")):
                    continue
                if name.rsplit("/", 1)[-1].startswith("._"):
                    continue
                table = pq.read_table(io.BytesIO(tar.extractfile(member).read()), columns=COLUMNS)
                pending.append(table)
                files += 1
                rows_seen += table.num_rows
                if len(pending) >= FILES_PER_BATCH:
                    flush()
                if max_files and files >= max_files:
                    break
    flush()
    print(f"done in {time.time() - start:.0f}s", flush=True)


def build_tables(extracted, private_dir, data_dir):
    fills = os.path.join(private_dir, "fills", "*.parquet").replace("\\", "/")
    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    con.execute("SET threads TO 4")
    con.execute(f"SET temp_directory = '{os.path.join(private_dir, 'duckdb_temp').replace(chr(92), '/')}'")
    load_tokens(con, extracted)

    print("when each outcome was last in doubt", flush=True)
    con.execute(f"""
        CREATE TABLE live AS
        SELECT th, max(block) FILTER (WHERE price BETWEEN {DECIDED_BELOW} AND {DECIDED_ABOVE}) AS live_block,
               sum(tokens * price) / 100.0 AS dollars
        FROM read_parquet('{fills}') f SEMI JOIN tok USING (th)
        WHERE price BETWEEN 0.1 AND 99.9
        GROUP BY th HAVING dollars >= {MIN_TOKEN_DOLLARS} AND live_block IS NOT NULL
    """)
    print(con.sql("SELECT count(*) FROM live").fetchall(), flush=True)

    print("the closing price", flush=True)
    con.execute(f"""
        CREATE TABLE closing AS
        SELECT l.th, round(sum(f.price * f.tokens) / sum(f.tokens), 2) AS close_cents, any_value(l.live_block) AS live_block,
               count(*) AS window_trades, round(sum(f.tokens)) AS window_contracts
        FROM read_parquet('{fills}') f JOIN live l USING (th)
        WHERE f.block <= l.live_block AND f.block > l.live_block - {WINDOW_BLOCKS} AND f.price BETWEEN 0.1 AND 99.9
        GROUP BY l.th
    """)
    blocks = f"read_parquet('{extracted}/data/polymarket/blocks/*.parquet')"
    out = os.path.join(data_dir, "polymarket_closing.parquet").replace("\\", "/")
    con.execute(f"""
        COPY (
            SELECT tok.slug, tok.outcome, c.close_cents, CAST(b.timestamp AS TIMESTAMP) AS live_end,
                   c.window_trades, c.window_contracts
            FROM closing c JOIN tok USING (th)
            JOIN (SELECT block_number, timestamp FROM {blocks}) b ON b.block_number = c.live_block
            ORDER BY tok.slug, tok.outcome
        ) TO '{out}' (FORMAT parquet, COMPRESSION zstd, ROW_GROUP_SIZE 20000)
    """)
    print(con.sql("SELECT count(*), round(avg(window_trades)) FROM closing").fetchall(), flush=True)

    print("how far the close sat from the price paid", flush=True)
    # The maker holds the outcome it bought (or, selling, the other one); the taker holds the opposite of the maker.
    con.execute(f"""
        CREATE TABLE maker_moves AS
        SELECT CASE WHEN f.maker_buys THEN f.price ELSE 100 - f.price END AS price,
               CASE WHEN f.maker_buys THEN c.close_cents - f.price ELSE f.price - c.close_cents END AS move,
               tok.seg
        FROM read_parquet('{fills}') f JOIN closing c USING (th) JOIN tok USING (th)
        WHERE f.block <= c.live_block AND f.price BETWEEN 0.1 AND 99.9
    """)
    con.execute("""
        CREATE TABLE moves AS
        SELECT 'maker' AS role, price, move, seg FROM maker_moves
        UNION ALL SELECT 'taker', 100 - price, -move, seg FROM maker_moves
    """)
    one = """
        SELECT '{name}' AS segment, role, least(greatest(round(price)::INT, 1), 99) AS price, count(*) AS trades,
               round(avg(move), 4) AS avg_move_cents, round(stddev_samp(move), 4) AS sd_move_cents,
               round(avg((move > 0)::INT), 6) AS share_up
        FROM moves {where} GROUP BY role, 3
    """
    parts = [one.format(name="all", where="")] + [
        one.format(name=name, where=f"WHERE seg = '{name}'") for name in ("sports", "politics", "crypto", "other")
    ]
    table = con.sql(" UNION ALL ".join(parts)).df().sort_values(["segment", "role", "price"])
    table.to_csv(os.path.join(data_dir, "polymarket_closing_benchmark.csv"), index=False)
    for (segment, role), group in table.groupby(["segment", "role"]):
        print(segment, role, round((group["avg_move_cents"] * group["trades"]).sum() / group["trades"].sum(), 3), "cents on average")


def main():
    step = sys.argv[1]
    if step == "fills":
        archive, extracted, private_dir = (os.path.abspath(a) for a in sys.argv[2:5])
        build_fills(archive, extracted.replace("\\", "/"), private_dir, int(sys.argv[5]) if len(sys.argv) > 5 else None)
    elif step == "tables":
        extracted, private_dir, data_dir = (os.path.abspath(a) for a in sys.argv[2:5])
        build_tables(extracted.replace("\\", "/"), private_dir, data_dir)
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
