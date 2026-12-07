"""Build the table of real Polymarket traders the app compares a history with.

Usage:
  python build_polymarket_traders.py wallets <archive.tar.zst> <extracted_dir> <data_dir> <private_dir> [max_files]
  python build_polymarket_traders.py groups <data_dir> <private_dir>

Step 1 (wallets) streams every trade file once, like build_polymarket_benchmark.py, and totals the settled fills of every
wallet: how many, how many as taker, the money staked and the profit after fees, and the figures the trader labels need
(trader_profile.py). It follows the same rules as an uploaded trade history, so a wallet's result is the result Tally
would show for it:
  - every fill is a position held to settlement, on the taker's side or the maker's side;
  - the taker pays Polymarket's published fee for the kind of market (polymarket_markets.py), the maker nothing;
  - only markets that settled cleanly to one outcome count; voided and unsettled markets are left out.
A trader who sells before settlement is still counted correctly in dollars: the sale is read as buying the opposite
outcome, which locks in the same profit. The stake of both legs is counted, so a return in percent of the stake comes
out lower for such a trader than for one who holds.

PRIVACY. Wallet addresses are read to tell wallets apart and turned straight into a 64-bit hash; the address is never
stored. Step 1 writes one row per wallet hash to <private_dir>, outside the project folder. Nothing with one row per
wallet is ever written into <data_dir>.

Step 2 (groups) labels the wallets, drops those with too few or too many settled fills, and writes <data_dir>/
polymarket_traders.csv: one row per group of similar wallets, kept only when it holds at least 20 wallets, with the
spread of the wallets' returns. That table holds no address, hash or single wallet.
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
from polymarket_markets import category_of, taker_fee_rate  # noqa: E402
from trader_profile import LARGE_STAKE_PERCENTILE, SMALL_STAKE_PERCENTILE  # noqa: E402

# The two exchange contracts. A trade file row whose taker is one of them is the transaction's summary event.
EXCHANGES = ("0x4bFb41d5B3570DeFd03C39a9A4D8dE6Bd8B8982E", "0xC5d563A36AE78145C45a50134d48A1215220f80a")
FILES_PER_BATCH = 150
COMPACT_EVERY = 10                  # batches between merging the running totals, to keep the totals small
COLUMNS = ["block_number", "maker", "taker", "maker_asset_id", "taker_asset_id", "maker_amount", "taker_amount"]
MIN_CENTS, MAX_CENTS = 0.1, 99.9    # the prices an uploaded Polymarket file may hold
SUMS = ", ".join(f"sum({name}) {name}" for name in real_traders.WALLET_COLUMNS)


def token_table(markets: pd.DataFrame) -> pd.DataFrame:
    """One row per outcome token: its market kind, fee rate and whether it won (1, 0, or None if not cleanly settled).

    `markets` has the columns question, slug, closed, outcome_prices and clob_token_ids of the public market files.
    Cleanly settled means closed, with two outcomes of which exactly one paid a full dollar (a voided 50/50 market is not).
    """
    category = category_of(markets["question"], markets["slug"])
    segment, rate = real_traders.segment_of(category), taker_fee_rate(category)
    rows = []
    for closed, prices, tokens, seg, fee_rate in zip(
        markets["closed"], markets["outcome_prices"], markets["clob_token_ids"], segment, rate
    ):
        try:
            tokens, prices = json.loads(tokens), [float(p) for p in json.loads(prices)]
        except (TypeError, ValueError):
            continue
        clean = bool(closed) and len(prices) == len(tokens) == 2 and sorted(prices)[1] >= 0.99 and sorted(prices)[0] <= 0.01
        for index, token in enumerate(tokens):
            rows.append((token, seg, float(fee_rate), int(prices[index] >= 0.99) if clean else None))
    return pd.DataFrame(rows, columns=["token", "seg", "rate", "win"]).drop_duplicates("token")


def load_tokens(con, extracted):
    markets = con.sql(
        f"SELECT question, slug, closed, outcome_prices, clob_token_ids "
        f"FROM read_parquet('{extracted}/data/polymarket/markets/*.parquet')"
    ).df()
    tokens = token_table(markets)
    con.register("tok_df", tokens)
    con.execute("CREATE TABLE tok AS SELECT * FROM tok_df")
    return len(markets), len(tokens), int(tokens["win"].notna().sum())


def make_table(con):
    con.execute("CREATE TABLE acc_wallet (w UBIGINT, fills BIGINT, taker_fills BIGINT, price_sum DOUBLE, stake DOUBLE, "
                "profit DOUBLE, fees DOUBLE, small_fills BIGINT, large_fills BIGINT, stake_sports DOUBLE, "
                "stake_politics DOUBLE, stake_crypto DOUBLE, stake_other DOUBLE)")


def add_batch(con, batch, small, large):
    """Add the positions in a batch of trade files to the running totals of each wallet."""
    a, b = EXCHANGES
    con.register("batch", batch)
    # Real fills in settled markets; the taker column is read only to drop the exchange's summary event.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE fills AS
        SELECT f.maker, f.taker, f.maker_buys, f.usdc, f.tokens, tok.seg, tok.rate, tok.win
        FROM (
            SELECT maker, taker, maker_asset_id = '0' AS maker_buys,
                   CASE WHEN maker_asset_id = '0' THEN taker_asset_id ELSE maker_asset_id END AS token,
                   CAST(CASE WHEN maker_asset_id = '0' THEN maker_amount ELSE taker_amount END AS DOUBLE) / 1e6 AS usdc,
                   CAST(CASE WHEN maker_asset_id = '0' THEN taker_amount ELSE maker_amount END AS DOUBLE) / 1e6 AS tokens
            FROM batch WHERE taker NOT IN ('{a}', '{b}') AND maker_amount > 0 AND taker_amount > 0
        ) f JOIN tok USING (token) WHERE tok.win IS NOT NULL
    """)
    # Each fill is two positions. The maker bought the token (maker_buys) or sold it; the taker did the opposite, so the
    # taker's stake and win are the maker's mirrored. A position is the outcome bought, held to settlement.
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE positions AS
        SELECT w, is_taker, seg, tokens, stake, 100 * stake / tokens AS cents,
               won * tokens - stake - CASE WHEN is_taker THEN round(rate * tokens * (stake / tokens) * (1 - stake / tokens), 5)
                                           ELSE 0 END AS profit_after_fees,
               CASE WHEN is_taker THEN round(rate * tokens * (stake / tokens) * (1 - stake / tokens), 5) ELSE 0 END AS fee
        FROM (
            SELECT hash(taker) AS w, TRUE AS is_taker, seg, rate, tokens,
                   CASE WHEN maker_buys THEN tokens - usdc ELSE usdc END AS stake,
                   CASE WHEN maker_buys THEN 1 - win ELSE win END AS won
            FROM fills
            UNION ALL
            SELECT hash(maker), FALSE, seg, rate, tokens,
                   CASE WHEN maker_buys THEN usdc ELSE tokens - usdc END,
                   CASE WHEN maker_buys THEN win ELSE 1 - win END
            FROM fills
        ) WHERE stake > 0
    """)
    con.execute(f"""
        INSERT INTO acc_wallet
        SELECT w, count(*), sum(CAST(is_taker AS INT)), sum(cents), sum(stake), sum(profit_after_fees), sum(fee),
               count(*) FILTER (WHERE stake < {small}), count(*) FILTER (WHERE stake > {large}),
               coalesce(sum(stake) FILTER (WHERE seg = 'sports'), 0), coalesce(sum(stake) FILTER (WHERE seg = 'politics'), 0),
               coalesce(sum(stake) FILTER (WHERE seg = 'crypto'), 0), coalesce(sum(stake) FILTER (WHERE seg = 'other'), 0)
        FROM positions WHERE cents BETWEEN {MIN_CENTS} AND {MAX_CENTS} GROUP BY w
    """)
    con.unregister("batch")


def compact(con):
    con.execute(f"CREATE TABLE acc_new AS SELECT w, {SUMS} FROM acc_wallet GROUP BY w")
    con.execute("DROP TABLE acc_wallet")
    con.execute("ALTER TABLE acc_new RENAME TO acc_wallet")


def stake_lines(data_dir):
    """The public stake sizes that separate small, medium and large stakes (the same ones the app uses)."""
    sizes = pd.read_csv(os.path.join(data_dir, "polymarket_stake_sizes.csv"))
    sizes = sizes[sizes["segment"] == "all"].set_index("percentile")["stake_dollars"]
    return float(sizes[SMALL_STAKE_PERCENTILE]), float(sizes[LARGE_STAKE_PERCENTILE])


def build_wallets(archive, extracted, data_dir, private_dir, max_files):
    os.makedirs(private_dir, exist_ok=True)
    database = os.path.join(private_dir, "polymarket_wallets.duckdb")
    if os.path.exists(database):
        os.remove(database)
    small, large = stake_lines(data_dir)
    con = duckdb.connect(database)
    con.execute("SET memory_limit = '6GB'")
    con.execute("SET threads TO 4")
    con.execute(f"SET temp_directory = '{os.path.join(private_dir, 'duckdb_temp').replace(chr(92), '/')}'")
    markets, tokens, settled = load_tokens(con, extracted)
    print(f"{markets} markets, {tokens} tokens, {settled} tokens in cleanly settled markets; "
          f"small stake under ${small:.2f}, large over ${large:.2f}", flush=True)
    make_table(con)

    start, files, rows_seen, batches, pending = time.time(), 0, 0, 0, []

    def flush():
        nonlocal pending, batches
        if pending:
            add_batch(con, pa.concat_tables(pending), small, large)
            pending, batches = [], batches + 1
            if batches % COMPACT_EVERY == 0:
                compact(con)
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
    compact(con)
    out = os.path.join(private_dir, "polymarket_wallets.parquet").replace("\\", "/")
    con.execute(f"COPY (SELECT * FROM acc_wallet) TO '{out}' (FORMAT PARQUET)")
    count = con.execute("SELECT count(*) FROM acc_wallet").fetchone()[0]
    print(f"done in {time.time() - start:.0f}s. {count:,} wallets written to the private folder", flush=True)
    con.close()
    os.remove(database)


def build_group_table(data_dir, private_dir):
    wallets = pd.read_parquet(os.path.join(private_dir, "polymarket_wallets.parquet"))
    print(f"{len(wallets):,} wallets with at least one settled fill")
    kept = wallets[wallets["fills"].between(real_traders.MIN_SETTLED_FILLS, real_traders.MAX_SETTLED_FILLS)]
    print(f"left out: {int((wallets['fills'] < real_traders.MIN_SETTLED_FILLS).sum()):,} with under "
          f"{real_traders.MIN_SETTLED_FILLS} settled fills, {int((wallets['fills'] > real_traders.MAX_SETTLED_FILLS).sum()):,} "
          f"with over {real_traders.MAX_SETTLED_FILLS:,} (market makers and bots); {len(kept):,} wallets kept")
    profiled = real_traders.profile_wallets(kept.drop(columns="w"))
    groups = real_traders.build_groups(profiled)
    groups.to_csv(os.path.join(data_dir, "polymarket_traders.csv"), index=False)
    print(f"{len(groups)} groups written to polymarket_traders.csv")
    for level, traits in real_traders.LEVELS:
        rows = groups[groups[real_traders.TRAITS].eq("any").sum(axis=1) == len(real_traders.TRAITS) - len(traits)]
        print(f"  {level}: {len(rows)} groups holding {int(rows['wallets'].sum()):,} wallets")
    return groups


def main():
    step = sys.argv[1]
    if step == "wallets":
        archive, extracted, data_dir, private_dir = (os.path.abspath(a) for a in sys.argv[2:6])
        build_wallets(archive, extracted.replace("\\", "/"), data_dir, private_dir, int(sys.argv[6]) if len(sys.argv) > 6 else None)
    elif step == "groups":
        build_group_table(*(os.path.abspath(a) for a in sys.argv[2:4]))
    else:
        raise SystemExit(__doc__)


if __name__ == "__main__":
    main()
