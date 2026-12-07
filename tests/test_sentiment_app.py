"""The Reddit Sentiment page, run without a browser on the real tables in data/, and checks on those tables."""
from pathlib import Path

import pandas as pd
import pytest
from streamlit.testing.v1 import AppTest

import sentiment
import sentiment_essay
import sentiment_notes
from reddit_topics import ALL_SUBS, TOPIC_NAMES

APP = str(Path(__file__).parent.parent / "app.py")
WEEKLY, TOTALS, TOP, COMMUNITIES = sentiment.read_tables()


def open_sentiment():
    app = AppTest.from_file(APP, default_timeout=120).run()
    assert not app.exception
    app.segmented_control(key="tool").set_value("Reddit Sentiment").run()
    assert not app.exception
    return app


def test_the_edge_audit_is_the_second_tool_and_the_reddit_page_is_not_shown_with_it():
    app = AppTest.from_file(APP, default_timeout=120).run()
    assert app.segmented_control(key="tool").options == ["Home", "Edge Audit", "Reddit Sentiment", "Market Information", "Rule Lab"]
    app.segmented_control(key="tool").set_value("Edge Audit").run()
    assert [h.value for h in app.subheader] == ["1. Choose a trade history"]
    assert len(app.tabs) == 0


def test_a_tool_link_opens_on_the_reddit_page():
    app = AppTest.from_file(APP, default_timeout=120)
    app.query_params["tool"] = "sentiment"
    app.run()
    assert not app.exception
    assert app.subheader[0].value == "Reddit Sentiment"


def test_the_reddit_page_has_its_choices_and_tabs():
    app = open_sentiment()
    assert [tab.label for tab in app.tabs] == ["Topics this week", "One topic over time", "Prediction-market communities", "How it works"]
    assert [r.label for r in app.radio] == ["Tone of"]
    assert [s.label for s in app.selectbox[:4]] == ["Start month", "Start year", "End month", "End year"]   # the window, like a date of birth
    assert [s.value for s in app.selectbox[:4]] == ["July", 2024, "December", 2024]
    assert app.select_slider(key="sent_week").value == pd.Timestamp("2024-07-01")      # starts at the first week of the start month
    assert app.multiselect[0].label == "Communities to read"
    assert "not investment, trading, legal or tax advice" in app.caption[-1].value


def test_the_topics_table_matches_the_counts_in_the_data():
    app = open_sentiment()
    week = pd.Timestamp("2024-11-04")                      # the week of the election
    app.select_slider(key="sent_week").set_value(week).run()
    assert not app.exception
    table = app.dataframe[0].value
    subs = sentiment.subs_in(TOTALS, sentiment.WINDOWS["election"])
    posts = WEEKLY[(WEEKLY["week"] == week) & (WEEKLY["kind"] == "post") & WEEKLY["subreddit"].isin(subs)].groupby("topic")["items"].sum()
    assert dict(zip(table["Topic"], table["Posts"])) == {topic: int(n) for topic, n in posts.items() if n > 0}
    both = WEEKLY[(WEEKLY["week"] == week) & WEEKLY["subreddit"].isin(subs)].groupby("topic")[["scored", "m_pos", "m_neg"]].sum()
    president = table.set_index("Topic").loc["President and elections"]
    expected = both.loc["President and elections"]
    assert president["Items scored"] == expected["scored"]
    assert float(president["Net tone (points)"]) == pytest.approx(100 * (expected["m_pos"] - expected["m_neg"]) / expected["scored"], abs=0.05)
    assert list(table["Posts"]) == sorted(table["Posts"], reverse=True)         # most posts first
    assert any("most posts was **" in m.value for m in app.markdown)           # the plain-words read

def test_a_topic_with_too_few_items_has_no_tone():
    app = open_sentiment()
    app.multiselect[0].set_value(["Bitcoin"]).run()
    assert not app.exception
    table = app.dataframe[0].value
    thin = table[table["Items scored"] < sentiment.MIN_ITEMS]
    assert (thin["Net tone (points)"] == "-").all()                  # a dash, not a number
    assert (table[table["Items scored"] >= sentiment.MIN_ITEMS]["Net tone (points)"] != "-").all()


def test_choosing_no_community_asks_for_one():
    app = open_sentiment()
    app.multiselect[0].set_value([]).run()
    assert not app.exception
    assert sum("at least one community" in info.value for info in app.info) == 2


def set_window(app, start_month, start_year, end_month, end_year):
    app.selectbox(key="sent_start_year").set_value(start_year)
    app.selectbox(key="sent_end_year").set_value(end_year)
    app.selectbox(key="sent_start_month").set_value(start_month)
    app.selectbox(key="sent_end_month").set_value(end_month).run()
    assert not app.exception


def test_the_other_window_shows_its_own_weeks():
    app = open_sentiment()
    set_window(app, "August", 2025, "February", 2026)
    weeks = app.select_slider(key="sent_week").options
    assert weeks[0].startswith("Aug 4, 2025") and weeks[-1].startswith("Feb 23, 2026")


def test_the_slider_starts_at_the_first_week_of_the_start_month_and_ends_in_the_end_month():
    app = open_sentiment()
    set_window(app, "September", 2024, "October", 2024)
    weeks = app.select_slider(key="sent_week").options
    assert weeks[0].startswith("Sep 2, 2024") and weeks[-1].startswith("Oct 28, 2024")
    assert app.select_slider(key="sent_week").value == pd.Timestamp("2024-09-02")


def test_important_weeks_are_starred_and_explained():
    app = open_sentiment()
    set_window(app, "November", 2024, "December", 2024)
    week = next(w for w in app.select_slider(key="sent_week").options if w.startswith("Nov 4, 2024"))
    assert "★ Election Day" in week
    assert any("Important moments in this window" in m.value and "Election Day" in m.value for m in app.markdown)
    app.select_slider(key="sent_week").set_value(pd.Timestamp("2024-11-04")).run()
    assert not app.exception
    assert any("An important week" in info.value and "Nov 5, 2024" in info.value for info in app.info)
    app.select_slider(key="sent_week").set_value(pd.Timestamp("2024-12-02")).run()
    assert not any("An important week" in info.value for info in app.info)


def test_a_window_that_ends_before_it_starts_asks_for_another():
    app = open_sentiment()
    set_window(app, "December", 2024, "July", 2024)
    assert any("end month comes before the start" in e.value for e in app.error)
    assert len(app.select_slider) == 0


def test_a_window_with_no_reddit_data_says_so():
    app = open_sentiment()
    set_window(app, "January", 2025, "June", 2025)
    assert any("Nothing in the chosen communities" in i.value or "Choose a time window" in i.value for i in app.info)


def test_the_window_maths():
    from datetime import date
    window = sentiment.make_window(2025, 8, 2026, 2)
    assert (window.first, window.after_last) == (date(2025, 8, 4), date(2026, 3, 2))
    assert sentiment.make_window(2024, 12, 2024, 7) is None
    assert sentiment.make_window(2024, 12, 2024, 12).after_last == date(2025, 1, 6)
    runs = sentiment.coverage()
    assert [(a.date(), b.date()) for a, b in runs] == [(date(2024, 7, 1), date(2024, 12, 23)), (date(2025, 8, 4), date(2026, 2, 16))]
    marked = sentiment.event_weeks(sentiment.make_window(2024, 7, 2024, 12))
    assert [e.name for e in marked[pd.Timestamp("2024-11-04")]] == ["Election Day"]
    assert all(week.weekday() == 0 for week in marked)


def test_one_topic_over_time_draws_a_chart_and_lists_top_posts():
    app = open_sentiment()
    set_window(app, "August", 2025, "February", 2026)
    for topic in ("NFL", "President and elections", "Bitcoin and crypto"):
        app.selectbox(key="sent_topic").set_value(topic).run()
        assert not app.exception
    posts = [d.value for d in app.dataframe if "Community" in d.value.columns]
    assert posts and 1 <= len(posts[0]) <= 3
    assert list(posts[0]["Score"]) == sorted(posts[0]["Score"], reverse=True)      # highest score first
    assert set(posts[0]["Wording (word list)"]) <= {"positive", "negative", "neutral"}
    assert all(link.startswith("https://www.reddit.com/comments/") for link in posts[0]["Link"])


def test_the_posts_only_choice_counts_only_posts():
    app = open_sentiment()
    app.radio(key="sent_kinds").set_value("Posts only").run()
    assert not app.exception
    table = app.dataframe[0].value
    assert (table["Items scored"] <= table["Posts"]).all()              # a sample of the posts


def test_prediction_market_communities_cover_every_month():
    app = open_sentiment()
    assert not app.exception
    shares = [d.value for d in app.dataframe if "Month" in d.value.columns][0]
    assert list(shares["Month"])[0] == "Aug 2025" and list(shares["Month"])[-1] == "Nov 2026" and len(shares) == 16
    assert "Prediction markets" not in shares.columns


def test_how_it_works_reports_the_hand_check_and_the_limits():
    app = open_sentiment()
    text = " ".join(m.value for m in app.markdown)
    assert "How accurate the tone is" in text and "50 items picked at random" in text
    assert "Net tone" in text and "Luck range" in text and "Limits" in text


# ---- the tables themselves ----

def test_tables_hold_counts_only_and_no_usernames():
    for table in (WEEKLY, TOTALS, TOP, COMMUNITIES):
        assert not any(word in column for column in table.columns for word in ("author", "user", "name"))
    assert set(WEEKLY["subreddit"]) | set(TOTALS["subreddit"]) | set(COMMUNITIES["subreddit"]) <= ALL_SUBS
    assert set(WEEKLY["topic"]) == set(TOPIC_NAMES)


def test_weeks_start_on_monday_and_positive_plus_negative_never_exceed_items():
    for table in (WEEKLY, TOTALS, TOP):
        assert (table["week"].dt.day_of_week == 0).all()
    for table in (WEEKLY, TOTALS, COMMUNITIES):
        assert (table["positive"] + table["negative"] <= table["items"]).all()
        assert (table["tone_sum"].abs() <= table["items"]).all()
    assert (COMMUNITIES["month"].dt.day == 1).all()


def test_topic_items_never_exceed_what_was_written_unless_an_item_has_several_topics():
    # One topic alone can never hold more items than the community wrote that week.
    keys = ["week", "subreddit", "kind"]
    joined = WEEKLY.merge(TOTALS, on=keys, suffixes=("", "_all"))
    assert (joined["items"] <= joined["items_all"]).all()
    assert len(joined) == len(WEEKLY)                                 # every topic row has a total to compare with


def test_the_windows_hold_whole_weeks_with_every_large_community():
    for window in sentiment.WINDOWS.values():
        assert window.first.weekday() == 0 and window.after_last.weekday() == 0
        weeks = pd.date_range(window.first, window.after_last, freq="W-MON", inclusive="left")
        for sub in sentiment.subs_in(TOTALS, window, prediction_markets=False):
            have = set(sentiment.in_window(TOTALS[(TOTALS["subreddit"] == sub) & (TOTALS["kind"] == "post")], window)["week"])
            assert have == set(weeks), f"{sub} is missing weeks of {window.name}"
        assert len(sentiment.subs_in(TOTALS, window, prediction_markets=False)) == 11


def test_prediction_market_communities_cover_august_2025_to_november_2026():
    months = sorted(set(COMMUNITIES["month"]))
    assert months[0] == pd.Timestamp("2025-08-01") and months[-1] == pd.Timestamp("2026-11-01") and len(months) == 16
    assert {"Kalshi", "Polymarket", "PredictionMarkets"} == set(COMMUNITIES["subreddit"])


def test_top_posts_are_at_most_three_a_week_and_topic_and_clean():
    assert TOP.groupby(["week", "topic"]).size().max() <= 3
    assert not TOP["title"].str.contains("[removed]", regex=False).any()
    assert not TOP["title"].str.contains("�").any()


def test_a_sports_topic_is_set_beside_polymarket_sports_trading_and_a_non_market_topic_is_not():
    app = open_sentiment()
    app.selectbox(key="sent_topic").set_value("NFL").run()
    assert not app.exception
    assert any(m.value == "#### Next to Polymarket trading" for m in app.markdown)
    assert any(b.label == "Download these weekly numbers (CSV)" for b in app.download_button)
    app.selectbox(key="sent_topic").set_value("Prediction markets").run()
    assert not any(m.value == "#### Next to Polymarket trading" for m in app.markdown)


def test_model_tables_cover_a_sample_of_every_large_community():
    scored = TOTALS.groupby("subreddit")[["items", "scored"]].sum()
    share = scored["scored"] / scored["items"]
    assert (share.drop(sentiment.COMMUNITIES) > 0.03).all() and (share.drop(sentiment.COMMUNITIES) < 0.07).all()
    assert (share[["Kalshi", "PredictionMarkets"]] > 0.15).all()
    assert (WEEKLY["m_pos"] + WEEKLY["m_neg"] <= WEEKLY["scored"]).all() and (WEEKLY["scored"] <= WEEKLY["items"]).all()

# ---- the notes and reports under the charts ----

COMMUNITY_POSTS, COMMUNITY_POSTS_MONTHLY = sentiment.read_community_posts()


def week_notes(app):
    """The week table under the topics chart (one row per community) as text, after its heading."""
    assert any(m.value == "#### What each community is talking about" for m in app.markdown)
    table = app.table[0].value
    return "\n".join(f"{name} | " + " | ".join(map(str, row)) for name, row in table.iterrows())


def notes_under(app, heading):
    """The bullets that follow a heading, as one text."""
    markdown = [m.value for m in app.markdown]
    start = markdown.index(heading)
    return markdown[start + 1] if markdown[start + 1].startswith("- ") else markdown[start + 2]


def test_the_prediction_market_communities_can_be_read_with_the_others():
    app = open_sentiment()
    set_window(app, "August", 2025, "February", 2026)
    options = app.multiselect[0].options
    assert {"r/Kalshi", "r/Polymarket", "r/PredictionMarkets"} <= set(options) and len(options) == 14
    assert "Kalshi" in app.multiselect[0].value                              # read by default
    bullets = week_notes(app)
    assert "r/Kalshi |" in bullets and "r/nfl |" in bullets
    app.select_slider(key="sent_week").set_value(pd.Timestamp("2026-02-23")).run()   # a week only the prediction-market communities have
    assert not app.exception
    text = week_notes(app)
    assert "r/Kalshi |" in text and "r/nfl |" not in text


def test_the_week_notes_follow_the_slider_and_the_communities():
    app = open_sentiment()
    app.select_slider(key="sent_week").set_value(pd.Timestamp("2024-11-04")).run()
    election = week_notes(app)
    assert "r/politics |" in election and "President and elections" in election and "Sen. Bernie Sanders" in election
    app.select_slider(key="sent_week").set_value(pd.Timestamp("2024-07-08")).run()
    assert week_notes(app) != election
    app.multiselect[0].set_value(["nfl"]).run()
    only_nfl = week_notes(app)
    assert "r/nfl |" in only_nfl and "r/politics |" not in only_nfl
    assert {"sent_week_report_txt", "sent_week_report_docx", "sent_week_report_pdf", "sent_week_report_gdoc"} <= {b.key for b in app.download_button}


def test_the_week_report_covers_each_community_and_changes_with_the_week():
    week, other = pd.Timestamp("2024-11-04"), pd.Timestamp("2024-09-09")
    window = sentiment.make_window(2024, 7, 2024, 12)
    subs = sentiment.subs_in(TOTALS, window)

    def report(when, chosen=subs):
        small_weekly, small_totals = WEEKLY[WEEKLY["week"].isin([when, when - pd.Timedelta(days=7)])], TOTALS[TOTALS["week"].isin([when, when - pd.Timedelta(days=7)])]
        return sentiment_essay.week_report(small_weekly, small_totals, when, chosen, "Posts and comments",
                                           ["post", "comment"], sentiment.event_weeks(window).get(when, []))

    text = report(week)
    assert "Monday November 4, 2024 to Sunday November 10, 2024" in text and "Election Day" in text
    assert text.index("SYNOPSIS") < text.index("THE COMMUNITIES IN DETAIL")
    synopsis = text.split("SYNOPSIS")[1].split("THE COMMUNITIES IN DETAIL")[0].strip().split("\n\n")
    assert 1 <= len(synopsis) <= 2 and all(len(p) > 200 for p in synopsis)             # one or two real paragraphs up front
    for sub in ("r/politics", "r/Conservative", "r/nfl", "r/Bitcoin"):
        assert f"\n{sub}\n" in text
    assert text.count("Links to the posts and comments discussed above:") == len(subs)  # each section ends with its links
    assert "The post that drew the most attention this week was" in text and "https://www.reddit.com/comments/" in text
    assert "Net tone is the share of positive items" in text and "not advice" in text
    assert report(other) != text and "Election Day" not in report(other)
    assert "\n  - " not in text and "**" not in text                          # an essay, not bullets or markdown marks
    assert report(week, ["nfl"]).count("Links to the posts") == 1 and "r/politics" not in report(week, ["nfl"]).split("THE COMMUNITIES")[1]


def pm_table(app, column):
    """The prediction-market table that has this column, as text (one line per community)."""
    table = next(t.value for t in app.table if column in t.value.columns)
    return table, "\n".join(f"{name} | " + " | ".join(map(str, row)) for name, row in table.iterrows())


def test_the_prediction_market_tab_has_its_own_months_and_notes():
    app = open_sentiment()
    boxes = [s for s in app.selectbox if (s.key or "").startswith("pm_")]
    assert [s.value for s in boxes] == ["August", 2025, "November", 2026]
    full_table, full = pm_table(app, "Busiest month")
    assert list(full_table.index) == ["r/Kalshi", "r/Polymarket", "r/PredictionMarkets"]
    assert any("August 2025 to November 2026" in m.value and "Share of the writing" in m.value for m in app.markdown)
    for key, value in (("pm_start_year", 2026), ("pm_start_month", "January"), ("pm_end_year", 2026), ("pm_end_month", "March")):
        app.selectbox(key=key).set_value(value)
    app.run()
    assert not app.exception
    _, activity = pm_table(app, "Busiest month")
    assert activity != full and "2026" in activity and "2025" not in activity
    assert any("January 2026 to March 2026" in m.value for m in app.markdown)
    tone_table, tone = pm_table(app, "Warmest topic")
    assert list(tone_table.columns) == ["Overall wording", "First to last month", "Warmest topic", "Coolest topic", "Is the gap real?"]
    assert "points" in tone and "Jan 2026" in tone
    shares = [d.value for d in app.dataframe if "Month" in d.value.columns][0]
    assert list(shares["Month"]) == ["Jan 2026", "Feb 2026", "Mar 2026"]
    keys = {b.key for b in app.download_button}
    for report in ("pm_report_activity", "pm_report_tone"):
        assert {f"{report}_{kind}" for kind in ("txt", "docx", "pdf", "gdoc")} <= keys

def test_the_prediction_market_tone_chart_has_no_luck_range_lines():
    from sentiment_charts import community_tone_chart
    monthly = sentiment.monthly_by_community(COMMUNITIES)
    figure = community_tone_chart(monthly)
    assert figure.data and all(trace.error_y.array is None for trace in figure.data)
    assert not any("luck range" in text for trace in figure.data for text in trace.hovertext)


def test_the_prediction_market_reports_follow_the_months_chosen():
    monthly = sentiment.monthly_by_community(COMMUNITIES)
    start, end = pd.Timestamp("2026-01-01"), pd.Timestamp("2026-02-01")
    for kind in ("activity", "tone"):
        text = sentiment_essay.pm_report(kind, monthly, COMMUNITIES, start, end, [])
        assert "January 2026 to February 2026" in text and "r/Kalshi" in text
        assert "March 2026" not in text and "December 2025" not in text
        assert text.index("SYNOPSIS") < text.index("THE COMMUNITIES IN DETAIL") and "Month by month:" in text
        assert "\nJanuary 2026:\n" in text and "\nFebruary 2026:\n" in text and "https://www.reddit.com/comments/" in text
    assert sentiment_essay.pm_report("activity", monthly, COMMUNITIES, start, end, []) != sentiment_essay.pm_report("activity", monthly, COMMUNITIES, start, start, [])
    assert sentiment_essay.pm_report("activity", monthly, COMMUNITIES, start, end, []) != sentiment_essay.pm_report("tone", monthly, COMMUNITIES, start, end, [])


def test_a_backwards_prediction_market_window_asks_for_another():
    app = open_sentiment()
    app.selectbox(key="pm_start_year").set_value(2026)
    app.selectbox(key="pm_end_year").set_value(2025).run()
    assert any("end month comes before the start" in e.value for e in app.error)


def test_the_market_information_reddit_tab_uses_the_same_boxes():
    app = AppTest.from_file(APP, default_timeout=120)
    app.query_params["tool"] = "market"
    app.run()
    app.radio(key="mi_platform").set_value("polymarket").run()
    app.radio(key="mi_segment_polymarket").set_value("sports").run()
    assert not app.exception
    boxes = [s for s in app.selectbox if (s.key or "").startswith("mi_") and s.key.endswith(("month", "year"))]
    assert [s.label for s in boxes] == ["Start month", "Start year", "End month", "End year"]
    for key, value in (("mi_start_year", 2025), ("mi_start_month", "August"), ("mi_end_year", 2026), ("mi_end_month", "January")):
        app.selectbox(key=key).set_value(value)
    app.run()
    assert not app.exception
    assert any("Important moments in this window" in m.value and "NFL season kicks off" in m.value for m in app.markdown)
    assert not [r for r in app.radio if r.label == "Time window"]            # the old two-choice window is gone

# ---- the report files ----

def sample_reports():
    week, window = pd.Timestamp("2024-11-04"), sentiment.make_window(2024, 11, 2024, 11)
    week_text = sentiment_essay.week_report(
        WEEKLY[WEEKLY["week"].isin([week, week - pd.Timedelta(days=7)])], TOTALS[TOTALS["week"].isin([week, week - pd.Timedelta(days=7)])], week,
        sentiment.subs_in(TOTALS, window), "Posts and comments", ["post", "comment"], sentiment.event_weeks(window).get(week, []),
    )
    monthly = sentiment.monthly_by_community(COMMUNITIES)
    pm_text = sentiment_essay.pm_report("tone", monthly, COMMUNITIES, pd.Timestamp("2026-01-01"), pd.Timestamp("2026-03-01"), [])
    return [week_text, pm_text]


@pytest.mark.parametrize("which", [0, 1])
def test_a_report_becomes_a_real_word_file_with_its_headings_and_paragraphs(which):
    import io
    from docx import Document
    import report_files
    text = sample_reports()[which]
    document = Document(io.BytesIO(report_files.as_bytes("docx", text)))
    styles = [p.style.name for p in document.paragraphs]
    assert styles[0] == "Title" and "Heading 1" in styles and "Heading 2" in styles
    assert [p.text for p in document.paragraphs if p.style.name == "Heading 2"][0] == "Synopsis"
    body = "\n".join(p.text for p in document.paragraphs)
    assert text.split("\n")[0] in body and "r/Kalshi" in body or "r/politics" in body
    assert "https://www.reddit.com/comments/" in body and "not advice" in body
    assert max(len(p.text) for p in document.paragraphs) > 300                 # paragraphs of prose, not one-line bullets


@pytest.mark.parametrize("which", [0, 1])
def test_a_report_becomes_a_real_pdf_with_its_text(which):
    import io
    from pypdf import PdfReader
    import report_files
    text = sample_reports()[which]
    pdf = report_files.as_bytes("pdf", text)
    assert pdf[:5] == b"%PDF-"
    reader = PdfReader(io.BytesIO(pdf))
    pages = "\n".join(page.extract_text() for page in reader.pages)
    assert len(reader.pages) >= 2 and text.split("\n")[0].split(" - ")[0] in pages
    assert "not advice" in pages.replace("\n", " ") and "https://www.reddit.com/comments/" in pages


def test_the_text_and_google_options_save_what_the_menu_says():
    import report_files
    text = sample_reports()[1]
    assert report_files.as_bytes("txt", text).decode("utf-8") == text
    assert report_files.FORMATS["gdoc"][1] == "docx" and "Open with, Google Docs" in report_files.GOOGLE_NOTE
    assert report_files.as_bytes("gdoc", text)[:2] == b"PK"                   # a Word file is a zip archive


def test_pdf_text_survives_emoji_and_curly_quotes():
    import report_files
    assert report_files.plain("“Puts” on Boeing 🔥 – don’t") == '"Puts" on Boeing  - don\'t'
    assert report_files.as_pdf("TITLE\n\n- a bullet with 🔥 and “quotes”")[:5] == b"%PDF-"
