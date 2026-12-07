"""The risk report: how deep the slumps ran, how long the losing streaks were, and how big the swings were.

It reads the trade ledger of an audit (audit.trade_ledger) and uses only trades in markets that have settled, in the
order they filled, after fees. To tell skill from the luck of the order the trades came in, the same trades are shuffled
into random order many times and the deepest slump and longest losing streak of each shuffle are kept.

Everything describes past trades. Nothing here says what to buy or sell.
"""
from dataclasses import dataclass

import numpy as np
import pandas as pd

SHUFFLES = 2000
SHUFFLE_CELLS = 10_000_000      # shuffles x trades; above this the number of shuffles is cut so the page stays quick
SEED = 2026                     # fixed, so the same history always gets the same luck ranges
EPISODES_SHOWN = 3
# A history this short has no slump or streak worth a luck range.
MIN_TRADES = 10


@dataclass
class Risk:
    trades: int                   # settled trades counted
    curve: pd.DataFrame           # per trade: trade_time, running (total so far), peak (highest total so far), slump
    slumps: pd.DataFrame          # the deepest slumps, deepest first: from, bottom, back, depth, trades, days
    deepest: float                # dollars below the previous high at the worst point
    deepest_pct: float            # the same as a percentage of the money staked
    longest_losing: int           # most losing trades in a row
    longest_losing_from: pd.Timestamp
    longest_losing_cost: float    # dollars lost over that streak
    longest_winning: int
    best_day: float               # dollars, the day's trades together
    best_day_date: pd.Timestamp
    worst_day: float
    worst_day_date: pd.Timestamp
    win_rate: float               # % of trades that ended with a profit after fees
    avg_win: float                # dollars
    avg_loss: float               # dollars, positive
    profit_factor: float | None   # dollars won per dollar lost; None when nothing was lost
    avg_return_pct: float         # profit after fees as % of stake, per trade
    swing_pct: float              # standard deviation of that return across trades
    shuffled_slump: tuple[float, float, float] | None     # 5th, 50th, 95th percentile over the shuffles
    shuffled_losing: tuple[float, float, float] | None


def risk_report(ledger: pd.DataFrame) -> Risk | None:
    """None when no trade in the ledger has settled."""
    settled = ledger[ledger["outcome"] != "not settled"].sort_values("trade_time", kind="stable").reset_index(drop=True)
    if settled.empty:
        return None
    profit = settled["profit_after_fees"].to_numpy(dtype=float)
    stake = settled["stake"].to_numpy(dtype=float)
    times = settled["trade_time"]

    running = np.cumsum(profit)
    peak = np.maximum.accumulate(np.maximum(running, 0.0))     # the history starts at zero, so a first loss is already a slump
    curve = pd.DataFrame({"trade_time": times, "running": running, "peak": peak, "slump": peak - running})

    losing = profit < 0
    streak_from, streak_len = _longest_run(losing)
    wins, losses = profit[profit > 0], profit[profit < 0]
    daily = settled.groupby(times.dt.normalize())["profit_after_fees"].sum()
    returns = profit / stake

    shuffled_slump = shuffled_losing = None
    if len(profit) >= MIN_TRADES:
        shuffled_slump, shuffled_losing = _shuffled(profit)
    slumps = _slumps(curve)
    deepest = float(curve["slump"].max())
    return Risk(
        trades=len(settled), curve=curve, slumps=slumps,
        deepest=deepest, deepest_pct=100 * deepest / stake.sum(),
        longest_losing=streak_len,
        longest_losing_from=times.iloc[streak_from] if streak_len else None,
        longest_losing_cost=float(profit[streak_from:streak_from + streak_len].sum()) if streak_len else 0.0,
        longest_winning=_longest_run(profit > 0)[1],
        best_day=float(daily.max()), best_day_date=daily.idxmax(),
        worst_day=float(daily.min()), worst_day_date=daily.idxmin(),
        win_rate=100 * float((profit > 0).mean()),
        avg_win=float(wins.mean()) if len(wins) else 0.0,
        avg_loss=float(-losses.mean()) if len(losses) else 0.0,
        profit_factor=float(wins.sum() / -losses.sum()) if len(losses) else None,
        avg_return_pct=100 * float(returns.mean()),
        swing_pct=100 * float(returns.std(ddof=1)) if len(returns) > 1 else 0.0,
        shuffled_slump=shuffled_slump, shuffled_losing=shuffled_losing,
    )


def _longest_run(flags: np.ndarray) -> tuple[int, int]:
    """(start position, length) of the longest stretch of True; (0, 0) when there is none."""
    best_start = best_len = run_start = run_len = 0
    for position, flag in enumerate(flags):
        if flag:
            if run_len == 0:
                run_start = position
            run_len += 1
            if run_len > best_len:
                best_start, best_len = run_start, run_len
        else:
            run_len = 0
    return best_start, best_len


def _slumps(curve: pd.DataFrame) -> pd.DataFrame:
    """The deepest slumps: each runs from a high, down to a bottom, to the trade that got back to that high (if one did)."""
    new_high = (curve["slump"] == 0).to_numpy()
    episode = np.cumsum(new_high)          # a new high starts a new episode; the first trades before any high belong to episode 0
    rows = []
    for number in np.unique(episode):
        part = curve[episode == number]
        depth = part["slump"].max()
        if depth <= 0:
            continue
        bottom = part["slump"].idxmax()
        # The high is the first row of an episode; before the first high the history began at zero, so its slump starts there.
        start = part.index[0] if number > 0 else 0
        back = part.index[-1] + 1
        times = curve["trade_time"]
        rows.append({
            "from": times.iloc[start],
            "bottom": times.iloc[bottom],
            "back": times.iloc[back] if back < len(curve) else pd.NaT,
            "depth": float(depth),
            "trades": int(bottom - start + (1 if number == 0 else 0)),
            "days": (times.iloc[bottom] - times.iloc[start]).days,
        })
    return pd.DataFrame(rows, columns=["from", "bottom", "back", "depth", "trades", "days"]).sort_values(
        "depth", ascending=False, kind="stable"
    ).head(EPISODES_SHOWN).reset_index(drop=True)


def _shuffled(profit: np.ndarray) -> tuple[tuple[float, float, float], tuple[float, float, float]]:
    """The deepest slump and the longest losing streak when the same trades come in random order (5th, 50th, 95th percentile)."""
    rng = np.random.default_rng(SEED)
    shuffles = int(min(SHUFFLES, max(100, SHUFFLE_CELLS // len(profit))))
    orders = rng.permuted(np.tile(profit, (shuffles, 1)), axis=1)
    running = np.cumsum(orders, axis=1)
    peak = np.maximum.accumulate(np.maximum(running, 0.0), axis=1)
    slump = (peak - running).max(axis=1)
    run = np.zeros(shuffles)
    longest = np.zeros(shuffles)
    for column in (orders < 0).T:            # one trade at a time, for every shuffle at once
        run = (run + 1) * column
        longest = np.maximum(longest, run)
    low, middle, high = (float(value) for value in np.percentile(slump, [5, 50, 95]))
    low_run, middle_run, high_run = (float(value) for value in np.percentile(longest, [5, 50, 95]))
    return (low, middle, high), (low_run, middle_run, high_run)
