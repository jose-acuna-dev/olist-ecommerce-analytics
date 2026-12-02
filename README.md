# Olist E-Commerce Analytics

A Python and SQLite pipeline that cleans and loads the Olist Brazilian e-commerce dataset (9 tables, about 99,000 orders), followed by four SQL analyses.

Built with AI assistance. I can walk through every query and the pipeline.

## Data

[Brazilian E-Commerce Public Dataset by Olist](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce) on Kaggle. The raw CSVs are not included. Download them and place them in `raw_data/`.

## Pipeline

`scripts/clean_and_load.py`:

1. Loads the 9 raw CSVs from `raw_data/`.
2. Cleans each table (types, nulls, duplicates, category translation) with pandas.
3. Loads the tables into a local SQLite database (`data/olist.db`) using explicit schema definitions with primary keys, foreign keys and indexes.
4. Runs referential-integrity checks (anti-joins that look for orphan records).

## SQL analyses

Each file in `sql/` opens with a comment block explaining the question, method and checks.

| File | Question |
|---|---|
| `01_market_share_by_state.sql` | What share of orders comes from each state? |
| `02_delivery_performance.sql` | How does actual delivery compare with the estimate, by state? |
| `03_mom_revenue_growth.sql` | How does revenue change month over month? (CTEs, `LAG`) |
| `04_rfm.sql` | How can customers be segmented by recency, frequency and spend? (CTEs, `NTILE`) |

RFM result: 94,983 customers split into recent (36,979), lapsed (23,258), other (18,997), at risk (14,736) and champion (1,013).

## How to run

```
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
python scripts/clean_and_load.py
```

Then open `data/olist.db` in DB Browser for SQLite (or any SQLite client) and run the files in `sql/`.

## Status

A Tableau dashboard is in progress.

## Tools

Python (pandas), SQLite, SQL (CTEs, window functions, joins), DB Browser for SQLite.
