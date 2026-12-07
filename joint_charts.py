"""The one chart Joint Markets adds: running profit of both platforms together and of each on its own."""
import pandas as pd
import plotly.graph_objects as go

from charts import (
    FONT, GAIN_TINT, GRIDLINE, INK, INK_SECONDARY, LOSS_TINT, MUTED, SURFACE, YOURS,
)

# The two platforms get colours that are not the gain green or the loss red.
PLATFORM_COLOURS = {"Kalshi": "#1c8c8c", "Polymarket": "#7a5ea8"}


def joint_profit_chart(ledger: pd.DataFrame) -> go.Figure:
    """Running profit or loss after fees on settled trades: both platforms together, and each platform alone."""
    settled = ledger[ledger["outcome"] != "not settled"]
    fig = go.Figure()
    series = [("Both platforms", settled, YOURS, 3)] + [
        (name, settled[settled["platform"] == name], colour, 1.5)
        for name, colour in PLATFORM_COLOURS.items() if (settled["platform"] == name).any()
    ]
    low = high = 0.0
    for name, rows, colour, width in series:
        running = rows["profit_after_fees"].cumsum()
        low, high = min(low, running.min()), max(high, running.max())
        fig.add_trace(go.Scatter(
            x=rows["trade_time"], y=running, mode="lines", name=name, line=dict(color=colour, width=width, shape="hv"),
            hovertemplate="%{y:$,.2f}",
        ))
    pad = 0.08 * (high - low)
    low, high = low - pad if low < 0 else 0, high + pad if high > 0 else 0
    for bottom, top, tint in [(0, high, GAIN_TINT), (low, 0, LOSS_TINT)]:
        if top > bottom:
            fig.add_shape(type="rect", xref="paper", x0=0, x1=1, y0=bottom, y1=top, fillcolor=tint, line=dict(width=0), layer="below")
    fig.update_layout(
        height=380, margin=dict(l=72, r=16, t=48, b=40), paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK)),
        hovermode="x unified",
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(showgrid=False, zeroline=False, showline=False, fixedrange=True, tickfont=dict(color=MUTED),
                   hoverformat="%b %d, %Y %H:%M"),
        yaxis=dict(
            title=dict(text="Running profit or loss, after fees", font=dict(color=INK_SECONDARY)),
            range=[low, high], tickformat="$,.0f", gridcolor=GRIDLINE, gridwidth=1,
            zeroline=True, zerolinecolor=MUTED, zerolinewidth=1, showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
    )
    return fig
