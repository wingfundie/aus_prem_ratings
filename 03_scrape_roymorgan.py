"""
03_scrape_roymorgan.py
Scrape Roy Morgan's publicly available findings for state premier approval data.

Roy Morgan publishes free press releases at roymorgan.com/findings/
that sometimes include state-level leader approval breakdowns.

Usage: python 03_scrape_roymorgan.py
"""

import re
import pandas as pd
from bs4 import BeautifulSoup

from utils import (
    fetch_page, get_logger, empty_df, make_row, save_csv,
    parse_percentage, parse_date_flexible, PREMIER_PARTY,
)

log = get_logger("roymorgan")

# Roy Morgan findings search
SEARCH_URLS = [
    "https://www.roymorgan.com/findings?search=premier+approval",
    "https://www.roymorgan.com/findings?search=state+premier",
    "https://www.roymorgan.com/findings?search=premier+satisfaction",
    "https://www.roymorgan.com/findings?search=premier+rating",
    "https://www.roymorgan.com/findings?search=state+voting+intention",
    "https://www.roymorgan.com/findings?search=state+election",
    "https://www.roymorgan.com/findings?search=premier+approve",
    "https://www.roymorgan.com/findings?search=better+premier",
]

# Generate year-based search URLs for 2015-2026
for _yr in range(2015, 2027):
    SEARCH_URLS.append(f"https://www.roymorgan.com/findings?search=premier+{_yr}")
    SEARCH_URLS.append(f"https://www.roymorgan.com/findings?search=state+voting+{_yr}")

# Known findings pages with premier data
KNOWN_PAGES = [
    # Victorian state polls
    "https://www.roymorgan.com/findings/10133-victorian-state-voting-intention-february-2026",
    # Add more known URLs as discovered during initial runs
]


def parse_roymorgan_page(url: str) -> pd.DataFrame:
    """
    Parse a Roy Morgan findings page for premier approval data.
    Data is typically embedded in the article text, not in tables.
    """
    log.info(f"Parsing: {url}")
    soup = fetch_page(url)
    if not soup:
        return empty_df()
    
    rows = []
    
    # Get publication date
    date_el = soup.find("time") or soup.find("meta", {"property": "article:published_time"})
    page_date = None
    if date_el:
        date_str = date_el.get("content", "") or date_el.get("datetime", "") or date_el.get_text(strip=True)
        page_date = parse_date_flexible(date_str)
    
    # Get article text
    article = soup.find("article") or soup.find("div", class_="content") or soup
    text = article.get_text()
    
    # Look for approval/disapproval patterns near premier names
    for name, (state, party) in PREMIER_PARTY.items():
        surname = name.split()[-1]
        
        # Pattern: "approve ... XX% ... disapprove ... YY%"
        # near the premier's name
        patterns = [
            # "Name ... XX% approve ... YY% disapprove"
            rf"{surname}.*?(\d{{1,2}})%?\s*(?:approve|approval|satisfied).*?(\d{{1,2}})%?\s*(?:disapprove|disapproval|dissatisfied)",
            # "approval of Name ... XX% ... disapproval ... YY%"
            rf"(?:approval|satisfaction).*?{surname}.*?(\d{{1,2}})%.*?(\d{{1,2}})%",
            # "Name ... +/-XX net approval"
            rf"{surname}.*?([+-]?\d{{1,2}})%?\s*(?:net|approval)",
        ]
        
        for pattern in patterns:
            match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
            if match:
                groups = match.groups()
                if len(groups) >= 2:
                    approval = float(groups[0])
                    disapproval = float(groups[1])
                    rows.append(make_row(
                        date=page_date,
                        state=state,
                        premier=name,
                        party=party,
                        pollster="Roy Morgan",
                        publisher="Roy Morgan",
                        approval_pct=approval,
                        disapproval_pct=disapproval,
                        source_url=url,
                    ))
                elif len(groups) == 1:
                    net = float(groups[0])
                    rows.append(make_row(
                        date=page_date,
                        state=state,
                        premier=name,
                        party=party,
                        pollster="Roy Morgan",
                        publisher="Roy Morgan",
                        net_approval=net,
                        source_url=url,
                    ))
                break  # Use first match per premier
    
    # Also look for tables
    for table in soup.find_all("table"):
        trs = table.find_all("tr")
        for tr in trs:
            cells = [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]
            cell_text = " ".join(cells).lower()
            
            for name, (state, party) in PREMIER_PARTY.items():
                if name.split()[-1].lower() in cell_text:
                    # Try to extract numbers
                    nums = [parse_percentage(c) for c in cells if parse_percentage(c) is not None]
                    if len(nums) >= 2:
                        already = any(r["premier"] == name for r in rows)
                        if not already:
                            rows.append(make_row(
                                date=page_date,
                                state=state,
                                premier=name,
                                party=party,
                                pollster="Roy Morgan",
                                publisher="Roy Morgan",
                                approval_pct=nums[0],
                                disapproval_pct=nums[1],
                                source_url=url,
                            ))
    
    if rows:
        log.info(f"  Found {len(rows)} data points")
    return pd.DataFrame(rows) if rows else empty_df()


def find_relevant_findings() -> list[str]:
    """Search Roy Morgan's findings for relevant pages."""
    log.info("Searching Roy Morgan findings...")
    urls = set(KNOWN_PAGES)
    
    for search_url in SEARCH_URLS:
        soup = fetch_page(search_url)
        if not soup:
            continue
        
        for a in soup.find_all("a", href=True):
            href = a["href"]
            title = a.get_text(strip=True).lower()
            if any(kw in title for kw in ["premier", "state voting", "state election"]):
                full_url = href if href.startswith("http") else f"https://www.roymorgan.com{href}"
                urls.add(full_url)
    
    log.info(f"Found {len(urls)} potential pages")
    return list(urls)


def main():
    log.info("=" * 60)
    log.info("Roy Morgan Premier Ratings Scraper")
    log.info("=" * 60)
    
    all_dfs = []
    urls = find_relevant_findings()
    
    for url in urls:
        df = parse_roymorgan_page(url)
        if not df.empty:
            all_dfs.append(df)
    
    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["date", "state", "premier", "approval_pct"],
            keep="first"
        )
        combined = combined.sort_values(["state", "date"]).reset_index(drop=True)
        save_csv(combined, "roymorgan_premier_ratings.csv")
        log.info(f"\nTotal: {len(combined)} records from Roy Morgan")
    else:
        log.warning("No data extracted from Roy Morgan")
        save_csv(empty_df(), "roymorgan_premier_ratings.csv")


if __name__ == "__main__":
    main()
