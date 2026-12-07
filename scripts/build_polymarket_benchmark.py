"""Build the Polymarket public-data tables the app compares trades against.

Usage: python build_polymarket_benchmark.py <archive.tar.zst> <extracted_dir> <data_dir> <private_dir> [max_files]

The archive is read as a stream, one trade file at a time, and only running totals are kept, so the 45 GB of Polymarket
trades never have to fit on disk. <extracted_dir> holds the market and block files (extract_polymarket_sample.py).

Each fill in the public data is one resting order (the maker) filled by one aggressor (the taker). It gives two
positions, one on each side of the market: the taker bought one outcome at the fill price and the maker holds the
other outcome at one minus that price. Each position is counted once, by role and by price in whole cents, with
whether it won. That is the same table build_benchmark.py makes for Kalshi.

Left out: the extra "summary" event every transaction has (its taker is the exchange contract itself, so counting it
doubles the volume), markets that have not settled cleanly yes/no (voided 50/50 markets included), and the older
legacy trades. The taker address is read only to recognise the exchange contract; no wallet address is ever
stored or written anywhere.

Writes into <data_dir>: polymarket_benchmark.csv, polymarket_stake_sizes.csv, polymarket_monthly.csv.
Writes into <private_dir>: polymarket_market_summary.parquet (one row per market; kept out of the project folder).
"""
import io
import json
import os
import sys
import tarfile
import time

import duckdb
import numpy as np
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq
import zstandard

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from polymarket_markets import SEGMENTS, category_of  # noqa: E402

# The two exchange contracts. A trade file row whose taker is one of them is the transaction's summary event.
EXCHANGES = ("0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E", "0xC5d563A36AE78145C45a50134d48A1215220f80a")
FILES_PER_BATCH = 150
COLUMNS = ["block_number", "taker", "maker_asset_id", "taker_asset_id", "maker_amount", "taker_amount"]
STAKE_BINS_PER_DECADE = 125         # fine enough that a percentile is right to within about 1%
STAKE_LOG_MIN = -2                  # dollars: 10 ** -2 is one cent


def load_markets(con, extracted):
    """One row per outcome token: its market, which segment the market is in, and whether it won (1, 0 or NULL)."""
    markets = con.sql(
        f"SELECT id, question, slug, closed, outcome_prices, clob_token_ids "
        f"FROM read_parquet('{extracted}/data/polymarket/markets/*.parquet')"
    ).df()
    category = category_of(markets["question"], markets["slug"])
    segment = pd.Series("other", index=markets.index)
    for name, categories in SEGMENTS.items():
        segment[category.isin(categories)] = name
    rows = []
    for market_id, closed, prices, tokens, seg in zip(
        markets["id"], markets["closed"], markets["outcome_prices"], markets["clob_token_ids"], segment
    ):
        try:
            tokens, prices = json.loads(tokens), [float(p) for p in json.loads(prices)]
        except (TypeError, ValueError):
            continue
        # Settled cleanly: the market is closed and exactly one outcome paid a full dollar.
        clean = bool(closed) and len(prices) == len(tokens) and sorted(prices)[-1] >= 0.99 and sorted(prices)[-2] <= 0.01
        for index, token in enumerate(tokens):
            rows.append((token, int(market_id), seg, (1 if prices[index] >= 0.99 else 0) if clean else None))
    tokens = pd.DataFrame(rows, columns=["token", "market_id", "seg", "win"]).drop_duplicates("token")
    con.register("tok_df", tokens)
    con.execute("CREATE TABLE tok AS SELECT * FROM tok_df")
    return len(markets), len(tokens), int(tokens["win"].notna().sum())


def month_starts(con, extracted):
    con.execute(
        f"CREATE TABLE months AS SELECT min(block_number) start_block, "
        f"strftime(CAST(timestamp AS TIMESTAMP), '%Y-%m') ym "
        f"FROM read_parquet('{extracted}/data/polymarket/blocks/*.parquet') GROUP BY 2"
    )


def make_tables(con):
    con.execute("CREATE TABLE acc_bench (seg VARCHAR, role VARCHAR, price INT, trades BIGINT, contracts DOUBLE, "
                "wins BIGINT, won_contracts DOUBLE)")
    con.execute("CREATE TABLE acc_stake (seg VARCHAR, bin INT, n BIGINT)")
    con.execute("CREATE TABLE acc_month (ym VARCHAR, seg VARCHAR, fills BIGINT, usdc DOUBLE)")
    con.execute("CREATE TABLE acc_market (market_id BIGINT, fills BIGINT, usdc DOUBLE, first_block BIGINT, last_block BIGINT)")


def add_batch(con, batch):
    a, b = EXCHANGES
    con.register("batch", batch)
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fills AS
        SELECT f.block_number, f.maker_buys, f.usdc, f.tokens, tok.market_id, tok.seg, tok.win
        FROM (
            SELECT block_number, maker_asset_id = '0' AS maker_buys,
                   CASE WHEN maker_asset_id = '0' THEN taker_asset_id ELSE maker_asset_id END AS token,
                   CAST(CASE WHEN maker_asset_id = '0' THEN maker_amount ELSE taker_amount END AS DOUBLE) / 1e6 AS usdc,
                   CAST(CASE WHEN maker_asset_id = '0' THEN taker_amount ELSE maker_amount END AS DOUBLE) / 1e6 AS tokens
            FROM batch WHERE taker NOT IN ('{a}', '{b}') AND maker_amount > 0 AND taker_amount > 0
        ) f JOIN tok USING (token)
    """)
    con.execute("""
        INSERT INTO acc_market
        SELECT market_id, count(*), sum(usdc), min(block_number), max(block_number) FROM fills GROUP BY 1
    """)
    con.execute("""
        INSERT INTO acc_month
        SELECT m.ym, f.seg, count(*), sum(f.usdc)
        FROM fills f ASOF JOIN months m ON f.block_number >= m.start_block GROUP BY 1, 2
    """)
    # The taker's position: the other outcome from the one the maker bought, so its price is one minus the fill price.
    con.execute("""
        CREATE OR REPLACE TEMP TABLE takers AS
        SELECT seg, win, tokens,
               CASE WHEN maker_buys THEN tokens - usdc ELSE usdc END AS stake,
               CAST(round(100 * CASE WHEN maker_buys THEN 1 - usdc / tokens ELSE usdc / tokens END) AS INT) AS cents,
               CASE WHEN maker_buys THEN 1 - win ELSE win END AS taker_win
        FROM fills WHERE win IS NOT NULL
    """)
    con.execute("""
        INSERT INTO acc_bench
        SELECT seg, 'taker', cents, count(*), sum(tokens), sum(taker_win), sum(taker_win * tokens)
        FROM takers WHERE cents BETWEEN 1 AND 99 GROUP BY 1, 3
        UNION ALL
        SELECT seg, 'maker', 100 - cents, count(*), sum(tokens), sum(1 - taker_win), sum((1 - taker_win) * tokens)
        FROM takers WHERE cents BETWEEN 1 AND 99 GROUP BY 1, 3
    """)
    con.execute(f"""
        INSERT INTO acc_stake
        SELECT seg, CAST(least(1000, greatest(0, floor((log10(stake) - ({STAKE_LOG_MIN})) * {STAKE_BINS_PER_DECADE}))) AS INT),
               count(*)
        FROM takers WHERE stake > 0 GROUP BY 1, 2
    """)
    con.unregister("batch")


def write_outputs(con, data_dir, private_dir, percentiles):
    bench = con.sql("SELECT seg, role, price, sum(trades) trades, sum(contracts) contracts, sum(wins) wins, "
                    "sum(won_contracts) won_contracts FROM acc_bench GROUP BY 1, 2, 3").df()
    everything = bench.groupby(["role", "price"], as_index=False)[["trades", "contracts", "wins", "won_contracts"]].sum()
    everything["seg"] = "all"
    bench = pd.concat([everything, bench[bench["seg"].isin(SEGMENTS)]])
    bench["win_rate"] = bench["wins"] / bench["trades"]
    bench["excess_return_pp"] = 100 * bench["win_rate"] - bench["price"]
    bench["return_on_cost_pct"] = 100 * bench["excess_return_pp"] / bench["price"]
    bench["excess_return_pp_by_contract"] = 100 * bench["won_contracts"] / bench["contracts"] - bench["price"]
    out = bench.rename(columns={"seg": "segment"})[[
        "segment", "role", "price", "trades", "contracts", "win_rate", "excess_return_pp", "return_on_cost_pct",
        "excess_return_pp_by_contract",
    ]].sort_values(["segment", "role", "price"])
    out.round({"contracts": 0, "win_rate": 6, "excess_return_pp": 4, "return_on_cost_pct": 4,
               "excess_return_pp_by_contract": 4}).to_csv(os.path.join(data_dir, "polymarket_benchmark.csv"), index=False)

    stake = con.sql("SELECT seg, bin, sum(n) n FROM acc_stake GROUP BY 1, 2").df()
    allseg = stake.groupby("bin", as_index=False)["n"].sum().assign(seg="all")
    stake = pd.concat([allseg, stake[stake["seg"].isin(SEGMENTS)]])
    rows = []
    for seg, part in stake.groupby("seg"):
        part = part.sort_values("bin")
        share = part["n"].cumsum() / part["n"].sum()
        for pct in percentiles:
            bin_ = int(part["bin"].to_numpy()[np.searchsorted(share.to_numpy(), pct / 100)])
            dollars = 10 ** (STAKE_LOG_MIN + (bin_ + 0.5) / STAKE_BINS_PER_DECADE)
            rows.append((seg, pct, round(dollars, 2)))
    pd.DataFrame(rows, columns=["segment", "percentile", "stake_dollars"]).sort_values(["segment", "percentile"]).to_csv(
        os.path.join(data_dir, "polymarket_stake_sizes.csv"), index=False)

    month = con.sql("SELECT ym AS month, seg, sum(fills) fills, sum(usdc) usdc FROM acc_month GROUP BY 1, 2").df()
    month["seg"] = month["seg"].where(month["seg"].isin(SEGMENTS), "other")
    month.groupby(["month", "seg"], as_index=False).sum().rename(columns={"seg": "segment", "usdc": "volume_usd"}).round(
        {"volume_usd": 0}).sort_values(["month", "segment"]).to_csv(os.path.join(data_dir, "polymarket_monthly.csv"), index=False)

    con.execute("""
        COPY (SELECT market_id, sum(fills) fills, round(sum(usdc), 2) volume_usd, min(first_block) first_block,
                     max(last_block) last_block FROM acc_market GROUP BY 1)
        TO '""" + os.path.join(private_dir, "polymarket_market_summary.parquet").replace("\\", "/") + "' (FORMAT PARQUET)")
    return out


def main():
    archive, extracted, data_dir, private_dir = (os.path.abspath(a) for a in sys.argv[1:5])
    max_files = int(sys.argv[5]) if len(sys.argv) > 5 else None
    extracted = extracted.replace("\\", "/")
    os.makedirs(private_dir, exist_ok=True)
    stakes = pd.read_csv(os.path.join(data_dir, "stake_sizes.csv"))
    percentiles = sorted(stakes["percentile"].unique())

    con = duckdb.connect()
    con.execute("SET memory_limit = '6GB'")
    con.execute("SET threads TO 4")
    markets, tokens, settled = load_markets(con, extracted)
    print(f"{markets} markets, {tokens} tokens, {settled} tokens in cleanly settled markets", flush=True)
    month_starts(con, extracted)
    make_tables(con)

    start, files, rows_seen, pending = time.time(), 0, 0, []

    def flush():
        nonlocal pending
        if pending:
            add_batch(con, pa.concat_tables(pending))
            pending = []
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
    out = write_outputs(con, data_dir, private_dir, percentiles)

    # Every fill is two opposite positions, so over all of them the average gap between win rate and price is zero.
    check = out[out["segment"] == "all"]
    gap = {role: float((part["excess_return_pp"] * part["trades"]).sum() / part["trades"].sum())
           for role, part in check.groupby("role")}
    print(f"done in {time.time() - start:.0f}s. Average win rate minus price, in points: {gap}")


if __name__ == "__main__":
    main()