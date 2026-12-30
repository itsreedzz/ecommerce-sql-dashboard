from pathlib import Path
import sqlite3
import sys

import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
RAW_DIR = BASE_DIR / "data" / "raw"
PROCESSED_DIR = BASE_DIR / "data" / "processed"
DB_PATH = PROCESSED_DIR / "ecommerce.db"

# 8 tabel inti Olist (olist_geolocation_dataset.csv sengaja dilewati agar DB ringan)
TABLES = {
    "customers": "olist_customers_dataset.csv",
    "orders": "olist_orders_dataset.csv",
    "order_items": "olist_order_items_dataset.csv",
    "order_payments": "olist_order_payments_dataset.csv",
    "order_reviews": "olist_order_reviews_dataset.csv",
    "products": "olist_products_dataset.csv",
    "sellers": "olist_sellers_dataset.csv",
    "category_translation": "product_category_name_translation.csv",
}

# Mapping kolom hex 32-karakter -> domain surrogate key integer agar ukuran DB ringkas
ID_COLUMNS = {
    "customers": {
        "customer_id": "customer",
        "customer_unique_id": "customer_unique",
    },
    "orders": {
        "order_id": "order",
        "customer_id": "customer",
    },
    "order_items": {
        "order_id": "order",
        "product_id": "product",
        "seller_id": "seller",
    },
    "order_payments": {
        "order_id": "order",
    },
    "order_reviews": {
        "review_id": "review",
        "order_id": "order",
    },
    "products": {
        "product_id": "product",
    },
    "sellers": {
        "seller_id": "seller",
    },
}

DATETIME_COLS = {
    "orders": [
        "order_purchase_timestamp",
        "order_approved_at",
        "order_delivered_carrier_date",
        "order_delivered_customer_date",
        "order_estimated_delivery_date",
    ],
    "order_items": ["shipping_limit_date"],
    "order_reviews": ["review_creation_date", "review_answer_timestamp"],
}

INDEX_SQL = [
    "CREATE INDEX IF NOT EXISTS idx_orders_customer ON orders(customer_id);",
    "CREATE INDEX IF NOT EXISTS idx_orders_status_date ON orders(order_status, order_purchase_timestamp);",
    "CREATE INDEX IF NOT EXISTS idx_items_order ON order_items(order_id);",
    "CREATE INDEX IF NOT EXISTS idx_items_product ON order_items(product_id);",
    "CREATE INDEX IF NOT EXISTS idx_items_seller ON order_items(seller_id);",
    "CREATE INDEX IF NOT EXISTS idx_payments_order ON order_payments(order_id);",
    "CREATE INDEX IF NOT EXISTS idx_reviews_order ON order_reviews(order_id);",
    "CREATE INDEX IF NOT EXISTS idx_customers_unique ON customers(customer_unique_id);",
]


def encode_id_column(
    series: pd.Series,
    domain: str,
    id_maps: dict[str, dict[str, int]],
) -> pd.Series:
    mapping = id_maps.setdefault(domain, {})
    encoded = []
    for val in series:
        if pd.isna(val):
            encoded.append(None)
            continue
        key = str(val)
        idx = mapping.get(key)
        if idx is None:
            idx = len(mapping) + 1
            mapping[key] = idx
        encoded.append(idx)

    if series.isna().any():
        return pd.Series(encoded, index=series.index, dtype="Int64")
    return pd.Series(encoded, index=series.index, dtype="int64")


def normalize_datetimes(df: pd.DataFrame, cols: list[str]) -> pd.DataFrame:
    for col in cols:
        if col in df.columns:
            parsed = pd.to_datetime(df[col], errors="coerce")
            df[col] = parsed.dt.strftime("%Y-%m-%d %H:%M:%S")
    return df


def clean_table(
    table_name: str,
    df: pd.DataFrame,
    id_maps: dict[str, dict[str, int]],
) -> pd.DataFrame:
    # Rapikan nama kolom (spasi berlebih / UTF-8 BOM)
    df.columns = [c.strip().lstrip("\ufeff") for c in df.columns]

    if table_name == "products":
        df = df.rename(
            columns={
                "product_name_lenght": "product_name_length",
                "product_description_lenght": "product_description_length",
            }
        )

    if table_name == "order_reviews":
        if "review_comment_message" in df.columns:
            df["has_comment"] = (
                df["review_comment_message"]
                .fillna("")
                .astype(str)
                .str.strip()
                .ne("")
                .astype(int)
            )
        # Hapus teks komentar panjang agar ecommerce.db tetap ringkas
        drop_cols = [
            c
            for c in ["review_comment_title", "review_comment_message"]
            if c in df.columns
        ]
        if drop_cols:
            df = df.drop(columns=drop_cols)

    if table_name in ID_COLUMNS:
        for col, domain in ID_COLUMNS[table_name].items():
            if col in df.columns:
                df[col] = encode_id_column(df[col], domain, id_maps)

    if table_name in DATETIME_COLS:
        df = normalize_datetimes(df, DATETIME_COLS[table_name])

    return df


def main() -> None:
    missing = [fname for fname in TABLES.values() if not (RAW_DIR / fname).exists()]
    if missing:
        print("Error: file CSV berikut belum ditemukan di data/raw/:")
        for fname in missing:
            print(f"  - {fname}")
        sys.exit(1)

    PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
    if DB_PATH.exists():
        DB_PATH.unlink()

    id_maps: dict[str, dict[str, int]] = {}
    conn = sqlite3.connect(DB_PATH)
    try:
        print(f"Membangun database SQLite: {DB_PATH}\n")
        for table_name, fname in TABLES.items():
            csv_path = RAW_DIR / fname
            df = pd.read_csv(csv_path, encoding="utf-8-sig", low_memory=False)
            df = clean_table(table_name, df, id_maps)
            df.to_sql(table_name, conn, if_exists="replace", index=False)
            print(f"[OK] {table_name:<22} -> {len(df):>8,} rows | {len(df.columns)} cols")

        print("\nMembuat index...")
        for stmt in INDEX_SQL:
            conn.execute(stmt)
        conn.commit()

        print("Menjalankan VACUUM...")
        conn.execute("VACUUM;")
    finally:
        conn.close()

    size_mb = DB_PATH.stat().st_size / (1024 * 1024)
    print(f"\nSelesai! Ukuran file: {size_mb:.2f} MB")
    if size_mb > 50:
        print(
            "Peringatan: ukuran DB masih > 50 MB. Jangan commit dulu — kabari "
            "supaya kita kompres ke ecommerce.db.gz sebelum push."
        )


if __name__ == "__main__":
    main()