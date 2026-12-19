"""T9: idempotent load into PostgreSQL."""
from __future__ import annotations

import psycopg  # noqa: F401
import pandas as pd
from .cleaning import CLEAN_COLUMNS

DDL = """
CREATE SCHEMA IF NOT EXISTS shipfast;
CREATE TABLE IF NOT EXISTS shipfast.shipments (
    shipment_id    text PRIMARY KEY,
    customer_phone text,
    carrier_code   text NOT NULL,
    origin_city    text NOT NULL,
    dest_city      text NOT NULL,
    created_at     timestamp NOT NULL,
    promised_date  date,
    weight_kg      numeric(10,3) NOT NULL,
    cost           numeric(14,2) NOT NULL,
    currency       char(3) NOT NULL,
    status         text NOT NULL,
    updated_at     timestamp NOT NULL
);
"""


def load_shipments(clean, dsn: str) -> None:
    """T9. Create the table if needed and upsert `clean` (re-running must not duplicate; older data never wins)."""
    columns = ", ".join(CLEAN_COLUMNS)
    placeholders = ", ".join(["%s"] * len(CLEAN_COLUMNS))
    updates = ", ".join(f"{col} = EXCLUDED.{col}" for col in CLEAN_COLUMNS[1:])
    # Only fixed column names enter the SQL. All row values are bound parameters.
    sql = f"""
        INSERT INTO shipfast.shipments AS stored ({columns})
        VALUES ({placeholders})
        ON CONFLICT (shipment_id) DO UPDATE SET {updates}
        WHERE EXCLUDED.updated_at > stored.updated_at
    """
    with psycopg.connect(dsn) as conn, conn.cursor() as cursor:
        cursor.execute(DDL)
        if not clean.empty:
            rows = clean[CLEAN_COLUMNS].itertuples(index=False, name=None)
            cursor.executemany(sql, (tuple(None if pd.isna(v) else v for v in row) for row in rows))
