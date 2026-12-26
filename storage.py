"""SQLite history, so trends can cover more than one store download."""
import os
import sqlite3
from contextlib import closing
from pathlib import Path

import pandas as pd

from fetchers import COLUMNS

SCHEMA = """CREATE TABLE IF NOT EXISTS reviews (
    app TEXT NOT NULL, source TEXT NOT NULL, id TEXT NOT NULL,
    date TEXT NOT NULL, rating REAL, text TEXT NOT NULL,
    PRIMARY KEY (app, source, id))"""


def _connect() -> sqlite3.Connection:
    path = Path(os.environ.get("FEEDBACK_DB", "data/feedback.db"))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.execute(SCHEMA)
    return connection


def save(df: pd.DataFrame, app: str) -> None:
    """Add reviews. A review that was edited in the store replaces its older copy."""
    dates = df["date"].dt.strftime("%Y-%m-%d %H:%M:%S")
    ratings = [None if pd.isna(r) else float(r) for r in df["rating"]]
    rows = [(app, *row) for row in zip(df["source"], df["id"].astype(str), dates, ratings, df["text"])]
    with closing(_connect()) as connection, connection:
        connection.executemany("INSERT OR REPLACE INTO reviews VALUES (?, ?, ?, ?, ?, ?)", rows)


def load(apps: list[str]) -> pd.DataFrame:
    marks = ", ".join("?" * len(apps))
    with closing(_connect()) as connection:
        df = pd.read_sql_query(f"SELECT {', '.join(COLUMNS)} FROM reviews WHERE app IN ({marks})",
                               connection, params=tuple(apps), parse_dates=["date"])
    df["rating"] = df["rating"].astype(float)
    return df
