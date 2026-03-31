"""
02_scrape_essential.py
Scrape the Essential Vision (Essential Research) archive for state premier
performance/approval data.

The Essential Report periodically asks: "Do you approve or disapprove of
the job <NAME> is doing as State Premier?"

Key URL: https://essentialvision.com.au/category/essentialreport
Direct premier page: https://essentialvision.com.au/performance-of-state-premiers

Usage: python 02_scrape_essential.py
"""

import re
import pandas as pd
from bs4 import BeautifulSoup

from utils import (
    fetch_page, get_logger, empty_df, make_row, save_csv,
    parse_percentage, parse_date_flexible, normalize_premier_name,
    PREMIER_PARTY,
)

log = get_logger("essential")

# Known Essential Vision pages with premier approval data
DIRECT_PAGES = [
    "https://essentialvision.com.au/performance-of-state-premiers",
    "https://essentialvision.com.au/performance-of-state-premiers-2",
    "https://essentialvision.com.au/performance-of-state-premiers-3",
]

# Search for more pages in the archive
ARCHIVE_SEARCH_URL = "https://essentialvision.com.au/?s=state+premier+approval"
ARCHIVE_CATEGORY_URL = "https://essentialvision.com.au/category/essentialreport"


def parse_essential_premier_page(url: str) -> pd.DataFrame:
    """
    Parse an Essential Vision page about state premier performance.
    These pages typically have tables or text with approve/disapprove percentages.
    """
    log.info(f"Parsing: {url}")
    soup = fetch_page(url)
    if not soup:
        return empty_df()
    
    rows = []
    
    # Try to get the publication date from the page
    date_el = soup.find("time") or soup.find("span", class_="date")
    page_date = None
    if date_el:
        page_date = parse_date_flexible(date_el.get_text(strip=True))
    
    # Method 1: Look for structured tables
    for table in soup.find_all("table"):
        trs = table.find_all("tr")
        if len(trs) < 2:
            continue
        
        headers = [th.get_text(strip=True) for th in trs[0].find_all(["th", "td"])]
        
        for tr in trs[1:]:
            cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
            if len(cells) < 2:
                continue
            
            # Try to identify: Premier name | Approve | Disapprove | ...
            name_candidate = cells[0]
            premier_match = None
            state = None
            party = None
            
            for known_name, (s, p) in PREMIER_PARTY.items():
                if known_name.split()[-1] in name_candidate:
                    premier_match = known_name
                    state = s
                    party = p
                    break
            
            if premier_match and len(cells) >= 2:
                approval = parse_percentage(cells[1]) if len(cells) > 1 else None
                disapproval = parse_percentage(cells[2]) if len(cells) > 2 else None
                
                rows.append(make_row(
                    date=page_date,
                    state=state,
                    premier=premier_match,
                    party=party,
                    pollster="Essential Research",
                    publisher="Essential Vision",
                    approval_pct=approval,
                    disapproval_pct=disapproval,
                    source_url=url,
                ))
    
    # Method 2: Parse from text content
    content = soup.find("div", class_="entry-content") or soup.find("article") or soup
    text = content.get_text()
    
    # Pattern: "Premier Name ... XX% approval ... YY% disapproval"
    # or "Name has XX% approval" or "Name is on +/-XX"
    for name, (state, party) in PREMIER_PARTY.items():
        surname = name.split()[-1]
        # Look for approval/disapproval near the name
        pattern = re.compile(
            rf"{surname}.*?(\d{{1,2}})%?\s*(?:approval|approv|satisfied)"
            rf".*?(\d{{1,2}})%?\s*(?:disapproval|disapprov|dissatisfied)",
            re.IGNORECASE | re.DOTALL
        )
        match = pattern.search(text)
        if match:
            approval = float(match.group(1))
            disapproval = float(match.group(2))
            # Avoid duplicates with table data
            already_found = any(
                r["premier"] == name and r["approval_pct"] == approval
                for r in rows
            )
            if not already_found:
                rows.append(make_row(
                    date=page_date,
                    state=state,
                    premier=name,
                    party=party,
                    pollster="Essential Research",
                    publisher="Essential Vision",
                    approval_pct=approval,
                    disapproval_pct=disapproval,
                    source_url=url,
                ))
    
    if rows:
        log.info(f"  Found {len(rows)} data points")
    return pd.DataFrame(rows) if rows else empty_df()


def find_premier_pages_in_archive() -> list[str]:
    """Search the Essential Vision archive for pages about premier approval."""
    log.info("Searching Essential Vision archive...")
    urls = set()
    
    # Multiple search queries
    search_queries = [
        "https://essentialvision.com.au/?s=state+premier+approval",
        "https://essentialvision.com.au/?s=state+premier",
        "https://essentialvision.com.au/?s=premier+performance",
        "https://essentialvision.com.au/?s=premier+satisfaction",
        "https://essentialvision.com.au/?s=state+leader",
    ]
    for search_url in search_queries:
        soup = fetch_page(search_url)
        if soup:
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "premier" in href.lower() or "state" in href.lower():
                    if "essentialvision.com.au" in href:
                        urls.add(href)
    
    # Category pages — crawl deep (Essential archive goes back to ~2014)
    # 50 pages should cover ~2015-2026
    for page_num in range(1, 51):
        cat_url = f"{ARCHIVE_CATEGORY_URL}/page/{page_num}/"
        soup = fetch_page(cat_url)
        if not soup:
            break
        
        found_any = False
        for a in soup.find_all("a", href=True):
            href = a["href"]
            title = a.get_text(strip=True).lower()
            if any(kw in title for kw in ["premier", "state leader", "performance of",
                                           "state government", "approval"]):
                if "essentialvision.com.au" in href:
                    urls.add(href)
                    found_any = True
        
        if not found_any and page_num > 10:
            log.info(f"  No relevant links found on page {page_num}, stopping crawl")
            break
    
    # Year-based archive pages
    for year in range(2015, 2027):
        for month in range(1, 13):
            archive_url = f"https://essentialvision.com.au/{year}/{month:02d}/"
            soup = fetch_page(archive_url, delay=(0.5, 1.5))
            if not soup:
                continue
            for a in soup.find_all("a", href=True):
                href = a["href"]
                title = a.get_text(strip=True).lower()
                if any(kw in title for kw in ["premier", "state leader", "performance"]):
                    if "essentialvision.com.au" in href:
                        urls.add(href)
    
    log.info(f"Found {len(urls)} potential pages in archive")
    return list(urls)


def main():
    log.info("=" * 60)
    log.info("Essential Vision Premier Ratings Scraper")
    log.info("=" * 60)
    
    all_dfs = []
    
    # Scrape known direct pages
    for url in DIRECT_PAGES:
        df = parse_essential_premier_page(url)
        if not df.empty:
            all_dfs.append(df)
    
    # Find and scrape additional pages from archive
    archive_urls = find_premier_pages_in_archive()
    for url in archive_urls:
        if url not in DIRECT_PAGES:
            df = parse_essential_premier_page(url)
            if not df.empty:
                all_dfs.append(df)
    
    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["date", "state", "premier", "approval_pct"],
            keep="first"
        )
        combined = combined.sort_values(["state", "date"]).reset_index(drop=True)
        save_csv(combined, "essential_premier_ratings.csv")
        log.info(f"\nTotal: {len(combined)} records from Essential Vision")
    else:
        log.warning("No data extracted from Essential Vision")
        save_csv(empty_df(), "essential_premier_ratings.csv")


if __name__ == "__main__":
    main()
