"""T10: the pipeline.

    python -m shipfast.main --data data --out out --api-url http://localhost:8000 --api-key dev-key [--dsn ...]
"""
from __future__ import annotations

import argparse
import sys
import json
from pathlib import Path
import pandas as pd

from .api import ApiClient
from .cleaning import clean_shipments, load_reference, read_shipments
from .events import delivery_metrics, read_events
from .report import carrier_report
from .load import load_shipments


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--api-url", required=True)
    ap.add_argument("--api-key", required=True)
    ap.add_argument("--dsn", help="optional: also load the clean shipments into PostgreSQL")
    a = ap.parse_args(argv)
    data, out = Path(a.data), Path(a.out)
    carriers, cities = load_reference(data)
    raw = read_shipments(data / "shipments.csv")
    clean, rejects = clean_shipments(raw, carriers, cities)
    events, stats = read_events(data / "events")
    metrics = delivery_metrics(clean, events)
    api = ApiClient(a.api_url, a.api_key)
    report = carrier_report(clean, metrics, carriers, api.get_rate)
    customers = api.get_all_customers()
    if a.dsn:
        load_shipments(clean, a.dsn)

    out.mkdir(parents=True, exist_ok=True)
    write_csv(clean, out / "clean_shipments.csv", {"weight_kg": 3, "cost": 2})
    rejects.to_csv(out / "rejects.csv", index=False)
    metrics["on_time"] = metrics["on_time"].map(lambda x: "" if pd.isna(x) else str(x).lower())
    write_csv(metrics, out / "delivery_metrics.csv", {"transit_hours": 2})
    write_csv(report, out / "carrier_report.csv",
              {"on_time_rate": 4, "avg_transit_hours": 2, "revenue_usd": 2})
    summary = dict(rows_read=len(raw), clean=len(clean), rejected=len(rejects),
                   rejects_by_reason=rejects["reason"].value_counts().to_dict(),
                   events=stats, customers=len(customers))
    (out / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return 0


def write_csv(frame, path, decimals):
    result = frame.copy()
    for col, places in decimals.items():
        result[col] = ["" if pd.isna(v) else f"{v:.{places}f}" for v in frame[col]]
    for col in ("created_at", "updated_at", "delivered_at"):
        if col in frame:
            result[col] = ["" if pd.isna(v) else v.strftime("%Y-%m-%d %H:%M:%S") for v in frame[col]]
    result.to_csv(path, index=False)


if __name__ == "__main__":
    sys.exit(main())
