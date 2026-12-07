"""The Reddit Sentiment tool: what Reddit's sports, politics, money and prediction-market communities talk about, and how
positive or negative their wording is, week by week. The numbers come from the tables scripts/build_sentiment.py wrote."""
import pandas as pd
import streamlit as st

import sentiment
import report_files
import sentiment_essay
import sentiment_notes
from reddit_topics import TOPIC_NAMES
from sentiment import KINDS, MIN_ITEMS, SUB_LABELS
from sentiment_charts import activity_chart, community_tone_chart, overlay_chart, ranking_chart, timeline_chart

DISCLAIMER = (
    "Tally describes Reddit conversation that already happened. It is not investment, trading, legal or tax advice, "
    "and it does not recommend any trade. How positive or negative people were on Reddit is not a forecast of any "
    "market or result. Tally is a class prototype and is not affiliated with Reddit. The posts and comments come from "
    "the public Arctic Shift archive of Reddit; no usernames are kept."
)
TABS = ["Topics this week", "One topic over time", "Prediction-market communities", "How it works"]
CHART_CONFIG = {"displayModeBar": False}
HANDCHECK_FILE = sentiment.DATA / "sentiment_handcheck.csv"


@st.cache_data
def load_polymarket_monthly() -> pd.DataFrame:
    return pd.read_csv(sentiment.DATA / "polymarket_monthly.csv")


@st.cache_data
def load_tables() -> tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame, pd.DataFrame]:
    return sentiment.read_tables()


@st.cache_data
def load_community_posts() -> tuple[pd.DataFrame | None, pd.DataFrame | None]:
    return sentiment.read_community_posts()


@st.cache_data
def load_digest() -> tuple[pd.DataFrame, pd.DataFrame]:
    return sentiment.read_digest()


def report_menu(label: str, report: str, file_stem: str, key: str) -> None:
    """One button that opens a menu of file types for a detailed report; the file is only made when a type is chosen."""
    with st.popover(label):
        st.caption("Choose a file type:")
        for kind, (name, extension, mime) in report_files.FORMATS.items():
            st.download_button(
                name, data=lambda kind=kind: report_files.as_bytes(kind, report), file_name=f"{file_stem}.{extension}",
                mime=mime, key=f"{key}_{kind}", width="stretch",
            )
        st.caption(report_files.GOOGLE_NOTE)


def weeks_of(totals: pd.DataFrame, window: sentiment.Window, subs: list[str]) -> list[pd.Timestamp]:
    rows = sentiment.in_window(totals[totals["subreddit"].isin(subs)], window)
    return sorted(pd.to_datetime(rows["week"].unique()))


def markdown(text: str) -> str:
    return text.replace("$", "\\$")


def table_cell(text: str) -> str:
    """A table cell for st.table, which reads markdown: a lone dash would turn into a bullet, so an empty cell says n/a."""
    return "n/a" if text == "-" else markdown(text)


def blank_unless(values: pd.Series, enough: pd.Series, pattern: str = "{:.1f}") -> pd.Series:
    """Numbers as text, with a dash where a topic has too few items for a tone."""
    return pd.Series([pattern.format(v) if ok else "-" for v, ok in zip(values, enough)], index=values.index)


def day(week: pd.Timestamp) -> str:
    return f"{week:%b} {week.day}, {week.year}"


def names_of(events: list[sentiment.Event]) -> str:
    return " / ".join(event.name for event in events)


def week_label(window: sentiment.Window):
    """How a week is written on a slider: its date, with a star and the event if something important happened in it."""
    marked = sentiment.event_weeks(window)
    return lambda week: day(week) + (f"  ★ {names_of(marked[week])}" if week in marked else "")


def mark_important_week(window: sentiment.Window, week: pd.Timestamp) -> None:
    events = sentiment.event_weeks(window).get(week)
    if events:
        st.info("★ **An important week.** " + " ".join(f"{e.name} ({e.day:%b} {e.day.day}, {e.day.year}), part of the {e.context}." for e in events))


def month_boxes(prefix: str, years: list[int], first: pd.Timestamp, last: pd.Timestamp) -> tuple[int, int, int, int]:
    """Four boxes, like a date of birth: start month, start year, end month, end year. Returns them as numbers."""
    boxes = st.columns(4)
    start_month = boxes[0].selectbox("Start month", sentiment.MONTHS, index=first.month - 1, key=f"{prefix}_start_month")
    start_year = boxes[1].selectbox("Start year", years, index=years.index(first.year), key=f"{prefix}_start_year")
    end_month = boxes[2].selectbox("End month", sentiment.MONTHS, index=last.month - 1, key=f"{prefix}_end_month")
    end_year = boxes[3].selectbox("End year", years, index=years.index(last.year), key=f"{prefix}_end_year")
    return start_year, sentiment.MONTHS.index(start_month) + 1, end_year, sentiment.MONTHS.index(end_month) + 1


def long_day(day: pd.Timestamp) -> str:
    return f"{day:%B} {day.day}, {day.year}"


def important_moments(events: list[sentiment.Event], heading: str) -> None:
    if events:
        st.markdown(
            f"**{heading}** " + "  ".join(f":orange-badge[★ {e.name}, {e.day:%b} {e.day.day}, {e.day.year}]" for e in events)
        )


def choose_window(prefix: str = "sent", slider: bool = True) -> sentiment.Window | None:
    """The time window, as four boxes. None if the end comes before the start. `slider` says whether a week slider follows."""
    runs = sentiment.coverage()
    first, last = runs[0]
    years = sorted({day.year for run in runs for day in run} | {sentiment.PM_WINDOW.first.year, sentiment.PM_WINDOW.after_last.year})
    st.markdown("**Time window**")
    window = sentiment.make_window(*month_boxes(prefix, years, first, last))
    if window is None:
        st.error("The end month comes before the start month. Pick an end month that is the same as or later than the start.")
        return None
    spans = " and ".join(f"{long_day(a)} to {long_day(b + pd.Timedelta(days=6))}" for a, b in runs)
    pm_last = pd.Timestamp(sentiment.PM_WINDOW.after_last) - pd.Timedelta(days=1)
    st.caption(
        f"Reddit's large communities were read in full for {spans}; r/Kalshi, r/Polymarket and r/PredictionMarkets for "
        f"{long_day(pd.Timestamp(sentiment.PM_WINDOW.first))} to {long_day(pm_last)}."
        + (" The slider starts at the first week that begins in the start month." if slider else "")
        + " Weeks outside those stretches have nothing to show."
    )
    important_moments(sentiment.events_in(window), "Important moments in this window:")
    return window

def topics_this_week(weekly: pd.DataFrame, totals: pd.DataFrame, window: sentiment.Window, subs: list[str], kind_name: str) -> None:
    kinds = KINDS[kind_name]
    weeks = weeks_of(totals, window, subs)
    if not weeks:
        st.info("Nothing in the chosen communities in this window.")
        return
    week = st.select_slider("Week starting (Monday)", options=weeks, value=weeks[0], format_func=week_label(window), key="sent_week")
    mark_important_week(window, week)
    # A community counts in a week only if it was read in full that week (the large ones stop before the last part-week).
    read = sentiment.in_window(totals[totals["subreddit"].isin(subs)], window)
    subs = [sub for sub in subs if sub in set(read.loc[read["week"] == week, "subreddit"])]
    rows = sentiment.ranking(weekly, totals, week, subs, kinds)
    everything = sentiment.everything_in_week(totals, week, subs, kinds)
    st.caption(
        f"Each topic is every post and comment in the chosen communities about it that week, found from the words used and from "
        f"the community it was written in. Topics are listed by how many posts there were. A topic with fewer than {MIN_ITEMS} "
        "scored items is left without a tone. The dashed line is the net tone of everything written that week, whatever the topic."
    )
    if rows.empty:
        st.info("Nothing in the chosen communities that week.")
        return
    st.plotly_chart(ranking_chart(rows, everything), theme=None, width="stretch", config=CHART_CONFIG)
    community_posts = load_community_posts()[0]
    # Only this week and the one before are needed, so the notes work on small slices of the tables.
    small_weekly = weekly[weekly["week"].isin([week, week - pd.Timedelta(days=7)])]
    small_totals = totals[totals["week"].isin([week, week - pd.Timedelta(days=7)])]
    communities = sentiment_notes.ordered_communities(small_weekly, small_totals, week, subs, kinds)
    st.markdown("#### What each community is talking about")
    st.caption("Notes for the week and communities chosen above. They change when you move the slider or change the communities.")
    headline = sentiment_notes.week_headline(small_weekly, small_totals, week, subs, kinds)
    if headline:
        st.markdown(markdown(headline))
    table = sentiment_notes.week_table(community_posts, week, communities)
    if len(table):
        st.table(table.map(table_cell))
    report = sentiment_essay.week_report(
        small_weekly, small_totals, week, subs, kind_name, kinds, sentiment.event_weeks(window).get(week, []), communities, load_digest(),
    )
    report_menu("Download a detailed report of this week", report, f"tally_reddit_week_{week:%Y-%m-%d}", "sent_week_report")
    shown = pd.DataFrame({
        "Topic": rows["topic"], "Posts": rows["posts"], "Posts the week before": rows["posts_before"],
        "Posts per 1,000": rows["posts_per_1000"], "Items scored": rows["scored"],
        "Net tone (points)": blank_unless(rows["net_tone"], rows["enough"], "{:+.1f}"),
        "Luck range (+/- points)": blank_unless(rows["margin"], rows["enough"]),
        "Positive (%)": blank_unless(rows["positive_pct"], rows["enough"]), "Negative (%)": blank_unless(rows["negative_pct"], rows["enough"]),
    })
    st.markdown(markdown(sentiment.week_in_words(rows, everything, week)))
    # Whole numbers with commas for the counts; the tone columns are text so a topic with too few items shows a dash.
    st.dataframe(
        shown, hide_index=True, width="stretch",
        column_config={name: st.column_config.NumberColumn(format="localized") for name in ("Posts", "Posts the week before", "Items scored")}
        | {"Posts per 1,000": st.column_config.NumberColumn(format="%.1f")},
    )
    st.download_button(
        "Download this table (CSV)", shown.to_csv(index=False).encode(), file_name=f"tally_reddit_topics_{week:%Y-%m-%d}.csv",
        mime="text/csv",
    )
    st.caption(
        "Posts are every post in the chosen communities that week. The tone comes from a random sample of posts and comments "
        "(about 5% in the large communities) scored by a language model, so Items scored is the sample size, not the number written. "
        "Posts per 1,000 is the topic's share of all posts that week."
    )


def one_topic_over_time(weekly: pd.DataFrame, totals: pd.DataFrame, top: pd.DataFrame, window: sentiment.Window,
                        subs: list[str], kinds: list[str]) -> None:
    topics = [topic for topic in sentiment.topics_in(sentiment.in_window(weekly, window)) if topic in TOPIC_NAMES]
    left, right = st.columns([2, 1])
    topic = left.selectbox("Topic", topics, key="sent_topic")
    show_all = right.checkbox("Also show the tone of everything written", value=True, key="sent_all")
    series = sentiment.weekly_series(weekly, totals, topic, subs, kinds, window)
    if series["items"].sum() == 0:
        st.info("Nothing about this topic in the chosen communities in this window.")
        return
    st.caption(
        "Top: posts a week on this topic. Bottom: the net tone of its posts and comments, with the band chance alone could move it. "
        "Shaded weeks marked ★ are the important moments listed under the time window (point at a star for its name). "
        f"(weeks with fewer than {MIN_ITEMS} items are left blank). Point at the chart for the numbers."
    )
    events = {week: names_of(found) for week, found in sentiment.event_weeks(window).items()}
    st.plotly_chart(timeline_chart(series, topic, show_all, events), theme=None, width="stretch", config=CHART_CONFIG)
    st.markdown(markdown(sentiment.topic_in_words(series, topic)))
    numbers = series[["week", "posts", "items", "scored", "net_tone", "margin", "enough"]].rename(columns={
        "items": "items_written", "scored": "items_scored", "net_tone": "net_tone_points", "margin": "luck_range_points"})
    st.download_button(
        "Download these weekly numbers (CSV)", numbers.to_csv(index=False).encode(), file_name="tally_reddit_" + topic.replace(" ", "_") + ".csv",
        mime="text/csv", key="sent_download_series",
    )

    weeks = list(series.loc[series["posts"] > 0, "week"])
    if not weeks:
        return
    week = st.select_slider("See the top posts of a week", options=weeks, value=series.loc[series["posts"].idxmax(), "week"], format_func=week_label(window), key="sent_top_week")
    mark_important_week(window, week)
    rows = top[(top["week"] == week) & (top["topic"] == topic)].sort_values("score", ascending=False)
    st.caption("The highest-scored posts that week on this topic, in all the communities Tally reads (not only the chosen ones).")
    st.dataframe(
        pd.DataFrame({
            "Community": rows["subreddit"].map(lambda sub: SUB_LABELS.get(sub, sub)), "Post": rows["title"], "Score": rows["score"],
            "Comments": rows["comments"], "Wording (word list)": rows["tone"].map(
                lambda t: "positive" if t >= 0.05 else "negative" if t <= -0.05 else "neutral"),
            "Link": rows["post_id"].map(lambda post_id: f"https://www.reddit.com/comments/{post_id}"),
        }),
        hide_index=True, width="stretch",
        column_config={
            "Link": st.column_config.LinkColumn("Link", display_text="Open on Reddit"),
            "Score": st.column_config.NumberColumn(format="localized"),
            "Comments": st.column_config.NumberColumn(format="localized"),
        },
    )
    overlay = sentiment.polymarket_overlay(weekly, topic, subs, window, load_polymarket_monthly())
    if overlay is not None:
        segment = sentiment.TOPIC_SEGMENT[topic]
        st.markdown("#### Next to Polymarket trading")
        st.caption(
            f"Reddit posts on this topic a week, and money traded a week on all Polymarket {segment} markets (not only this topic), by month. "
            "Each is shown as an index, 100 being its own average over the months shown, so the shapes can be compared. "
            "Two lines moving together does not mean one causes the other, and the Polymarket data ends in January 2026."
        )
        st.plotly_chart(overlay_chart(overlay, topic, segment), theme=None, width="stretch", config=CHART_CONFIG)


def prediction_market_communities(communities: pd.DataFrame) -> None:
    all_months = sentiment.monthly_by_community(communities)
    if all_months.empty:
        st.info("No data for the prediction-market communities yet.")
        return
    first, last = all_months["month"].min(), all_months["month"].max()
    st.caption(
        "The communities for traders on Kalshi, Polymarket and prediction markets in general. Unlike the large communities, "
        "every post and every comment in these is read, so the counts are complete. r/Polymarket was almost silent until "
        "February 2026, so its early months are left out of the tone chart. This tab has its own time window, in months."
    )
    st.markdown("**Time window**")
    start_year, start_month, end_year, end_month = month_boxes("pm", sorted({first.year, last.year}), first, last)
    start, end = pd.Timestamp(start_year, start_month, 1), pd.Timestamp(end_year, end_month, 1)
    if end < start:
        st.error("The end month comes before the start month. Pick an end month that is the same as or later than the start.")
        return
    monthly = sentiment_notes.in_months(all_months, start, end)
    if monthly.empty:
        st.info(f"Nothing in these communities between {sentiment_notes.span_text(start, end)}. They were read from {first:%B %Y} to {last:%B %Y}.")
        return
    st.caption(f"Read in full from {first:%B %Y} to {last:%B %Y}. Everything below, the notes and the reports included, follows the months chosen.")
    events = [e for e in sentiment.EVENTS if start <= pd.Timestamp(e.day.replace(day=1)) <= end]
    important_moments(events, "Important moments in these months:")

    def show(table: pd.DataFrame, headline: str = "") -> None:
        if headline:
            st.markdown(markdown(headline))
        if len(table):
            st.table(table.map(table_cell))

    st.markdown("#### How much they write")
    st.plotly_chart(activity_chart(monthly), theme=None, width="stretch", config=CHART_CONFIG)
    show(sentiment_notes.activity_table(all_months, communities, start, end), sentiment_notes.activity_headline(all_months, start, end))
    report_menu(
        "Download a detailed report on how much they write",
        sentiment_essay.pm_report("activity", all_months, communities, start, end, events, load_digest()),
        f"tally_prediction_market_activity_{start:%Y-%m}_to_{end:%Y-%m}", "pm_report_activity",
    )
    st.markdown("#### How positive or negative they are")
    st.caption(
        f"Net tone of everything written in the community that month: the share of positive items minus the share of negative "
        f"ones. Months with fewer than {MIN_ITEMS} scored items are left out."
    )
    st.plotly_chart(community_tone_chart(monthly), theme=None, width="stretch", config=CHART_CONFIG)
    show(sentiment_notes.tone_table(all_months, communities, start, end))
    report_menu(
        "Download a detailed report on how positive or negative they are",
        sentiment_essay.pm_report("tone", all_months, communities, start, end, events, load_digest()),
        f"tally_prediction_market_tone_{start:%Y-%m}_to_{end:%Y-%m}", "pm_report_tone",
    )
    st.markdown("#### What they write about")
    shares = sentiment.topic_shares(communities)
    shares = shares[(shares.index >= start) & (shares.index <= end)]
    st.caption(
        "The share of everything written in the three communities that month that is about each topic. An item can be about "
        "more than one topic, so the columns do not add up to 100%. Items about none of these topics are not counted in any column."
    )
    table = shares.reset_index().rename(columns={"month": "Month"})
    table["Month"] = table["Month"].dt.strftime("%b %Y")
    st.dataframe(
        table, hide_index=True, width="stretch",
        column_config={name: st.column_config.NumberColumn(format="%.1f%%") for name in table.columns[1:]},
    )

def how_it_works(weekly: pd.DataFrame, totals: pd.DataFrame) -> None:
    posts = int(totals.loc[totals["kind"] == "post", "items"].sum())
    comments = int(totals.loc[totals["kind"] == "comment", "items"].sum())
    st.markdown(
        f"""
**What is read.** {posts:,} posts and {comments:,} comments from Reddit's public archive (Arctic Shift), with no usernames.
For the large communities (r/politics, r/Conservative, r/nfl, r/nba, r/CFB, r/baseball, r/sportsbook, r/sportsbetting,
r/wallstreetbets, r/Economics, r/Bitcoin) there are two stretches with full coverage: July to December 2024 (the 2024 US election) and
August 2025 to February 2026 (the 2025 NFL season). The time-window boxes choose any months in them; weeks marked ★ are important moments in those two stories, such as Election Day and the Super Bowl. Every post is counted; comments are a sample of
up to 300 a day in each community, spread over the day. For r/Kalshi, r/Polymarket and r/PredictionMarkets, every post and
every comment from August 2025 on is read. Posts and comments removed by moderators or deleted, and bot and moderator
comments, are left out.

**Topics.** Each post or comment is given a topic from its words (for example *Chiefs* or *Super Bowl* for the NFL, *Fed* or
*inflation* for the economy), and from the community it is in (everything in r/nfl is about the NFL). A comment also takes the
topic of the post it replies under. One item can have several topics. Sports topics are looked for only in sports communities,
and politics, economy and crypto topics only elsewhere, so the word *Patriots* in r/Conservative is not a football post.

**Tone.** A language model trained on social-media text (cardiffnlp's twitter-roberta-base-sentiment) reads each item and calls it
positive, negative or neutral. It is slow on a laptop, so it reads a random sample: about 5% of the items in each large community
and 20% of those in the prediction-market communities, drawn the same way everywhere so that the sample stands for the whole.
(Counts of posts are of every post; only the tone comes from the sample.) **Net tone** is the share of positive items minus the share
of negative items, in percentage points. It measures how positive the *wording* is. It does not say who the writers think will win:
a post that says *the Eagles got robbed* is negative whether it comes from a fan of the winning or the losing side.
**Luck range.** The line or band on each tone is how far chance alone could move it, 9 times in 10, treating every item as an
independent draw. Comments in one thread are alike, so the real range is wider. A week of a topic with fewer than {MIN_ITEMS} items
is not given a tone at all.

**Comparing tones.** How positive the wording is differs a lot between communities and topics: political talk is usually
much more negative than sports talk, so a lower number for politics does not mean politics went worse than sports. Compare a topic with its own
earlier weeks, or with the dashed line for everything written, not one topic with another.
"""
    )
    check = pd.read_csv(HANDCHECK_FILE) if HANDCHECK_FILE.exists() else None
    if check is not None and len(check):
        def result(column: str) -> tuple[float, int, int]:
            clear = check[check["by_hand"] != "neutral"]
            wrong = ((clear[column] != "neutral") & (clear[column] != clear["by_hand"])).sum()
            return 100 * (check[column] == check["by_hand"]).mean(), int(wrong), len(clear)

        model_agree, model_wrong, clear_items = result("tally")
        word_agree, word_wrong, _ = result("vader")
        called, by_hand = check["tally"].value_counts(), check["by_hand"].value_counts()
        st.markdown(
            f"**How accurate the tone is.** {len(check)} items picked at random were read by hand and labelled positive, negative or "
            f"neutral. The language model's label matched in {model_agree:.0f}% of them (guessing would match about a third). Of the "
            f"{clear_items} that were clearly positive or negative by hand, it had the opposite sign for {model_wrong}. For comparison, the "
            f"simpler word-list method Tally started with matched {word_agree:.0f}% and had the opposite sign for {word_wrong}. The model called "
            f"{called.get('positive', 0)} positive and {called.get('negative', 0)} negative; by hand it was {by_hand.get('positive', 0)} and "
            f"{by_hand.get('negative', 0)}, so it errs mostly by calling a mildly worded item neutral. The reading was done by the AI "
            "assistant that helped build Tally, so treat it as a sanity check, not a study; even 150 items leaves a margin of about "
            "plus or minus 7 points on the match rate. Sarcasm and jokes are still sometimes missed, so a single item can be wrong; the "
            "weekly figures average many items, where errors that do not lean one way mostly cancel."
        )
    st.markdown(
        """
**Limits.** Reddit is not the market: its users are a small, self-selected group. The stretches read are fixed, so this is a look back, not
a live feed. The topic rules are keyword lists and some posts will be put in the wrong topic or none. Posts whose text was
removed are scored on their title alone. A topic-week with few posts has few scored items, so many small topics show no tone. Nothing here says what will happen next.
"""
    )


def show_sentiment() -> None:
    st.subheader("Reddit Sentiment")
    st.write(
        "What Reddit's sports, politics, money and prediction-market communities talked about, and how positive or negative the "
        "wording was, week by week. Pick a start and end month and the communities to read, then look at the topics of a week, one "
        "topic over time, or the prediction-market communities themselves."
    )
    weekly, totals, top, communities = load_tables()
    window = choose_window()
    available = sentiment.subs_in(totals, window) if window else []
    subs = st.multiselect(
        "Communities to read", available, default=available, format_func=SUB_LABELS.get,
        key=f"sent_subs_{window.first}_{window.after_last}" if window else "sent_subs_none",
    )
    kind_name = st.radio("Tone of", list(KINDS), horizontal=True, key="sent_kinds")
    kinds = KINDS[kind_name]

    this_week_tab, over_time_tab, communities_tab, method_tab = st.tabs(TABS)
    with this_week_tab:
        if window and subs:
            topics_this_week(weekly, totals, window, subs, kind_name)
        else:
            st.info("Choose a time window with data and at least one community.")
    with over_time_tab:
        if window and subs:
            one_topic_over_time(weekly, totals, top, window, subs, kinds)
        else:
            st.info("Choose a time window with data and at least one community.")
    with communities_tab:
        st.caption("This tab does not use the window or community choices above; it has its own months.")
        prediction_market_communities(communities)
    with method_tab:
        how_it_works(weekly, totals)
    st.divider()
    st.caption(DISCLAIMER.replace("$", "\\$"))

