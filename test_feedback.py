from datetime import datetime, timedelta
from io import StringIO
from pathlib import Path

import pandas as pd
import pytest
import requests
from streamlit.testing.v1 import AppTest

import analysis
import fetchers
import report
import storage


@pytest.fixture(autouse=True)
def database(tmp_path, monkeypatch):
    monkeypatch.setenv("FEEDBACK_DB", str(tmp_path / "test.db"))


def make(rows):
    return analysis.add_sentiment(fetchers.normalize(
        [(i, datetime(2026, 1, 1) + timedelta(days=d), r, t) for i, (d, r, t) in enumerate(rows)], "Test"))


def test_sentiment_and_confidence():
    df = make([(0, 5, "I love it, excellent"), (0, 1, "Terrible, I hate it"), (0, None, "It has a menu")])
    assert list(df["sentiment"]) == ["positive", "negative", "neutral"]
    assert df["confidence"].between(0, 1).all()


def test_trend_directions():
    good, bad = (5, "great, love it"), (1, "awful, hate it")
    falling = make([(d, *(good if d < 10 else bad)) for d in range(20)])
    rising = make([(d, *(bad if d < 10 else good)) for d in range(20)])
    assert analysis.trend(falling)["direction"] == "declining"
    assert analysis.trend(rising)["direction"] == "improving"
    assert analysis.trend(make([(d, *good) for d in range(20)]))["direction"] == "stable"
    assert analysis.trend(falling.head(2))["direction"] == "not enough data"


def test_frequent_negative_topic_is_critical():
    df = make([(d, 1, "It crashes, terrible") for d in range(6)] + [(d, 5, "great") for d in range(10)])
    top = analysis.find_issues(df).iloc[0]
    assert (top["topic"], top["priority"], top["negative_reviews"]) == ("Crashes and bugs", "critical", 6)
    assert analysis.find_issues(make([(0, 5, "great")])).empty


def test_themes_separate_unlisted_complaints():
    df = make([(0, 1, f"terrible shuffle repeats songs {i}") for i in range(8)]
              + [(0, 1, f"awful lyrics translation missing {i}") for i in range(8)])
    themes = analysis.find_themes(df)
    assert themes["reviews"].sum() == 16
    assert any("shuffle" in t for t in themes["theme"]) and any("lyrics" in t for t in themes["theme"])
    assert analysis.find_themes(df.head(3)).empty
    assert analysis.find_themes(make([(0, 1, f"hate{i}") for i in range(12)])).empty


def test_csv_validation():
    df = fetchers.load_csv(StringIO("Date,Text,Rating\n2026-01-01,Good,9\nbad date,x,3\n2026-01-02,,3\n"))
    assert len(df) == 1 and pd.isna(df["rating"][0])
    for broken in ("a,b\n1,2\n", "", "date,text\n"):
        with pytest.raises(fetchers.FetchError):
            fetchers.load_csv(StringIO(broken))


def test_history_is_kept_per_app_without_duplicates():
    old, new = make([(0, 5, "good")]), make([(0, None, "edited"), (1, 1, "bad")])
    storage.save(old, "a")
    storage.save(new, "a")
    storage.save(old, "b")
    saved = storage.load(["a"]).sort_values("date")
    assert list(saved["text"]) == ["edited", "bad"]
    assert pd.isna(saved["rating"].iloc[0]) and saved["date"].iloc[1] == new["date"].iloc[1]
    assert len(storage.load(["a", "b"])) == 3 and storage.load(["none"]).empty


def test_same_csv_gives_same_ids_and_keeps_repeated_answers():
    text = "date,text\n2026-01-01,Good\n2026-01-01,Good\n"
    first, second = (fetchers.load_csv(StringIO(text)) for _ in range(2))
    assert len(first) == 2 and list(first["id"]) == list(second["id"])


def test_network_errors_become_fetch_errors(monkeypatch):
    def fail(*args, **kwargs):
        raise requests.ConnectionError("offline")
    monkeypatch.setattr(requests.Session, "get", fail)
    monkeypatch.setattr(fetchers, "reviews", fail)
    with pytest.raises(fetchers.FetchError):
        fetchers.fetch_app_store("123")
    with pytest.raises(fetchers.FetchError):
        fetchers.fetch_google_play("com.example")
    with pytest.raises(fetchers.FetchError):
        fetchers.fetch_app_store("not-a-number")


def test_pdf_handles_emoji_and_uses_last_week():
    df = make([(0, 5, "old"), (20, 1, "It crashes \U0001f621 terrible " + "x" * 300), (21, 5, "great")])
    assert len(report.last_week(df)) == 2
    assert report.build_pdf(df, "Caf\u00e9 \U0001f600").startswith(b"%PDF")


def test_dashboard_with_sample_survey():
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=60).run()
    app.sidebar.text_input[1].set_value("")
    app.sidebar.text_input[2].set_value("")
    app.sidebar.checkbox[0].check()
    app.sidebar.button[0].click().run()
    assert not app.exception
    assert app.metric[0].value == "10"
    app.multiselect[1].set_value(["negative"]).run()
    assert not app.exception and int(app.metric[0].value) < 10


def test_dashboard_uses_history_when_a_store_is_offline(monkeypatch):
    def offline(*args, **kwargs):
        raise fetchers.FetchError("offline")
    storage.save(fetchers.normalize([(1, "2026-01-01", 5, "great")], "Google Play"), "com.offline/us")
    monkeypatch.setattr(fetchers, "fetch_google_play", offline)
    app = AppTest.from_file(str(Path(__file__).with_name("app.py")), default_timeout=60).run()
    app.sidebar.text_input[1].set_value("com.offline")
    app.sidebar.text_input[2].set_value("")
    app.sidebar.button[0].click().run()
    assert not app.exception and app.warning[0].value == "offline"
    assert app.metric[0].value == "1"
