from __future__ import annotations
import sqlite3
from pathlib import Path
from datetime import datetime, timezone

APP_DIR = Path(__file__).resolve().parent
DB_PATH = APP_DIR / "databases" / "shadowburn.db"

def seed_database():
    if not DB_PATH.exists():
        print(f"Database not found at {DB_PATH}.")
        return

    conn = sqlite3.connect(DB_PATH)
    cursor = conn.cursor()

    outpost_count = cursor.execute("SELECT COUNT(*) FROM outposts").fetchone()[0]
    if outpost_count > 0:
        print("Database already has records. Skipping seed.")
        conn.close()
        return

    print("Seeding dummy data for Beyond Miles presentation...")

    outposts = [
        ("OP-ASSAM-001", "Guwahati Central Depot", "AS", "Kamrup", "Main Transit Hub", "Logistics Lead"),
        ("OP-MEGH-001", "Shillong Mountain Outpost", "ML", "East Khasi Hills", "High Altitude Checkpoint", "Operations Officer"),
        ("OP-ARUN-001", "Itanagar Supply Node", "AR", "Papum Pare", "Sector Forward Base", "Supply Chief"),
    ]
    
    for op in outposts:
        cursor.execute(
            """INSERT OR IGNORE INTO outposts 
            (outpost_id, outpost_name, state_code, district_or_area, location_reference, coordinate_classification, data_classification, responsible_role, is_active, created_at_utc)
            VALUES (?, ?, ?, ?, ?, 'NOT_PROVIDED', 'RESTRICTED', ?, 1, ?)""",
            (op[0], op[1], op[2], op[3], op[4], op[5], datetime.now(timezone.utc).isoformat())
        )

    cat_id = cursor.execute("SELECT category_id FROM inventory_categories LIMIT 1").fetchone()
    if cat_id:
        c_id = cat_id[0]
        items = [
            ("ITM-RICE-001", "Emergency Rice Rations", c_id, "kg", 500.0),
            ("ITM-MED-002", "First Aid & Medical Kits", c_id, "box", 50.0),
            ("ITM-FUEL-003", "Diesel Reserve", c_id, "litre", 1000.0),
        ]
        for itm in items:
            cursor.execute(
                """INSERT OR IGNORE INTO inventory_items
                (item_id, item_name, category_id, unit_of_measure, default_reorder_level, expiry_tracking_required, is_active)
                VALUES (?, ?, ?, ?, ?, 0, 1)""",
                (itm[0], itm[1], itm[2], itm[3], itm[4])
            )

    transactions = [
        ("TX-001", "OP-ASSAM-001", "ITM-RICE-001", "OPENING_BALANCE", 2500.0, "kg", "VERIFIED", "Commander Roy"),
        ("TX-002", "OP-ASSAM-001", "ITM-FUEL-003", "OPENING_BALANCE", 5000.0, "litre", "VERIFIED", "Commander Roy"),
        ("TX-003", "OP-MEGH-001", "ITM-MED-002", "RECEIPT", 120.0, "box", "PENDING", "Officer Das"),
    ]

    for tx in transactions:
        cursor.execute(
            """INSERT OR IGNORE INTO stock_transactions
            (transaction_id, occurred_at_utc, outpost_id, item_id, transaction_type, quantity_delta, unit_of_measure, verification_status, reported_by)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (tx[0], datetime.now(timezone.utc).isoformat(), tx[1], tx[2], tx[3], tx[4], tx[5], tx[6], tx[7])
        )

    conn.commit()
    conn.close()
    print("Database seeding completed successfully!")

if __name__ == "__main__":
    seed_database()