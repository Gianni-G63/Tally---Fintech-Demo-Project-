"""The Market Information tool's numbers: how much trades, how prices compare with results, and who trades, for one platform
and one kind of market. Everything is read from the public tables in the data folder and describes the past."""
import numpy as np
import pandas as pd

from real_traders import MIN_WALLETS

# Segments each platform's tables hold, with how the page names them. "all" is every market.
SEGMENTS = {
    "kalshi": {"all": "All markets", "sports": "Sports"},
    "polymarket": {"all": "All markets", "sports": "Sports", "politics": "Politics", "crypto": "Crypto"},
}
# The highest taker fee rate in each platform's schedule (fee = rate x price x (1 - price)); some markets pay less.
TOP_TAKER_RATE = {"kalshi": 0.07, "polymarket": 0.05}
# Price bands, in cents: (first, last, name).
BANDS = [
    (1, 9, "1-9c (longshots)"), (10, 29, "10-29c"), (30, 49, "30-49c"),
    (50, 69, "50-69c"), (70, 89, "70-89c"), (90, 99, "90-99c (near-certain)"),
]
BAND_NAMES = [name for _, _, name in BANDS]
ORDER_NAMES = {"taker": "Takers (fill right away)", "mixed": "Mixed", "maker": "Makers (resting orders)"}
PRICE_NAMES = {"low": "Low prices (under 40c)", "middle": "Middle prices (40-60c)", "high": "High prices (over 60c)"}
STAKE_NAMES = {"small": "Small stakes", "medium": "Medium stakes", "large": "Large stakes"}
TRADER_TOPICS = {"sports": "Sports", "politics": "Politics", "crypto": "Crypto", "other": "Other", "mixed": "Mixed"}
STAKE_PERCENTILES = [5, 10, 25, 50, 75, 90, 95]


def monthly_volume(monthly: pd.DataFrame, segment: str) -> pd.DataFrame:
    """Trades and dollars by month in a segment. "all" adds every segment of the file together."""
    rows = monthly if segment == "all" else monthly[monthly["segment"] == segment]
    return rows.groupby("month", as_index=False)[["fills", "volume_usd"]].sum().assign(
        month=lambda d: pd.to_datetime(d["month"])).sort_values("month").reset_index(drop=True)


def yearly_volume(monthly_rows: pd.DataFrame) -> pd.DataFrame:
    """Year totals from the monthly table. The last year is often partial; the page says so."""
    years = monthly_rows.assign(year=monthly_rows["month"].dt.year).groupby("year", as_index=False).agg(
        fills=("fills", "sum"), volume_usd=("volume_usd", "sum"), months=("month", "count"))
    return years


def price_profile(benchmark: pd.DataFrame, segment: str, role: str, rate: float) -> pd.DataFrame:
    """For one role, how often positions won in each price band compared with their price.

    gap_cents is win rate minus price, in cents per contract, before fees. For takers fee_cents is the fee at `rate`
    on an average position of the band, and after_fee_cents is the gap minus it. Bands with no trades are left out.
    """
    rows = benchmark[(benchmark["segment"] == segment) & (benchmark["role"] == role)]
    out = []
    for first, last, name in BANDS:
        band = rows[(rows["price"] >= first) & (rows["price"] <= last)]
        trades = band["trades"].sum()
        if trades == 0:
            continue
        weights = band["trades"] / trades
        price = float((weights * band["price"]).sum())
        win = float((weights * band["win_rate"]).sum())
        fee = rate * (price / 100) * (1 - price / 100) * 100 if role == "taker" else 0.0
        out.append({
            "band": name, "trades": int(trades), "average_price": price, "won_pct": 100 * win,
            "gap_cents": 100 * win - price, "fee_cents": fee, "after_fee_cents": 100 * win - price - fee,
        })
    table = pd.DataFrame(out)
    table.insert(2, "share_pct", 100 * table["trades"] / table["trades"].sum())
    return table


def overall_gap(profile: pd.DataFrame) -> float:
    """The trade-weighted average gap of a price_profile table, in cents per contract."""
    return float(np.average(profile["gap_cents"], weights=profile["trades"]))


def volume_in_words(rows: pd.DataFrame, platform: str, segment_name: str) -> str:
    """A short description of the monthly table: the total, the busiest month and the latest month."""
    busiest = rows.loc[rows["volume_usd"].idxmax()]
    last = rows.iloc[-1]
    return (
        f"{platform} {segment_name.lower()}: {int(rows['fills'].sum()):,} trades and ${rows['volume_usd'].sum() / 1e9:,.2f} billion "
        f"traded from {rows['month'].min():%B %Y} to {last['month']:%B %Y}. The busiest month was {busiest['month']:%B %Y} "
        f"(${busiest['volume_usd'] / 1e6:,.0f} million); the last month in the data, {last['month']:%B %Y}, had "
        f"${last['volume_usd'] / 1e6:,.0f} million."
    )


def pricing_in_words(takers: pd.DataFrame, makers: pd.DataFrame, platform: str, segment_name: str) -> str:
    """The pricing profile in two sentences: who gave up how much per contract, and where it concentrates."""
    worst = takers.loc[takers["gap_cents"].idxmin()]
    longshots = takers[takers["band"] == BAND_NAMES[0]]
    longshot_share = float(longshots["share_pct"].sum())
    return (
        f"On {platform} {segment_name.lower()}, takers won {abs(overall_gap(takers)):.2f} cents per contract "
        f"{'less' if overall_gap(takers) < 0 else 'more'} than the price they paid, before fees, and makers "
        f"{abs(overall_gap(makers)):.2f} cents {'less' if overall_gap(makers) < 0 else 'more'}. For takers the gap was widest "
        f"in the {worst['band']} band ({worst['gap_cents']:+.2f} cents) and {longshot_share:.0f}% of their trades were longshots "
        "under 10 cents. These are averages over everyone: they describe past trades and say nothing about the next one."
    )


def stake_sizes(stakes: pd.DataFrame, segment: str) -> pd.DataFrame:
    """Typical dollar stake per trade at chosen percentiles; empty if the segment has none."""
    rows = stakes[(stakes["segment"] == segment) & (stakes["percentile"].isin(STAKE_PERCENTILES))]
    return rows.sort_values("percentile").rename(columns={"stake_dollars": "stake"})[["percentile", "stake"]].reset_index(drop=True)


def wallet_mix(traders: pd.DataFrame, segment: str) -> dict[str, pd.DataFrame] | None:
    """Real Polymarket wallets in a segment, split by order style, price range, stake size and topic.

    Each table has the wallet count, its share, and the share of those wallets that made a profit after fees.
    Uses the full four-trait groups, so every group has at least MIN_WALLETS wallets and no wallet is named. For a segment
    other than "all" only wallets whose main topic is that segment count. None if fewer than MIN_WALLETS wallets remain.
    """
    full = traders[(traders[["order_style", "price_range", "stake_size", "topic"]] != "any").all(axis=1)]
    if segment != "all":
        full = full[full["topic"] == segment]
    if full["wallets"].sum() < MIN_WALLETS:
        return None
    tables = {}
    for trait, names in [("order_style", ORDER_NAMES), ("price_range", PRICE_NAMES), ("stake_size", STAKE_NAMES), ("topic", TRADER_TOPICS)]:
        groups = full.assign(profit=full["wallets"] * full["profitable_pct"]).groupby(trait).agg(
            wallets=("wallets", "sum"), profit=("profit", "sum"))
        groups = groups.reindex([key for key in names if key in groups.index])
        table = pd.DataFrame({
            "group": [names[key] for key in groups.index], "wallets": groups["wallets"].astype(int).to_numpy(),
            "share_pct": (100 * groups["wallets"] / groups["wallets"].sum()).to_numpy(),
            "profitable_pct": (groups["profit"] / groups["wallets"]).to_numpy(),
        })
        tables[trait] = table
    return tables


