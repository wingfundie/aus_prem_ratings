"""
Shared utilities for Australian Premier Approval Rating scrapers.
"""
import os
import re
import time
import random
import logging
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

import pandas as pd
import requests
from bs4 import BeautifulSoup

# --- Config ---
DATA_DIR = Path(__file__).parent / "data"
DB_PATH = DATA_DIR / "premier_ratings.db"
DATA_DIR.mkdir(exist_ok=True)

HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
}

# --- Logging ---
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)


# --- Polite fetching ---
def fetch_page(url: str, delay: tuple = (1.5, 3.5), max_retries: int = 3) -> Optional[BeautifulSoup]:
    """Fetch a page with polite delays and retries. Returns BeautifulSoup or None."""
    logger = get_logger("fetch")
    for attempt in range(max_retries):
        try:
            time.sleep(random.uniform(*delay))
            resp = requests.get(url, headers=HEADERS, timeout=30)
            resp.raise_for_status()
            return BeautifulSoup(resp.text, "lxml")
        except requests.RequestException as e:
            logger.warning(f"Attempt {attempt + 1}/{max_retries} failed for {url}: {e}")
            if attempt < max_retries - 1:
                time.sleep(5 * (attempt + 1))
    logger.error(f"All retries exhausted for {url}")
    return None


# --- Premier/state normalization ---
STATE_ALIASES = {
    "new south wales": "NSW",
    "victoria": "VIC",
    "queensland": "QLD",
    "western australia": "WA",
    "south australia": "SA",
    "tasmania": "TAS",
    "australian capital territory": "ACT",
    "northern territory": "NT",
    "nsw": "NSW",
    "vic": "VIC",
    "qld": "QLD",
    "wa": "WA",
    "sa": "SA",
    "tas": "TAS",
    "act": "ACT",
    "nt": "NT",
}

PREMIER_PARTY = {
    # === Current as of March 2026 ===
    "Peter Malinauskas": ("SA", "ALP"),
    "Chris Minns": ("NSW", "ALP"),
    "David Crisafulli": ("QLD", "LNP"),
    "Roger Cook": ("WA", "ALP"),
    "Jeremy Rockliff": ("TAS", "LIB"),
    "Jacinta Allan": ("VIC", "ALP"),

    # === VIC — premiers & opposition leaders 2014+ ===
    "Daniel Andrews": ("VIC", "ALP"),       # Premier 2014-2023
    "Denis Napthine": ("VIC", "LIB"),       # Premier 2013-2014
    "Matthew Guy": ("VIC", "LIB"),          # Opp leader 2014-2018, 2021-2022
    "Michael O'Brien": ("VIC", "LIB"),      # Opp leader 2018-2021
    "John Pesutto": ("VIC", "LIB"),         # Opp leader 2022-2024
    "Brad Battin": ("VIC", "LIB"),          # Opp leader 2024-2025
    "Jess Wilson": ("VIC", "LIB"),          # Opp leader 2025-

    # === NSW — premiers & opposition leaders 2014+ ===
    "Mike Baird": ("NSW", "LIB"),           # Premier 2014-2017
    "Barry O'Farrell": ("NSW", "LIB"),      # Premier 2011-2014
    "Gladys Berejiklian": ("NSW", "LIB"),   # Premier 2017-2021
    "Dominic Perrottet": ("NSW", "LIB"),    # Premier 2021-2023
    "Luke Foley": ("NSW", "ALP"),           # Opp leader 2015-2018
    "Michael Daley": ("NSW", "ALP"),        # Opp leader 2018-2019
    "Jodi McKay": ("NSW", "ALP"),           # Opp leader 2019-2021
    "Mark Speakman": ("NSW", "LIB"),        # Opp leader 2023-2025
    "Kellie Sloane": ("NSW", "LIB"),        # Opp leader 2025-

    # === QLD — premiers & opposition leaders 2015+ ===
    "Campbell Newman": ("QLD", "LNP"),      # Premier 2012-2015
    "Annastacia Palaszczuk": ("QLD", "ALP"),# Premier 2015-2023
    "Steven Miles": ("QLD", "ALP"),         # Premier 2023-2024
    "Lawrence Springborg": ("QLD", "LNP"),  # Opp leader 2015
    "Tim Nicholls": ("QLD", "LNP"),         # Opp leader 2016-2018
    "Deb Frecklington": ("QLD", "LNP"),     # Opp leader 2018-2020

    # === WA — premiers & opposition leaders 2015+ ===
    "Colin Barnett": ("WA", "LIB"),         # Premier 2008-2017
    "Mark McGowan": ("WA", "ALP"),          # Premier 2017-2023
    "Mike Nahan": ("WA", "LIB"),            # Opp leader 2017-2019
    "Liza Harvey": ("WA", "LIB"),           # Opp leader 2019-2020
    "Zak Kirkup": ("WA", "LIB"),            # Opp leader 2020-2021
    "Mia Davies": ("WA", "NAT"),            # Opp leader 2021-2023
    "Libby Mettam": ("WA", "LIB"),          # Opp leader 2023-2024
    "Shane Love": ("WA", "NAT"),            # Opp leader 2024-

    # === SA — premiers & opposition leaders 2015+ ===
    "Jay Weatherill": ("SA", "ALP"),        # Premier 2011-2018
    "Steven Marshall": ("SA", "LIB"),       # Premier 2018-2022
    "Isobel Redmond": ("SA", "LIB"),        # Opp leader 2009-2013
    "Vincent Tarzia": ("SA", "LIB"),        # Opp leader 2022-2024
    "Ashton Hurn": ("SA", "LIB"),           # Opp leader 2024-

    # === TAS — premiers & opposition leaders 2014+ ===
    "Will Hodgman": ("TAS", "LIB"),         # Premier 2014-2020
    "Peter Gutwein": ("TAS", "LIB"),        # Premier 2020-2022
    "Bryan Green": ("TAS", "ALP"),          # Opp leader 2014-2017
    "Rebecca White": ("TAS", "ALP"),        # Opp leader 2017-2024
    "Dean Winter": ("TAS", "ALP"),          # Opp leader 2024-

    # === Territories ===
    "Michael Gunner": ("NT", "ALP"),        # CM 2016-2022
    "Natasha Fyles": ("NT", "ALP"),         # CM 2022-2023
    "Eva Lawler": ("NT", "ALP"),            # CM 2023-2024
    "Lia Finocchiaro": ("NT", "CLP"),       # CM 2024-
    "Andrew Barr": ("ACT", "ALP"),          # CM 2014-
    "Adam Cocks": ("NT", "CLP"),            # Opp leader
}


def normalize_state(raw: str) -> str:
    """Normalize state name to abbreviation."""
    return STATE_ALIASES.get(raw.strip().lower(), raw.strip().upper())


def normalize_premier_name(raw: str) -> str:
    """Clean premier name string."""
    name = raw.strip()
    # Remove titles
    for prefix in ["Premier ", "The Hon ", "Hon ", "Dr ", "Mr ", "Ms ", "Mrs "]:
        if name.startswith(prefix):
            name = name[len(prefix):]
    return name.strip()


def parse_percentage(raw: str) -> Optional[float]:
    """Extract a percentage number from a string like '67%' or '+33'."""
    if not raw or raw.strip() in ("", "—", "–", "-", "N/A", "n/a"):
        return None
    match = re.search(r"([+-]?\d+\.?\d*)", raw.replace(",", ""))
    if match:
        return float(match.group(1))
    return None


def parse_date_flexible(raw: str) -> Optional[str]:
    """Parse various date formats to YYYY-MM-DD."""
    if not raw or not raw.strip():
        return None
    from dateutil import parser as dateparser
    try:
        dt = dateparser.parse(raw.strip(), dayfirst=True)
        return dt.strftime("%Y-%m-%d")
    except (ValueError, TypeError):
        pass
    # Try extracting just month/year
    match = re.search(r"(\w+)\s+(\d{4})", raw)
    if match:
        try:
            dt = dateparser.parse(f"1 {match.group(1)} {match.group(2)}", dayfirst=True)
            return dt.strftime("%Y-%m-01")
        except (ValueError, TypeError):
            pass
    return None


# --- DataFrame schema ---
COLUMNS = [
    "date",
    "state",
    "premier",
    "party",
    "pollster",
    "publisher",
    "sample_size",
    "approval_pct",
    "disapproval_pct",
    "net_approval",
    "preferred_premier_pct",
    "source_url",
    "notes",
]


def empty_df() -> pd.DataFrame:
    return pd.DataFrame(columns=COLUMNS)


def make_row(**kwargs) -> dict:
    """Create a row dict with defaults for missing columns."""
    row = {col: None for col in COLUMNS}
    row.update(kwargs)
    # Auto-compute net approval if we have both parts
    if row["net_approval"] is None and row["approval_pct"] is not None and row["disapproval_pct"] is not None:
        row["net_approval"] = round(row["approval_pct"] - row["disapproval_pct"], 1)
    return row


def save_csv(df: pd.DataFrame, filename: str):
    """Save DataFrame to data directory."""
    path = DATA_DIR / filename
    df.to_csv(path, index=False)
    get_logger("save").info(f"Saved {len(df)} rows to {path}")


# --- SQLite ---
def init_db():
    """Initialize the SQLite database."""
    conn = sqlite3.connect(DB_PATH)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS premier_ratings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            date TEXT,
            state TEXT,
            premier TEXT,
            party TEXT,
            pollster TEXT,
            publisher TEXT,
            sample_size INTEGER,
            approval_pct REAL,
            disapproval_pct REAL,
            net_approval REAL,
            preferred_premier_pct REAL,
            source_url TEXT,
            notes TEXT,
            UNIQUE(date, state, premier, pollster, approval_pct)
        )
    """)
    conn.commit()
    conn.close()
