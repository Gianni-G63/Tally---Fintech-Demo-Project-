"""Build Tally's benchmark table from the Becker Kalshi dataset.

Usage: python build_benchmark.py <extracted_dir> <benchmark.csv>

For every price from 1 to 99 cents, and for takers and makers separately, the
table says how often that position actually won, compared with the price paid.
The app ships only this small table, never the raw trades.

Method (follows Becker, "The Microstructure of Wealth Transfer in Prediction
Markets"):
  - Only markets that resolved yes or no are used.
  - Markets with under $100 traded are dropped.
  - The taker bought `taker_side` at that side's price. The maker holds the
    opposite side at 100 minus that price.
  - excess_return_pp = win rate - price, in percentage points, gross of fees.
Trades whose yes and no prices do not add to 100 cents are dropped (sub-cent
prices that the data stores cut off to whole cents, from Oct 2025 on).
"""
import sys

import duckdb

MIN_MARKET_DOLLARS = 100

# Ticker prefixes treated as sports. A keyword heuristic, checked by eye against
# the largest prefixes (see the printed lists when this script runs).
SPORTS_PATTERN = (
    "NFL|NBA|MLB|NHL|NCAA|PGA|UFC|MARMAD|LALIGA|SERIEA|BUNDESLIGA|LIGUE1|FIFA|SOCCER"
    "|TENNIS|SINGLES|GOLF|MASTERS|RYDER|SPORTS|NASCAR|BOXING|HEISMAN|STANLEYCUP"
    "|WORLDSERIES|SUPERBOWL|CRICKET|ESPORTS|WIMBLEDON|USOPEN|FRENCHOPEN|AUSOPEN"
    "|CLUBWC|THEOPEN|UEFA|DAVISCUP|PREMIERLEAGUE|INDY500|LEAGUEWORLDS"
    "|^(KX)?(SB|UCL|UEL|EPL|MLS|F1|IPL|ATP|WTA|CFB|CBB|LOL|CS2|CSGO|VALORANT|DOTA|AFC|NFC|FOMEN|FOWOMEN)"
)
# Markets that mention a league but are not bets on the sport itself.
NOT_SPORTS_PATTERN = "MENTION|ADS$"


def main():
    root, out_csv = sys.argv[1].replace("\\", "/"), sys.argv[2]
    trades = f"read_parquet('{root}/data/kalshi/trades/*.parquet')"
    markets = f"read_parquet('{root}/data/kalshi/markets/*.parquet')"
    con = duckdb.connect()
    con.execute("SET threads TO 4")
    con.execute("SET memory_limit = '4GB'")
    con.execute(f"SET temp_directory = '{root}/_duckdb_tmp'")

    con.execute(f"""
        CREATE TEMP TABLE resolved AS
        SELECT ticker, result, split_part(ticker, '-', 1) AS prefix
        FROM {markets} WHERE result IN ('yes', 'no')
    """)
    con.execute(f"""
        CREATE TEMP TABLE t AS
        SELECT t.ticker, m.prefix, t.count AS contracts,
               CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END AS taker_price,
               (t.taker_side = m.result) AS taker_won
        FROM {trades} t JOIN resolved m USING (ticker)
        WHERE t.yes_price + t.no_price = 100 AND t.yes_price BETWEEN 1 AND 99
          AND t.taker_side IN ('yes', 'no')
    """)
    con.execute(f"""
        CREATE TEMP TABLE big_enough AS
        SELECT ticker FROM t GROUP BY ticker
        HAVING sum(contracts * taker_price) / 100.0 >= {MIN_MARKET_DOLLARS}
    """)
    con.execute(f"""
        CREATE TEMP TABLE pos AS
        SELECT role, price, won, contracts, ticker,
               regexp_matches(prefix, '{SPORTS_PATTERN}')
               AND NOT regexp_matches(prefix, '{NOT_SPORTS_PATTERN}') AS is_sports, prefix
        FROM (
            SELECT 'taker' AS role, taker_price AS price, taker_won AS won, contracts, ticker, prefix FROM t
            UNION ALL
            SELECT 'maker', 100 - taker_price, NOT taker_won, contracts, ticker, prefix FROM t
        ) SEMI JOIN big_enough USING (ticker)
    """)

    def one(sql):
        return con.sql(sql).fetchall()[0]

    all_trades = one(f"SELECT count(*) FROM {trades}")[0]
    in_resolved = one(f"SELECT count(*) FROM {trades} t JOIN resolved USING (ticker)")[0]
    clean = one("SELECT count(*) FROM t")[0]
    used = one("SELECT count(*) FROM pos WHERE role = 'taker'")[0]
    print(f"trades in files:                 {all_trades:>12,}")
    print(f"  in markets resolved yes/no:    {in_resolved:>12,}")
    print(f"  with clean whole-cent prices:  {clean:>12,}")
    print(f"  in markets with >= ${MIN_MARKET_DOLLARS} traded:  {used:>12,}")

    segment_sql = """
        SELECT '{name}' AS segment, role, price,
               count(*) AS trades, sum(contracts) AS contracts, count(DISTINCT ticker) AS markets,
               avg(won::INT) AS win_rate,
               sum(won::INT * contracts) / sum(contracts) AS win_rate_by_contract
        FROM pos {where} GROUP BY role, price
    """
    con.execute(
        "CREATE TEMP TABLE bench AS "
        + segment_sql.format(name="all", where="")
        + " UNION ALL "
        + segment_sql.format(name="sports", where="WHERE is_sports")
    )
    table = con.sql("""
        SELECT segment, role, price, trades, contracts, markets,
               round(win_rate, 6) AS win_rate,
               round(100 * win_rate - price, 4) AS excess_return_pp,
               round(100 * (100 * win_rate - price) / price, 4) AS return_on_cost_pct,
               round(100 * win_rate_by_contract - price, 4) AS excess_return_pp_by_contract
        FROM bench ORDER BY segment, role, price
    """).df()
    table.to_csv(out_csv, index=False)
    print(f"\nwrote {len(table)} rows to {out_csv}")

    print("\n=== checks against Becker's published numbers")
    for segment in ("all", "sports"):
        where = "" if segment == "all" else "AND is_sports"
        for role in ("taker", "maker"):
            n, excess = one(
                f"SELECT count(*), avg(100 * won::INT - price) FROM pos WHERE role = '{role}' {where}"
            )
            print(f"{segment:>6} {role}: {n:>12,} trades, average excess return {excess:+.2f} pp")
    takers = table[(table.segment == "all") & (table.role == "taker")]
    print(f"price levels where takers are negative: {(takers.excess_return_pp < 0).sum()} of {len(takers)}")
    for price in (1, 5, 50, 95, 99):
        row = takers[takers.price == price].iloc[0]
        print(f"  taker at {price:>2}c: win rate {100 * row.win_rate:.2f}%, "
              f"excess {row.excess_return_pp:+.2f} pp, return on cost {row.return_on_cost_pct:+.1f}%")

    def show(title, sql):
        print(f"\n=== {title}")
        print(con.sql(sql).df().to_string())

    show("largest prefixes counted as sports",
         "SELECT prefix, count(*) AS trades FROM pos WHERE role = 'taker' AND is_sports GROUP BY ALL ORDER BY trades DESC LIMIT 45")
    show("largest prefixes NOT counted as sports",
         "SELECT prefix, count(*) AS trades FROM pos WHERE role = 'taker' AND NOT is_sports GROUP BY ALL ORDER BY trades DESC LIMIT 45")


if __name__ == "__main__":
    main()
