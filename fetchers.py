"""Collect reviews from Google Play, the App Store and CSV files in one format."""
from collections.abc import Iterable
from datetime import timezone
from pathlib import Path
from typing import IO, Any

import pandas as pd
import requests
from google_play_scraper import Sort, reviews
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

COLUMNS = ["id", "source", "date", "rating", "text"]


class FetchError(Exception):
    """A source could not be read. The message is safe to show to users."""


def normalize(rows: Iterable[Any], source: str) -> pd.DataFrame:
    df = pd.DataFrame(list(rows), columns=["id", "date", "rating", "text"])
    df["source"] = source
    df["date"] = pd.to_datetime(df["date"], utc=True, errors="coerce", format="mixed").dt.tz_localize(None)
    df["rating"] = pd.to_numeric(df["rating"], errors="coerce")
    df.loc[~df["rating"].between(1, 5), "rating"] = float("nan")
    df["text"] = df["text"].fillna("").astype(str).str.strip()
    df = df[df["date"].notna() & (df["text"] != "")]
    return df.drop_duplicates("id")[COLUMNS].reset_index(drop=True)


def fetch_google_play(app_id: str, count: int = 200, country: str = "us") -> pd.DataFrame:
    try:
        items, _ = reviews(app_id, lang="en", country=country, sort=Sort.NEWEST, count=count)
    except Exception as e:  # the library raises many unrelated error types
        raise FetchError(f"Google Play: could not load '{app_id}' ({type(e).__name__})") from e
    if not items:
        raise FetchError(f"Google Play: no reviews found for '{app_id}'. Check the app ID.")
    # The library returns local time without a timezone
    return normalize(
        [(r["reviewId"], r["at"].astimezone(timezone.utc), r["score"], r["content"]) for r in items],
        "Google Play",
    )


def fetch_app_store(app_id: str, count: int = 200, country: str = "us") -> pd.DataFrame:
    if not str(app_id).isdigit():
        raise FetchError("App Store: the app ID must be a number, for example 324684580.")
    session = requests.Session()
    retry = Retry(total=3, backoff_factor=1, status_forcelist=[429, 500, 502, 503, 504])
    session.mount("https://", HTTPAdapter(max_retries=retry))
    rows: list[tuple[str, str, str, str]] = []
    # The feed has at most 10 pages of 50 reviews
    for page in range(1, min(10, -(-count // 50)) + 1):
        url = (f"https://itunes.apple.com/{country}/rss/customerreviews/"
               f"page={page}/id={app_id}/sortby=mostrecent/json")
        try:
            response = session.get(url, timeout=15)
            response.raise_for_status()
            entries = response.json()["feed"].get("entry", [])
        except (requests.RequestException, ValueError, KeyError) as e:
            if rows:  # keep the pages that did load
                break
            raise FetchError(f"App Store: could not load '{app_id}' ({type(e).__name__})") from e
        if isinstance(entries, dict):  # a single entry is not wrapped in a list
            entries = [entries]
        entries = [e for e in entries if "im:rating" in e]
        if not entries:
            break
        rows += [(e["id"]["label"], e["updated"]["label"], e["im:rating"]["label"],
                  f"{e['title']['label']}. {e['content']['label']}") for e in entries]
    if not rows:
        raise FetchError(f"App Store: no reviews found for '{app_id}' in '{country}'.")
    return normalize(rows[:count], "App Store")


def load_csv(file: str | Path | IO[Any]) -> pd.DataFrame:
    try:
        df = pd.read_csv(file)
    except (ValueError, OSError) as e:
        raise FetchError(f"CSV: could not read the file ({type(e).__name__})") from e
    df.columns = df.columns.str.strip().str.lower()
    missing = {"date", "text"} - set(df.columns)
    if missing:
        raise FetchError(f"CSV: missing column(s): {', '.join(sorted(missing))}")
    if "rating" not in df:
        df["rating"] = None
    # Content-based IDs: importing the same file twice adds nothing to the saved history
    key = pd.util.hash_pandas_object(df[["date", "rating", "text"]].astype(str), index=False)
    df["id"] = [f"csv-{k:016x}-{n}" for k, n in zip(key, key.groupby(key).cumcount())]
    result = normalize(df[["id", "date", "rating", "text"]].values.tolist(), "CSV survey")
    if result.empty:
        raise FetchError("CSV: no rows with a valid date and text.")
    return result
