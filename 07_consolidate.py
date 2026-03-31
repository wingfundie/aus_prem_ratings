"""
07_consolidate.py
Merge all scraped CSVs into a single deduplicated database.

This script:
1. Loads all source CSVs from data/
2. Normalizes names, dates, pollsters
3. Deduplicates (same poll reported across multiple sources)
4. Builds a SQLite database
5. Exports final CSV and Parquet

Usage: python 07_consolidate.py
"""

import re
import sqlite3
from pathlib import Path

import pandas as pd

from utils import (
    get_logger, DATA_DIR, DB_PATH, COLUMNS, PREMIER_PARTY,
    normalize_state, normalize_premier_name, init_db,
)

log = get_logger("consolidate")

# Source CSVs to merge
SOURCE_FILES = [
    "manual_seed.csv",  # Manually verified baseline data
    "wiki_premier_ratings.csv",
    "essential_premier_ratings.csv",
    "roymorgan_premier_ratings.csv",
    "pollbludger_premier_ratings.csv",
    "bonham_premier_ratings.csv",
    "conversation_premier_ratings.csv",
]

# Pollster name normalization
POLLSTER_ALIASES = {
    "newspoll": "Newspoll",
    "resolve strategic": "Resolve Strategic",
    "resolve": "Resolve Strategic",
    "freshwater strategy": "Freshwater Strategy",
    "freshwater": "Freshwater Strategy",
    "essential research": "Essential Research",
    "essential": "Essential Research",
    "essential media": "Essential Research",
    "roy morgan": "Roy Morgan",
    "morgan": "Roy Morgan",
    "demosau": "DemosAU",
    "demos au": "DemosAU",
    "demos": "DemosAU",
    "redbridge group": "RedBridge Group",
    "redbridge": "RedBridge Group",
    "red bridge": "RedBridge Group",
    "yougov": "YouGov",
    "yougov galaxy": "YouGov",
    "galaxy": "YouGov",
    "emrs": "EMRS",
    "ipsos": "Ipsos",
    "pyxis": "Newspoll",  # Pyxis administers Newspoll
}


def normalize_pollster(raw: str) -> str:
    if not raw or pd.isna(raw):
        return "Unknown"
    key = raw.strip().lower()
    return POLLSTER_ALIASES.get(key, raw.strip())


def normalize_premier(raw: str) -> str:
    if not raw or pd.isna(raw):
        return None
    name = normalize_premier_name(raw)
    # Try exact match first
    if name in PREMIER_PARTY:
        return name
    # Try surname match
    for known_name in PREMIER_PARTY:
        if known_name.split()[-1].lower() == name.split()[-1].lower():
            return known_name
    return name


def load_and_merge() -> pd.DataFrame:
    """Load all source CSVs and concatenate."""
    dfs = []
    for filename in SOURCE_FILES:
        path = DATA_DIR / filename
        if path.exists():
            df = pd.read_csv(path)
            source_label = filename.replace("_premier_ratings.csv", "")
            df["_source_file"] = source_label
            dfs.append(df)
            log.info(f"Loaded {len(df)} rows from {filename}")
        else:
            log.warning(f"File not found: {path}")
    
    if not dfs:
        log.error("No source files found!")
        return pd.DataFrame(columns=COLUMNS)
    
    combined = pd.concat(dfs, ignore_index=True)
    log.info(f"Total raw rows: {len(combined)}")
    return combined


def clean_and_normalize(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize all fields."""
    # State
    if "state" in df.columns:
        df["state"] = df["state"].apply(lambda x: normalize_state(str(x)) if pd.notna(x) else None)
    
    # Premier
    if "premier" in df.columns:
        df["premier"] = df["premier"].apply(lambda x: normalize_premier(str(x)) if pd.notna(x) else None)
    
    # Fill party from premier lookup
    def fill_party(row):
        if pd.notna(row.get("party")):
            return row["party"]
        premier = row.get("premier")
        if premier and premier in PREMIER_PARTY:
            return PREMIER_PARTY[premier][1]
        return None
    
    df["party"] = df.apply(fill_party, axis=1)
    
    # Fill state from premier lookup
    def fill_state(row):
        if pd.notna(row.get("state")) and row["state"] in ["NSW","VIC","QLD","WA","SA","TAS","ACT","NT"]:
            return row["state"]
        premier = row.get("premier")
        if premier and premier in PREMIER_PARTY:
            return PREMIER_PARTY[premier][0]
        return row.get("state")
    
    df["state"] = df.apply(fill_state, axis=1)
    
    # Pollster
    if "pollster" in df.columns:
        df["pollster"] = df["pollster"].apply(normalize_pollster)
    
    # Numeric fields
    for col in ["approval_pct", "disapproval_pct", "net_approval", "preferred_premier_pct"]:
        if col in df.columns:
            df[col] = pd.to_numeric(df[col], errors="coerce")
    
    if "sample_size" in df.columns:
        df["sample_size"] = pd.to_numeric(df["sample_size"], errors="coerce").astype("Int64")
    
    # Compute net approval where missing
    mask = df["net_approval"].isna() & df["approval_pct"].notna() & df["disapproval_pct"].notna()
    df.loc[mask, "net_approval"] = (
        df.loc[mask, "approval_pct"] - df.loc[mask, "disapproval_pct"]
    ).round(1)
    
    return df


def deduplicate(df: pd.DataFrame) -> pd.DataFrame:
    """
    Deduplicate records that represent the same poll reported across sources.
    
    Priority: Wikipedia > Bonham > Conversation > Poll Bludger > Essential > Roy Morgan
    (Wikipedia has structured tables, Bonham has precise numbers)
    """
    source_priority = {
        "wiki": 1,
        "bonham": 2,
        "conversation": 3,
        "pollbludger": 4,
        "essential": 5,
        "roymorgan": 6,
    }
    
    if "_source_file" in df.columns:
        df["_priority"] = df["_source_file"].map(source_priority).fillna(99)
    else:
        df["_priority"] = 99
    
    # Sort by priority (lower = better)
    df = df.sort_values("_priority")
    
    # Dedup on date + state + premier + pollster (same poll from same pollster)
    # Allow slight differences in approval numbers (rounding)
    df["_dedup_key"] = (
        df["date"].astype(str) + "|" +
        df["state"].astype(str) + "|" +
        df["premier"].astype(str) + "|" +
        df["pollster"].astype(str)
    )
    
    df = df.drop_duplicates(subset="_dedup_key", keep="first")
    
    # Also dedup on date + state + premier + approval_pct (same numbers, different source attribution)
    df["_dedup_key2"] = (
        df["date"].astype(str) + "|" +
        df["state"].astype(str) + "|" +
        df["premier"].astype(str) + "|" +
        df["approval_pct"].astype(str)
    )
    df = df.drop_duplicates(subset="_dedup_key2", keep="first")
    
    # Drop helper columns
    df = df.drop(columns=["_priority", "_dedup_key", "_dedup_key2", "_source_file"], errors="ignore")
    
    return df


def validate(df: pd.DataFrame) -> pd.DataFrame:
    """Apply data quality checks."""
    initial_len = len(df)
    
    # Remove rows with no date
    df = df[df["date"].notna()]
    
    # Remove rows with no state
    df = df[df["state"].notna()]
    
    # Remove rows with no numeric data at all
    has_data = (
        df["approval_pct"].notna() |
        df["disapproval_pct"].notna() |
        df["net_approval"].notna() |
        df["preferred_premier_pct"].notna()
    )
    df = df[has_data]
    
    # Sanity checks on approval numbers
    if "approval_pct" in df.columns:
        # Approval should be 0-100
        mask = df["approval_pct"].notna() & ((df["approval_pct"] < 0) | (df["approval_pct"] > 100))
        df.loc[mask, "approval_pct"] = None
    
    if "disapproval_pct" in df.columns:
        mask = df["disapproval_pct"].notna() & ((df["disapproval_pct"] < 0) | (df["disapproval_pct"] > 100))
        df.loc[mask, "disapproval_pct"] = None
    
    # Net approval should be -100 to 100
    if "net_approval" in df.columns:
        mask = df["net_approval"].notna() & ((df["net_approval"] < -100) | (df["net_approval"] > 100))
        df.loc[mask, "net_approval"] = None
    
    # Valid states only
    valid_states = {"NSW", "VIC", "QLD", "WA", "SA", "TAS", "ACT", "NT"}
    df = df[df["state"].isin(valid_states)]
    
    removed = initial_len - len(df)
    if removed > 0:
        log.info(f"Validation removed {removed} rows")
    
    return df


def build_sqlite(df: pd.DataFrame):
    """Write to SQLite database."""
    init_db()
    conn = sqlite3.connect(DB_PATH)
    
    # Clear existing data
    conn.execute("DELETE FROM premier_ratings")
    
    # Insert
    cols = [c for c in COLUMNS if c in df.columns]
    df[cols].to_sql("premier_ratings", conn, if_exists="append", index=False)
    
    conn.commit()
    
    # Create useful indexes
    conn.execute("CREATE INDEX IF NOT EXISTS idx_state_date ON premier_ratings(state, date)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_premier ON premier_ratings(premier)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_pollster ON premier_ratings(pollster)")
    conn.commit()
    
    # Report
    count = conn.execute("SELECT COUNT(*) FROM premier_ratings").fetchone()[0]
    log.info(f"SQLite database: {count} rows in {DB_PATH}")
    
    conn.close()


def export_summary(df: pd.DataFrame):
    """Print summary statistics."""
    log.info("\n" + "=" * 60)
    log.info("DATABASE SUMMARY")
    log.info("=" * 60)
    
    log.info(f"\nTotal records: {len(df)}")
    
    log.info(f"\nDate range: {df['date'].min()} to {df['date'].max()}")
    
    log.info("\nRecords by state:")
    for state, count in df["state"].value_counts().items():
        date_range = f"{df[df['state']==state]['date'].min()} to {df[df['state']==state]['date'].max()}"
        log.info(f"  {state}: {count} records ({date_range})")
    
    log.info("\nRecords by pollster:")
    for pollster, count in df["pollster"].value_counts().items():
        log.info(f"  {pollster}: {count}")
    
    log.info("\nPremiers covered:")
    for premier, count in df["premier"].value_counts().items():
        state = df[df["premier"]==premier]["state"].mode()
        state_str = state.iloc[0] if len(state) > 0 else "?"
        log.info(f"  {premier} ({state_str}): {count}")
    
    log.info("\nRecords by year:")
    df["_year"] = pd.to_datetime(df["date"], errors="coerce").dt.year
    for year, count in df["_year"].value_counts().sort_index().items():
        if pd.notna(year):
            log.info(f"  {int(year)}: {count}")


def main():
    log.info("=" * 60)
    log.info("Consolidation: Merging all premier ratings sources")
    log.info("=" * 60)
    
    # 1. Load and merge
    df = load_and_merge()
    if df.empty:
        log.error("No data to consolidate")
        return
    
    # 2. Clean and normalize
    log.info("\nNormalizing...")
    df = clean_and_normalize(df)
    
    # 3. Validate
    log.info("\nValidating...")
    df = validate(df)
    
    # 4. Deduplicate
    log.info("\nDeduplicating...")
    df = deduplicate(df)
    
    # 5. Sort
    df = df.sort_values(["state", "date", "premier", "pollster"]).reset_index(drop=True)
    
    # 6. Export
    log.info("\nExporting...")
    
    # CSV
    csv_path = DATA_DIR / "premier_ratings_consolidated.csv"
    df.to_csv(csv_path, index=False)
    log.info(f"CSV: {csv_path}")
    
    # Parquet
    try:
        parquet_path = DATA_DIR / "premier_ratings_consolidated.parquet"
        df.to_parquet(parquet_path, index=False)
        log.info(f"Parquet: {parquet_path}")
    except Exception as e:
        log.warning(f"Parquet export failed (install pyarrow): {e}")
    
    # SQLite
    build_sqlite(df)
    
    # Summary
    export_summary(df)
    
    log.info("\n✓ Consolidation complete!")


if __name__ == "__main__":
    main()
