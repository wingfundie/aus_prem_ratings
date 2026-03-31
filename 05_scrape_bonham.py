"""
05_scrape_bonham.py
Scrape Dr Kevin Bonham's blog for state premier approval data.

Kevin Bonham (kevinbonham.blogspot.com) is one of Australia's most respected
psephologists. His blog has detailed posts on Newspoll state premier ratings,
particularly the COVID-era batches which are the richest historical source.

Usage: python 05_scrape_bonham.py
"""

import re
import pandas as pd

from utils import (
    fetch_page, get_logger, empty_df, make_row, save_csv,
    parse_date_flexible, PREMIER_PARTY,
)

log = get_logger("bonham")

# Known posts with state premier Newspoll data
KNOWN_POSTS = [
    # COVID-era Newspoll batches (extremely data-rich — all 6 premiers)
    "https://kevinbonham.blogspot.com/2020/04/newspoll-off-scale-leader-ratings.html",
    "https://kevinbonham.blogspot.com/2020/06/newspoll-another-batch-of-off-scale.html",
    "https://kevinbonham.blogspot.com/2020/09/newspoll-more-state-leader-ratings.html",
    "https://kevinbonham.blogspot.com/2020/11/newspoll-covid-state-premiers-november.html",
    "https://kevinbonham.blogspot.com/2021/02/newspoll-state-leaders-february-2021.html",
    "https://kevinbonham.blogspot.com/2021/06/newspoll-state-leaders-june-2021.html",
    "https://kevinbonham.blogspot.com/2021/09/newspoll-state-leaders-september-2021.html",
    # Federal Newspoll records page (has historical context)
    "https://kevinbonham.blogspot.com/2018/06/federal-newspoll-records-page.html",
    # State election analysis posts (contain pre-election premier ratings)
    # QLD 2015
    "https://kevinbonham.blogspot.com/2015/01/queensland-election-2015-guide.html",
    # NSW 2015
    "https://kevinbonham.blogspot.com/2015/03/nsw-election-2015-guide.html",
    # TAS 2018
    "https://kevinbonham.blogspot.com/2018/03/tasmanian-election-2018-guide.html",
    # VIC 2018
    "https://kevinbonham.blogspot.com/2018/11/victorian-election-2018-guide.html",
    # SA 2018
    "https://kevinbonham.blogspot.com/2018/03/south-australian-election-2018-guide.html",
    # QLD 2017
    "https://kevinbonham.blogspot.com/2017/11/queensland-election-2017-guide.html",
    # WA 2017
    "https://kevinbonham.blogspot.com/2017/03/western-australian-election-2017-guide.html",
    # NSW 2019
    "https://kevinbonham.blogspot.com/2019/03/nsw-election-2019-guide.html",
    # QLD 2020
    "https://kevinbonham.blogspot.com/2020/10/queensland-election-2020-guide.html",
    # WA 2021
    "https://kevinbonham.blogspot.com/2021/03/western-australian-election-2021-guide.html",
    # TAS 2021
    "https://kevinbonham.blogspot.com/2021/04/tasmanian-election-2021-guide.html",
    # SA 2022
    "https://kevinbonham.blogspot.com/2022/03/south-australian-election-2022-guide.html",
    # VIC 2022
    "https://kevinbonham.blogspot.com/2022/11/victorian-election-2022-guide.html",
    # NSW 2023
    "https://kevinbonham.blogspot.com/2023/03/nsw-election-2023-guide.html",
    # TAS 2024
    "https://kevinbonham.blogspot.com/2024/03/tasmanian-election-2024-guide.html",
    # QLD 2024
    "https://kevinbonham.blogspot.com/2024/10/queensland-election-2024-guide.html",
]

# Search for more posts — multiple labels and search terms
SEARCH_URLS = [
    "https://kevinbonham.blogspot.com/search?q=state+premier+newspoll",
    "https://kevinbonham.blogspot.com/search?q=premier+approval",
    "https://kevinbonham.blogspot.com/search?q=premier+satisfaction",
    "https://kevinbonham.blogspot.com/search?q=state+leader+rating",
    "https://kevinbonham.blogspot.com/search?q=satisfied+dissatisfied+premier",
]
LABEL_URLS = [
    "https://kevinbonham.blogspot.com/search/label/state%20Newspolls",
    "https://kevinbonham.blogspot.com/search/label/state%20Premiers",
    "https://kevinbonham.blogspot.com/search/label/Berejiklian",
    "https://kevinbonham.blogspot.com/search/label/Daniel%20Andrews",
    "https://kevinbonham.blogspot.com/search/label/Mark%20McGowan",
    "https://kevinbonham.blogspot.com/search/label/Gutwein",
    "https://kevinbonham.blogspot.com/search/label/Marshall",
    "https://kevinbonham.blogspot.com/search/label/Palaszczuk",
    "https://kevinbonham.blogspot.com/search/label/Tasmania",
    "https://kevinbonham.blogspot.com/search/label/Victoria",
    "https://kevinbonham.blogspot.com/search/label/NSW",
    "https://kevinbonham.blogspot.com/search/label/Queensland",
    "https://kevinbonham.blogspot.com/search/label/Newspoll",
]


def parse_bonham_covid_post(url: str) -> pd.DataFrame:
    """
    Parse a Bonham blog post about state premier Newspoll results.
    
    His format is typically:
    "Premier Name (State) is on +XX (YY-ZZ)"
    where YY = satisfied%, ZZ = dissatisfied%
    
    or:
    "Gladys Berejiklian (NSW) is on +42 (-4) (68-26)"
    meaning net +42, change of -4, 68% satisfied, 26% dissatisfied
    """
    log.info(f"Parsing: {url}")
    soup = fetch_page(url)
    if not soup:
        return empty_df()
    
    rows = []
    
    # Get post date
    date_el = soup.find("time") or soup.find("abbr", class_="published")
    page_date = None
    if date_el:
        date_str = date_el.get("datetime", "") or date_el.get("title", "") or date_el.get_text(strip=True)
        page_date = parse_date_flexible(date_str)
    
    # Get post content
    content = soup.find("div", class_="post-body") or soup.find("div", class_="entry-content") or soup
    text = content.get_text(separator="\n")
    
    # Pattern 1: "Name (State) is on +XX (change) (approve-disapprove)"
    # e.g. "Gladys Berejiklian (NSW) is on +42 (-4) (68-26)"
    pattern1 = re.compile(
        r"(\w[\w\s]+?)\s*\((\w+)\)\s*is\s*on\s*([+-]\d+)\s*"
        r"(?:\([+-]?\d+\)\s*)?"  # optional change
        r"\((\d+)-(\d+)\)",
        re.MULTILINE
    )
    
    for m in pattern1.finditer(text):
        name_raw = m.group(1).strip()
        state_raw = m.group(2).strip()
        net = float(m.group(3))
        approval = float(m.group(4))
        disapproval = float(m.group(5))
        
        # Match to known premier
        premier_name = None
        for known_name, (s, p) in PREMIER_PARTY.items():
            if known_name.split()[-1] in name_raw:
                premier_name = known_name
                state = s
                party = p
                break
        
        if premier_name:
            rows.append(make_row(
                date=page_date,
                state=state,
                premier=premier_name,
                party=party,
                pollster="Newspoll",
                publisher="The Australian (via Kevin Bonham)",
                approval_pct=approval,
                disapproval_pct=disapproval,
                net_approval=net,
                source_url=url,
                notes="COVID-era Newspoll state batch",
            ))
    
    # Pattern 2: Simpler format — "Name ... satisfied rating ... XX% ... YY%"
    for name, (state, party) in PREMIER_PARTY.items():
        surname = name.split()[-1]
        if surname.lower() not in text.lower():
            continue
        
        # Already found via pattern 1?
        if any(r["premier"] == name for r in rows):
            continue
        
        # Look for "XX-YY" near the name (satisfied-dissatisfied)
        for m in re.finditer(re.escape(surname), text, re.IGNORECASE):
            context = text[m.start():min(len(text), m.end() + 200)]
            
            score_match = re.search(r"(\d{2})-(\d{1,2})", context)
            if score_match:
                a = float(score_match.group(1))
                d = float(score_match.group(2))
                if 20 <= a <= 95 and 3 <= d <= 80:  # Sanity check
                    rows.append(make_row(
                        date=page_date,
                        state=state,
                        premier=name,
                        party=party,
                        pollster="Newspoll",
                        publisher="The Australian (via Kevin Bonham)",
                        approval_pct=a,
                        disapproval_pct=d,
                        source_url=url,
                    ))
                    break
    
    if rows:
        log.info(f"  Found {len(rows)} data points")
    return pd.DataFrame(rows) if rows else empty_df()


def find_bonham_posts() -> list[str]:
    """Search Bonham's blog for relevant posts via labels and search."""
    urls = set(KNOWN_POSTS)
    
    # Search queries
    for search_url in SEARCH_URLS:
        log.info(f"Searching: {search_url}")
        soup = fetch_page(search_url)
        if not soup:
            continue
        
        for a in soup.find_all("a", href=True):
            href = a["href"]
            if "kevinbonham.blogspot.com" in href and "/20" in href:
                title = a.get_text(strip=True).lower()
                if any(kw in title for kw in ["premier", "state leader", "newspoll",
                                               "state news", "election", "approval",
                                               "satisfied", "rating"]):
                    urls.add(href)
                elif any(kw in href.lower() for kw in ["premier", "state-leader",
                                                        "newspoll", "election"]):
                    urls.add(href)
    
    # Label pages (with pagination — Blogspot shows ~25 posts per label page)
    for label_url in LABEL_URLS:
        log.info(f"Label: {label_url}")
        current_url = label_url
        pages_crawled = 0
        while current_url and pages_crawled < 10:
            soup = fetch_page(current_url)
            if not soup:
                break
            
            for a in soup.find_all("a", href=True):
                href = a["href"]
                if "kevinbonham.blogspot.com" in href and "/20" in href:
                    # Accept any blog post from a label page — they're already filtered
                    if ".html" in href:
                        urls.add(href)
            
            # Find "Older Posts" pagination link
            older = soup.find("a", class_="blog-pager-older-link")
            if older and older.get("href"):
                current_url = older["href"]
                pages_crawled += 1
            else:
                break
    
    log.info(f"Total posts to scrape: {len(urls)}")
    return list(urls)


def main():
    log.info("=" * 60)
    log.info("Kevin Bonham Blog Premier Ratings Scraper")
    log.info("=" * 60)
    
    all_dfs = []
    urls = find_bonham_posts()
    
    for url in urls:
        df = parse_bonham_covid_post(url)
        if not df.empty:
            all_dfs.append(df)
    
    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["date", "state", "premier", "approval_pct"],
            keep="first"
        )
        combined = combined.sort_values(["state", "date"]).reset_index(drop=True)
        save_csv(combined, "bonham_premier_ratings.csv")
        log.info(f"\nTotal: {len(combined)} records from Kevin Bonham")
    else:
        log.warning("No data extracted from Kevin Bonham")
        save_csv(empty_df(), "bonham_premier_ratings.csv")


if __name__ == "__main__":
    main()
