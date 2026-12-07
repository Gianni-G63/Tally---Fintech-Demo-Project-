"""Reddit tone tables: the build from raw files, and the weekly figures the app shows."""
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

import sentiment
from sentiment import MIN_ITEMS, Window

TALLY = Path(__file__).parent.parent
sys.path.insert(0, str(TALLY / "scripts"))
import build_sentiment                      # noqa: E402

WINDOW = Window("Test", "two weeks", date(2025, 9, 1), date(2025, 9, 15))
MONDAY, NEXT_MONDAY = pd.Timestamp("2025-09-01"), pd.Timestamp("2025-09-08")


def stamp(day: str) -> int:
    return int(datetime.fromisoformat(day).replace(tzinfo=timezone.utc).timestamp())


def write_raw(folder: Path) -> None:
    posts = pd.DataFrame([
        # id, day, sub, title, selftext, score, bot
        ("p1", "2025-09-02", "nfl", "Great win for the Chiefs!", "", 50, False),
        ("p2", "2025-09-03", "nfl", "Terrible loss, awful game", "[removed]", 90, False),
        ("p3", "2025-09-03", "politics", "Trump signs the bill", "", 10, False),
        ("p4", "2025-09-09", "politics", "Senate votes on the shutdown deal", "", 5, False),
        ("p5", "2025-09-09", "politics", "Weekly discussion thread", "", 1, True),                # a bot's post
        ("p6", "2025-09-09", "politics", "[removed]", "", 1, False),
        ("p7", "2025-09-10", "Kalshi", "Kalshi has great markets for the NFL", "", 7, False),
    ], columns=["id", "day", "subreddit", "title", "selftext", "score", "bot"])
    posts["created_utc"] = posts["day"].map(stamp)
    posts["num_comments"] = 3
    posts["distinguished"] = None
    comments = pd.DataFrame([
        ("c1", "2025-09-02", "nfl", "I love it", "t3_p1", False),
        ("c2", "2025-09-02", "nfl", "This is awful", "t3_p1", False),
        ("c3", "2025-09-03", "politics", "Great news", "t3_p3", False),
        ("c4", "2025-09-03", "politics", "Please read the rules before posting", "t3_p3", False),     # an automatic reply
        ("c5", "2025-09-03", "politics", "Good for everyone", "t3_p3", True),                          # flagged as a bot
        ("c6", "2025-09-03", "politics", "It is Tuesday", "t3_unknown", False),
        ("c7", "2025-09-10", "Kalshi", "Awful fees on Kalshi", "t3_p7", False),
    ], columns=["id", "day", "subreddit", "body", "link_id", "bot"])
    comments["created_utc"] = comments["day"].map(stamp)
    comments["score"] = 1
    for kind, frame in [("posts", posts), ("comments", comments)]:
        for sub, rows in frame.groupby("subreddit"):
            target = folder / kind / sub
            target.mkdir(parents=True)
            rows.drop(columns="day").to_parquet(target / "2025-09.parquet")


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    raw, out = tmp_path_factory.mktemp("raw"), tmp_path_factory.mktemp("out")
    write_raw(raw)
    old = sys.argv
    sys.argv = ["build_sentiment.py", str(raw), str(out)]
    try:
        build_sentiment.main()
    finally:
        sys.argv = old
    return sentiment.read_tables(out)


def test_build_leaves_out_bots_removed_posts_and_automatic_replies(built):
    weekly, totals, _, _ = built
    counts = totals.groupby(["subreddit", "kind"])["items"].sum().to_dict()
    assert counts == {
        ("nfl", "post"): 2, ("nfl", "comment"): 2, ("politics", "post"): 2, ("politics", "comment"): 2,
        ("Kalshi", "post"): 1, ("Kalshi", "comment"): 1,
    }


def test_build_counts_positive_and_negative_items_by_week_and_topic(built):
    weekly, _, _, _ = built
    nfl = weekly[(weekly["topic"] == "NFL") & (weekly["kind"] == "post")].iloc[0]
    assert (nfl["week"], nfl["items"], nfl["positive"], nfl["negative"]) == (MONDAY, 2, 1, 1)
    assert nfl["tone_sum"] == pytest.approx(0, abs=0.5)


def test_a_comment_takes_the_topic_of_the_post_it_replies_under(built):
    weekly, _, _, _ = built
    # c3 is under the Trump post, so it is about the president though its own words ("Great news") name no topic.
    row = weekly[(weekly["topic"] == "President and elections") & (weekly["kind"] == "comment")].iloc[0]
    assert row["items"] == 1 and row["positive"] == 1
    # c6 replies to a post that is not in the data and has no topic words, so it has no topic.
    assert weekly[(weekly["subreddit"] == "politics") & (weekly["kind"] == "comment")]["items"].sum() == 1


def test_prediction_market_communities_are_also_counted_by_month(built):
    _, _, _, communities = built
    assert set(communities["subreddit"]) == {"Kalshi"}
    everything = communities[communities["topic"] == "All items"].set_index("kind")
    assert everything.loc["post", "items"] == 1 and everything.loc["comment", "items"] == 1
    assert everything.loc["comment", "negative"] == 1 and set(communities["month"]) == {pd.Timestamp("2025-09-01")}
    assert "NFL" in set(communities["topic"])                   # a prediction-market sub is about every topic


def test_build_keeps_each_weeks_top_posts_and_no_usernames(built):
    weekly, totals, top, communities = built
    assert list(top.columns) == ["week", "topic", "subreddit", "title", "score", "comments", "tone", "post_id"]
    nfl = top[(top["topic"] == "NFL") & (top["week"] == MONDAY)]
    assert list(nfl["post_id"]) == ["p2", "p1"]               # highest score first
    assert list(top[(top["topic"] == "NFL") & (top["week"] == NEXT_MONDAY)]["post_id"]) == ["p7"]
    for table in (weekly, totals, top, communities):
        assert not any("author" in column or "user" in column for column in table.columns)


def test_net_tone_is_share_positive_minus_share_negative():
    assert sentiment.net_tone(10, 6, 2) == pytest.approx(40)
    assert sentiment.net_tone(0, 0, 0) == 0
    assert list(sentiment.net_tone([10, 4], [5, 0], [5, 4])) == [0, -100]


def test_luck_range_shrinks_with_more_items_and_is_zero_when_all_alike():
    assert sentiment.tone_margin(400, 120, 80) < sentiment.tone_margin(100, 30, 20)
    assert sentiment.tone_margin(100, 30, 20) == pytest.approx(100 * 1.645 * np.sqrt((0.5 - 0.1 ** 2) / 100))
    assert sentiment.tone_margin(50, 50, 0) == 0                  # every item positive: nothing for luck to move
    assert sentiment.tone_margin(50, 0, 0) == 0


def tables():
    rows = []
    for week, n in [(MONDAY, 100), (NEXT_MONDAY, 10)]:
        rows += [
            (week, "politics", "Congress", "post", n, n // 2, n // 4, 0.0),
            (week, "politics", "Congress", "comment", n * 3, n, n, 0.0),
            (week, "Conservative", "Congress", "post", n, 0, n // 2, 0.0),
            (week, "politics", "Economy and markets", "post", 5, 5, 0, 0.0),
        ]
    weekly = sentiment.add_scored(
        pd.DataFrame(rows, columns=["week", "subreddit", "topic", "kind", "items", "positive", "negative", "tone_sum"]), None, [])
    totals = weekly.drop(columns="topic").groupby(["week", "subreddit", "kind"]).sum().reset_index()
    return weekly, totals


def test_weekly_series_adds_up_the_chosen_communities():
    weekly, totals = tables()
    series = sentiment.weekly_series(weekly, totals, "Congress", ["politics", "Conservative"], ["post", "comment"], WINDOW)
    assert list(series["week"]) == [MONDAY, NEXT_MONDAY]
    first, second = series.iloc[0], series.iloc[1]
    assert (first["items"], first["m_pos"], first["m_neg"], first["posts"]) == (500, 150, 175, 200)
    assert first["net_tone"] == pytest.approx(-5)
    assert (second["items"], second["enough"]) == (50, True)    # 50 items is more than MIN_ITEMS


def test_weekly_series_blanks_a_week_with_too_few_items():
    weekly, totals = tables()
    series = sentiment.weekly_series(weekly, totals, "Congress", ["politics"], ["post"], WINDOW)
    assert series["items"].tolist() == [100, 10]
    assert series["enough"].tolist() == [True, False]           # 10 posts is fewer than MIN_ITEMS
    assert MIN_ITEMS == 20
    assert series["all_items"].tolist() == [105, 15]            # everything written in the community that week


def test_ranking_lists_topics_by_posts_with_last_weeks_posts():
    weekly, totals = tables()
    rows = sentiment.ranking(weekly, totals, NEXT_MONDAY, ["politics", "Conservative"], ["post", "comment"])
    assert list(rows["topic"]) == ["Congress", "Economy and markets"]
    congress = rows.iloc[0]
    assert (congress["posts"], congress["posts_before"], congress["items"]) == (20, 200, 50)
    assert congress["posts_per_1000"] == pytest.approx(1000 * 20 / 25)
    assert list(rows["enough"]) == [True, False]


def test_everything_in_week_is_none_when_nothing_was_written():
    weekly, totals = tables()
    assert sentiment.everything_in_week(totals, pd.Timestamp("2026-01-05"), ["politics"], ["post"]) is None
    assert sentiment.everything_in_week(totals, MONDAY, ["politics"], ["post"])["items"] == 105


def test_prediction_market_months_and_topic_shares():
    rows = []
    for month in pd.date_range("2025-09-01", periods=2, freq="MS"):
        rows += [
            (month, "Kalshi", "Sports betting", "post", 30, 20, 5, 0.0),
            (month, "Kalshi", "Prediction markets", "post", 40, 20, 5, 0.0),
            (month, "Kalshi", "NFL", "comment", 60, 30, 10, 0.0),
            (month, "Kalshi", "All items", "post", 100, 40, 10, 0.0),
            (month, "Kalshi", "All items", "comment", 300, 90, 30, 0.0),
        ]
    communities = sentiment.add_scored(
        pd.DataFrame(rows, columns=["month", "subreddit", "topic", "kind", "items", "positive", "negative", "tone_sum"]), None, [])
    monthly = sentiment.monthly_by_community(communities)
    sept = monthly[monthly["month"] == pd.Timestamp("2025-09-01")].iloc[0]
    assert (sept["posts"], sept["comments"], sept["items"]) == (100, 300, 400)
    assert sept["net_tone"] == pytest.approx(100 * (130 - 40) / 400)
    shares = sentiment.topic_shares(communities)
    assert "Prediction markets" not in shares.columns           # it would be 100% of every community, so it is left out
    assert list(shares.columns) == ["NFL", "Sports betting"]
    assert shares.loc[pd.Timestamp("2025-09-01"), "Sports betting"] == pytest.approx(100 * 30 / 400)
    assert shares.loc[pd.Timestamp("2025-09-01"), "NFL"] == pytest.approx(100 * 60 / 400)


def test_a_community_with_only_posts_still_has_a_comments_column():
    communities = sentiment.add_scored(pd.DataFrame(
        [(pd.Timestamp("2025-09-01"), "Kalshi", "All items", "post", 50, 10, 5, 0.0)],
        columns=["month", "subreddit", "topic", "kind", "items", "positive", "negative", "tone_sum"]), None, [])
    monthly = sentiment.monthly_by_community(communities)
    assert (monthly.iloc[0]["posts"], monthly.iloc[0]["comments"]) == (50, 0)

def test_the_model_sample_sets_the_tone_while_items_stay_the_volume():
    week = pd.Timestamp("2025-09-01")
    weekly = pd.DataFrame([(week, "nfl", "NFL", "post", 1000, 700, 100, 0.0)],
                          columns=["week", "subreddit", "topic", "kind", "items", "positive", "negative", "tone_sum"])
    model = pd.DataFrame([(week, "nfl", "NFL", "post", 50, 20, 10)], columns=["week", "subreddit", "topic", "kind", "items", "positive", "negative"])
    merged = sentiment.add_scored(weekly, model, ["week", "subreddit", "topic", "kind"])
    row = sentiment.add_tone(merged).iloc[0]
    assert (row["items"], row["scored"]) == (1000, 50)                  # 1,000 posts written, 50 of them scored by the model
    assert row["net_tone"] == pytest.approx(100 * (20 - 10) / 50)        # not the word list's (700 - 100) / 1000
    assert row["enough"]
    missing = sentiment.add_scored(weekly.assign(subreddit="nba"), model, ["week", "subreddit", "topic", "kind"])
    assert missing.iloc[0]["scored"] == 0 and not sentiment.add_tone(missing).iloc[0]["enough"]