"""The Reddit charts: tone by topic for one week, one topic over the weeks, and the prediction-market communities by month."""
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from charts import (
    FONT, GAIN, GRIDLINE, INK, INK_SECONDARY, LOSS, MUTED, PUBLIC, SURFACE, YOURS, YOURS_FAINT,
)
from sentiment import MIN_ITEMS, SUB_LABELS

ROW_HEIGHT = 36
THIRD = "#7a5bb5"
EVENT_BAND = "#f2d98a"
COMMUNITY_STYLES = {
    "Kalshi": (YOURS, "circle"), "Polymarket": (PUBLIC, "diamond"), "PredictionMarkets": (THIRD, "square"),
}


def points(value: float) -> str:
    return f"{value:+.0f}" if round(value) else "0"


def _layout(fig: go.Figure, height: int, **extra) -> None:
    fig.update_layout(
        height=height, paper_bgcolor=SURFACE, plot_bgcolor=SURFACE,
        font=dict(family=FONT, size=13, color=INK_SECONDARY),
        hoverlabel=dict(bgcolor=SURFACE, bordercolor=GRIDLINE, font=dict(family=FONT, size=13, color=INK)),
        **extra,
    )


def _axis(**more) -> dict:
    return dict(showgrid=False, zeroline=False, showline=False, fixedrange=True, tickfont=dict(color=MUTED)) | more


def ranking_chart(rows: pd.DataFrame, everything: pd.Series | None) -> go.Figure:
    """Net tone of each topic's items in one week, with its luck range. The dashed line is the tone of every item."""
    rows = rows.iloc[::-1]          # the first row is drawn at the bottom
    enough = rows["enough"].to_numpy()
    tone = np.where(enough, rows["net_tone"].fillna(0), 0.0)
    margin = np.where(enough, rows["margin"].fillna(0), 0.0)
    colours = [(GAIN if value > 0 else LOSS) if shown else "rgba(0, 0, 0, 0)" for value, shown in zip(tone, enough)]
    # Topics with too few items stay in the chart as an empty row, so every topic of the table has a place.
    fig = go.Figure(go.Bar(
        x=tone, y=rows["topic"], orientation="h", width=0.6, marker=dict(color=colours, line=dict(width=0)),
        error_x=dict(type="data", array=margin, color=INK_SECONDARY, thickness=1.5, width=5),
        hovertext=[
            f"<b>{r.topic}</b><br>Net tone {r.net_tone:+.1f} points (luck range {r.net_tone - r.margin:+.1f} to {r.net_tone + r.margin:+.1f})<br>"
            f"{r.positive_pct:.0f}% positive, {r.negative_pct:.0f}% negative<br>{r.scored:,} items scored"
            if r.enough else f"<b>{r.topic}</b><br>Fewer than {MIN_ITEMS} items, so no tone is shown"
            for r in rows.itertuples()
        ],
        hoverinfo="text",
    ))
    # Each tone is written just past the end of its luck range, so the line through the bar never covers it.
    for r, value, spread in zip(rows.itertuples(), tone, margin):
        if r.enough:
            fig.add_annotation(
                x=value + spread if value >= 0 else value - spread, y=r.topic, xref="x", yref="y", showarrow=False,
                xanchor="left" if value >= 0 else "right", xshift=6 if value >= 0 else -6, text=f"<b>{points(value)}</b>",
                font=dict(family=FONT, size=13, color=INK),
            )
        else:
            fig.add_annotation(
                x=0, y=r.topic, xref="x", yref="y", showarrow=False, xanchor="left", xshift=8,
                text=f"fewer than {MIN_ITEMS} items", font=dict(family=FONT, size=12, color=MUTED),
            )
    extra = [everything["net_tone"]] if everything is not None else []
    low, high = min([0, *(tone - margin), *extra]), max([0, *(tone + margin), *extra])
    room = 0.12 * ((high - low) or 10)
    if everything is not None:
        fig.add_shape(
            type="line", x0=everything["net_tone"], x1=everything["net_tone"], xref="x", yref="paper", y0=0, y1=1,
            line=dict(color=INK_SECONDARY, width=1.5, dash="dash"),
        )
        fig.add_annotation(
            x=everything["net_tone"], xref="x", yref="paper", y=1, yanchor="bottom", showarrow=False,
            text=f"All items: {points(everything['net_tone'])}", font=dict(family=FONT, size=12, color=INK_SECONDARY),
        )
    _layout(
        fig, 72 + ROW_HEIGHT * len(rows), margin=dict(l=16, r=16, t=28, b=56), showlegend=False,
        xaxis=_axis(
            title=dict(text="Net tone: share of positive items minus share of negative items (points)", font=dict(color=INK_SECONDARY)),
            range=[low - room, high + room], gridcolor=GRIDLINE, gridwidth=1, showgrid=True,
            zeroline=True, zerolinecolor=MUTED, zerolinewidth=1,
        ),
        yaxis=_axis(automargin=True, ticks="outside", ticklen=8, tickcolor=SURFACE, tickfont=dict(color=INK), categoryorder="array",
                    categoryarray=list(rows["topic"])),
    )
    return fig

def timeline_chart(series: pd.DataFrame, topic: str, show_all: bool, events: dict[pd.Timestamp, str] | None = None) -> go.Figure:
    """Posts per week on a topic (top) and the net tone of its items with a luck band (bottom).

    `events` maps the Monday of a week to what happened in it; those weeks are shaded and labelled across both charts.
    """
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.34, 0.66], vertical_spacing=0.07)
    fig.add_trace(go.Bar(
        x=series["week"], y=series["posts"], marker=dict(color=MUTED, line=dict(width=0)), name="Posts",
        hovertemplate="%{y:,} posts<extra></extra>",
    ), row=1, col=1)
    tone = series["net_tone"].where(series["enough"].fillna(False))
    margin = series["margin"].where(series["enough"].fillna(False))
    fig.add_trace(go.Scatter(
        x=series["week"], y=tone + margin, mode="lines", line=dict(width=0), showlegend=False, hoverinfo="skip", connectgaps=False,
    ), row=2, col=1)
    fig.add_trace(go.Scatter(
        x=series["week"], y=tone - margin, mode="lines", line=dict(width=0), fill="tonexty", fillcolor=YOURS_FAINT,
        name="Luck range", hoverinfo="skip", connectgaps=False,
    ), row=2, col=1)
    fig.add_trace(go.Scatter(
        x=series["week"], y=tone, mode="lines+markers", name=f"{topic}", line=dict(color=YOURS, width=2),
        marker=dict(color=YOURS, size=7, line=dict(width=1.5, color=SURFACE)), connectgaps=False,
        hovertext=[
            f"<b>Week of {r.week:%b %d, %Y}</b><br>Net tone {r.net_tone:+.1f} points (luck range {r.net_tone - r.margin:+.1f} to "
            f"{r.net_tone + r.margin:+.1f})<br>{r.positive_pct:.0f}% positive, {r.negative_pct:.0f}% negative<br>{r.scored:,} items scored"
            if r.enough else f"<b>Week of {r.week:%b %d, %Y}</b><br>Fewer than {MIN_ITEMS} items, so no tone is shown"
            for r in series.itertuples()
        ],
        hoverinfo="text",
    ), row=2, col=1)
    if show_all:
        fig.add_trace(go.Scatter(
            x=series["week"], y=series["all_net_tone"].where(series["all_enough"].fillna(False)), mode="lines",
            name="All items in the chosen communities", line=dict(color=INK_SECONDARY, width=1.5, dash="dash"),
            connectgaps=False, hovertemplate="All items: %{y:+.1f} points<extra></extra>",
        ), row=2, col=1)
    for week, label in (events or {}).items():
        fig.add_vrect(x0=week - pd.Timedelta(days=3.5), x1=week + pd.Timedelta(days=3.5), row="all", col=1, fillcolor=EVENT_BAND,
                      opacity=0.5, line_width=0, layer="below")
        fig.add_annotation(
            x=week, y=1, xref="x", yref="paper", yanchor="top", showarrow=False, text="★", hovertext=label, bgcolor=SURFACE,
            font=dict(family=FONT, size=11, color=INK_SECONDARY),
        )
    _layout(
        fig, 480, margin=dict(l=72, r=16, t=40, b=40), bargap=0.25,
        legend=dict(orientation="h", x=0, y=1.08, yanchor="bottom", font=dict(color=INK)), hovermode="x unified",
    )
    fig.update_xaxes(**_axis(), row=1, col=1)
    fig.update_xaxes(**_axis(hoverformat="%b %d, %Y"), row=2, col=1)
    fig.update_yaxes(**_axis(title=dict(text="Posts a week", font=dict(color=INK_SECONDARY)), gridcolor=GRIDLINE, showgrid=True,
                             rangemode="tozero"), row=1, col=1)
    fig.update_yaxes(**_axis(title=dict(text="Net tone (points)", font=dict(color=INK_SECONDARY)), gridcolor=GRIDLINE, showgrid=True,
                             zeroline=True, zerolinecolor=MUTED, zerolinewidth=1), row=2, col=1)
    return fig


def activity_chart(monthly: pd.DataFrame) -> go.Figure:
    """Posts and comments a month in each prediction-market community."""
    fig = go.Figure()
    for sub, (colour, symbol) in COMMUNITY_STYLES.items():
        rows = monthly[monthly["subreddit"] == sub]
        fig.add_trace(go.Scatter(
            x=rows["month"], y=rows["posts"] + rows["comments"], mode="lines+markers", name=SUB_LABELS[sub],
            line=dict(color=colour, width=2), marker=dict(symbol=symbol, size=8, color=colour, line=dict(width=1.5, color=SURFACE)),
            hovertext=[f"<b>{SUB_LABELS[sub]}, {r.month:%B %Y}</b><br>{r.posts:,} posts and {r.comments:,} comments" for r in rows.itertuples()],
            hoverinfo="text",
        ))
    _layout(
        fig, 340, margin=dict(l=72, r=16, t=40, b=40),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK)),
        xaxis=_axis(hoverformat="%b %Y"),
        yaxis=_axis(title=dict(text="Posts and comments a month", font=dict(color=INK_SECONDARY)), gridcolor=GRIDLINE, showgrid=True,
                    rangemode="tozero", tickformat=","),
    )
    return fig


def community_tone_chart(monthly: pd.DataFrame) -> go.Figure:
    """Net tone a month in each prediction-market community, with its luck range. Months with few items are left out."""
    fig = go.Figure()
    for sub, (colour, symbol) in COMMUNITY_STYLES.items():
        rows = monthly[(monthly["subreddit"] == sub) & monthly["enough"]]
        fig.add_trace(go.Scatter(
            x=rows["month"], y=rows["net_tone"], mode="lines+markers", name=SUB_LABELS[sub],
            line=dict(color=colour, width=2), marker=dict(symbol=symbol, size=8, color=colour, line=dict(width=1.5, color=SURFACE)),
            hovertext=[
                f"<b>{SUB_LABELS[sub]}, {r.month:%B %Y}</b><br>Net tone {r.net_tone:+.1f} points<br>"
                f"{r.positive_pct:.0f}% positive, {r.negative_pct:.0f}% negative<br>{r.scored:,} items scored"
                for r in rows.itertuples()
            ],
            hoverinfo="text",
        ))
    _layout(
        fig, 340, margin=dict(l=72, r=16, t=40, b=40),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK)),
        xaxis=_axis(hoverformat="%b %Y"),
        yaxis=_axis(title=dict(text="Net tone (points)", font=dict(color=INK_SECONDARY)), gridcolor=GRIDLINE, showgrid=True,
                    zeroline=True, zerolinecolor=MUTED, zerolinewidth=1),
    )
    return fig


def overlay_chart(table: pd.DataFrame, topic: str, segment: str, platform: str = "Polymarket") -> go.Figure:
    """Reddit posts on a topic and a platform's trading in its segment, each as an index (100 = the average of the months shown)."""
    fig = go.Figure()
    series = [
        ("reddit_index", f"Reddit posts on {topic}", YOURS, "circle", lambda r: f"{r.reddit_posts_per_week:,.0f} posts a week"),
        ("polymarket_index", f"{platform} trading, all {segment} markets", PUBLIC, "diamond", lambda r: f"${r.polymarket_usd_per_week / 1e6:,.1f} million traded a week"),
    ]
    for column, name, colour, symbol, say in series:
        fig.add_trace(go.Scatter(
            x=table["month"], y=table[column], mode="lines+markers", name=name, line=dict(color=colour, width=2),
            marker=dict(symbol=symbol, size=8, color=colour, line=dict(width=1.5, color=SURFACE)),
            hovertext=[f"<b>{name}, {r.month:%B %Y}</b><br>{say(r)}<br>Index {getattr(r, column):.0f}" for r in table.itertuples()],
            hoverinfo="text",
        ))
    _layout(
        fig, 340, margin=dict(l=72, r=16, t=40, b=40),
        legend=dict(orientation="h", x=0, y=1.02, yanchor="bottom", font=dict(color=INK)),
        xaxis=_axis(hoverformat="%b %Y", tickformat="%b %Y", dtick="M1"),
        yaxis=_axis(title=dict(text="Index (100 = average of the months shown)", font=dict(color=INK_SECONDARY)), gridcolor=GRIDLINE,
                    showgrid=True, rangemode="tozero"),
    )
    return fig