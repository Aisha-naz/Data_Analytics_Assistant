# Raw Olist Dataset Directory

Place the official **Olist Brazilian E-Commerce** CSV files from Kaggle here if you want to build `data/olist.db` from the full ~100k-order public dataset:

- `olist_orders_dataset.csv`
- `olist_order_items_dataset.csv`
- `olist_order_payments_dataset.csv`
- `olist_order_reviews_dataset.csv`
- `olist_customers_dataset.csv`
- `olist_products_dataset.csv`
- `olist_sellers_dataset.csv`
- `olist_geolocation_dataset.csv`
- `product_category_name_translation.csv`

Then run:

```bash
python scripts/build_db.py
```

If the CSV files are not present, you can generate a realistic deterministic sample Olist database for development, demo, and automated testing with:

```bash
python scripts/build_db.py --sample
```
