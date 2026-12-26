"""Weekly PDF report."""
from io import BytesIO
from typing import Any

import pandas as pd
from fpdf import FPDF
from matplotlib.figure import Figure

import analysis

COLORS = {"positive": "#2e7d32", "neutral": "#9e9e9e", "negative": "#c62828"}


def last_week(df: pd.DataFrame) -> pd.DataFrame:
    return df[df["date"] > df["date"].max() - pd.Timedelta(days=7)]


def _charts(df: pd.DataFrame) -> BytesIO:
    figure = Figure(figsize=(9, 3.2), layout="constrained")
    left, right = figure.subplots(1, 2)
    daily = analysis.daily_sentiment(df)
    left.plot(pd.DatetimeIndex(daily.index).strftime("%d %b"), daily["mean"], marker="o", color="#5e35b1")
    left.axhline(0, color="#bdbdbd", linewidth=1)
    left.set(title="Average sentiment per day", ylim=(-1, 1))
    counts = df["sentiment"].value_counts().reindex(list(COLORS), fill_value=0)
    right.bar(counts.index, counts, color=list(COLORS.values()))
    right.set_title("Reviews by sentiment")
    image = BytesIO()
    figure.savefig(image, format="png", dpi=150)
    return image


def _clean(text: str) -> str:
    # The built-in PDF fonts support Latin-1 only
    return " ".join(str(text).encode("latin-1", "ignore").decode("latin-1").split())


def build_pdf(df: pd.DataFrame, app_name: str = "App") -> bytes:
    week = last_week(df)
    summary, issues = analysis.summarize(week), analysis.find_issues(week)
    pdf = FPDF()
    pdf.set_auto_page_break(True, margin=15)
    pdf.add_page()

    def line(text: str, size: int = 10, style: Any = "", height: int = 6) -> None:
        pdf.set_font("Helvetica", style, size)
        pdf.multi_cell(0, height, _clean(text), new_x="LMARGIN", new_y="NEXT")

    line(f"Weekly feedback report: {app_name}", 18, "B", 10)
    line(f"{week['date'].min():%d %b %Y} to {week['date'].max():%d %b %Y} | "
         f"Sources: {', '.join(sorted(week['source'].unique()))}")
    pdf.ln(3)
    line("Summary", 13, "B", 8)
    rating = summary["average_rating"]
    change = summary["trend"]["change"]
    line(f"Reviews: {summary['total']}    Average rating: {'n/a' if pd.isna(rating) else f'{rating:.2f}'}    "
         f"Positive: {summary['positive']:.0%}    Negative: {summary['negative']:.0%}")
    line(f"Sentiment trend this week: {summary['trend']['direction']}"
         + ("" if change is None else f" ({change:+.2f})"))
    pdf.ln(2)
    pdf.image(_charts(week), w=pdf.epw)
    pdf.ln(3)
    line("Top issues", 13, "B", 8)
    if issues.empty:
        line("No recurring issues were found in negative reviews.")
    for i, (_, issue) in enumerate(issues.head(5).iterrows(), 1):
        line(f"{i}. {issue['topic']} [{issue['priority']}]", 11, "B")
        line(f"{issue['negative_reviews']} negative reviews ({issue['share']}% of all reviews)")
        line(f"Example: {issue['example']}", 9, "I", 5)
        pdf.ln(1)
    return bytes(pdf.output())
