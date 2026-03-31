#!/usr/bin/env python3
"""
run_all.py
Master runner — executes all scrapers in order, then consolidates.

Usage:
    python run_all.py           # Run everything
    python run_all.py --skip 3  # Skip scraper 03 (Roy Morgan)
    python run_all.py --only 1  # Only run scraper 01 (Wikipedia)
"""

import sys
import subprocess
import argparse
from pathlib import Path

SCRIPTS = [
    ("01", "01_scrape_wikipedia.py",    "Wikipedia"),
    ("02", "02_scrape_essential.py",    "Essential Vision"),
    ("03", "03_scrape_roymorgan.py",    "Roy Morgan"),
    ("04", "04_scrape_pollbludger.py",  "Poll Bludger"),
    ("05", "05_scrape_bonham.py",       "Kevin Bonham"),
    ("06", "06_scrape_conversation.py", "The Conversation"),
    ("07", "07_consolidate.py",         "Consolidation"),
]


def run_script(script_path: str, name: str) -> bool:
    print(f"\n{'='*60}")
    print(f"Running: {name} ({script_path})")
    print(f"{'='*60}")
    
    result = subprocess.run(
        [sys.executable, script_path],
        cwd=Path(__file__).parent,
    )
    
    if result.returncode != 0:
        print(f"⚠ {name} exited with code {result.returncode}")
        return False
    
    print(f"✓ {name} complete")
    return True


def main():
    parser = argparse.ArgumentParser(description="Run Australian Premier Ratings scrapers")
    parser.add_argument("--skip", nargs="*", default=[], help="Script numbers to skip (e.g. 03 04)")
    parser.add_argument("--only", nargs="*", default=[], help="Only run these script numbers")
    args = parser.parse_args()
    
    print("=" * 60)
    print("Australian Premier Approval Ratings — Data Collection")
    print("=" * 60)
    
    # Create data directory
    (Path(__file__).parent / "data").mkdir(exist_ok=True)
    
    successes = 0
    failures = 0
    
    for num, script, name in SCRIPTS:
        if args.only and num not in args.only:
            print(f"\nSkipping {name} (not in --only list)")
            continue
        if num in args.skip:
            print(f"\nSkipping {name} (--skip)")
            continue
        
        ok = run_script(script, name)
        if ok:
            successes += 1
        else:
            failures += 1
    
    print(f"\n{'='*60}")
    print(f"Done! {successes} succeeded, {failures} failed")
    print(f"{'='*60}")
    print(f"\nOutputs in: {Path(__file__).parent / 'data'}")
    print(f"  - premier_ratings_consolidated.csv")
    print(f"  - premier_ratings_consolidated.parquet")
    print(f"  - premier_ratings.db (SQLite)")


if __name__ == "__main__":
    main()
