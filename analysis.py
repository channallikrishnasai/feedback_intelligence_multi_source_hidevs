"""Sentiment, trends and issue priorities. No network or UI code here."""
import re

import pandas as pd
from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

_vader = SentimentIntensityAnalyzer()

# shortcut: English keywords only, replace with topic modelling for other languages
TOPICS = {
    "Crashes and bugs": r"crash|bug|glitch|freez|broken|not work|doesn'?t work|stopped working|error",
    "Performance": r"\bslow|\blag|loading|buffer|battery",
    "Login and account": r"log ?in|sign ?in|password|account|locked out",
    "Price and billing": r"price|expensive|subscription|charge|refund|billing|premium|\bpay",
    "Ads": r"\bads?\b|advert|commercials",
    "Updates and design": r"update|interface|\bui\b|layout|design",
    "Customer support": r"support|customer service|no response",
    "Feature requests": r"please add|\bwish\b|would be (?:nice|great)|feature|option to",
}


def text_score(text):
    return _vader.polarity_scores(text)["compound"]


def add_sentiment(df):
    """Add score (-1 to 1), sentiment and confidence (0 to 1).

    The score averages the text with the star rating when there is one: short
    or sarcastic reviews are often clear only from the stars.
    """
    df = df.copy()
    text = df["text"].map(text_score).astype(float)
    stars = (df["rating"].astype(float) - 3) / 2
    df["score"] = ((text + stars) / 2).fillna(text)
    df["sentiment"] = "neutral"
    df.loc[df["score"] >= 0.15, "sentiment"] = "positive"
    df.loc[df["score"] <= -0.15, "sentiment"] = "negative"
    strength = df["score"].abs()
    df["confidence"] = (0.5 + strength / 2).where(df["sentiment"] != "neutral", 1 - strength).round(2)
    return df


def halves(df):
    """Split into an earlier and a later half of the time span."""
    middle = df["date"].min() + (df["date"].max() - df["date"].min()) / 2
    return df[df["date"] <= middle], df[df["date"] > middle]


def trend(df, threshold=0.1, minimum=5):
    """Compare average sentiment in the later half of the period with the earlier half."""
    early, late = halves(df)
    if min(len(early), len(late)) < minimum:
        return {"direction": "not enough data", "change": None}
    change = late["score"].mean() - early["score"].mean()
    direction = "improving" if change > threshold else "declining" if change < -threshold else "stable"
    return {"direction": direction, "change": round(change, 2)}


def daily_sentiment(df):
    return df.groupby(df["date"].dt.normalize())["score"].agg(["mean", "count"])


def find_issues(df):
    """Rank topics by how often, and how strongly, they appear in negative reviews."""
    early, late = halves(df)
    negative = df[df["sentiment"] == "negative"]
    rows = []
    for topic, pattern in TOPICS.items():
        def share(part):
            hits = part["text"].str.contains(pattern, flags=re.IGNORECASE)
            return (hits & (part["sentiment"] == "negative")).mean() if len(part) else 0.0

        hits = negative[negative["text"].str.contains(pattern, flags=re.IGNORECASE)]
        if hits.empty:
            continue
        frequency = len(hits) / len(df)
        severity = -hits["score"].mean()
        priority = ("critical" if frequency >= 0.10 and len(hits) >= 5
                    else "high" if frequency >= 0.05 and len(hits) >= 3
                    else "medium" if len(hits) >= 3 else "low")
        rows.append({
            "topic": topic, "priority": priority, "negative_reviews": len(hits),
            "share": round(100 * frequency, 1), "severity": round(severity, 2),
            "change": round(100 * (share(late) - share(early)), 1),
            "example": hits.sort_values("score").iloc[0]["text"][:200],
            "impact": frequency * severity,
        })
    columns = ["topic", "priority", "negative_reviews", "share", "severity", "change", "example", "impact"]
    result = pd.DataFrame(rows, columns=columns).sort_values("impact", ascending=False)
    return result.drop(columns="impact").reset_index(drop=True)


def summarize(df):
    return {
        "total": len(df),
        "average_rating": df["rating"].mean(),
        "positive": (df["sentiment"] == "positive").mean(),
        "negative": (df["sentiment"] == "negative").mean(),
        "trend": trend(df),
    }
