# Australian State Premier Approval Ratings Database

Scrapes and consolidates historical approval/satisfaction rating data for Australian state premiers from multiple public sources.

## Quick Start

```bash
cd premier_ratings
pip install -r requirements.txt
python run_all.py
```

## What You Get

Three output files in `data/`:

| File | Format | Use |
|---|---|---|
| `premier_ratings_consolidated.csv` | CSV | Excel, pandas, any tool |
| `premier_ratings_consolidated.parquet` | Parquet | Fast columnar reads in Python/R |
| `premier_ratings.db` | SQLite | SQL queries, DBeaver, etc. |

### Schema

| Column | Description |
|---|---|
| `date` | Poll fieldwork/publication date (YYYY-MM-DD) |
| `state` | NSW, VIC, QLD, WA, SA, TAS |
| `premier` | Premier name |
| `party` | ALP, LIB, LNP |
| `pollster` | Newspoll, Resolve Strategic, Freshwater, etc. |
| `publisher` | Media outlet publishing the poll |
| `sample_size` | Respondents (when known) |
| `approval_pct` | % satisfied/approve |
| `disapproval_pct` | % dissatisfied/disapprove |
| `net_approval` | approval - disapproval |
| `preferred_premier_pct` | % choosing as preferred premier |
| `source_url` | Source URL |
| `notes` | Caveats |

## Running Individual Scrapers

```bash
python run_all.py --only 01      # Wikipedia only
python run_all.py --skip 03 04   # Skip Roy Morgan and Poll Bludger
python 01_scrape_wikipedia.py    # Run directly
```

## Sources (6 scrapers)

| # | Source | Type | Coverage |
|---|---|---|---|
| 01 | Wikipedia | Structured tables | Best starting point, all states |
| 02 | Essential Vision | Archive pages | Intermittent premier ratings |
| 03 | Roy Morgan | Press releases | Monthly with state breakdowns |
| 04 | Poll Bludger | Blog prose parsing | Most comprehensive aggregator |
| 05 | Kevin Bonham | Blog posts | COVID-era Newspoll batches |
| 06 | The Conversation | Article parsing | Adrian Beaumont's roundups |

## Important Caveats

- **Approval ≠ preferred premier** — these are different questions
- **Pollsters use different question wording**: Newspoll = "satisfied/dissatisfied", Resolve = "positive/negative/neutral" (net likeability), DemosAU = "positive/negative/neutral"
- **Small state samples**: WA, SA, TAS from national polls often have n=200-400
- **Pre-2020 data is sparse** — Newspoll only irregularly polled state premiers before COVID
- **COVID era (2020-2021) is the richest period** — Newspoll ran special national batches
- **Text parsing is imperfect** — scrapers 04-06 extract from prose and may miss or misattribute some data points

## Sample Queries (SQLite)

```sql
-- Latest net approval by state
SELECT state, premier, date, net_approval, pollster
FROM premier_ratings
WHERE date = (SELECT MAX(date) FROM premier_ratings p2 WHERE p2.state = premier_ratings.state)
ORDER BY net_approval DESC;

-- Time series for Victoria
SELECT date, premier, net_approval, pollster
FROM premier_ratings
WHERE state = 'VIC'
ORDER BY date;

-- All-time most/least popular premiers
SELECT premier, state, MIN(net_approval) as worst, MAX(net_approval) as best, COUNT(*) as n
FROM premier_ratings
GROUP BY premier, state
ORDER BY best DESC;
```

## Extending

To add a new source, create a new scraper following the pattern:
1. Import from `utils.py`
2. Use `make_row()` to build rows with the standard schema
3. Save with `save_csv(df, "newsource_premier_ratings.csv")`
4. Add the CSV filename to `SOURCE_FILES` in `07_consolidate.py`
