"""Build the table of how big trades are in the Becker Kalshi dataset.

Usage: python build_stake_sizes.py <extracted_dir> <stake_sizes.csv>

For sports markets and for all markets, the table gives the stake (dollars paid
for contracts, before fees) below which a given share of positions fall. The
trader profile uses it to say whether a history's stakes are small, medium or
large next to the public data.

A position is one side of one trade, and the same trades are used as in
build_benchmark.py: resolved markets with at least $100 traded and whole-cent
prices. The taker paid the taker price per contract; the maker paid 100 cents
minus that. One order can fill as several trades, so these stakes run smaller
than whole orders would.
"""
import sys

import duckdb

MIN_MARKET_DOLLARS = 100
PERCENTILES = [5, 10, 25, 33, 50, 67, 75, 90, 95]
# Keep both patterns the same as in build_benchmark.py.
SPORTS_PATTERN = (
    "NFL|NBA|MLB|NHL|NCAA|PGA|UFC|MARMAD|LALIGA|SERIEA|BUNDESLIGA|LIGUE1|FIFA|SOCCER"
    "|TENNIS|SINGLES|GOLF|MASTERS|RYDER|SPORTS|NASCAR|BOXING|HEISMAN|STANLEYCUP"
    "|WORLDSERIES|SUPERBOWL|CRICKET|ESPORTS|WIMBLEDON|USOPEN|FRENCHOPEN|AUSOPEN"
    "|CLUBWC|THEOPEN|UEFA|DAVISCUP|PREMIERLEAGUE|INDY500|LEAGUEWORLDS"
    "|^(KX)?(SB|UCL|UEL|EPL|MLS|F1|IPL|ATP|WTA|CFB|CBB|LOL|CS2|CSGO|VALORANT|DOTA|AFC|NFC|FOMEN|FOWOMEN)"
)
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
        CREATE TEMP TABLE t AS
        SELECT t.ticker, split_part(t.ticker, '-', 1) AS prefix, t.count AS contracts,
               CASE WHEN t.taker_side = 'yes' THEN t.yes_price ELSE t.no_price END AS taker_price
        FROM {trades} t SEMI JOIN (SELECT ticker FROM {markets} WHERE result IN ('yes', 'no')) USING (ticker)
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
        SELECT stake,
               regexp_matches(prefix, '{SPORTS_PATTERN}')
               AND NOT regexp_matches(prefix, '{NOT_SPORTS_PATTERN}') AS is_sports
        FROM (
            SELECT contracts * taker_price / 100.0 AS stake, ticker, prefix FROM t
            UNION ALL
            SELECT contracts * (100 - taker_price) / 100.0, ticker, prefix FROM t
        ) SEMI JOIN big_enough USING (ticker)
    """)

    shares = ", ".join(str(p / 100) for p in PERCENTILES)
    rows = []
    for segment, where in (("all", ""), ("sports", "WHERE is_sports")):
        positions, stakes = con.sql(
            f"SELECT count(*), quantile_cont(stake, [{shares}]) FROM pos {where}"
        ).fetchall()[0]
        print(f"{segment}: {positions:,} positions")
        for percentile, stake in zip(PERCENTILES, stakes):
            rows.append(f"{segment},{percentile},{stake:.2f}")
            print(f"  {percentile:>2}% of positions staked under ${stake:,.2f}")
    with open(out_csv, "w", newline="\n") as f:
        f.write("segment,percentile,stake_dollars\n" + "\n".join(rows) + "\n")
    print(f"wrote {len(rows)} rows to {out_csv}")


if __name__ == "__main__":
    main()
