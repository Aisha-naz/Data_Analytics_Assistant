"""Build the Olist SQLite database from raw CSVs or generate a realistic sample DB."""

from __future__ import annotations

import argparse
import random
import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_RAW_DIR = PROJECT_ROOT / "data" / "raw"
DEFAULT_DB_PATH = PROJECT_ROOT / "data" / "olist.db"

CSV_TO_TABLE: dict[str, str] = {
    "olist_orders_dataset.csv": "orders",
    "olist_order_items_dataset.csv": "order_items",
    "olist_order_payments_dataset.csv": "order_payments",
    "olist_order_reviews_dataset.csv": "order_reviews",
    "olist_customers_dataset.csv": "customers",
    "olist_products_dataset.csv": "products",
    "olist_sellers_dataset.csv": "sellers",
    "olist_geolocation_dataset.csv": "geolocation",
    "product_category_name_translation.csv": "product_category_translation",
}

INDEX_STATEMENTS: tuple[str, ...] = (
    "CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders(customer_id)",
    "CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(order_status)",
    "CREATE INDEX IF NOT EXISTS idx_orders_purchase_ts ON orders(order_purchase_timestamp)",
    "CREATE INDEX IF NOT EXISTS idx_order_items_order_id ON order_items(order_id)",
    "CREATE INDEX IF NOT EXISTS idx_order_items_product_id ON order_items(product_id)",
    "CREATE INDEX IF NOT EXISTS idx_order_items_seller_id ON order_items(seller_id)",
    "CREATE INDEX IF NOT EXISTS idx_order_payments_order_id ON order_payments(order_id)",
    "CREATE INDEX IF NOT EXISTS idx_order_reviews_order_id ON order_reviews(order_id)",
    "CREATE INDEX IF NOT EXISTS idx_customers_unique_id ON customers(customer_unique_id)",
    "CREATE INDEX IF NOT EXISTS idx_customers_state ON customers(customer_state)",
    "CREATE INDEX IF NOT EXISTS idx_products_category ON products(product_category_name)",
)


def build_from_csvs(raw_dir: Path, db_path: Path) -> bool:
    """Load official Olist CSV files into SQLite if all required files exist."""
    missing = [csv for csv in CSV_TO_TABLE if not (raw_dir / csv).exists()]
    if missing:
        print(f"Missing CSV files in {raw_dir}: {', '.join(missing)}")
        return False

    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    conn = sqlite3.connect(db_path)
    try:
        for csv_name, table_name in CSV_TO_TABLE.items():
            csv_path = raw_dir / csv_name
            print(f"Loading {csv_name} -> {table_name}...")
            df = pd.read_csv(csv_path)
            df.to_sql(table_name, conn, if_exists="replace", index=False)

        for idx_sql in INDEX_STATEMENTS:
            conn.execute(idx_sql)
        conn.commit()
    finally:
        conn.close()

    print(f"Successfully built Olist SQLite database at {db_path}")
    return True


def build_sample_database(db_path: Path, num_orders: int = 600, seed: int = 42) -> Path:
    """Create a realistic, deterministic sample Olist database matching exact schema."""
    rng = random.Random(seed)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()

    categories = [
        ("cama_mesa_banho", "bed_bath_table"),
        ("beleza_saude", "health_beauty"),
        ("esporte_lazer", "sports_leisure"),
        ("informatica_acessorios", "computers_accessories"),
        ("moveis_decoracao", "furniture_decor"),
        ("relogios_presentes", "watches_gifts"),
        ("telefonia", "telephony"),
        ("utilidades_domesticas", "housewares"),
        ("automotivo", "auto"),
        ("brinquedos", "toys"),
    ]

    states_cities = [
        ("SP", "sao paulo", "01310", -23.5505, -46.6333),
        ("SP", "campinas", "13010", -22.9099, -47.0626),
        ("RJ", "rio de janeiro", "20040", -22.9068, -43.1729),
        ("MG", "belo horizonte", "30130", -19.9167, -43.9345),
        ("RS", "porto alegre", "90010", -30.0346, -51.2177),
        ("PR", "curitiba", "80010", -25.4284, -49.2733),
        ("BA", "salvador", "40020", -12.9714, -38.5014),
        ("SC", "florianopolis", "88010", -27.5954, -48.5480),
        ("DF", "brasilia", "70040", -15.7975, -47.8919),
        ("PE", "recife", "50010", -8.0476, -34.8770),
    ]

    # 1. Category translations
    translation_rows = [
        {"product_category_name": pt, "product_category_name_english": en}
        for pt, en in categories
    ]

    # 2. Geolocation
    geo_rows = [
        {
            "geolocation_zip_code_prefix": int(zip_prefix),
            "geolocation_lat": lat,
            "geolocation_lng": lng,
            "geolocation_city": city,
            "geolocation_state": state,
        }
        for state, city, zip_prefix, lat, lng in states_cities
    ]

    # 3. Sellers
    seller_rows = []
    for i in range(1, 31):
        state, city, zip_prefix, _, _ = rng.choice(states_cities)
        seller_rows.append(
            {
                "seller_id": f"seller_{i:04d}",
                "seller_zip_code_prefix": int(zip_prefix),
                "seller_city": city,
                "seller_state": state,
            }
        )

    # 4. Products
    product_rows = []
    for i in range(1, 81):
        pt_cat, _ = rng.choice(categories)
        product_rows.append(
            {
                "product_id": f"prod_{i:04d}",
                "product_category_name": pt_cat,
                "product_name_lenght": rng.randint(25, 65),
                "product_description_lenght": rng.randint(150, 900),
                "product_photos_qty": rng.randint(1, 6),
                "product_weight_g": rng.randint(150, 12000),
                "product_length_cm": rng.randint(12, 60),
                "product_height_cm": rng.randint(5, 45),
                "product_width_cm": rng.randint(10, 50),
            }
        )

    # 5. Customers (allow repeat buyers via shared customer_unique_id pool)
    unique_customer_pool = [
        (f"uniq_cust_{i:04d}", *rng.choice(states_cities)) for i in range(1, 421)
    ]

    customer_rows = []
    order_rows = []
    order_item_rows = []
    payment_rows = []
    review_rows = []

    start_dt = datetime(2017, 1, 5, 8, 0, 0)
    statuses = ["delivered"] * 88 + ["shipped"] * 5 + ["canceled"] * 4 + ["processing"] * 3
    payment_types = ["credit_card"] * 72 + ["boleto"] * 18 + ["voucher"] * 6 + ["debit_card"] * 4

    for idx in range(1, num_orders + 1):
        order_id = f"ord_{idx:05d}"
        cust_id = f"cust_{idx:05d}"
        uniq_id, state, city, zip_prefix, _, _ = rng.choice(unique_customer_pool)

        customer_rows.append(
            {
                "customer_id": cust_id,
                "customer_unique_id": uniq_id,
                "customer_zip_code_prefix": int(zip_prefix),
                "customer_city": city,
                "customer_state": state,
            }
        )

        # Spread across 2017-01 to 2018-08
        days_offset = rng.randint(0, 595)
        purchase_dt = start_dt + timedelta(
            days=days_offset, hours=rng.randint(0, 23), minutes=rng.randint(0, 59)
        )
        approved_dt = purchase_dt + timedelta(hours=rng.randint(1, 24))
        status = rng.choice(statuses)
        est_delivery_dt = purchase_dt + timedelta(days=rng.randint(14, 28))

        if status == "delivered":
            carrier_dt = approved_dt + timedelta(days=rng.randint(1, 4))
            # ~12% late deliveries
            if rng.random() < 0.12:
                delivered_dt = est_delivery_dt + timedelta(days=rng.randint(1, 10))
            else:
                delivered_dt = purchase_dt + timedelta(days=rng.randint(4, 16))
            carrier_str = carrier_dt.strftime("%Y-%m-%d %H:%M:%S")
            delivered_str = delivered_dt.strftime("%Y-%m-%d %H:%M:%S")
        elif status == "shipped":
            carrier_str = (approved_dt + timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
            delivered_str = None
        else:
            carrier_str = None
            delivered_str = None

        order_rows.append(
            {
                "order_id": order_id,
                "customer_id": cust_id,
                "order_status": status,
                "order_purchase_timestamp": purchase_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "order_approved_at": approved_dt.strftime("%Y-%m-%d %H:%M:%S"),
                "order_delivered_carrier_date": carrier_str,
                "order_delivered_customer_date": delivered_str,
                "order_estimated_delivery_date": est_delivery_dt.strftime("%Y-%m-%d %H:%M:%S"),
            }
        )

        # 1 to 3 items per order
        n_items = rng.choices([1, 2, 3], weights=[75, 18, 7])[0]
        order_total = 0.0
        for item_seq in range(1, n_items + 1):
            prod = rng.choice(product_rows)
            seller = rng.choice(seller_rows)
            price = round(rng.uniform(25.0, 480.0), 2)
            freight = round(rng.uniform(10.0, 45.0), 2)
            order_total += price + freight
            order_item_rows.append(
                {
                    "order_id": order_id,
                    "order_item_id": item_seq,
                    "product_id": prod["product_id"],
                    "seller_id": seller["seller_id"],
                    "shipping_limit_date": (approved_dt + timedelta(days=5)).strftime(
                        "%Y-%m-%d %H:%M:%S"
                    ),
                    "price": price,
                    "freight_value": freight,
                }
            )

        # Payments
        ptype = rng.choice(payment_types)
        installments = rng.randint(1, 10) if ptype == "credit_card" else 1
        payment_rows.append(
            {
                "order_id": order_id,
                "payment_sequential": 1,
                "payment_type": ptype,
                "payment_installments": installments,
                "payment_value": round(order_total, 2),
            }
        )

        # Reviews (correlated with late delivery)
        is_late = (
            delivered_str is not None
            and delivered_str > est_delivery_dt.strftime("%Y-%m-%d %H:%M:%S")
        )
        if status == "canceled" or is_late:
            score = rng.choices([1, 2, 3, 4, 5], weights=[40, 25, 20, 10, 5])[0]
        else:
            score = rng.choices([1, 2, 3, 4, 5], weights=[4, 4, 10, 27, 55])[0]

        review_dt = (purchase_dt + timedelta(days=15)).strftime("%Y-%m-%d %H:%M:%S")
        review_rows.append(
            {
                "review_id": f"rev_{idx:05d}",
                "order_id": order_id,
                "review_score": score,
                "review_comment_title": "Good" if score >= 4 else "Delay issue",
                "review_comment_message": (
                    "Product arrived as expected."
                    if score >= 4
                    else "Delivery took longer than estimated."
                ),
                "review_creation_date": review_dt,
                "review_answer_timestamp": review_dt,
            }
        )

    conn = sqlite3.connect(db_path)
    try:
        tables = {
            "orders": pd.DataFrame(order_rows),
            "order_items": pd.DataFrame(order_item_rows),
            "order_payments": pd.DataFrame(payment_rows),
            "order_reviews": pd.DataFrame(review_rows),
            "customers": pd.DataFrame(customer_rows),
            "products": pd.DataFrame(product_rows),
            "sellers": pd.DataFrame(seller_rows),
            "geolocation": pd.DataFrame(geo_rows),
            "product_category_translation": pd.DataFrame(translation_rows),
        }
        for name, df in tables.items():
            df.to_sql(name, conn, if_exists="replace", index=False)

        for idx_sql in INDEX_STATEMENTS:
            conn.execute(idx_sql)
        conn.commit()
    finally:
        conn.close()

    print(f"Successfully built sample Olist SQLite database ({num_orders} orders) at {db_path}")
    return db_path


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Build data/olist.db from raw Olist CSVs or generate sample data."
    )
    parser.add_argument("--raw-dir", type=Path, default=DEFAULT_RAW_DIR)
    parser.add_argument("--db-path", type=Path, default=DEFAULT_DB_PATH)
    parser.add_argument(
        "--sample",
        action="store_true",
        help="Generate synthetic sample Olist SQLite DB instead of reading CSVs.",
    )
    parser.add_argument(
        "--sample-orders",
        type=int,
        default=600,
        help="Number of synthetic orders when using --sample.",
    )
    args = parser.parse_args()

    if args.sample:
        build_sample_database(args.db_path, num_orders=args.sample_orders)
        return

    loaded = build_from_csvs(args.raw_dir, args.db_path)
    if not loaded:
        print("Falling back to sample Olist database generation...")
        build_sample_database(args.db_path, num_orders=args.sample_orders)


if __name__ == "__main__":
    main()
