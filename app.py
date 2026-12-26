"""Streamlit dashboard. Run with: streamlit run app.py"""
import sqlite3
from functools import partial
from pathlib import Path

import pandas as pd
import streamlit as st

import analysis
import fetchers
import report
import storage

st.set_page_config(page_title="Feedback Intelligence", layout="wide")
google_play = st.cache_data(ttl=900, show_spinner=False)(fetchers.fetch_google_play)
app_store = st.cache_data(ttl=900, show_spinner=False)(fetchers.fetch_app_store)

st.title("Feedback Intelligence System")

with st.sidebar.form("sources"):
    st.header("Sources")
    name = st.text_input("App name", "Spotify")
    play_id = st.text_input("Google Play app ID", "com.spotify.music", help="Leave empty to skip")
    store_id = st.text_input("App Store app ID", "324684580", help="Leave empty to skip")
    country = st.text_input("Country code", "us", max_chars=2).lower()
    count = st.slider("Reviews per store", 50, 500, 200, 50)
    upload = st.file_uploader("Survey CSV (date, text, optional rating)", type="csv")
    sample = st.checkbox("Include the sample survey")
    history = st.checkbox("Include saved reviews", True, help="Adds reviews from earlier downloads of the same sources")
    submitted = st.form_submit_button("Load feedback", type="primary")

if submitted:
    jobs = []
    # Each source has a history key, so different apps and countries never mix
    if play_id:
        jobs.append((f"{play_id.strip()}/{country}", partial(google_play, play_id.strip(), count, country)))
    if store_id:
        jobs.append((f"{store_id.strip()}/{country}", partial(app_store, store_id.strip(), count, country)))
    if upload:
        jobs.append((f"survey/{name}", partial(fetchers.load_csv, upload)))
    if sample:
        jobs.append(("sample survey", partial(fetchers.load_csv, Path(__file__).with_name("sample_survey.csv"))))
    frames = []
    with st.spinner("Loading reviews..."):
        for key, job in jobs:
            try:
                frames.append(job())
                storage.save(frames[-1], key)
            except fetchers.FetchError as e:  # one failed source must not stop the others
                st.warning(str(e))
            except (sqlite3.Error, OSError) as e:
                st.warning(f"Reviews could not be saved ({type(e).__name__}).")
        if history and jobs:
            try:
                saved = storage.load([key for key, _ in jobs])
                frames = [pd.concat([*frames, saved]).drop_duplicates(["source", "id"])]
            except (sqlite3.Error, OSError) as e:
                st.warning(f"Saved reviews could not be read ({type(e).__name__}).")
    frames = [frame for frame in frames if not frame.empty]
    if frames:
        st.session_state["data"] = analysis.add_sentiment(pd.concat(frames, ignore_index=True))
        st.session_state["name"] = name

if "data" not in st.session_state:
    st.info("Choose your sources on the left, then select Load feedback.")
    st.stop()

data = st.session_state["data"]
first, last = data["date"].min().date(), data["date"].max().date()
a, b, c = st.columns(3)
dates = a.date_input("Date range", (first, last), min_value=first, max_value=last)
sources = b.multiselect("Source", sorted(data["source"].unique()), placeholder="All sources")
moods = c.multiselect("Sentiment", ["positive", "neutral", "negative"], placeholder="All sentiments")
if len(dates) != 2:
    st.info("Select an end date.")
    st.stop()
view = data[data["date"].dt.date.between(*dates)]
if sources:
    view = view[view["source"].isin(sources)]
if moods:
    view = view[view["sentiment"].isin(moods)]
if view.empty:
    st.warning("No feedback matches these filters.")
    st.stop()

summary = analysis.summarize(view)
issues = analysis.find_issues(view)
m = st.columns([1, 1, 1, 1, 1.5])
m[0].metric("Reviews", summary["total"])
m[1].metric("Average rating", "n/a" if pd.isna(summary["average_rating"]) else f"{summary['average_rating']:.2f}")
m[2].metric("Positive", f"{summary['positive']:.0%}")
m[3].metric("Negative", f"{summary['negative']:.0%}")
m[4].metric("Sentiment trend", summary["trend"]["direction"].capitalize(), summary["trend"]["change"])

critical = issues[issues["priority"] == "critical"]
if not critical.empty:
    st.error("Critical issues: " + ", ".join(critical["topic"]))

left, right = st.columns(2)
left.subheader("Average sentiment per day")
left.line_chart(analysis.daily_sentiment(view)["mean"], y_label="Sentiment (-1 to 1)", x_label="")
right.subheader("Sentiment by source")
by_source = pd.crosstab(view["source"], view["sentiment"]).reindex(columns=list(report.COLORS), fill_value=0)
right.bar_chart(by_source, color=list(report.COLORS.values()), y_label="Reviews", x_label="")

st.subheader("Issues by priority")
st.caption("Share: % of all reviews. Change: percentage points, later half of the period against the earlier half.")
st.dataframe(issues, hide_index=True)

st.subheader("Themes in negative reviews")
themes = analysis.find_themes(view)
if themes.empty:
    st.caption("At least 10 negative reviews that share words are needed to find themes.")
else:
    st.caption("Found automatically from words that appear together, so they can reveal issues outside the list above.")
    st.dataframe(themes, hide_index=True)

st.subheader("Reviews")
st.dataframe(view.sort_values("date", ascending=False)[
    ["date", "source", "rating", "sentiment", "confidence", "text"]], hide_index=True)

st.download_button("Download weekly PDF report", report.build_pdf(view, st.session_state["name"]),
                   "weekly_report.pdf", "application/pdf")
