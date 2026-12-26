# Feedback Intelligence System

Collects app reviews and survey answers, measures sentiment, ranks recurring issues and creates a weekly PDF report.

[Watch the demo video](https://youtu.be/8e_zGakDL4Q) (1 min 28 s, computer-generated narration)

![Dashboard](docs/dashboard.png)

![Issues and reviews](docs/issues.png)

## Setup

Requires Python 3.10 or later. No API keys are needed.

```
python -m venv .venv
.venv\Scripts\activate        # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
streamlit run app.py
```

Or with Docker, keeping the saved reviews in a volume, then open http://localhost:8501:

```
docker build -t feedback .
docker run -p 127.0.0.1:8501:8501 -v feedback-data:/data feedback
```

On the left, enter the app IDs and select **Load feedback**.

- Google Play ID: the `id=` part of the store URL, for example `com.spotify.music`
- App Store ID: the number after `id` in the store URL, for example `324684580`
- CSV: columns `date` and `text`, plus an optional `rating` from 1 to 5. See `sample_survey.csv`.

## How it works

| File | Purpose |
|---|---|
| `fetchers.py` | Google Play, App Store RSS and CSV, all converted to one format |
| `analysis.py` | Sentiment, trends and issue priorities |
| `storage.py` | Saved reviews in SQLite |
| `report.py` | PDF report for the latest 7 days in the current view |
| `app.py` | Streamlit dashboard |
| `test_feedback.py` | Tests |

- **Sentiment:** the VADER text score averaged with the star rating when there is one. Confidence is a heuristic based on the strength of the score, not a calibrated probability.
- **Trend:** average sentiment in the later half of the period against the earlier half. A change above 0.1 counts as improving or declining. Each half needs at least 5 reviews.
- **Priority:** *critical* means a topic appears in at least 10% of all reviews as a negative review (minimum 5), *high* means at least 5% (minimum 3).
- **Themes:** TF-IDF and NMF topic modelling groups negative reviews by shared words, which shows complaints the keyword topics do not cover.
- **History:** every download is saved in `data/feedback.db` (change it with the `FEEDBACK_DB` variable), so trends grow longer with each run. If a store is offline, its saved reviews are still shown.
- **Errors:** App Store requests are retried on rate limits and server errors. If one source fails, a warning is shown and the others still load. Store results are cached for 15 minutes.

## Development

```
pip install -r requirements-dev.txt
mypy .
pytest
```

GitHub Actions runs the type check and tests on Python 3.10 and 3.13, then builds the Docker image and checks that it starts.

## Limits

- English text only.
- The App Store feed returns at most 500 recent reviews per country. For very popular apps this can cover only a day or two, so load it regularly to build up history, or add a CSV.
- Issue priorities use keywords, so unusual wording is only caught by the themes.
- There are no user accounts: everyone who can open the dashboard shares the saved reviews, including uploaded surveys.
