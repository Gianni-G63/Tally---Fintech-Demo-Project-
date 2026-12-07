"""The trade-history file Tally accepts: a CSV with one row per filled order.

The columns, and what a price or a side may look like, depend on the platform (platforms.py). Without one, the
Kalshi file is meant.
"""
import pandas as pd

COLUMNS = {
    "trade_time": "when the order filled, as YYYY-MM-DD HH:MM:SS (UTC)",
    "ticker": "Kalshi market ticker, e.g. KXNFLGAME-25NOV09ATLIND-IND",
    "market_title": "plain-language name of the market",
    "side": "the contract bought: yes or no",
    "price_cents": "price paid per contract, a whole number from 1 to 99",
    "contracts": "number of contracts bought",
    "role": "taker (the order filled right away) or maker (a resting limit order)",
    "result": "how the market settled: yes or no; blank if not settled yet",
}

SIDES = {"yes", "no"}
ROLES = {"taker", "maker"}


def find_problems(trades: pd.DataFrame, platform=None) -> list[str]:
    """Return plain-language problems with an uploaded file; an empty list means it is usable."""
    columns = platform.columns if platform else COLUMNS
    sides = (platform.sides if platform else SIDES) or None      # None: any outcome name will do
    whole_cents = platform.whole_cent_prices if platform else True
    missing = [c for c in columns if c not in trades.columns]
    if missing:
        return [f"Missing column(s): {', '.join(missing)}"]
    if trades.empty:
        return ["The file has no trades."]

    problems = []

    def flag(bad, message):
        if bad.any():
            first = bad[bad].index[0] + 2  # +2: header line, and files count rows from 1
            problems.append(f"{message} ({int(bad.sum())} row(s), first at line {first})")

    trades = trades.reset_index(drop=True)
    flag(pd.to_datetime(trades["trade_time"], errors="coerce").isna(), "trade_time is not a date and time")
    for column in ("ticker", "market_title"):
        flag(trades[column].isna() | (trades[column].astype(str).str.strip() == ""), f"{column} is blank")
    if sides:
        flag(~trades["side"].isin(sides), "side must be yes or no")
    else:
        flag(trades["side"].astype(str).str.strip() == "", "side is blank")
    flag(~trades["role"].isin(ROLES), "role must be taker or maker")

    price = pd.to_numeric(trades["price_cents"], errors="coerce")
    if whole_cents:
        flag(price.isna() | (price % 1 != 0) | (price < 1) | (price > 99), "price_cents must be a whole number from 1 to 99")
    else:
        flag(price.isna() | (price < 0.1) | (price > 99.9), "price_cents must be a number from 0.1 to 99.9")
    contracts = pd.to_numeric(trades["contracts"], errors="coerce")
    flag(contracts.isna() | (contracts <= 0), "contracts must be a number above 0")

    result = trades["result"]
    if sides:
        flag(result.notna() & ~result.isin(sides | {""}), "result must be yes, no, or blank")
    return problems


def load_csv(file) -> pd.DataFrame | None:
    """Read a trade-history CSV (a path or an uploaded file) with tidy column names and values; None if it is not a CSV."""
    try:
        trades = pd.read_csv(file, keep_default_na=False, skipinitialspace=True)
    except Exception:
        return None
    trades.columns = trades.columns.str.strip().str.lower()
    for column in ("side", "role", "result"):
        if column in trades.columns:
            trades[column] = trades[column].astype(str).str.strip().str.lower()
    return trades


def read_trades(file, platform=None) -> tuple[pd.DataFrame | None, list[str]]:
    """Read a trade-history CSV (a path or an uploaded file) and check it.

    Returns the trades and an empty list when the file is usable, otherwise None
    and the problems to show the user.
    """
    trades = load_csv(file)
    if trades is None:
        return None, ["The file could not be read as a CSV."]
    problems = find_problems(trades, platform)
    if problems:
        return None, problems
    return prepare(trades, platform), []


def prepare(trades: pd.DataFrame, platform=None) -> pd.DataFrame:
    """The checked trades with numbers as numbers and only the platform's columns."""
    whole_cents = platform.whole_cent_prices if platform else True
    trades["price_cents"] = pd.to_numeric(trades["price_cents"]).astype(int if whole_cents else float)
    trades["contracts"] = pd.to_numeric(trades["contracts"])
    return trades[list(platform.columns if platform else COLUMNS)]
