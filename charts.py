"""The charts: profit and loss over time and by league or bet type, win rate by price band, and the comparison with simulated traders."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go

from audit import MIN_TRADES_PER_BAND
from real_traders import GRID, RealComparison
from report import money, points, signed_money, signed_percent
from trader_profile import Comparison

# Two series, so two colours and two marker shapes. Text stays in the ink colours.
YOURS = "#2a78d6"
YOURS_FAINT = "rgba(42, 120, 214, 0.45)"
PUBLIC = "#eb6834"
PUBLIC_FAINT = "rgba(235, 104, 52, 0.35)"
SURFACE = "#fcfcfb"
INK = "#0b0b0b"
INK_SECONDARY = "#52514e"
MUTED = "#898781"
GRIDLINE = "#e1e0d9"
# A gain is green and a loss is red, always next to a plus or minus sign so colour is never the only cue.
GAIN = "#006300"
LOSS = "#d03b3b"
GAIN_TINT = "rgba(0, 99, 0, 0.05)"
LOSS_TINT = "rgba(208, 59, 59, 0.05)"
FONT = 'system-ui, -apple-system, "Segoe UI", sans-serif'
COMPARISON_BARS = 40             # about how many bars the comparison chart is cut into
BREAKDOWN_ROW_HEIGHT = 36        # pixels for each league or bet type, of which the bar takes 60%


def result_colour(amount: float) -> str:
    """Green for a gain, red for a loss."""
    amount = round(amount, 2)
    return GAIN if amount > 0 else LOSS if amount < 0 else INK


def band_chart(by_band: pd.DataFrame) -> go.Figure:
    """Your win rate minus price in each band, with its luck range, next to the public data."""
    bands = by_band.reset_index(drop=True)
    traded = bands[bands["trades"] > 0]
    fig = go.Figure()

    styles = [
        (True, "Your trades", "circle", YOURS),
        (False, f"Your trades (fewer than {MIN_TRADES_PER_BAND}: mostly luck)", "circle-open", YOURS_FAINT),
    ]
    for enough, name, symbol, range_colour in styles:
        rows = traded[traded["enough_data"] == enough]
        if rows.empty:
            continue
        hover = [
            f"<b>{r.band}: your trades</b><br>"
            f"Won {r.win_pct:.1f}% at an average price of {r.avg_price_cents:.1f}c<br>"
            f"Win rate minus price: {points(r.excess_return_pp)} points<br>"
            f"Luck range: {points(r.excess_return_pp - r.margin_pp)} to {points(r.excess_return_pp + r.margin_pp)}<br>"
            f"{r.trades} settled trades"
            for r in rows.itertuples()
        ]
        fig.add_trace(go.Scatter(
            x=rows.index - 0.12, y=rows["excess_return_pp"], mode="markers", name=name,
            marker=dict(symbol=symbol, size=13, color=YOURS, line=dict(width=2, color=YOURS if not enough else SURFACE)),
            error_y=dict(type="data", array=rows["margin_pp"], color=range_colour, thickness=2, width=6),
            hovertext=hover, hoverinfo="text",
        ))

    fig.add_trace(go.Scatter(
        x=traded.index + 0.12, y=traded["benchmark_pp"], mode="markers",
        name="Public data: same role, same prices",
        marker=dict(symbol="diamond", size=12, color=PUBLIC, line=dict(width=2, color=SURFACE)),
        hovertext=[
            f"<b>{r.band}: public data</b><br>Win rate minus price: {points(r.benchmark_pp)} points<br>"
            "All traders in the same role at the same prices"
            for r in traded.itertuples()
        ],
        hoverinfo="text",
    ))

    ticks = [
        f"{r.band}<br>{r.trades} trade{'' if r.trades == 1 else 's'}" if r.trades else f"{r.band}<br>no trades"
        for r in bands.itertuples()
    ]
    fig.update_layout(
        height=400, margin=dict(l=64, r=16, t=48, b=56),
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK)),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(
            tickvals=list(bands.index), ticktext=ticks, range=[-0.5, len(bands) - 0.5],
            showgrid=False, zeroline=False, showline=False, fixedrange=True, tickfont=dict(color=INK_SECONDARY),
        ),
        yaxis=dict(
            title=dict(text="Win rate minus price paid (points)", font=dict(color=INK_SECONDARY)),
            gridcolor=GRIDLINE, gridwidth=1, zeroline=True, zerolinecolor=MUTED, zerolinewidth=1,
            showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
    )
    return fig


def profit_chart(ledger: pd.DataFrame) -> go.Figure:
    """Running profit or loss on settled trades, after fees, with the before-fees line for context."""
    settled = ledger[ledger["outcome"] != "not settled"]
    before, after = settled["profit_before_fees"].cumsum(), settled["profit_after_fees"].cumsum()
    fig = go.Figure()
    # The after-fees line is the result; the before-fees line is context, so it stays grey.
    fig.add_trace(go.Scatter(
        x=settled["trade_time"], y=before, mode="lines", name="Before fees",
        line=dict(color=MUTED, width=2, shape="hv"), hovertemplate="%{y:$,.2f}",
    ))
    # Not a line of its own: it only puts the fees so far (the gap between the two lines) in the hover box.
    fig.add_trace(go.Scatter(
        x=settled["trade_time"], y=after, customdata=settled["fee"].cumsum(), mode="lines",
        name="Taken by fees so far", line=dict(color="rgba(0, 0, 0, 0)", width=0),
        hovertemplate="%{customdata:$,.2f}", showlegend=False,
    ))
    fig.add_trace(go.Scatter(
        x=settled["trade_time"], y=after, mode="lines", name="After fees",
        line=dict(color=YOURS, width=2, shape="hv"), hovertemplate="%{y:$,.2f}",
    ))

    # A faint green wash above zero and a faint red one below it.
    low, high = min(0, before.min(), after.min()), max(0, before.max(), after.max())
    pad = 0.08 * (high - low)
    low, high = low - pad if low < 0 else 0, high + pad if high > 0 else 0
    for bottom, top, tint in [(0, high, GAIN_TINT), (low, 0, LOSS_TINT)]:
        if top > bottom:
            fig.add_shape(type="rect", xref="paper", x0=0, x1=1, y0=bottom, y1=top,
                          fillcolor=tint, line=dict(width=0), layer="below")

    fig.update_layout(
        height=360, margin=dict(l=72, r=16, t=48, b=40),
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK), traceorder="reversed"),
        hovermode="x unified",
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(showgrid=False, zeroline=False, showline=False, fixedrange=True, tickfont=dict(color=MUTED),
                   hoverformat="%b %d, %Y %H:%M"),
        yaxis=dict(
            title=dict(text="Running profit or loss", font=dict(color=INK_SECONDARY)),
            range=[low, high], tickformat="$,.0f", gridcolor=GRIDLINE, gridwidth=1,
            zeroline=True, zerolinecolor=MUTED, zerolinewidth=1,
            showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
    )
    return fig


def closing_chart(by_band: pd.DataFrame) -> go.Figure:
    """In each price band, how far the market moved toward your side beyond the public data, with its luck range."""
    bands = by_band.reset_index(drop=True)
    traded = bands[bands["trades"] > 0]
    fig = go.Figure()
    styles = [
        (True, "Your trades", "circle"),
        (False, f"Your trades (fewer than {MIN_TRADES_PER_BAND}: mostly luck)", "circle-open"),
    ]
    for enough, name, symbol in styles:
        rows = traded[traded["enough_data"] == enough]
        if rows.empty:
            continue
        hover = [
            f"<b>{r.band}</b><br>The close was {r.avg_move_cents:+.1f} cents from your price on average "
            f"(public data at the same prices: {r.public_move_cents:+.1f})<br>"
            f"Beyond the public data: {r.excess_cents:+.1f} cents<br>"
            f"Luck range: {r.excess_cents - r.margin_cents:+.1f} to {r.excess_cents + r.margin_cents:+.1f}<br>"
            f"{r.trades} trades"
            for r in rows.itertuples()
        ]
        fig.add_trace(go.Scatter(
            x=rows.index, y=rows["excess_cents"], mode="markers", name=name,
            marker=dict(symbol=symbol, size=13, color=YOURS, line=dict(width=2, color=YOURS if not enough else SURFACE)),
            error_y=dict(type="data", array=rows["margin_cents"], color=YOURS if enough else YOURS_FAINT, thickness=2, width=6),
            hovertext=hover, hoverinfo="text",
        ))
    ticks = [
        f"{r.band}<br>{r.trades} trade{'' if r.trades == 1 else 's'}" if r.trades else f"{r.band}<br>no trades"
        for r in bands.itertuples()
    ]
    fig.update_layout(
        height=380, margin=dict(l=64, r=16, t=48, b=56),
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK)),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(
            tickvals=list(bands.index), ticktext=ticks, range=[-0.5, len(bands) - 0.5],
            showgrid=False, zeroline=False, showline=False, fixedrange=True, tickfont=dict(color=INK_SECONDARY),
        ),
        yaxis=dict(
            title=dict(text="Move beyond the public data (cents)", font=dict(color=INK_SECONDARY)),
            gridcolor=GRIDLINE, gridwidth=1, zeroline=True, zerolinecolor=MUTED, zerolinewidth=1,
            showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
    )
    return fig


def slump_chart(curve: pd.DataFrame) -> go.Figure:
    """How far below its highest point the running total sat after each settled trade (the 'underwater' chart)."""
    fig = go.Figure(go.Scatter(
        x=curve["trade_time"], y=-curve["slump"], mode="lines", name="Below the previous high",
        line=dict(color=LOSS, width=2, shape="hv"), fill="tozeroy", fillcolor="rgba(208, 59, 59, 0.12)",
        customdata=curve[["running", "peak"]].to_numpy(),
        hovertemplate="%{y:$,.2f} below the high<br>Running total %{customdata[0]:$,.2f} (high %{customdata[1]:$,.2f})<extra></extra>",
    ))
    fig.update_layout(
        height=300, margin=dict(l=72, r=16, t=24, b=40),
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY), showlegend=False,
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(showgrid=False, zeroline=False, showline=False, fixedrange=True, tickfont=dict(color=MUTED),
                   hoverformat="%b %d, %Y %H:%M"),
        yaxis=dict(
            title=dict(text="Below the previous high", font=dict(color=INK_SECONDARY)),
            tickformat="$,.0f", gridcolor=GRIDLINE, gridwidth=1, zeroline=True, zerolinecolor=MUTED, zerolinewidth=1,
            showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
    )
    return fig


def comparison_chart(comparison: Comparison) -> go.Figure:
    """Where the simulated traders ended up, with a line marking the history's own result."""
    results, yours = comparison.results, comparison.yours
    edges, share = comparison_bars(comparison)
    step = edges[1] - edges[0]

    def dollars(amount):
        return f"{'-' if amount < 0 else ''}${abs(amount):,.{0 if step >= 1 else 2}f}"

    spans = [f"Between {dollars(left)} and {dollars(right)}" for left, right in zip(edges[:-1], edges[1:])]
    if results.min() < edges[0]:
        spans[0] = f"{dollars(edges[1])} or less"
    if results.max() > edges[-1]:
        spans[-1] = f"{dollars(edges[-2])} or more"

    fig = go.Figure(go.Bar(
        x=(edges[:-1] + edges[1:]) / 2, y=share, marker=dict(color=PUBLIC, line=dict(width=0)),
        hovertext=[f"<b>{span}</b><br>{pct:.1f}% of simulated traders" for span, pct in zip(spans, share)],
        hoverinfo="text",
    ))
    fig.add_shape(type="line", x0=yours, x1=yours, yref="paper", y0=0, y1=1, line=dict(color=YOURS, width=2))
    # The label sits over the line, pulled inwards near either edge so it is never cut off.
    place = (yours - edges[0]) / (edges[-1] - edges[0])
    fig.add_annotation(
        x=yours, yref="paper", y=1, yanchor="bottom", showarrow=False,
        xanchor="left" if place < 0.2 else "right" if place > 0.8 else "center",
        text=f"<b>You: {'+' if round(yours, 2) > 0 else '-' if round(yours, 2) < 0 else ''}${abs(yours):,.2f}</b>",
        font=dict(family=FONT, size=13, color=INK),
    )
    fig.update_layout(
        height=340, margin=dict(l=64, r=16, t=40, b=56), bargap=0.1, showlegend=False,
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(
            title=dict(text="Profit or loss after fees", font=dict(color=INK_SECONDARY)),
            range=[edges[0] - step / 2, edges[-1] + step / 2], tickformat="$,.0f", showgrid=False,
            ticks="outside", ticklen=6, tickcolor=SURFACE,
            zeroline=True, zerolinecolor=MUTED, zerolinewidth=1,
            showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
        yaxis=dict(
            title=dict(text="Share of simulated traders", font=dict(color=INK_SECONDARY)),
            ticksuffix="%", rangemode="tozero", gridcolor=GRIDLINE, gridwidth=1, zeroline=False,
            showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
    )
    return fig


def comparison_bars(comparison: Comparison) -> tuple[np.ndarray, np.ndarray]:
    """Where each bar of the comparison chart starts and ends, and the share of simulated traders in it (percent)."""
    results = comparison.results
    # The few traders far out on either side are gathered into the end bars, so the middle stays readable.
    low, high = np.percentile(results, [0.5, 99.5])
    low, high = min(low, comparison.yours), max(high, comparison.yours)
    step = round_step((high - low) / COMPARISON_BARS)
    first = np.floor(low / step)
    edges = np.arange(first, max(np.ceil(high / step), first + 1) + 1) * step
    return edges, 100 * np.histogram(np.clip(results, edges[0], edges[-1]), bins=edges)[0] / len(results)


def real_traders_chart(real: RealComparison) -> go.Figure:
    """Where real wallets ended up, as a return on the stake, with a line marking the history's own return.

    The light bar spans nine in ten wallets, the darker bar the middle half, and the tick the middle wallet.
    """
    q = dict(zip(GRID, real.quantiles))
    spans = [
        ("Nine in ten wallets", q[5], q[95], PUBLIC_FAINT, 0.5),
        ("The middle half of wallets", q[25], q[75], PUBLIC, 0.5),
    ]
    fig = go.Figure()
    for name, left, right, colour, width in spans:
        fig.add_trace(go.Bar(
            y=[""], x=[right - left], base=[left], orientation="h", width=width, name=name,
            marker=dict(color=colour, line=dict(width=0)),
            hovertext=f"<b>{name}</b><br>Returned between {signed_percent(left)} and {signed_percent(right)}", hoverinfo="text",
        ))
    fig.add_trace(go.Scatter(
        y=[""], x=[q[50]], mode="markers", name="The middle wallet",
        marker=dict(symbol="line-ns", size=34, color=INK, line=dict(width=3, color=INK)),
        hovertext=f"<b>The middle wallet</b><br>Returned {signed_percent(q[50])}", hoverinfo="text",
    ))
    yours = real.yours
    fig.add_shape(type="line", x0=yours, x1=yours, yref="paper", y0=0, y1=1, line=dict(color=YOURS, width=2))
    low, high = min(0, q[5], yours), max(0, q[95], yours)
    room = 0.08 * ((high - low) or 1)
    place = (yours - low) / ((high - low) or 1)
    fig.add_annotation(
        x=yours, yref="paper", y=1, yanchor="bottom", showarrow=False,
        xanchor="left" if place < 0.2 else "right" if place > 0.8 else "center",
        text=f"<b>You: {signed_percent(yours)}</b>", font=dict(family=FONT, size=13, color=INK),
    )
    fig.update_layout(
        height=270, margin=dict(l=16, r=16, t=40, b=100), barmode="overlay",
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        legend=dict(orientation="h", x=0, y=-0.62, yanchor="top", font=dict(color=INK)),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(
            title=dict(text="Return after fees, as a percentage of the money staked", font=dict(color=INK_SECONDARY)),
            range=[low - room, high + room], ticksuffix="%", gridcolor=GRIDLINE, gridwidth=1,
            zeroline=True, zerolinecolor=MUTED, zerolinewidth=1, showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
        yaxis=dict(showgrid=False, zeroline=False, showticklabels=False, fixedrange=True),
    )
    return fig


def breakdown_chart(table: pd.DataFrame) -> go.Figure:
    """Profit or loss after fees for each league or bet type (audit._breakdown), biggest stake at the top."""
    rows = table.iloc[::-1]          # the first row is drawn at the bottom
    result = rows["profit_after_fees"].fillna(0)
    hover = [
        f"<b>{r.group}</b><br>{r.orders} trade{'' if r.orders == 1 else 's'}, {money(r.stake)} staked "
        f"({r.stake_pct:.0f}% of your stake)<br>Fees: {money(r.fees)}<br>"
        + (f"{r.trades} settled: {signed_money(r.profit_after_fees)} after fees" if r.trades else "None settled yet")
        for r in rows.itertuples()
    ]
    fig = go.Figure(go.Bar(
        x=result, y=rows["group"], orientation="h", width=0.6,
        marker=dict(color=[GAIN if amount > 0 else LOSS for amount in result], line=dict(width=0)),
        # The amount sits at the end of its bar, with its sign, so colour is not the only cue.
        text=[signed_money(r.profit_after_fees) if r.trades else "not settled" for r in rows.itertuples()],
        textposition="outside", textfont=dict(family=FONT, size=13, color=INK), cliponaxis=False,
        hovertext=hover, hoverinfo="text",
    ))
    low, high = min(0, result.min()), max(0, result.max())
    room = 0.18 * ((high - low) or 1)            # space for the amounts beside the bars
    fig.update_layout(
        height=72 + BREAKDOWN_ROW_HEIGHT * len(rows), margin=dict(l=16, r=16, t=16, b=56), showlegend=False,
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(
            title=dict(text="Profit or loss after fees", font=dict(color=INK_SECONDARY)),
            range=[low - room, high + room], tickformat="$,.0f", gridcolor=GRIDLINE, gridwidth=1,
            zeroline=True, zerolinecolor=MUTED, zerolinewidth=1,
            showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
        yaxis=dict(
            showgrid=False, zeroline=False, showline=False, fixedrange=True, automargin=True,
            ticks="outside", ticklen=8, tickcolor=SURFACE, tickfont=dict(color=INK),
        ),
    )
    return fig


def round_step(size: float) -> float:
    """The nearest round number (1, 2, 2.5 or 5, times a power of ten), so the bars start and end on round dollars."""
    if size <= 0:
        return 1.0
    power = 10.0 ** np.floor(np.log10(size))
    return float(min((lead * power for lead in (1, 2, 2.5, 5, 10)), key=lambda step: abs(np.log(step / size))))
