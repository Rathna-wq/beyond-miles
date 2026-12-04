from __future__ import annotations

import csv
import sqlite3
from pathlib import Path

ROOT = Path(__file__).resolve().parent
REDESIGN = ROOT / "shadowburn_redesign"
DB_DIR = ROOT / "databases"
DB_PATH = DB_DIR / "shadowburn.db"
SCHEMA_PATH = REDESIGN / "docs" / "schema.sql"
REGIONS_PATH = REDESIGN / "databases" / "reference" / "regions.csv"
CATEGORIES_PATH = REDESIGN / "databases" / "reference" / "inventory_categories.csv"


def main() -> None:
    for path in (SCHEMA_PATH, REGIONS_PATH, CATEGORIES_PATH):
        if not path.exists():
            raise FileNotFoundError(f"Required project file is missing: {path}")

    DB_DIR.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA foreign_keys = ON")
        conn.executescript(SCHEMA_PATH.read_text(encoding="utf-8-sig"))

        with REGIONS_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                conn.execute(
                    """INSERT OR IGNORE INTO regions
                    (state_code, state_name, region_name, country_code)
                    VALUES (?, ?, ?, ?)""",
                    (row["state_code"], row["state_name"], row["region_name"], row["country_code"]),
                )

        with CATEGORIES_PATH.open("r", encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                allow_custom = int(row["allow_custom_items"].strip().lower() in {"yes", "true", "1"})
                conn.execute(
                    """INSERT OR IGNORE INTO inventory_categories
                    (category_id, category_name, description, allow_custom_items)
                    VALUES (?, ?, ?, ?)""",
                    (row["category_id"], row["category_name"], row["description"], allow_custom),
                )

        state_count = conn.execute("SELECT COUNT(*) FROM regions").fetchone()[0]
        category_count = conn.execute("SELECT COUNT(*) FROM inventory_categories").fetchone()[0]

    print(f"Database ready: {DB_PATH}")
    print(f"Northeast states: {state_count}")
    print(f"Inventory categories: {category_count}")
    print("No outposts, stock balances, GPS points or convoy movements were fabricated.")


if __name__ == "__main__":
    main()
