"""
01_scrape_wikipedia.py
Scrape Australian state election opinion polling pages from Wikipedia.
These pages contain structured HTML tables with leader approval ratings.

Usage: python 01_scrape_wikipedia.py
"""

import re
from typing import Optional

import pandas as pd
from bs4 import BeautifulSoup, Tag

from utils import (
    fetch_page, get_logger, empty_df, make_row, save_csv,
    parse_percentage, parse_date_flexible, normalize_premier_name,
    normalize_state, PREMIER_PARTY,
)

log = get_logger("wiki")

# --- Wikipedia pages to scrape ---
# Pattern: "Opinion polling for the {year} {state} state election"
# We include both current and past cycles.

WIKI_PAGES = {
    # Victoria — elections: 2014, 2018, 2022, 2026
    "VIC": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2026_Victorian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2022_Victorian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2018_Victorian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2014_Victorian_state_election",
    ],
    # NSW — elections: 2015, 2019, 2023, (2027 next)
    "NSW": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_next_New_South_Wales_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2023_New_South_Wales_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2019_New_South_Wales_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2015_New_South_Wales_state_election",
    ],
    # Queensland — elections: 2015, 2017, 2020, 2024, (2028 next)
    "QLD": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_next_Queensland_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2024_Queensland_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2020_Queensland_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2017_Queensland_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2015_Queensland_state_election",
    ],
    # WA — elections: 2017, 2021, 2025, (2029 next)
    "WA": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_next_Western_Australian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2025_Western_Australian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2021_Western_Australian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2017_Western_Australian_state_election",
    ],
    # SA — elections: 2014, 2018, 2022, 2026
    "SA": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2026_South_Australian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2022_South_Australian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2018_South_Australian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2014_South_Australian_state_election",
    ],
    # Tasmania — elections: 2014, 2018, 2021 (early), 2024, (2028 next)
    "TAS": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_next_Tasmanian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2024_Tasmanian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2021_Tasmanian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2018_Tasmanian_state_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2014_Tasmanian_state_election",
    ],
    # NT — elections: 2016, 2020, 2024
    "NT": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2024_Northern_Territory_general_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2020_Northern_Territory_general_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2016_Northern_Territory_general_election",
    ],
    # ACT — elections: 2016, 2020, 2024
    "ACT": [
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2024_Australian_Capital_Territory_general_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2020_Australian_Capital_Territory_general_election",
        "https://en.wikipedia.org/wiki/Opinion_polling_for_the_2016_Australian_Capital_Territory_general_election",
    ],
}


def identify_leader_tables(soup: BeautifulSoup) -> list[tuple[str, Tag]]:
    """
    Find tables related to leader approval/satisfaction ratings.
    Returns list of (section_title, table_element) tuples.
    """
    results = []
    
    # Look for section headings that indicate leader ratings
    leader_keywords = [
        "satisfaction", "approval", "disapproval", "preferred premier",
        "leader", "premier", "net approval", "net satisfaction",
        "leadership", "better premier", "rating",
    ]
    
    for heading in soup.find_all(["h2", "h3", "h4"]):
        heading_text = heading.get_text(strip=True).lower()
        if any(kw in heading_text for kw in leader_keywords):
            # Find the next table(s) after this heading
            sibling = heading.find_next_sibling()
            while sibling:
                if sibling.name == "table" and "wikitable" in sibling.get("class", []):
                    results.append((heading.get_text(strip=True), sibling))
                    break
                if sibling.name in ("h2", "h3"):
                    break  # Moved to next section
                sibling = sibling.find_next_sibling()
    
    # Also check for tables that contain leader names in headers
    if not results:
        for table in soup.find_all("table", class_="wikitable"):
            header_text = " ".join(th.get_text(strip=True) for th in table.find_all("th"))
            if any(kw in header_text.lower() for kw in ["satisfied", "dissatisfied", "approval", "premier"]):
                results.append(("(auto-detected)", table))
    
    return results


def parse_leader_table(table: Tag, state: str, url: str) -> pd.DataFrame:
    """
    Parse a wikitable containing leader approval data.
    Wikipedia tables vary in structure, so this handles multiple formats.
    """
    rows_data = []
    
    # Extract all rows
    trs = table.find_all("tr")
    if len(trs) < 2:
        return empty_df()
    
    # Get header row(s)
    headers = []
    header_rows = []
    for tr in trs:
        ths = tr.find_all("th")
        if ths and len(ths) > 1:
            header_rows.append([th.get_text(strip=True) for th in ths])
        else:
            break
    
    if header_rows:
        headers = header_rows[-1]  # Use last header row (might be multi-row headers)
    
    if not headers:
        # Try first row as header
        first_cells = trs[0].find_all(["th", "td"])
        headers = [c.get_text(strip=True) for c in first_cells]
    
    log.debug(f"Headers: {headers}")
    
    # Map header positions to known fields
    col_map = {}
    for i, h in enumerate(headers):
        h_lower = h.lower()
        if any(x in h_lower for x in ["date", "conducted", "fieldwork", "published"]):
            col_map["date"] = i
        elif any(x in h_lower for x in ["pollster", "polling", "firm", "poll"]):
            col_map["pollster"] = i
        elif any(x in h_lower for x in ["sample", "n =", "size"]):
            col_map["sample_size"] = i
        elif "satisfied" in h_lower and "dis" not in h_lower:
            col_map["approval"] = i
        elif "dissatisfied" in h_lower or "disapprov" in h_lower:
            col_map["disapproval"] = i
        elif any(x in h_lower for x in ["approv"]) and "dis" not in h_lower:
            col_map["approval"] = i
        elif "net" in h_lower:
            col_map["net"] = i
        elif "preferred" in h_lower or "better" in h_lower:
            col_map["preferred"] = i
    
    # Parse data rows
    for tr in trs:
        tds = tr.find_all(["td", "th"])
        if not tds:
            continue
        
        cells = [td.get_text(strip=True) for td in tds]
        
        # Skip header-like rows
        if all(c.lower() in [h.lower() for h in headers] for c in cells[:3] if c):
            continue
        
        # Need at least a date-like and a number-like cell
        if len(cells) < 2:
            continue
        
        # Try to build a row
        row_dict = {"state": state, "source_url": url}
        
        # Extract date
        date_idx = col_map.get("date")
        if date_idx is not None and date_idx < len(cells):
            row_dict["date"] = parse_date_flexible(cells[date_idx])
        else:
            # Try to find a date in any cell
            for cell in cells:
                d = parse_date_flexible(cell)
                if d:
                    row_dict["date"] = d
                    break
        
        # Extract pollster
        pollster_idx = col_map.get("pollster")
        if pollster_idx is not None and pollster_idx < len(cells):
            row_dict["pollster"] = cells[pollster_idx]
        
        # Extract sample size
        sample_idx = col_map.get("sample_size")
        if sample_idx is not None and sample_idx < len(cells):
            val = parse_percentage(cells[sample_idx])
            if val and val > 50:
                row_dict["sample_size"] = int(val)
        
        # Extract approval
        approval_idx = col_map.get("approval")
        if approval_idx is not None and approval_idx < len(cells):
            row_dict["approval_pct"] = parse_percentage(cells[approval_idx])
        
        # Extract disapproval
        disapproval_idx = col_map.get("disapproval")
        if disapproval_idx is not None and disapproval_idx < len(cells):
            row_dict["disapproval_pct"] = parse_percentage(cells[disapproval_idx])
        
        # Extract net
        net_idx = col_map.get("net")
        if net_idx is not None and net_idx < len(cells):
            row_dict["net_approval"] = parse_percentage(cells[net_idx])
        
        # Extract preferred premier
        pref_idx = col_map.get("preferred")
        if pref_idx is not None and pref_idx < len(cells):
            row_dict["preferred_premier_pct"] = parse_percentage(cells[pref_idx])
        
        # Only keep rows with at least a date and some numeric data
        has_data = any(row_dict.get(k) is not None for k in 
                       ["approval_pct", "disapproval_pct", "net_approval", "preferred_premier_pct"])
        if row_dict.get("date") and has_data:
            rows_data.append(make_row(**row_dict))
    
    return pd.DataFrame(rows_data)


def extract_premier_from_section(section_title: str, url: str, state: str) -> Optional[str]:
    """Try to extract the premier name from the section heading or URL context."""
    # Check if any known premier name appears in the title
    for name, (prem_state, _) in PREMIER_PARTY.items():
        if prem_state == state:
            surname = name.split()[-1]
            if surname.lower() in section_title.lower():
                return name
    return None


def scrape_wiki_page(url: str, state: str) -> pd.DataFrame:
    """Scrape a single Wikipedia opinion polling page."""
    log.info(f"Scraping: {url}")
    soup = fetch_page(url)
    if not soup:
        log.warning(f"Failed to fetch {url}")
        return empty_df()
    
    # Find leader rating tables
    leader_tables = identify_leader_tables(soup)
    log.info(f"Found {len(leader_tables)} leader rating table(s)")
    
    all_data = []
    for section_title, table in leader_tables:
        log.info(f"  Parsing section: {section_title}")
        df = parse_leader_table(table, state, url)
        
        # Try to assign premier name from section context
        premier = extract_premier_from_section(section_title, url, state)
        if premier and "premier" not in df.columns or df["premier"].isna().all():
            df["premier"] = premier
            party_info = PREMIER_PARTY.get(premier)
            if party_info:
                df["party"] = party_info[1]
        
        if not df.empty:
            all_data.append(df)
            log.info(f"    Extracted {len(df)} data points")
    
    if not all_data:
        # Fallback: try parsing ALL wikitables on the page
        log.info("  Fallback: scanning all wikitables...")
        for table in soup.find_all("table", class_="wikitable"):
            header_text = " ".join(
                th.get_text(strip=True).lower() for th in table.find_all("th")
            )
            # Check if table has approval-related columns
            if any(kw in header_text for kw in 
                   ["satisfied", "dissatisfied", "approval", "disapproval", 
                    "preferred premier", "better premier", "net"]):
                df = parse_leader_table(table, state, url)
                if not df.empty:
                    all_data.append(df)
                    log.info(f"    Fallback found {len(df)} data points")
    
    if all_data:
        return pd.concat(all_data, ignore_index=True)
    return empty_df()


def main():
    """Scrape all Wikipedia state election polling pages."""
    log.info("=" * 60)
    log.info("Wikipedia Premier Approval Ratings Scraper")
    log.info("=" * 60)
    
    all_dfs = []
    
    for state, urls in WIKI_PAGES.items():
        log.info(f"\n--- {state} ---")
        for url in urls:
            df = scrape_wiki_page(url, state)
            if not df.empty:
                all_dfs.append(df)
    
    if all_dfs:
        combined = pd.concat(all_dfs, ignore_index=True)
        combined = combined.drop_duplicates(
            subset=["date", "state", "premier", "pollster", "approval_pct"],
            keep="first"
        )
        combined = combined.sort_values(["state", "date"]).reset_index(drop=True)
        save_csv(combined, "wiki_premier_ratings.csv")
        log.info(f"\nTotal: {len(combined)} records from Wikipedia")
        log.info(f"States: {combined['state'].value_counts().to_dict()}")
    else:
        log.warning("No data extracted from Wikipedia")
        save_csv(empty_df(), "wiki_premier_ratings.csv")


if __name__ == "__main__":
    main()
