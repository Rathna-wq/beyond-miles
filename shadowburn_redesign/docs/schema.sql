CREATE TABLE IF NOT EXISTS regions (
    state_code TEXT PRIMARY KEY,
    state_name TEXT NOT NULL,
    region_name TEXT NOT NULL,
    country_code TEXT NOT NULL DEFAULT 'IN'
);

CREATE TABLE IF NOT EXISTS inventory_categories (
    category_id TEXT PRIMARY KEY,
    category_name TEXT NOT NULL UNIQUE,
    description TEXT,
    allow_custom_items INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS outposts (
    outpost_id TEXT PRIMARY KEY,
    outpost_name TEXT NOT NULL,
    state_code TEXT NOT NULL,
    district_or_area TEXT,
    location_reference TEXT,
    coordinate_classification TEXT NOT NULL DEFAULT 'NOT_PROVIDED',
    data_classification TEXT NOT NULL DEFAULT 'RESTRICTED',
    responsible_role TEXT,
    is_active INTEGER NOT NULL DEFAULT 1,
    created_at_utc TEXT NOT NULL,
    FOREIGN KEY (state_code) REFERENCES regions(state_code)
);

CREATE TABLE IF NOT EXISTS inventory_items (
    item_id TEXT PRIMARY KEY,
    item_name TEXT NOT NULL,
    category_id TEXT NOT NULL,
    unit_of_measure TEXT NOT NULL,
    description TEXT,
    expiry_tracking_required INTEGER NOT NULL DEFAULT 0,
    default_reorder_level REAL,
    is_active INTEGER NOT NULL DEFAULT 1,
    FOREIGN KEY (category_id) REFERENCES inventory_categories(category_id)
);

CREATE TABLE IF NOT EXISTS stock_transactions (
    transaction_id TEXT PRIMARY KEY,
    occurred_at_utc TEXT NOT NULL,
    outpost_id TEXT NOT NULL,
    item_id TEXT NOT NULL,
    transaction_type TEXT NOT NULL,
    quantity_delta REAL NOT NULL,
    unit_of_measure TEXT NOT NULL,
    reported_by TEXT NOT NULL,
    verification_status TEXT NOT NULL DEFAULT 'PENDING',
    source_system TEXT,
    notes TEXT,
    FOREIGN KEY (outpost_id) REFERENCES outposts(outpost_id),
    FOREIGN KEY (item_id) REFERENCES inventory_items(item_id)
);

CREATE TABLE IF NOT EXISTS audit_log (
    audit_id TEXT PRIMARY KEY,
    occurred_at_utc TEXT NOT NULL,
    user_id TEXT NOT NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    after_value_json TEXT,
    source_ip_or_device TEXT,
    result TEXT NOT NULL
);

CREATE VIEW IF NOT EXISTS verified_current_stock AS
SELECT outpost_id, item_id, unit_of_measure, SUM(quantity_delta) AS current_quantity
FROM stock_transactions
WHERE verification_status = 'VERIFIED'
GROUP BY outpost_id, item_id, unit_of_measure;
