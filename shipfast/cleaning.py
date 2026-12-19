"""T4: shipment cleaning."""
from __future__ import annotations

import json
import pathlib

import pandas as pd

from .parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight  # noqa: F401

CLEAN_COLUMNS = ["shipment_id", "customer_phone", "carrier_code", "origin_city", "dest_city", "created_at",
                 "promised_date", "weight_kg", "cost", "currency", "status", "updated_at"]


def load_reference(data_dir) -> tuple[list[dict], dict]:
    """Given: returns (carriers, cities) from carriers.json and cities.json."""
    d = pathlib.Path(data_dir)
    carriers = json.loads((d / "carriers.json").read_text(encoding="utf-8"))["carriers"]
    cities = json.loads((d / "cities.json").read_text(encoding="utf-8"))
    return carriers, cities


def read_shipments(path) -> pd.DataFrame:
    """Given: every column as a string, empty cells as "" (not NaN)."""
    return pd.read_csv(path, dtype=str, keep_default_na=False, encoding="utf-8")


def clean_shipments(raw: pd.DataFrame, carriers: list[dict], cities: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    """T4. Returns (clean, rejects). See TASKS.md for the exact rules, columns and order."""
    codes = {item["code"].strip().upper() for item in carriers}
    aliases = {name.strip().casefold(): city for city, names in cities.items()
               for name in [city, *names]}
    latest, accepted, rejected = {}, [], []
    for number, row in enumerate(raw.itertuples(index=False), 1):
        sid = row.shipment_id.strip()
        if not sid:
            rejected.append((number, "", "MISSING_ID"))
            continue
        # ISO timestamps sort chronologically. Equality favors the later file row.
        if sid not in latest or row.updated_at >= latest[sid][1].updated_at:
            latest[sid] = (number, row)

    for sid in sorted(latest):
        number, row = latest[sid]
        try:
            created = parse_datetime(row.created_at)
            promised = parse_date(row.promised_date)
            if created is None:
                raise ValueError("Missing creation time")
        except ValueError:
            rejected.append((number, sid, "BAD_DATE"))
            continue
        try:
            weight = parse_weight(row.weight_kg)
            if weight is None or weight <= 0:
                raise ValueError("Non-positive weight")
        except ValueError:
            rejected.append((number, sid, "BAD_WEIGHT"))
            continue
        try:
            cost = parse_amount(row.cost)
            if cost is None or cost <= 0:
                raise ValueError("Non-positive cost")
        except ValueError:
            rejected.append((number, sid, "BAD_COST"))
            continue

        code = row.carrier_code.strip().upper()
        origin = aliases.get(row.origin_city.strip().casefold())
        dest = aliases.get(row.dest_city.strip().casefold())
        status = row.status.strip().lower().replace("-", "_").replace(" ", "_")
        if status == "canceled":
            status = "cancelled"
        if code not in codes:
            rejected.append((number, sid, "UNKNOWN_CARRIER"))
        elif origin is None or dest is None:
            rejected.append((number, sid, "UNKNOWN_CITY"))
        elif status not in {"created", "in_transit", "delivered", "cancelled", "lost"}:
            rejected.append((number, sid, "BAD_STATUS"))
        else:
            accepted.append((sid, normalize_phone(row.customer_phone), code, origin, dest,
                             created, promised, weight, cost, row.currency.strip().upper(),
                             status, parse_datetime(row.updated_at)))

    clean = pd.DataFrame(accepted, columns=CLEAN_COLUMNS)
    for field in ("customer_phone", "promised_date"):
        clean[field] = clean[field].astype(object).where(clean[field].notna(), None)
    rejects = pd.DataFrame(sorted(rejected), columns=["row", "shipment_id", "reason"])
    return clean, rejects.astype({"row": int})
