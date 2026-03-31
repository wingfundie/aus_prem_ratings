"""
04_scrape_pollbludger.py
Scrape The Poll Bludger (pollbludger.net) for state premier approval data.

Poll Bludger is the most comprehensive aggregation source for Australian
polling, but data is embedded in blog prose rather than tables.

Usage: python 04_scrape_pollbludger.py
"""

import re
import pandas as pd
from bs4 import BeautifulSoup
from urllib.parse import urljoin

from utils import (
    fetch_page, get_logger, empty_df, make_row, save_csv,
    parse_percentage, parse_date_flexible, PREMIER_PARTY,
)

log = get_logger("pollbludger")

BASE_URL = "https://www.pollbludger.net"

# State politics category pages
STATE_CATEGORY_URLS = {
    "VIC": f"{BASE_URL}/category/victorian-politics/",
    "NSW": f"{BASE_URL}/category/nsw-politics/",
    "QLD": f"{BASE_URL}/category/queensland-politics/",
    "WA": f"{BASE_URL}/category/western-australian-politics/",
    "SA": f"{BASE_URL}/category/south-australian-politics/",
    "TAS": f"{BASE_URL}/category/tasmanian-politics/",
}

# Known posts with Newspoll state premier batches (COVID era, very data-rich)
KNOWN_BATCH_POSTS = [
    # COVID-era Newspoll premier batches (all 6 premiers in each)
    f"{BASE_URL}/2020/04/28/newspoll-state-premiers-approval-ratings/",
    f"{BASE_URL}/2020/06/30/newspoll-state-leaders-coronavirus-polling/",
    f"{BASE_URL}/2020/09/01/newspoll-state-leaders-and-coronavirus-polling-2/",
    f"{BASE_URL}/2020/11/03/newspoll-state-leaders-november-2020/",
    f"{BASE_URL}/2021/02/09/newspoll-state-leaders-february-2021/",
    f"{BASE_URL}/2021/06/22/newspoll-state-leaders-june-2021/",
    f"{BASE_URL}/2021/09/14/newspoll-state-leaders-september-2021/",
    # State-specific election coverage (pre-election polls with premier ratings)
    # QLD 2015
    f"{BASE_URL}/2015/01/31/queensland-state-election-live/",
    # NSW 2015
    f"{BASE_URL}/2015/03/28/nsw-state-election-2015-live/",
    # QLD 2017
    f"{BASE_URL}/2017/11/25/queensland-state-election-2017-live/",
    # VIC 2018
    f"{BASE_URL}/2018/11/24/victorian-state-election-2018-live/",
    # NSW 2019
    f"{BASE_URL}/2019/03/23/nsw-state-election-2019-live/",
    # QLD 2020
    f"{BASE_URL}/2020/10/31/queensland-state-election-2020-live/",
    # WA 2021
    f"{BASE_URL}/2021/03/13/western-australian-state-election-2021-live/",
    # SA 2022
    f"{BASE_URL}/2022/03/19/south-australian-state-election-2022-live/",
    # VIC 2022
    f"{BASE_URL}/2022/11/26/victorian-state-election-2022-live/",
    # NSW 2023
    f"{BASE_URL}/2023/03/25/nsw-state-election-2023-live/",
    # TAS 2024
    f"{BASE_URL}/2024/03/23/tasmanian-state-election-2024-live/",
    # QLD 2024
    f"{BASE_URL}/2024/10/26/queensland-state-election-2024-live/",
    # SA 2026
    f"{BASE_URL}/2026/03/21/south-australian-state-election-2026-live/",
    # BludgerTrack data pages
    f"{BASE_URL}/vic2026/bludgertrack/",
]

# Max pages to crawl per category — need ~50 to reach back to 2015
# (each page has ~10 posts, ~4-6 posts/month, so 50 pages ≈ 500 posts ≈ 7-10 years)
MAX_PAGES_PER_CATEGORY = 50


def extract_approval_from_text(text: str, page_date: str, url: str) -> list[dict]:
    """
    Extract premier approval data from prose text.
    
    Common patterns in Poll Bludger:
    - "Jacinta Allan is at minus 32" / "plus 18"
    - "Allan records ... 26% approval ... 68% disapproval"
    - "net approval rating of plus 18"
    - "Malinauskas is down two on approval to 65% and up four on disapproval to 31%"
    - "McGowan was on +79 (88-9)"
    """
    rows = []
    
    for name, (state, party) in PREMIER_PARTY.items():
        surname = name.split()[-1]
        first_name = name.split()[0] if len(name.split()) > 1 else ""
        
        # Use both full name and surname for matching
        name_variants = [name, surname]
        if first_name:
            name_variants.append(first_name)
        
        for name_var in name_variants:
            if name_var.lower() not in text.lower():
                continue
            
            # Extract context around the name (500 chars)
            for match in re.finditer(re.escape(name_var), text, re.IGNORECASE):
                start = max(0, match.start() - 50)
                end = min(len(text), match.end() + 500)
                context = text[start:end]
                
                approval = None
                disapproval = None
                net = None
                pollster = None
                sample_size = None
                
                # Pattern: "XX% approval ... YY% disapproval" or "XX% satisfied ... YY% dissatisfied"
                appr_match = re.search(
                    r"(\d{1,2})%?\s*(?:approval|satisfied|approve)",
                    context, re.IGNORECASE
                )
                disapp_match = re.search(
                    r"(\d{1,2})%?\s*(?:disapproval|dissatisfied|disapprove)",
                    context, re.IGNORECASE
                )
                
                if appr_match:
                    approval = float(appr_match.group(1))
                if disapp_match:
                    disapproval = float(disapp_match.group(1))
                
                # Pattern: "net approval ... +/-XX" or "is at minus/plus XX"
                net_patterns = [
                    r"net\s*(?:approval|rating|satisfaction).*?(?:of\s*)?([+-]?\s*\d{1,2})",
                    r"(?:is|was|at)\s*(?:at\s*)?(?:minus|negative)\s*(\d{1,2})",
                    r"(?:is|was|at)\s*(?:at\s*)?(?:plus|positive)\s*(\d{1,2})",
                    r"\((\d{1,2})-(\d{1,2})\)",  # Pattern: (88-9) meaning approve-disapprove
                    r"([+-]\d{1,2})%?\s*(?:net|approval)",
                ]
                
                for np in net_patterns:
                    nm = re.search(np, context, re.IGNORECASE)
                    if nm:
                        groups = nm.groups()
                        if len(groups) == 2:
                            # (approve-disapprove) format
                            a, d = float(groups[0]), float(groups[1])
                            if a > d and a > 20:  # Sanity check
                                approval = a
                                disapproval = d
                        elif len(groups) == 1:
                            val_str = groups[0].replace(" ", "")
                            if "minus" in context[nm.start()-20:nm.start()+5].lower():
                                net = -abs(float(val_str))
                            elif "plus" in context[nm.start()-20:nm.start()+5].lower():
                                net = abs(float(val_str))
                            else:
                                net = float(val_str)
                        break
                
                # Try to identify pollster from context
                pollster_patterns = [
                    (r"Newspoll", "Newspoll"),
                    (r"Resolve", "Resolve Strategic"),
                    (r"Freshwater", "Freshwater Strategy"),
                    (r"Essential", "Essential Research"),
                    (r"Roy Morgan|Morgan", "Roy Morgan"),
                    (r"DemosAU|Demos", "DemosAU"),
                    (r"RedBridge|Red\s*Bridge", "RedBridge Group"),
                    (r"YouGov", "YouGov"),
                    (r"EMRS", "EMRS"),
                ]
                
                # Search in broader context
                broad_start = max(0, match.start() - 500)
                broad_context = text[broad_start:end]
                for pattern, pollster_name in pollster_patterns:
                    if re.search(pattern, broad_context, re.IGNORECASE):
                        pollster = pollster_name
                        break
                
                # Sample size
                sample_match = re.search(
                    r"sample\s*(?:of|size)?\s*(?:of\s*)?(\d{3,4})",
                    broad_context, re.IGNORECASE
                )
                if sample_match:
                    sample_size = int(sample_match.group(1))
                
                # Only add if we found actual data
                has_data = any(x is not None for x in [approval, disapproval, net])
                if has_data:
                    # Avoid duplicate entries for the same person from same text
                    already = any(
                        r["premier"] == name and r.get("approval_pct") == approval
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
                            publisher="The Poll Bludger",
                            sample_size=sample_size,
                            approval_pct=approval,
                            disapproval_pct=disapproval,
                            net_approval=net,
                            source_url=url,
                        ))
                        break  # One entry per name per context window
    
    return rows


def scrape_post(url: str) -> pd.DataFrame:
    """Scrape a single Poll Bludger post."""
    log.info(f"Scraping post: {url}")
    soup = fetch_page(url)
    if not soup:
        return empty_df()
    
    # Get post date
    date_el = soup.find("time")
    page_date = None
    if date_el:
        date_str = date_el.get("datetime", "") or date_el.get_text(strip=True)
        page_date = parse_date_flexible(date_str)
    
    # Get post content
    content = soup.find("div", class_="entry-content") or soup.find("article") or soup
    text = content.get_text(separator=" ")
    
    rows = extract_approval_from_text(text, page_date, url)
    
    if rows:
        log.info(f"  Found {len(rows)} data points")
    return pd.DataFrame(rows) if rows else empty_df()


def find_posts_from_category(category_url: str, max_pages: int = MAX_PAGES_PER_CATEGORY) -> list[str]:
    """Crawl category pages to find relevant posts."""
    post_urls = []
    
    for page_num in range(1, max_pages + 1):
        if page_num == 1:
            url = category_url
        else:
            url = f"{category_url}page/{page_num}/"
        
        log.info(f"  Crawling category page {page_num}: {url}")
        soup = fetch_page(url)
        if not soup:
            break
        
        # Find post links
        articles = soup.find_all("article") or soup.find_all("div", class_="post")
        if not articles:
            # Try finding links to posts
            found_any = False
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if (BASE_URL in href and 
                    "/category/" not in href and 
                    "/page/" not in href and
                    "/tag/" not in href and
                    re.search(r"/\d{4}/\d{2}/", href)):
                    post_urls.append(href)
                    found_any = True
            if not found_any:
                break
        else:
            for article in articles:
                link = article.find("a", href=True)
                if link:
                    href = link["href"]
                    full_url = urljoin(BASE_URL, href)
                    post_urls.append(full_url)
    
    # Deduplicate while preserving order
    seen = set()
    unique = []
    for url in post_urls:
        if url not in seen:
            seen.add(url)
            unique.append(url)
    
    return unique


def main():
    log.info("=" * 60)
    log.info("Poll Bludger Premier Ratings Scraper")
    log.info("=" * 60)
    
    all_dfs = []
    
    # First, scrape known high-value posts (COVID-era Newspoll batches)
    log.info("\n--- Known batch posts ---")
    for url in KNOWN_BATCH_POSTS:
        df = scrape_post(url)
        if not df.empty:
            all_dfs.append(df)
    
    # Then crawl state category pages
    scraped_urls = set(KNOWN_BATCH_POSTS)
    
    for state, cat_url in STATE_CATEGORY_URLS.items():
        log.info(f"\n--- {state} category ---")
        post_urls = find_posts_from_category(cat_url)
        log.info(f"  Found {len(post_urls)} posts")
        
        for url in post_urls:
            if url in scraped_urls:
                continue
            scraped_urls.add(url)
            
            # Quick filter: only scrape posts likely to have approval data
            # (checking title would require another fetch, so we scrape generously)
            df = scrape_post(url)
            if not df.empty:
                all_dfs.append(df)
    
    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["date", "state", "premier", "pollster", "approval_pct", "net_approval"],
            keep="first"
        )
        combined = combined.sort_values(["state", "date"]).reset_index(drop=True)
        save_csv(combined, "pollbludger_premier_ratings.csv")
        log.info(f"\nTotal: {len(combined)} records from Poll Bludger")
    else:
        log.warning("No data extracted from Poll Bludger")
        save_csv(empty_df(), "pollbludger_premier_ratings.csv")


if __name__ == "__main__":
    main()
