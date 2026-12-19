"""T8: carrier report."""
from __future__ import annotations

from decimal import Decimal
import pandas as pd

REPORT_COLUMNS = ["carrier_code", "carrier_name", "shipments", "delivered", "on_time_rate",
                  "avg_transit_hours", "revenue_usd"]


def carrier_report(clean: pd.DataFrame, metrics: pd.DataFrame, carriers: list[dict], get_rate) -> pd.DataFrame:
    """T8. One row per carrier in carriers.json, sorted by carrier_code. get_rate(date, currency) -> float."""
    deliveries = {m.shipment_id: m for m in metrics.itertuples()}
    active = clean[clean["status"] != "cancelled"]
    grouped = {code: group for code, group in active.groupby("carrier_code")}
    rows = []
    for carrier in sorted(carriers, key=lambda c: c["code"]):
        code = carrier["code"]
        count = delivered = 0
        punctual, hours = [], []
        revenue = Decimal(0)
        if code in grouped:
            for shipment in grouped[code].itertuples():
                count += 1
                rate = get_rate(shipment.created_at.date(), shipment.currency)
                revenue += Decimal(str(shipment.cost)) / Decimal(str(rate))
                metric = deliveries.get(shipment.shipment_id)
                if metric is not None and pd.notna(metric.delivered_at):
                    delivered += 1
                    if pd.notna(metric.transit_hours):
                        hours.append(float(metric.transit_hours))
                    if pd.notna(metric.on_time):
                        punctual.append(bool(metric.on_time))
        ratio = round(sum(punctual) / len(punctual), 4) if punctual else None
        average = round(sum(hours) / len(hours), 2) if hours else None
        rows.append((code, carrier["name"], count, delivered, ratio, average, float(round(revenue, 2))))
    return pd.DataFrame(rows, columns=REPORT_COLUMNS, dtype=object)
