"""Price against the close: did the market's price move toward the side you bought after you bought it?

For every settled trade whose market has a closing price (see scripts/build_kalshi_closing.py), the move is the
closing price of the side you bought minus the price you paid, in cents. A positive move means the market came to
agree with you. Because prices drift in ways that have nothing to do with skill (a 95 cent price cannot rise much, a
resting order tends to be filled just before the price moves against it), each move is also set against the public data:
the average move for every trade of the same role at the same price. The difference is the move beyond the public data.

Everything describes past trades. Nothing here says what to buy or sell.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

from audit import BAND_EDGES, BAND_LABELS, MIN_TRADES_PER_BAND, price_level

# A closing price built from fewer trades than this is too thin to lean on.
MIN_WINDOW_TRADES = 3


@dataclass
class Closing:
    trades: int                  # trades in the history
    used: int                    # trades with a usable closing price: these are all that is counted below
    unmatched: int               # trades in markets Tally has no closing price for
    thin: int                    # trades whose market closed on fewer than MIN_WINDOW_TRADES trades
    late: int                    # trades made after the result was nearly settled, which have no closing price to compare with
    avg_move: float              # cents, the closing price of the side bought minus the price paid
    avg_public_move: float       # cents, the same for the public data at the same roles and prices
    excess: float                # cents, avg_move minus avg_public_move
    margin: float                # cents, how far luck alone could move excess (95% range)
    share_up: float              # % of trades where the close was above the price paid
    share_up_public: float
    dollars: float               # dollars, contracts times excess move, before fees
    by_band: pd.DataFrame        # see _by, one row per price band
    by_role: pd.DataFrame        # one row per order type
    by_group: pd.DataFrame       # one row per league or topic
    detail: pd.DataFrame         # one row per trade used


def load_closing(path, tickers, kalshi_style: bool) -> pd.DataFrame:
    """The closing prices of the given markets, one row per market and side bought.

    Columns: ticker, side, close_side (cents, the closing price of that side), live_end, window_trades, window_contracts.
    Kalshi's file has one row per market with the yes price, so each market gives a yes row and a no row. Polymarket's has
    one row per outcome, named in lower case as read_trades reads a history's sides.
    """
    tickers = list(pd.unique(pd.Series(tickers)))
    if kalshi_style:
        closing = pd.read_parquet(path, filters=[("ticker", "in", tickers)])
        yes = closing.assign(side="yes", close_side=closing["close_yes"])
        no = closing.assign(side="no", close_side=100 - closing["close_yes"])
        closing = pd.concat([yes, no], ignore_index=True)
    else:
        closing = pd.read_parquet(path, filters=[("slug", "in", tickers)]).rename(
            columns={"slug": "ticker", "outcome": "side", "close_cents": "close_side"}
        )
        closing["side"] = closing["side"].astype(str).str.strip().str.lower()
    return closing[["ticker", "side", "close_side", "live_end", "window_trades", "window_contracts"]].drop_duplicates(["ticker", "side"])


def closing_report(ledger: pd.DataFrame, closing: pd.DataFrame, benchmark: pd.DataFrame, segment: str) -> Closing | None:
    """None when no trade has a closing price. closing comes from load_closing for the history's markets; benchmark is
    the platform's closing benchmark file."""
    merged = ledger.merge(closing, on=["ticker", "side"], how="left")
    known = merged["close_side"].notna()
    thin = known & (merged["window_trades"] < MIN_WINDOW_TRADES)
    late = known & ~thin & (merged["trade_time"] > merged["live_end"])
    used = merged[known & ~thin & ~late].copy()
    if used.empty:
        return None

    used["level"] = price_level(used["price_cents"])
    used["move"] = used["close_side"] - used["price_cents"]
    reference = benchmark.loc[benchmark["segment"] == segment, ["role", "price", "avg_move_cents", "share_up"]]
    used = used.merge(
        reference.rename(columns={"price": "level", "avg_move_cents": "public_move", "share_up": "public_up"}),
        on=["role", "level"], how="left",
    )
    used = used[used["public_move"].notna()].reset_index(drop=True)     # a price level the public data never saw
    if used.empty:
        return None
    used["excess"] = used["move"] - used["public_move"]
    used["up"] = 100.0 * (used["move"] > 0)
    used["band"] = pd.cut(used["level"], BAND_EDGES, labels=BAND_LABELS)

    return Closing(
        trades=len(ledger), used=len(used),
        unmatched=int((~known).sum()), thin=int(thin.sum()), late=int(late.sum()),
        avg_move=float(used["move"].mean()), avg_public_move=float(used["public_move"].mean()),
        excess=float(used["excess"].mean()), margin=_margin(used["excess"]),
        share_up=float(used["up"].mean()), share_up_public=float(100 * used["public_up"].mean()),
        dollars=float((used["contracts"] * used["excess"] / 100).sum()),
        by_band=_by(used, "band"), by_role=_by(used, "role"), by_group=_by(used, "league"),
        detail=used,
    )


def _margin(excess: pd.Series) -> float:
    """How far luck alone could move an average of these per-trade figures (95% range, cents)."""
    return float(1.96 * excess.std(ddof=1) / np.sqrt(len(excess))) if len(excess) > 1 else float("nan")


def _by(used: pd.DataFrame, by: str) -> pd.DataFrame:
    """Per price band, order type or league: trades, average price, average move, the public data's move, and the difference.

    The group column is named by `by`; excess_cents is avg_move minus public_move, margin_cents is its luck range, and
    enough_data is False when the group has fewer than MIN_TRADES_PER_BAND trades.
    """
    rows = []
    for key, part in used.groupby(by, observed=False, sort=False):
        rows.append({
            by: key, "trades": len(part), "avg_price_cents": part["price_cents"].mean(),
            "avg_move_cents": part["move"].mean() if len(part) else np.nan,
            "public_move_cents": part["public_move"].mean() if len(part) else np.nan,
            "excess_cents": part["excess"].mean() if len(part) else np.nan,
            "margin_cents": _margin(part["excess"]) if len(part) else np.nan,
            "dollars": float((part["contracts"] * part["excess"] / 100).sum()),
            "enough_data": len(part) >= MIN_TRADES_PER_BAND,
        })
    table = pd.DataFrame(rows)
    if by == "band":     # keep the bands in price order, and show an empty one rather than drop it
        table = table.set_index("band").reindex(BAND_LABELS).rename_axis("band").reset_index()
        table["trades"] = table["trades"].fillna(0).astype(int)
        table["enough_data"] = table["enough_data"].eq(True)
        return table
    return table.sort_values("trades", ascending=False, kind="stable").reset_index(drop=True)
