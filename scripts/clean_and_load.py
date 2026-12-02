"""
clean_and_load.py
=================
Olist E-Commerce Analytics — Data Cleaning & SQLite Loading Pipeline
---------------------------------------------------------------------
Stage 1  : Load all 9 raw CSVs from /raw_data/
Stage 2  : Clean each table  (types, nulls, deduplication, translation)
Stage 3  : Load cleaned tables into /data/olist.db (SQLite)

Run from the project root with the venv activated:
    python scripts/clean_and_load.py
"""

import os
import sqlite3
import pandas as pd
import logging
import sys

# ---------------------------------------------------------------------------
# Path Configuration  (relative — no hardcoded absolutes)
# ---------------------------------------------------------------------------
BASE_DIR   = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
RAW_DIR    = os.path.join(BASE_DIR, "raw_data")
DATA_DIR   = os.path.join(BASE_DIR, "data")
DB_PATH    = os.path.join(DATA_DIR, "olist.db")

os.makedirs(DATA_DIR, exist_ok=True)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s  %(levelname)-8s %(message)s",
    datefmt="%H:%M:%S",
)
logger = logging.getLogger("clean_and_load")

# ---------------------------------------------------------------------------
# Schema Definition — explicit DDL so we get real PKs/FKs/indexes
# (pandas' to_sql cannot express these on its own)
# ---------------------------------------------------------------------------
SCHEMA_DDL = """
CREATE TABLE customers (
    customer_id             TEXT PRIMARY KEY,
    customer_unique_id      TEXT,
    customer_zip_code_prefix TEXT,
    customer_city           TEXT,
    customer_state          TEXT
);

CREATE TABLE sellers (
    seller_id               TEXT PRIMARY KEY,
    seller_zip_code_prefix  TEXT,
    seller_city             TEXT,
    seller_state            TEXT
);

CREATE TABLE category_translation (
    product_category_name          TEXT PRIMARY KEY,
    product_category_name_english  TEXT
);

CREATE TABLE products (
    product_id                     TEXT PRIMARY KEY,
    product_category_name          TEXT,
    product_name_length            REAL,
    product_description_length     REAL,
    product_photos_qty             REAL,
    product_weight_g               REAL,
    product_length_cm              REAL,
    product_height_cm              REAL,
    product_width_cm               REAL,
    product_category_name_english  TEXT
);

CREATE TABLE geolocation (
    geolocation_zip_code_prefix TEXT,
    geolocation_lat              REAL,
    geolocation_lng              REAL,
    geolocation_city             TEXT,
    geolocation_state            TEXT
);

CREATE TABLE orders (
    order_id                        TEXT PRIMARY KEY,
    customer_id                     TEXT NOT NULL,
    order_status                    TEXT,
    order_purchase_timestamp        TIMESTAMP,
    order_approved_at               TIMESTAMP,
    order_delivered_carrier_date    TIMESTAMP,
    order_delivered_customer_date   TIMESTAMP,
    order_estimated_delivery_date   TIMESTAMP,
    delivered_late                  INTEGER,
    FOREIGN KEY (customer_id) REFERENCES customers (customer_id)
);

CREATE TABLE order_items (
    order_id             TEXT NOT NULL,
    order_item_id        INTEGER NOT NULL,
    product_id           TEXT NOT NULL,
    seller_id             TEXT NOT NULL,
    shipping_limit_date  TIMESTAMP,
    price                REAL,
    freight_value        REAL,
    total_item_value     REAL,
    PRIMARY KEY (order_id, order_item_id),
    FOREIGN KEY (order_id)   REFERENCES orders (order_id),
    FOREIGN KEY (product_id) REFERENCES products (product_id),
    FOREIGN KEY (seller_id)  REFERENCES sellers (seller_id)
);

CREATE TABLE order_payments (
    order_id             TEXT NOT NULL,
    payment_sequential   INTEGER NOT NULL,
    payment_type         TEXT,
    payment_installments INTEGER,
    payment_value        REAL,
    PRIMARY KEY (order_id, payment_sequential),
    FOREIGN KEY (order_id) REFERENCES orders (order_id)
);

CREATE TABLE order_reviews (
    review_id               TEXT PRIMARY KEY,
    order_id                TEXT NOT NULL,
    review_score            INTEGER,
    review_comment_title    TEXT,
    review_comment_message  TEXT,
    review_creation_date    TIMESTAMP,
    review_answer_timestamp TIMESTAMP,
    FOREIGN KEY (order_id) REFERENCES orders (order_id)
);
"""

INDEX_DDL = """
CREATE INDEX idx_orders_customer_id       ON orders (customer_id);
CREATE INDEX idx_order_items_order_id     ON order_items (order_id);
CREATE INDEX idx_order_items_product_id   ON order_items (product_id);
CREATE INDEX idx_order_items_seller_id    ON order_items (seller_id);
CREATE INDEX idx_order_payments_order_id  ON order_payments (order_id);
CREATE INDEX idx_order_reviews_order_id   ON order_reviews (order_id);
CREATE INDEX idx_geolocation_zip          ON geolocation (geolocation_zip_code_prefix);
CREATE INDEX idx_customers_zip            ON customers (customer_zip_code_prefix);
CREATE INDEX idx_sellers_zip              ON sellers (seller_zip_code_prefix);
"""

# ---------------------------------------------------------------------------
# Helper Utilities
# ---------------------------------------------------------------------------
def load_csv(filename: str) -> pd.DataFrame:
    """Load a CSV from raw_data/ and report shape. Raises a clear error
    if the file is missing or unreadable, instead of a raw traceback."""
    path = os.path.join(RAW_DIR, filename)
    if not os.path.isfile(path):
        raise FileNotFoundError(
            f"Expected raw data file not found: {path}\n"
            f"  -> Check that '{filename}' exists in {RAW_DIR}/"
        )
    try:
        df = pd.read_csv(path)
    except pd.errors.ParserError as e:
        raise pd.errors.ParserError(
            f"Failed to parse {filename} as CSV: {e}"
        ) from e
    logger.info(f"[LOAD]  {filename:<45} {df.shape[0]:>7,} rows x {df.shape[1]} cols")
    return df

def report_nulls(df: pd.DataFrame, label: str) -> None:
    """Log null counts for any column that has them."""
    nulls = df.isnull().sum()
    nulls = nulls[nulls > 0]
    if not nulls.empty:
        logger.warning(f"[NULLS] {label}:")
        for col, cnt in nulls.items():
            logger.warning(f"        {col}: {cnt:,}")


def to_sqlite(df: pd.DataFrame, table_name: str, conn: sqlite3.Connection) -> None:
    """Insert a DataFrame's rows into an existing SQLite table
    (schema/constraints created separately by create_schema)."""
    df.to_sql(table_name, conn, if_exists="append", index=False)
    logger.info(f"[DB]    Written -> {table_name:<40} {len(df):>7,} rows")

def create_schema(conn: sqlite3.Connection) -> None:
    """Drop and recreate all tables from explicit DDL (PKs + FKs),
    and enable foreign key enforcement for this connection."""
    conn.execute("PRAGMA foreign_keys = ON;")
    for table in [
        "order_reviews", "order_payments", "order_items",  # children first
        "orders", "geolocation", "products",
        "category_translation", "sellers", "customers",     # parents last
    ]:
        conn.execute(f"DROP TABLE IF EXISTS {table};")
    conn.executescript(SCHEMA_DDL)
    logger.info("[DB]    Schema created (tables + PK/FK constraints)")


def create_indexes(conn: sqlite3.Connection) -> None:
    """Create indexes on FK/lookup columns for JOIN performance."""
    conn.executescript(INDEX_DDL)
    logger.info("[DB]    Indexes created")

def validate_referential_integrity(conn: sqlite3.Connection) -> None:
    """
    Post-load check: verify no foreign key points to a row that doesn't
    exist in the parent table. Hard checks raise RuntimeError (a broken
    load should fail loudly). The "orders with zero order_items" check is
    a soft check -- it's a known, expected property of this dataset
    (cancelled/unavailable orders never had items attached), not a bug,
    so it's logged as a warning instead of failing the pipeline.
    """
    hard_checks = [
        ("order_items.order_id -> orders.order_id",
         """SELECT COUNT(*) FROM order_items oi
            LEFT JOIN orders o ON oi.order_id = o.order_id
            WHERE o.order_id IS NULL"""),
        ("order_items.product_id -> products.product_id",
         """SELECT COUNT(*) FROM order_items oi
            LEFT JOIN products p ON oi.product_id = p.product_id
            WHERE p.product_id IS NULL"""),
        ("order_items.seller_id -> sellers.seller_id",
         """SELECT COUNT(*) FROM order_items oi
            LEFT JOIN sellers s ON oi.seller_id = s.seller_id
            WHERE s.seller_id IS NULL"""),
        ("order_payments.order_id -> orders.order_id",
         """SELECT COUNT(*) FROM order_payments op
            LEFT JOIN orders o ON op.order_id = o.order_id
            WHERE o.order_id IS NULL"""),
        ("order_reviews.order_id -> orders.order_id",
         """SELECT COUNT(*) FROM order_reviews r
            LEFT JOIN orders o ON r.order_id = o.order_id
            WHERE o.order_id IS NULL"""),
        ("orders.customer_id -> customers.customer_id",
         """SELECT COUNT(*) FROM orders o
            LEFT JOIN customers c ON o.customer_id = c.customer_id
            WHERE c.customer_id IS NULL"""),
    ]

    soft_checks = [
        ("orders with zero matching order_items",
         """SELECT COUNT(*) FROM orders o
            LEFT JOIN order_items oi ON o.order_id = oi.order_id
            WHERE oi.order_id IS NULL""",
         "Known/expected: cancelled, unavailable, or not-yet-shipped orders "
         "commonly have no line items in this dataset. Excluded from JOINs "
         "against order_items automatically -- no action needed."),
    ]

    logger.info("[Stage 4] Validating referential integrity ...")

    failures = []
    for label, sql in hard_checks:
        orphan_count = conn.execute(sql).fetchone()[0]
        flag = "  [OK]" if orphan_count == 0 else "  [!!]"
        logger.info(f"{flag} {label:<45} orphans: {orphan_count:,}")
        if orphan_count > 0:
            failures.append((label, orphan_count))

    for label, sql, note in soft_checks:
        orphan_count = conn.execute(sql).fetchone()[0]
        if orphan_count > 0:
            logger.warning(f"  [~~] {label:<45} orphans: {orphan_count:,}")
            logger.warning(f"       {note}")
        else:
            logger.info(f"  [OK] {label:<45} orphans: {orphan_count:,}")

    if failures:
        details = "; ".join(f"{label} ({count})" for label, count in failures)
        raise RuntimeError(
            f"Referential integrity check failed -- orphaned rows found: {details}"
        )

# ---------------------------------------------------------------------------
# Stage 2 — Per-Table Cleaning Functions
# ---------------------------------------------------------------------------

def _clean_zip_column(series: pd.Series) -> pd.Series:
    """
    Safely normalize a zip-code-prefix column to a zero-padded 5-char string.
    Handles the pandas float-upcast-on-NaN gotcha: an int column with any
    missing values becomes float64 on CSV read, so a naive .astype(str)
    produces values like '1001.0' instead of '01001'.
    Rows where the zip is missing/unparseable are left as pd.NA (not "nan"
    the string) so they can be explicitly filtered or flagged downstream,
    rather than silently joining on garbage.
    """
    numeric = pd.to_numeric(series, errors="coerce")   # NaN for anything unparseable
    out = pd.Series(pd.NA, index=series.index, dtype="object")
    valid = numeric.notna()
    out[valid] = numeric[valid].astype("Int64").astype(str).str.zfill(5)
    return out

def clean_customers(df: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: customer_id, customer_unique_id, customer_zip_code_prefix,
             customer_city, customer_state
    - Drop full duplicates
    - Standardise city to title-case, state to upper-case
    - Cast zip code to string (leading-zero preservation)
    """
    df = df.drop_duplicates()
    df["customer_city"]  = df["customer_city"].str.strip().str.title()
    df["customer_state"] = df["customer_state"].str.strip().str.upper()
    df["customer_zip_code_prefix"] = _clean_zip_column(df["customer_zip_code_prefix"])
    return df


def clean_geolocation(df: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: geolocation_zip_code_prefix, geolocation_lat, geolocation_lng,
             geolocation_city, geolocation_state
    - Very large table (1M+ rows) — deduplicate on zip/lat/lng
    - Drop rows outside Brazil's bounding box (rough filter)
    - Standardise city / state
    """
    df = df.drop_duplicates(subset=["geolocation_zip_code_prefix",
                                    "geolocation_lat",
                                    "geolocation_lng"])
    # Brazil bounding box filter
    df = df[
        (df["geolocation_lat"].between(-34.0, 5.5)) &
        (df["geolocation_lng"].between(-74.0, -28.0))
    ]
    df["geolocation_city"]  = df["geolocation_city"].str.strip().str.title()
    df["geolocation_state"] = df["geolocation_state"].str.strip().str.upper()
    df["geolocation_zip_code_prefix"] = _clean_zip_column(df["geolocation_zip_code_prefix"])
    return df


def clean_orders(df: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: order_id, customer_id, order_status,
             order_purchase_timestamp, order_approved_at,
             order_delivered_carrier_date, order_delivered_customer_date,
             order_estimated_delivery_date
    - Cast all timestamp columns to datetime
    - Drop duplicated order_ids (keep first)
    - Flag: delivered_late (1/0/NA) based on actual vs estimated delivery
      NA means the order has no delivered_customer_date yet (in transit,
      cancelled, etc.) -- it is NOT the same as "on time."
    """
    datetime_cols = [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ]
    for col in datetime_cols:
        df[col] = pd.to_datetime(df[col], errors="coerce")

    df = df.drop_duplicates(subset=["order_id"])

    # Only compute the flag where BOTH dates are present.
    # A missing delivered_customer_date means "not yet delivered" --
    # that is unknown lateness, not on-time.
    # Derived flag — useful for Delivery Performance SQL query
    
    both_present = (
        df["order_delivered_customer_date"].notna()
        & df["order_estimated_delivery_date"].notna()
    )
    delivered_late = pd.Series(pd.NA, index=df.index, dtype="Int8")
    delivered_late[both_present] = (
        df.loc[both_present, "order_delivered_customer_date"]
        > df.loc[both_present, "order_estimated_delivery_date"]
    ).astype("Int8")
    df["delivered_late"] = delivered_late

    return df


def clean_order_items(df: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: order_id, order_item_id, product_id, seller_id,
             shipping_limit_date, price, freight_value
    - Cast shipping_limit_date to datetime
    - Drop rows with non-positive price or freight_value
    - Add total_item_value = price + freight_value
    """
    df["shipping_limit_date"] = pd.to_datetime(df["shipping_limit_date"], errors="coerce")
    df = df[(df["price"] > 0) & (df["freight_value"] >= 0)]
    df["total_item_value"] = df["price"] + df["freight_value"]
    df = df.drop_duplicates()
    return df


def clean_order_payments(df: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: order_id, payment_sequential, payment_type,
             payment_installments, payment_value
    - Drop rows with payment_value <= 0
    - Standardise payment_type to lower-case
    - Drop full duplicates
    """
    df = df[df["payment_value"] > 0]
    df["payment_type"] = df["payment_type"].str.strip().str.lower()
    df = df.drop_duplicates()
    return df


def clean_order_reviews(df: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: review_id, order_id, review_score, review_comment_title,
             review_comment_message, review_creation_date, review_answer_timestamp
    - Cast date columns to datetime
    - Clamp review_score to valid range [1, 5]
    - Fill missing text fields with empty string
    - Drop duplicate review_ids (keep highest score on tie)
    """
    df["review_creation_date"]    = pd.to_datetime(df["review_creation_date"],    errors="coerce")
    df["review_answer_timestamp"] = pd.to_datetime(df["review_answer_timestamp"], errors="coerce")

    df["review_score"] = df["review_score"].clip(lower=1, upper=5)
    df["review_comment_title"]   = df["review_comment_title"].fillna("").str.strip()
    df["review_comment_message"] = df["review_comment_message"].fillna("").str.strip()

    # Keep one review per review_id (highest score wins)
    df = (df.sort_values("review_score", ascending=False)
            .drop_duplicates(subset=["review_id"])
            .reset_index(drop=True))
    return df


def clean_products(df: pd.DataFrame, translation: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: product_id, product_category_name, product_name_lenght,
             product_description_lenght, product_photos_qty,
             product_weight_g, product_length_cm, product_height_cm,
             product_width_cm
    - Fix column name typos (_lenght -> _length)
    - Merge English category names from translation table
    - Drop rows missing product_id
    - Fill numeric nulls with column median
    """
    df = df.rename(columns={
        "product_name_lenght":        "product_name_length",
        "product_description_lenght": "product_description_length",
    })

    df = df.dropna(subset=["product_id"])

    numeric_cols = [
        "product_name_length", "product_description_length",
        "product_photos_qty", "product_weight_g",
        "product_length_cm", "product_height_cm", "product_width_cm",
    ]
    for col in numeric_cols:
        df[col] = pd.to_numeric(df[col], errors="coerce")
        df[col] = df[col].fillna(df[col].median())

    # Merge English category names
    df = df.merge(translation, on="product_category_name", how="left")
    df["product_category_name_english"] = (
        df["product_category_name_english"]
        .fillna(df["product_category_name"])   # fallback: keep Portuguese name
        .str.strip()
        .str.replace("_", " ", regex=False)
        .str.title()
    )

    df = df.drop_duplicates(subset=["product_id"])
    return df


def clean_sellers(df: pd.DataFrame) -> pd.DataFrame:
    """
    Columns: seller_id, seller_zip_code_prefix, seller_city, seller_state
    - Standardise city / state
    - Cast zip to zero-padded string
    - Drop full duplicates
    """
    df = df.drop_duplicates()
    df["seller_city"]  = df["seller_city"].str.strip().str.title()
    df["seller_state"] = df["seller_state"].str.strip().str.upper()
    df["seller_zip_code_prefix"] = _clean_zip_column(df["seller_zip_code_prefix"])
    return df


def clean_category_translation(df: pd.DataFrame) -> pd.DataFrame:
    """Simple deduplication and strip."""
    df = df.drop_duplicates(subset=["product_category_name"])
    df["product_category_name"]         = df["product_category_name"].str.strip()
    df["product_category_name_english"] = df["product_category_name_english"].str.strip()
    return df


# ---------------------------------------------------------------------------
# Stage 3 — Orchestration
# ---------------------------------------------------------------------------

def main():
    try:
        logger.info("=" * 65)
        logger.info("  Olist E-Commerce -- Data Cleaning & Loading Pipeline")
        logger.info("=" * 65)

    # -- Stage 1: Load -------------------------------------------------------
        print("\n[Stage 1] Loading raw CSVs ...")
        customers    = load_csv("olist_customers_dataset.csv")
        geolocation  = load_csv("olist_geolocation_dataset.csv")
        orders       = load_csv("olist_orders_dataset.csv")
        order_items  = load_csv("olist_order_items_dataset.csv")
        payments     = load_csv("olist_order_payments_dataset.csv")
        reviews      = load_csv("olist_order_reviews_dataset.csv")
        products     = load_csv("olist_products_dataset.csv")
        sellers      = load_csv("olist_sellers_dataset.csv")
        translation  = load_csv("product_category_name_translation.csv")

    # -- Stage 2: Clean ------------------------------------------------------
        print("\n[Stage 2] Cleaning tables ...")

        print("\n  -> customers")
        customers = clean_customers(customers)
        report_nulls(customers, "customers")

        print("  -> geolocation")
        geolocation = clean_geolocation(geolocation)
        report_nulls(geolocation, "geolocation")

        print("  -> orders")
        orders = clean_orders(orders)
        report_nulls(orders, "orders")

        print("  -> order_items")
        order_items = clean_order_items(order_items)
        report_nulls(order_items, "order_items")

        print("  -> order_payments")
        payments = clean_order_payments(payments)
        report_nulls(payments, "order_payments")

        print("  -> order_reviews")
        reviews = clean_order_reviews(reviews)
        report_nulls(reviews, "order_reviews")

        print("  -> category_translation")
        translation = clean_category_translation(translation)

        print("  -> products  (+ merge translation)")
        products = clean_products(products, translation)
        report_nulls(products, "products")

        print("  -> sellers")
        sellers = clean_sellers(sellers)
        report_nulls(sellers, "sellers")

    # -- Stage 3: Load to SQLite ---------------------------------------------
        logger.info(f"[Stage 3] Writing to SQLite -> {DB_PATH} ...")
        conn = sqlite3.connect(DB_PATH)

        create_schema(conn)   # NEW -- must run first

         # Order matters here: parents before children (foreign keys enforced)
        to_sqlite(customers,   "customers",            conn)
        to_sqlite(sellers,     "sellers",              conn)
        to_sqlite(translation, "category_translation", conn)
        to_sqlite(products,    "products",             conn)
        to_sqlite(geolocation, "geolocation",          conn)
        to_sqlite(orders,      "orders",               conn)      # needs customers
        to_sqlite(order_items, "order_items",          conn)      # needs orders, products, sellers
        to_sqlite(payments,    "order_payments",       conn)      # needs orders
        to_sqlite(reviews,     "order_reviews",        conn)      # needs orders

        create_indexes(conn)  # NEW -- after data is loaded

# -- Stage 4: Validate -----------------------------------------------
        validate_referential_integrity(conn)

        conn.close()

        logger.info("=" * 65)
        logger.info("  Pipeline complete!")
        logger.info(f"  Database : {DB_PATH}")
        logger.info("=" * 65)

    except Exception as e:
        logger.error(f"Pipeline failed: {e}")
        sys.exit(1)

if __name__ == "__main__":
    main()

