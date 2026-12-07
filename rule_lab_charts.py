"""The Rule Lab chart: return on the money staked for each slice of a rule's markets."""
import pandas as pd
import plotly.graph_objects as go

from charts import BREAKDOWN_ROW_HEIGHT, FONT, GAIN, GRIDLINE, INK, INK_SECONDARY, LOSS, MUTED, SURFACE


def roi_chart(table: pd.DataFrame, label: str) -> go.Figure:
    """Profit after fees as % of stake for each row of rule_lab's _by tables, in the order given (first row on top)."""
    rows = table.iloc[::-1]
    result = rows["roi_after"].fillna(0)
    fig = go.Figure(go.Bar(
        x=result, y=rows[label], orientation="h", width=0.6,
        marker=dict(color=[GAIN if value > 0 else LOSS for value in result], line=dict(width=0)),
        text=[f"{value:+.1f}%" for value in result], textposition="outside", textfont=dict(family=FONT, size=13, color=INK),
        cliponaxis=False,
        hovertext=[
            f"<b>{getattr(r, label.replace(' ', '_'))}</b><br>{r.markets:,} markets, ${r.stake:,.0f} staked<br>"
            f"{r.roi_after:+.1f}% after fees, won {r.win_rate:.0f}% of them"
            for r in rows.rename(columns={label: label.replace(" ", "_")}).itertuples()
        ],
        hoverinfo="text",
    ))
    low, high = min(0, result.min()), max(0, result.max())
    room = 0.18 * ((high - low) or 1)
    fig.update_layout(
        height=72 + BREAKDOWN_ROW_HEIGHT * len(rows), margin=dict(l=16, r=16, t=16, b=56), showlegend=False,
        paper_bgcolor=SURFACE, plot_bgcolor=SURFACE, font=dict(family=FONT, size=13, color=INK_SECONDARY),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        xaxis=dict(
            title=dict(text="Profit after fees, % of the money staked", font=dict(color=INK_SECONDARY)),
            range=[low - room, high + room], ticksuffix="%", gridcolor=GRIDLINE, gridwidth=1,
            zeroline=True, zerolinecolor=MUTED, zerolinewidth=1, showline=False, fixedrange=True, tickfont=dict(color=MUTED),
        ),
        yaxis=dict(
            showgrid=False, zeroline=False, showline=False, fixedrange=True, automargin=True, ticks="outside", ticklen=8,
            tickcolor=SURFACE, tickfont=dict(color=INK), type="category",
        ),
    )
    return fig
