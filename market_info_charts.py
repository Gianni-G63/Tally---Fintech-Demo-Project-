"""The Market Information charts: trading by month, and win rate against price by price band."""
import pandas as pd
import plotly.graph_objects as go

from charts import FONT, GRIDLINE, INK, INK_SECONDARY, MUTED, PUBLIC, SURFACE, YOURS
from sentiment_charts import _axis, _layout


def volume_chart(rows: pd.DataFrame, platform: str) -> go.Figure:
    """Dollars traded each month as bars."""
    fig = go.Figure(go.Bar(
        x=rows["month"], y=rows["volume_usd"] / 1e6, marker=dict(color=YOURS, line=dict(width=0)),
        hovertext=[
            f"<b>{r.month:%B %Y}</b><br>${r.volume_usd / 1e6:,.1f} million traded<br>{int(r.fills):,} trades" for r in rows.itertuples()
        ],
        hoverinfo="text",
    ))
    _layout(
        fig, 340, margin=dict(l=72, r=16, t=20, b=40),
        xaxis=_axis(hoverformat="%b %Y", tickformat="%b %Y"),
        yaxis=_axis(title=dict(text=f"Million dollars traded a month on {platform}", font=dict(color=INK_SECONDARY)),
                    gridcolor=GRIDLINE, showgrid=True, rangemode="tozero", tickformat=","),
    )
    return fig


def price_gap_chart(takers: pd.DataFrame, makers: pd.DataFrame) -> go.Figure:
    """Win rate minus price, in cents per contract, by price band: takers, takers after the fee, and makers."""
    fig = go.Figure()
    series = [
        ("Takers, before fees", takers, "gap_cents", YOURS),
        ("Takers, after fees at the top rate", takers, "after_fee_cents", "#c75a5a"),
        ("Makers (no fee)", makers, "gap_cents", PUBLIC),
    ]
    for name, table, column, colour in series:
        fig.add_trace(go.Bar(
            x=table["band"], y=table[column], name=name, marker=dict(color=colour, line=dict(width=0)),
            hovertext=[
                f"<b>{name}, {r.band}</b><br>{getattr(r, column):+.2f} cents per contract<br>{r.trades:,} trades ({r.share_pct:.0f}% of the role's)"
                for r in table.itertuples()
            ],
            hoverinfo="text",
        ))
    _layout(
        fig, 360, margin=dict(l=72, r=16, t=40, b=40), barmode="group",
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK)),
        xaxis=_axis(),
        yaxis=_axis(title=dict(text="Win rate minus price (cents per contract)", font=dict(color=INK_SECONDARY)), gridcolor=GRIDLINE,
                    showgrid=True, zeroline=True, zerolinecolor=MUTED, zerolinewidth=1),
    )
    return fig
