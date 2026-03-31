# Australian State Premier Approval Ratings — Data Collection Plan

## Objective
Build a consolidated time-series database of Australian state/territory premier approval ratings, indexed by date, state, premier name, pollster, and metric type (approval %, disapproval %, net approval, preferred premier).

---

## Data Architecture

### Schema: `premier_approval_ratings`
| Column | Type | Description |
|---|---|---|
| date | DATE | Poll fieldwork end date (or publication date if fieldwork unknown) |
| state | TEXT | NSW, VIC, QLD, WA, SA, TAS, ACT, NT |
| premier | TEXT | Name of the premier |
| party | TEXT | ALP, LIB, NAT, LNP |
| pollster | TEXT | Newspoll, Resolve, Freshwater, Essential, Roy Morgan, DemosAU, RedBridge |
| publisher | TEXT | The Australian, SMH, Herald Sun, etc. |
| sample_size | INT | n respondents (nullable) |
| approval_pct | FLOAT | % satisfied/approve |
| disapproval_pct | FLOAT | % dissatisfied/disapprove |
| net_approval | FLOAT | approval - disapproval |
| preferred_premier_pct | FLOAT | % choosing this leader as preferred premier (nullable) |
| source_url | TEXT | URL of source |
| notes | TEXT | Any caveats (methodology change, COVID special, etc.) |

### Output Format
- SQLite database: `premier_ratings.db`
- CSV export: `premier_ratings.csv`
- Parquet export: `premier_ratings.parquet`

---

## Source Hierarchy (ordered by scrapability × coverage)

### Tier 1: Structured, freely accessible, high coverage
These are the primary targets for automated scraping.

#### 1. Wikipedia — State Election Opinion Polling Pages
- **What**: HTML tables with pollster, date, approval, disapproval, preferred premier
- **Coverage**: Each upcoming/recent state election has a dedicated page
- **Format**: Well-structured HTML tables, easy to parse with BeautifulSoup
- **URLs follow pattern**: `https://en.wikipedia.org/wiki/Opinion_polling_for_the_{year}_{state}_state_election`
- **Historical depth**: Usually covers the current electoral cycle (3-4 years)
- **Key pages to scrape**:
  - Opinion polling for the 2026 Victorian state election
  - Opinion polling for the 2026 South Australian state election (just held March 2026)
  - Opinion polling for the next New South Wales state election (2027)
  - Opinion polling for the next Queensland state election (2028)
  - Opinion polling for the next Western Australian state election (2029)
  - Opinion polling for the next Tasmanian state election (2028)
  - Plus PREVIOUS election pages for historical data:
    - 2022 Victorian state election
    - 2023 NSW state election
    - 2024 Queensland state election
    - 2025 WA state election (if it existed)
    - 2022 SA state election
    - 2024 Tasmanian state election
- **Scraping approach**: requests + BeautifulSoup, parse all tables, identify leader rating tables

#### 2. Essential Vision Archive (essentialvision.com.au)
- **What**: Public archive of Essential Research polling reports
- **Coverage**: Federal + intermittent state premier ratings
- **Format**: Blog-style posts with embedded data
- **Key URL**: `https://essentialvision.com.au/performance-of-state-premiers`
- **Scraping approach**: Crawl category pages, extract poll data from HTML

#### 3. Roy Morgan (roymorgan.com/findings/)
- **What**: Free press releases with state-level data
- **Coverage**: Monthly federal polls with state breakdowns, occasional state premier approval
- **Format**: HTML with embedded tables and text
- **Scraping approach**: Search their findings archive for "premier" or "state" keywords

### Tier 2: Semi-structured, freely accessible, moderate coverage

#### 4. The Poll Bludger (pollbludger.net)
- **What**: Blog posts aggregating all published polls with numerical data in text
- **Coverage**: Comprehensive — captures virtually every published poll
- **Format**: Blog posts with polls reported in text (not tables)
- **Key sections**: State politics category pages, BludgerTrack data pages
- **Scraping approach**: Crawl blog posts, use regex/NLP to extract poll numbers
- **Challenge**: Data is embedded in prose, not structured tables

#### 5. Kevin Bonham's Blog (kevinbonham.blogspot.com)
- **What**: Detailed psephological analysis with historical Newspoll records
- **Coverage**: Particularly strong on COVID-era premier ratings and Tasmanian politics
- **Format**: Blog posts with numbers in text
- **Key posts**: State premier Newspoll batches (April 2020, June 2020, etc.)
- **Scraping approach**: Target specific known posts about premier ratings

#### 6. Adrian Beaumont / The Conversation
- **What**: Weekly poll roundups covering all state polls
- **Coverage**: 2023-present, very comprehensive
- **Format**: Article text with numbers
- **URL pattern**: theconversation.com articles by Adrian Beaumont
- **Scraping approach**: Search + parse articles

### Tier 3: Paywalled or restricted — manual collection required

#### 7. The Australian (theaustralian.com.au) — Newspoll
- **Paywalled**. The primary Newspoll data source.
- **Workaround**: Data is reproduced on Wikipedia and Poll Bludger within days of publication
- **Manual option**: If you have a subscription, can scrape the polling data pages

#### 8. Nine Newspapers (SMH, Age, Brisbane Times) — Resolve Strategic
- **Soft paywall** (limited free articles)
- **Workaround**: Data reproduced on Poll Bludger and The Conversation

#### 9. Herald Sun — Freshwater Strategy
- **Paywalled** (News Corp)
- **Workaround**: Data reproduced on Poll Bludger

---

## Scraping Scripts — Execution Order

### Phase 1: Wikipedia (highest ROI)
Script: `01_scrape_wikipedia.py`
- Scrape all state election opinion polling pages
- Parse HTML tables for leader approval data
- Output: `wiki_premier_ratings.csv`

### Phase 2: Essential Vision
Script: `02_scrape_essential.py`
- Crawl the Essential Vision archive
- Extract premier performance data
- Output: `essential_premier_ratings.csv`

### Phase 3: Roy Morgan
Script: `03_scrape_roymorgan.py`
- Search Roy Morgan findings for state premier data
- Parse press releases
- Output: `roymorgan_premier_ratings.csv`

### Phase 4: Poll Bludger
Script: `04_scrape_pollbludger.py`
- Crawl state politics category pages
- Use regex to extract poll data from blog text
- Output: `pollbludger_premier_ratings.csv`

### Phase 5: Kevin Bonham
Script: `05_scrape_bonham.py`
- Target known premier rating posts
- Extract COVID-era batch data
- Output: `bonham_premier_ratings.csv`

### Phase 6: The Conversation (Adrian Beaumont)
Script: `06_scrape_conversation.py`
- Search for Beaumont's poll roundup articles
- Parse state premier data from text
- Output: `conversation_premier_ratings.csv`

### Phase 7: Consolidation
Script: `07_consolidate.py`
- Merge all CSVs
- Deduplicate (same poll reported across multiple sources)
- Normalize premier names, dates, pollster names
- Build SQLite database
- Export final CSV and Parquet

---

## Known Data Gaps & Caveats

1. **Pre-2018 state premier approval data is very sparse** — Newspoll only irregularly polled state premiers before COVID made it a hot topic
2. **COVID era (2020-2021) has the richest data** — Newspoll ran special national batches of all 6 state premiers multiple times
3. **Methodology varies across pollsters**: Newspoll asks "satisfied/dissatisfied", Resolve asks "positive/negative/neutral" (net likeability, not approval), DemosAU asks "positive/negative/neutral". These are NOT directly comparable but can be stored with metadata
4. **Small state sample sizes**: WA, SA, TAS samples from national polls are often 200-400 respondents, making margins of error large (±5-7%)
5. **Wikipedia tables are maintained by volunteers** — data should be cross-referenced where possible
6. **Preferred premier ≠ approval** — these are different questions but both useful signals

---

## Expected Output Coverage

| State | Approx. Start | Approx. Data Points | Primary Pollsters |
|---|---|---|---|
| VIC | ~2014 | 120-200 | Newspoll, Resolve, Freshwater, DemosAU, RedBridge, Roy Morgan |
| NSW | ~2015 | 100-160 | Newspoll, Resolve, DemosAU, Roy Morgan |
| QLD | ~2015 | 80-130 | Newspoll, Resolve, DemosAU, Roy Morgan |
| WA | ~2017 | 50-90 | Newspoll, Roy Morgan |
| SA | ~2015 | 50-90 | Newspoll, DemosAU, Roy Morgan |
| TAS | ~2015 | 30-60 | Newspoll, EMRS, DemosAU |
| NT | ~2016 | 10-30 | Newspoll, Roy Morgan |
| ACT | ~2016 | 10-20 | Roy Morgan |

Total estimated: **500-800+ data points** across all states and pollsters.

Note: Pre-2020 state premier ratings are significantly sparser than post-COVID data.
Newspoll only ran dedicated state premier batches from April 2020 onwards. Before that,
premier ratings appeared in state-specific Newspolls published around election campaigns.
Wikipedia election polling pages are the best source for pre-2020 data.
