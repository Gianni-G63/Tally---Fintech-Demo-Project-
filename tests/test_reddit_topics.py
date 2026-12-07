"""The Reddit topic rules, the text clean-up and the tone score."""
import pytest

from reddit_topics import clean, is_text, label_of, score_frame, tone_of, topics_of
import pandas as pd


@pytest.mark.parametrize("text, sub, topic", [
    ("Chiefs cover easily, Mahomes was perfect", "sportsbook", "NFL"),
    ("Who wins the Super Bowl this year?", "sportsbetting", "NFL"),
    ("Heisman race is wide open", "CFB", "College football"),
    ("Lakers and the Celtics tonight", "sportsbook", "NBA"),
    ("Ohtani hits another home run", "baseball", "MLB"),
    ("Trump and Harris debate tonight", "politics", "President and elections"),
    ("Senate passes the shutdown deal", "politics", "Congress"),
    ("The Fed holds interest rates as inflation cools", "politics", "Economy and markets"),
    ("Bitcoin hits a new high", "wallstreetbets", "Bitcoin and crypto"),
    ("Kalshi and Polymarket are growing fast", "politics", "Prediction markets"),
    ("Parlay of the day is a lock", "sportsbook", "Sports betting"),
])
def test_words_give_the_topic(text, sub, topic):
    assert topic in topics_of(text, sub)


def test_a_community_about_one_topic_gives_that_topic_to_everything_in_it():
    assert topics_of("anything at all", "nfl") == {"NFL"}
    assert topics_of("anything at all", "Economics") == {"Economy and markets"}
    assert "Sports betting" in topics_of("anything at all", "sportsbook")
    assert topics_of("anything at all", "Kalshi") == {"Prediction markets"}


def test_sports_words_count_only_in_sports_communities():
    assert topics_of("Patriots, rally to save the country", "Conservative") == set()
    assert "NFL" in topics_of("Patriots win again", "sportsbook")
    assert "NFL" in topics_of("Patriots win again", "Kalshi")        # a prediction-market sub is about everything


def test_politics_words_do_not_count_in_sports_communities():
    assert "President and elections" not in topics_of("Trump watched the game and the polls", "nfl")


def test_everyday_team_names_are_not_enough():
    assert topics_of("Giants and Jets and Cardinals and Panthers", "sportsbook") == {"Sports betting"}


def test_words_are_matched_whole():
    assert topics_of("Nflx and the Fedora", "wallstreetbets") == set()
    assert "Economy and markets" in topics_of("the fed said", "wallstreetbets")


def test_an_item_can_have_several_topics():
    found = topics_of("Trump says tariffs and inflation will hit Congress", "politics")
    assert {"President and elections", "Congress", "Economy and markets"} <= found


def test_clean_keeps_the_words_a_person_wrote():
    assert clean("> quoted reply\nMy **own** words [here](https://x.com/a) https://y.com &amp; more") == "My own words here & more"
    assert clean("Trump�s plan") == "Trump's plan"


@pytest.mark.parametrize("text, expected", [
    ("[removed]", False), ("[deleted]", False), ("", False), ("nan", False), ("[ Removed by moderator ]", False),
    ("[removed by reddit]", False), ("What was removed from the game", True),
    ("I am a bot, and this action was performed automatically", False),
    ("Your submission was removed because of rule 3", False),
    ("The Chiefs looked great", True),
])
def test_only_real_words_are_scored(text, expected):
    assert is_text(text) is expected


def test_violent_words_are_neutral_in_sports_but_not_in_politics():
    text = "They destroy and kill every team"
    assert tone_of(text, "nfl") == 0.0
    assert tone_of(text, "politics") < -0.5


def test_betting_and_market_slang_has_a_tone():
    assert tone_of("this is a lock, easy cashed ticket", "sportsbook") > 0.05
    assert tone_of("bagholders got rekt", "wallstreetbets") < -0.05
    assert tone_of("bullish on this", "wallstreetbets") > 0.05
    assert tone_of("bearish on this", "wallstreetbets") < -0.05


def test_ordinary_words_keep_their_tone():
    assert tone_of("I love this team, great win", "nfl") > 0.5
    assert tone_of("terrible, I hate it", "nfl") < -0.5
    assert tone_of("the game is on tuesday", "nfl") == 0.0


@pytest.mark.parametrize("score, label", [(0.05, "positive"), (0.049, "neutral"), (0, "neutral"), (-0.049, "neutral"), (-0.05, "negative")])
def test_label_cut_offs(score, label):
    assert label_of(score) == label


def test_score_frame_drops_items_without_words_and_adds_tone():
    frame = pd.DataFrame({
        "subreddit": ["nfl", "nfl", "politics"], "body": ["Great win!", "[removed]", "This is awful"],
    })
    scored = score_frame(frame, "body")
    assert list(scored["text"]) == ["Great win!", "This is awful"]
    assert scored["tone"].iloc[0] > 0.05 and scored["tone"].iloc[1] < -0.05
