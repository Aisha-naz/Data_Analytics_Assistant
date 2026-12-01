"""Domain data dictionary and schema metadata for the Olist E-Commerce database."""

from __future__ import annotations

from typing import Any

TABLE_DESCRIPTIONS: dict[str, dict[str, Any]] = {
    "orders": {
        "description": "Core order lifecycle table containing order status and key timestamps.",
        "primary_key": "order_id",
        "foreign_keys": {"customer_id": "customers.customer_id"},
        "columns": {
            "order_id": "Unique order identifier.",
            "customer_id": "Order-level customer foreign key (masked in output).",
            "order_status": "Lifecycle status: delivered, shipped, canceled, invoiced, processing, unavailable, created, approved.",
            "order_purchase_timestamp": "ISO timestamp when customer placed the order.",
            "order_approved_at": "ISO timestamp when payment was approved.",
            "order_delivered_carrier_date": "ISO timestamp when order was handed to logistics carrier.",
            "order_delivered_customer_date": "ISO timestamp when customer actually received the order.",
            "order_estimated_delivery_date": "ISO timestamp of promised/estimated delivery date.",
        },
        "notes": "Revenue is NOT stored in orders; join order_items (price + freight_value) or order_payments (payment_value).",
    },
    "order_items": {
        "description": "Line items within each order, including item price, freight cost, product, and seller.",
        "primary_key": "(order_id, order_item_id)",
        "foreign_keys": {
            "order_id": "orders.order_id",
            "product_id": "products.product_id",
            "seller_id": "sellers.seller_id",
        },
        "columns": {
            "order_id": "Order identifier.",
            "order_item_id": "Sequential line-item number within the order (1, 2, ...).",
            "product_id": "Product identifier.",
            "seller_id": "Seller identifier (masked in output).",
            "shipping_limit_date": "Seller deadline to hand item to carrier.",
            "price": "Item unit price in Brazilian Reais (BRL).",
            "freight_value": "Shipping/freight fee for the item in BRL.",
        },
        "notes": "Item gross merchandise value (GMV) = price; total order item charge = price + freight_value.",
    },
    "order_payments": {
        "description": "Payment transactions for each order (an order may use multiple payment rows/installments).",
        "primary_key": "(order_id, payment_sequential)",
        "foreign_keys": {"order_id": "orders.order_id"},
        "columns": {
            "order_id": "Order identifier.",
            "payment_sequential": "Sequence number for split payments on the same order.",
            "payment_type": "Method: credit_card, boleto, voucher, debit_card, not_defined.",
            "payment_installments": "Number of installments chosen by the customer.",
            "payment_value": "Transaction amount in BRL.",
        },
        "notes": "Use SUM(payment_value) for total payment revenue; avoid double-counting when joining order_items directly without pre-aggregating.",
    },
    "order_reviews": {
        "description": "Customer satisfaction scores (1 to 5) and optional review comments per order.",
        "primary_key": "review_id",
        "foreign_keys": {"order_id": "orders.order_id"},
        "columns": {
            "review_id": "Unique review identifier.",
            "order_id": "Order identifier.",
            "review_score": "Integer rating from 1 (worst) to 5 (best).",
            "review_comment_title": "Optional review headline.",
            "review_comment_message": "Optional free-text review body.",
            "review_creation_date": "Timestamp when satisfaction survey was sent.",
            "review_answer_timestamp": "Timestamp when customer submitted review.",
        },
    },
    "customers": {
        "description": "Customer records. Each order creates a new customer_id; customer_unique_id identifies the actual person.",
        "primary_key": "customer_id",
        "columns": {
            "customer_id": "Per-order customer key (masked in output).",
            "customer_unique_id": "Unique person identifier across repeat orders (masked in output).",
            "customer_zip_code_prefix": "5-digit Brazilian CEP prefix (masked in output).",
            "customer_city": "Customer city name.",
            "customer_state": "Two-letter Brazilian state code (e.g., SP, RJ, MG).",
        },
        "notes": "Use COUNT(DISTINCT customer_unique_id) to count unique customers.",
    },
    "products": {
        "description": "Product catalog attributes and dimensions.",
        "primary_key": "product_id",
        "foreign_keys": {
            "product_category_name": "product_category_translation.product_category_name"
        },
        "columns": {
            "product_id": "Unique product identifier.",
            "product_category_name": "Category name in Portuguese.",
            "product_name_lenght": "Character length of product title (Olist original spelling).",
            "product_description_lenght": "Character length of product description.",
            "product_photos_qty": "Number of published product photos.",
            "product_weight_g": "Product weight in grams.",
            "product_length_cm": "Length in cm.",
            "product_height_cm": "Height in cm.",
            "product_width_cm": "Width in cm.",
        },
    },
    "sellers": {
        "description": "Marketplace seller locations.",
        "primary_key": "seller_id",
        "columns": {
            "seller_id": "Unique seller identifier (masked in output).",
            "seller_zip_code_prefix": "5-digit CEP prefix (masked in output).",
            "seller_city": "Seller city name.",
            "seller_state": "Two-letter Brazilian state code.",
        },
    },
    "geolocation": {
        "description": "Brazilian zip code prefix to latitude/longitude mapping.",
        "columns": {
            "geolocation_zip_code_prefix": "5-digit CEP prefix (masked in output).",
            "geolocation_lat": "Latitude (masked in output).",
            "geolocation_lng": "Longitude (masked in output).",
            "geolocation_city": "City name.",
            "geolocation_state": "Two-letter state code.",
        },
    },
    "product_category_translation": {
        "description": "Lookup table mapping Portuguese product_category_name to English.",
        "primary_key": "product_category_name",
        "columns": {
            "product_category_name": "Portuguese category name.",
            "product_category_name_english": "English category name.",
        },
    },
}

DATA_DICTIONARY: dict[str, dict[str, str]] = {
    "revenue": {
        "definition": "Total sales amount in BRL. Prefer SUM(order_items.price) for product sales or SUM(order_payments.payment_value) for total collected payments (which includes freight). Typically filter orders.order_status NOT IN ('canceled', 'unavailable') unless asked for all orders.",
        "tables": "order_items, order_payments, orders",
        "formula": "SUM(order_items.price) or SUM(order_payments.payment_value)",
    },
    "gmv": {
        "definition": "Gross Merchandise Value: total item price excluding freight.",
        "tables": "order_items, orders",
        "formula": "SUM(order_items.price)",
    },
    "aov": {
        "definition": "Average Order Value: total revenue divided by distinct order count.",
        "tables": "order_items, order_payments, orders",
        "formula": "SUM(payment_value) / COUNT(DISTINCT order_id)",
    },
    "delivery_time": {
        "definition": "Actual delivery duration in days from purchase to customer delivery.",
        "tables": "orders",
        "formula": "julianday(order_delivered_customer_date) - julianday(order_purchase_timestamp)",
    },
    "late_delivery": {
        "definition": "An order delivered after its estimated delivery date.",
        "tables": "orders",
        "formula": "order_delivered_customer_date > order_estimated_delivery_date",
    },
    "delivery_delay_days": {
        "definition": "Days past estimated delivery date (positive means late, negative means early).",
        "tables": "orders",
        "formula": "julianday(order_delivered_customer_date) - julianday(order_estimated_delivery_date)",
    },
    "unique_customers": {
        "definition": "Number of distinct individual buyers across orders.",
        "tables": "customers",
        "formula": "COUNT(DISTINCT customers.customer_unique_id)",
    },
    "repeat_customers": {
        "definition": "Customers with more than 1 distinct order.",
        "tables": "customers, orders",
        "formula": "COUNT(DISTINCT o.order_id) > 1 GROUP BY c.customer_unique_id",
    },
    "category": {
        "definition": "English product category name joined from product_category_translation.",
        "tables": "products, product_category_translation",
        "formula": "COALESCE(t.product_category_name_english, p.product_category_name)",
    },
    "review_score": {
        "definition": "Customer satisfaction score on a 1 to 5 scale.",
        "tables": "order_reviews",
        "formula": "AVG(order_reviews.review_score)",
    },
    "freight_ratio": {
        "definition": "Shipping freight cost as a share of item price.",
        "tables": "order_items",
        "formula": "freight_value / NULLIF(price, 0)",
    },
}


def get_table_metadata(table_name: str) -> dict[str, Any] | None:
    """Return metadata dictionary for an allowlisted table, or None."""
    return TABLE_DESCRIPTIONS.get(table_name.strip().lower())


def lookup_business_term(term: str) -> dict[str, Any]:
    """Search the data dictionary for matching business terms or table definitions."""
    normalized = term.strip().lower()
    matches: dict[str, Any] = {}

    for key, info in DATA_DICTIONARY.items():
        if normalized in key or normalized in info["definition"].lower():
            matches[key] = info

    for table, info in TABLE_DESCRIPTIONS.items():
        if normalized in table or normalized in info["description"].lower():
            matches[f"table:{table}"] = {
                "description": info["description"],
                "notes": info.get("notes", ""),
                "foreign_keys": info.get("foreign_keys", {}),
            }

    return matches
