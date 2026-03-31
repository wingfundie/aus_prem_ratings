"""
06_scrape_conversation.py
Scrape The Conversation for Adrian Beaumont's polling roundup articles,
which contain comprehensive state premier approval data.

Beaumont publishes weekly/fortnightly roundups covering all published polls
including state-level premier ratings from Newspoll, Resolve, Freshwater,
DemosAU, RedBridge, and Roy Morgan.

Usage: python 06_scrape_conversation.py
"""

import re
import pandas as pd
from urllib.parse import urljoin

from utils import (
    fetch_page, get_logger, empty_df, make_row, save_csv,
    parse_date_flexible, PREMIER_PARTY,
)

log = get_logger("conversation")

# Adrian Beaumont's author page (primary source from ~2023 onwards)
AUTHOR_URL = "https://theconversation.com/profiles/adrian-beaumont-638891/articles"
# Other authors who cover state polling
AUTHOR_URLS = [
    "https://theconversation.com/profiles/adrian-beaumont-638891/articles",
    # William Bowe also writes for The Conversation occasionally
]

# Search queries — broad set to catch state premier data across years
SEARCH_URLS = [
    "https://theconversation.com/au/search?q=premier+approval+poll&language=en&sort=date",
    "https://theconversation.com/au/search?q=newspoll+premier+state&language=en&sort=date",
    "https://theconversation.com/au/search?q=state+poll+premier+net+approval&language=en&sort=date",
    "https://theconversation.com/au/search?q=premier+satisfaction+newspoll&language=en&sort=date",
    "https://theconversation.com/au/search?q=state+election+poll+preferred+premier&language=en&sort=date",
    "https://theconversation.com/au/search?q=premier+satisfied+dissatisfied&language=en&sort=date",
    # State-specific searches
    "https://theconversation.com/au/search?q=victorian+poll+premier&language=en&sort=date",
    "https://theconversation.com/au/search?q=nsw+poll+premier&language=en&sort=date",
    "https://theconversation.com/au/search?q=queensland+poll+premier&language=en&sort=date",
    "https://theconversation.com/au/search?q=south+australian+poll+premier&language=en&sort=date",
    "https://theconversation.com/au/search?q=western+australian+poll+premier&language=en&sort=date",
    "https://theconversation.com/au/search?q=tasmanian+poll+premier&language=en&sort=date",
    # Year-specific for older coverage (before Beaumont's regular series)
    "https://theconversation.com/au/search?q=newspoll+state+premier+2015&language=en&sort=date",
    "https://theconversation.com/au/search?q=newspoll+state+premier+2016&language=en&sort=date",
    "https://theconversation.com/au/search?q=newspoll+state+premier+2017&language=en&sort=date",
    "https://theconversation.com/au/search?q=newspoll+state+premier+2018&language=en&sort=date",
    "https://theconversation.com/au/search?q=newspoll+state+premier+2019&language=en&sort=date",
    "https://theconversation.com/au/search?q=state+election+poll+2020&language=en&sort=date",
    "https://theconversation.com/au/search?q=state+election+poll+2021&language=en&sort=date",
    "https://theconversation.com/au/search?q=state+election+poll+2022&language=en&sort=date",
]

# Known high-value articles with state premier rating data
KNOWN_ARTICLES = [
    # 2026
    "https://theconversation.com/two-victorian-polls-have-one-nation-at-23-24-but-differ-on-which-party-is-in-the-lead-277331",
    "https://theconversation.com/the-coalition-leads-in-victorian-demosau-poll-with-one-nation-posting-21-support-275791",
    # 2025
    "https://theconversation.com/coalitions-primary-vote-plunges-to-record-low-and-one-nation-surges-to-record-high-in-newspoll-268563",
    "https://theconversation.com/labor-maintains-dominant-lead-in-redbridge-poll-despite-expenses-claims-271525",
    "https://theconversation.com/albanese-records-worst-newspoll-ratings-this-term-victorian-labors-primary-plunges-248222",
    # 2021 (COVID-era premier ratings)
    "https://theconversation.com/coalition-still-well-ahead-in-nsw-poll-newspoll-premiers-ratings-and-wa-upper-house-electoral-reforms-168259",
    # 2020 (COVID premier approval articles)
    "https://theconversation.com/blunders-aside-most-australians-believe-state-premiers-have-been-effective-leaders-during-pandemic-147998",
    # State election coverage articles
    "https://theconversation.com/queensland-election-2024-polls-tracker-241153",
    "https://theconversation.com/nsw-election-2023-polls-tracker-196883",
    "https://theconversation.com/victorian-election-2022-polls-tracker-192853",
    "https://theconversation.com/south-australian-election-2022-polls-tracker-177113",
    "https://theconversation.com/queensland-election-2020-polls-tracker-147741",
    "https://theconversation.com/nsw-election-2019-polls-tracker-113095",
    "https://theconversation.com/victorian-election-2018-polls-tracker-105363",
    "https://theconversation.com/queensland-election-2017-polls-tracker-87235",
]

# Max pages to crawl per search/author query
MAX_SEARCH_PAGES = 5


def parse_conversation_article(url: str) -> pd.DataFrame:
    """
    Parse a Conversation article for state premier approval data.
    Articles contain poll data embedded in analysis text.
    """
    log.info(f"Parsing: {url}")
    soup = fetch_page(url)
    if not soup:
        return empty_df()
    
    rows = []
    
    # Get article date
    date_el = soup.find("time")
    page_date = None
    if date_el:
        date_str = date_el.get("datetime", "") or date_el.get_text(strip=True)
        page_date = parse_date_flexible(date_str)
    
    # Get article text
    content = soup.find("div", class_="content-body") or soup.find("article") or soup
    text = content.get_text(separator=" ")
    
    # Search for premier approval patterns
    for name, (state, party) in PREMIER_PARTY.items():
        surname = name.split()[-1]
        if surname.lower() not in text.lower():
            continue
        
        # Find all mentions and extract data from context
        for match in re.finditer(re.escape(surname), text, re.IGNORECASE):
            start = max(0, match.start() - 100)
            end = min(len(text), match.end() + 600)
            context = text[start:end]
            
            approval = None
            disapproval = None
            net = None
            pollster = None
            sample_size = None
            
            # Pattern: "XX% approval/satisfied ... YY% disapproval/dissatisfied"
            appr = re.search(r"(\d{1,2})%?\s*(?:approval|satisfied|positive)", context, re.IGNORECASE)
            disapp = re.search(r"(\d{1,2})%?\s*(?:disapproval|dissatisfied|negative)", context, re.IGNORECASE)
            
            if appr:
                approval = float(appr.group(1))
            if disapp:
                disapproval = float(disapp.group(1))
            
            # Pattern: "net approval/likeability of +/-XX" or "net +/-XX"
            net_match = re.search(
                r"net\s*(?:approval|likeability|rating|satisfaction|positive)?\s*"
                r"(?:of\s*|was\s*|is\s*)?([+-]\s*\d{1,2})",
                context, re.IGNORECASE
            )
            if net_match:
                net = float(net_match.group(1).replace(" ", ""))
            
            # Pattern: "minus XX" / "plus XX" nearby
            if net is None:
                minus_match = re.search(r"(?:minus|negative)\s*(\d{1,2})", context, re.IGNORECASE)
                plus_match = re.search(r"(?:plus|positive)\s*(\d{1,2})", context, re.IGNORECASE)
                if minus_match:
                    net = -float(minus_match.group(1))
                elif plus_match:
                    net = float(plus_match.group(1))
            
            # Identify pollster from broader context
            broad_start = max(0, match.start() - 500)
            broad_context = text[broad_start:end]
            
            pollster_map = [
                (r"Newspoll", "Newspoll"),
                (r"Resolve\s*Strategic|Resolve", "Resolve Strategic"),
                (r"Freshwater\s*Strategy|Freshwater", "Freshwater Strategy"),
                (r"DemosAU|Demos\s*AU", "DemosAU"),
                (r"RedBridge|Red\s*Bridge", "RedBridge Group"),
                (r"Essential", "Essential Research"),
                (r"Roy\s*Morgan|Morgan", "Roy Morgan"),
                (r"YouGov", "YouGov"),
            ]
            for pattern, pname in pollster_map:
                if re.search(pattern, broad_context, re.IGNORECASE):
                    pollster = pname
                    break
            
            # Sample size
            sample_match = re.search(r"sample\s*(?:of\s*)?(\d{3,4})", broad_context, re.IGNORECASE)
            if sample_match:
                sample_size = int(sample_match.group(1))
            
            has_data = any(x is not None for x in [approval, disapproval, net])
            if has_data:
                already = any(
                    r["premier"] == name 
                    and r.get("approval_pct") == approval 
                    and r.get("net_approval") == net
                    for r in rows
                )
                if not already:
                    rows.append(make_row(
                        date=page_date,
                        state=state,
                        premier=name,
                        party=party,
                        pollster=pollster or "Unknown",
                        publisher="The Conversation",
                        sample_size=sample_size,
                        approval_pct=approval,
                        disapproval_pct=disapproval,
                        net_approval=net,
                        source_url=url,
                    ))
                    break  # One entry per premier per article
    
    if rows:
        log.info(f"  Found {len(rows)} data points")
    return pd.DataFrame(rows) if rows else empty_df()


def find_articles() -> list[str]:
    """Find relevant articles from The Conversation, going back to 2015."""
    urls = set(KNOWN_ARTICLES)
    
    # Crawl author pages (with pagination)
    for author_url in AUTHOR_URLS:
        log.info(f"Crawling author: {author_url}")
        for page in range(1, 20):  # Up to 20 pages of author articles
            paged_url = f"{author_url}?page={page}" if page > 1 else author_url
            soup = fetch_page(paged_url)
            if not soup:
                break
            
            found_any = False
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "theconversation.com" in href and re.search(r"-\d{5,}", href):
                    urls.add(href)
                    found_any = True
            
            if not found_any:
                break
    
    # Search pages (with pagination)
    for search_url in SEARCH_URLS:
        log.info(f"Searching: {search_url}")
        for page in range(1, MAX_SEARCH_PAGES + 1):
            paged_url = f"{search_url}&page={page}" if page > 1 else search_url
            soup = fetch_page(paged_url)
            if not soup:
                break
            
            found_any = False
            for a in soup.find_all("a", href=True):
                href = a["href"]
                title = a.get_text(strip=True).lower()
                if any(kw in title for kw in ["poll", "newspoll", "premier", "state",
                                               "election", "approval", "voting"]):
                    full_url = urljoin("https://theconversation.com", href)
                    if re.search(r"-\d{5,}", full_url):
                        urls.add(full_url)
                        found_any = True
            
            if not found_any:
                break
    
    log.info(f"Total articles to scrape: {len(urls)}")
    return list(urls)


def main():
    log.info("=" * 60)
    log.info("The Conversation Premier Ratings Scraper")
    log.info("=" * 60)
    
    all_dfs = []
    urls = find_articles()
    
    for url in urls:
        df = parse_conversation_article(url)
        if not df.empty:
            all_dfs.append(df)
    
    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["date", "state", "premier", "pollster", "approval_pct", "net_approval"],
            keep="first"
        )
        combined = combined.sort_values(["state", "date"]).reset_index(drop=True)
        save_csv(combined, "conversation_premier_ratings.csv")
        log.info(f"\nTotal: {len(combined)} records from The Conversation")
    else:
        log.warning("No data extracted from The Conversation")
        save_csv(empty_df(), "conversation_premier_ratings.csv")


if __name__ == "__main__":
    main()
