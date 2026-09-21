#!/usr/bin/env python
"""Generates the synthetic e-commerce sample data used throughout this repo.

Produces:
  data/raw/customers.csv   - 500 customers, ~4% with injected quality issues
  data/raw/orders.csv      - 2000 orders,   ~6% with injected quality issues
  data/batches/orders_batch2.csv - a later "batch" with schema drift
                                    (renamed column + a new, undeclared column)

The generation is deterministic (fixed random seed) so the repo's README
example output, the CI demo run, and the integration tests all see the same
data. Injected issues are deliberate and documented inline below -- this is
the "system under test" that the dq_framework package validates.

Run with:  python scripts/generate_sample_data.py
"""

from __future__ import annotations

import random
import uuid
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
from faker import Faker

SEED = 42
N_CUSTOMERS = 500
N_ORDERS = 2000

ROOT = Path(__file__).resolve().parent.parent
RAW_DIR = ROOT / "data" / "raw"
BATCH_DIR = ROOT / "data" / "batches"

VALID_STATUSES = ["pending", "shipped", "delivered", "cancelled", "returned"]
INVALID_STATUSES = ["backordered", "IN_TRANSIT", "unknown", ""]
COUNTRIES = ["BR", "US", "PT", "AR", "CL", "DE", "FR", "CA"]

random.seed(SEED)
fake = Faker()
Faker.seed(SEED)


def generate_customers() -> pd.DataFrame:
    today = date.today()
    rows = []
    for _ in range(N_CUSTOMERS):
        signup_date = today - timedelta(days=random.randint(1, 365 * 3))
        rows.append(
            {
                "customer_id": str(uuid.uuid4()),
                "full_name": fake.name(),
                "email": fake.email(),
                "country": random.choice(COUNTRIES),
                "signup_date": signup_date.isoformat(),
                "age": random.randint(18, 85),
            }
        )

    df = pd.DataFrame(rows)

    # --- Inject data quality issues -----------------------------------
    n = len(df)
    rng = random.Random(SEED)

    # 1) Null emails in ~2% of rows (violates not_null contract on `email`).
    null_email_idx = rng.sample(range(n), k=max(1, n // 50))
    df.loc[null_email_idx, "email"] = None

    # 2) Duplicate customer_id: pick a few rows and clone them with a
    #    duplicated primary key (violates the `unique` check on customer_id).
    dup_source_idx = rng.sample(range(n), k=5)
    dup_rows = df.loc[dup_source_idx].copy()
    dup_rows["full_name"] = dup_rows["full_name"].apply(lambda _: fake.name())
    df = pd.concat([df, dup_rows], ignore_index=True)

    # 3) Out-of-range ages: a handful of clearly invalid ages
    #    (violates in_range check, e.g. [0, 110]).
    n = len(df)
    bad_age_idx = rng.sample(range(n), k=6)
    bad_ages = [-5, -1, 150, 200, 999, -30]
    for idx, val in zip(bad_age_idx, bad_ages, strict=True):
        df.loc[idx, "age"] = val

    # Shuffle so injected-issue rows aren't clustered at specific positions.
    df = df.sample(frac=1.0, random_state=SEED).reset_index(drop=True)
    return df


def generate_orders(customers: pd.DataFrame) -> pd.DataFrame:
    customer_ids = customers["customer_id"].tolist()
    today = date.today()
    rows = []
    for _ in range(N_ORDERS):
        # All orders are deliberately at least 10 days old so the freshness
        # check has something real to catch (simulating a pipeline that
        # stopped receiving fresh data / late-arriving batches).
        order_date = today - timedelta(days=random.randint(10, 90))
        rows.append(
            {
                "order_id": str(uuid.uuid4()),
                "customer_id": random.choice(customer_ids),
                "order_date": order_date.isoformat(),
                "amount": round(random.uniform(5, 500), 2),
                "status": random.choice(VALID_STATUSES),
            }
        )

    df = pd.DataFrame(rows)
    n = len(df)
    rng = random.Random(SEED + 1)

    # 1) Null required fields (order_id / customer_id).
    null_order_id_idx = rng.sample(range(n), k=4)
    df.loc[null_order_id_idx, "order_id"] = None
    null_customer_id_idx = rng.sample(range(n), k=8)
    df.loc[null_customer_id_idx, "customer_id"] = None

    # 2) Duplicate order_id (clone a handful of rows with the same PK).
    dup_source_idx = rng.sample(range(n), k=7)
    dup_rows = df.loc[dup_source_idx].copy()
    df = pd.concat([df, dup_rows], ignore_index=True)

    # 3) Referential integrity breaks: customer_id that does not exist in
    #    the customers dataset at all (orphaned foreign key).
    n = len(df)
    orphan_idx = rng.sample(range(n), k=10)
    for idx in orphan_idx:
        df.loc[idx, "customer_id"] = str(uuid.uuid4())

    # 4) Out-of-range amounts: negative totals and absurd outliers.
    outlier_idx = rng.sample(range(n), k=9)
    outlier_values = [
        -50.0,
        -1.0,
        -0.01,
        15000.0,
        99999.99,
        -250.5,
        20000.0,
        50000.0,
        -10.0,
    ]
    for idx, val in zip(outlier_idx, outlier_values, strict=True):
        df.loc[idx, "amount"] = val

    # 5) Invalid / drifted status values not in the allowed set.
    bad_status_idx = rng.sample(range(n), k=6)
    for i, idx in enumerate(bad_status_idx):
        df.loc[idx, "status"] = INVALID_STATUSES[i % len(INVALID_STATUSES)]

    df = df.sample(frac=1.0, random_state=SEED + 1).reset_index(drop=True)
    return df


def generate_batch2_with_schema_drift(customers: pd.DataFrame) -> pd.DataFrame:
    """A later "batch" of orders where an upstream change renamed `amount`
    to `order_amount` and added a brand-new `discount_code` column -- a
    realistic schema drift scenario the contract/schema check should catch.
    """
    customer_ids = customers["customer_id"].tolist()
    today = date.today()
    rows = []
    for _ in range(80):
        rows.append(
            {
                "order_id": str(uuid.uuid4()),
                "customer_id": random.choice(customer_ids),
                "order_date": (
                    today - timedelta(days=random.randint(0, 3))
                ).isoformat(),
                "order_amount": round(
                    random.uniform(5, 500), 2
                ),  # renamed from `amount`
                "status": random.choice(VALID_STATUSES),
                "discount_code": random.choice([None, "SAVE10", "WELCOME", "VIP20"]),
            }
        )
    return pd.DataFrame(rows)


def main() -> None:
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    BATCH_DIR.mkdir(parents=True, exist_ok=True)

    customers = generate_customers()
    orders = generate_orders(customers)
    batch2 = generate_batch2_with_schema_drift(customers)

    customers.to_csv(RAW_DIR / "customers.csv", index=False)
    orders.to_csv(RAW_DIR / "orders.csv", index=False)
    batch2.to_csv(BATCH_DIR / "orders_batch2.csv", index=False)

    print(f"Wrote {len(customers)} customers -> {RAW_DIR / 'customers.csv'}")
    print(f"Wrote {len(orders)} orders -> {RAW_DIR / 'orders.csv'}")
    print(f"Wrote {len(batch2)} drifted orders -> {BATCH_DIR / 'orders_batch2.csv'}")


if __name__ == "__main__":
    main()
