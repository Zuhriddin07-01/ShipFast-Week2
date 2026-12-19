"""T5–T6. Read tracking data and calculate delivery metrics."""
import json
from pathlib import Path

import pandas as pd

from .parsing import parse_datetime

EVENT_COLUMNS = ["event_id", "shipment_id", "type", "ts"]
METRIC_COLUMNS = ["shipment_id", "delivered_at", "transit_hours", "on_time"]


def read_events(folder) -> tuple[pd.DataFrame, dict]:
    stats = dict(files=0, lines=0, bad_lines=0, duplicates=0, events=0)
    rows, seen = [], set()
    for path in sorted(Path(folder).glob("*.jsonl")):
        if not path.is_file():
            continue
        stats["files"] += 1
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                stats["lines"] += 1
                try:
                    event = json.loads(line)
                    if not isinstance(event, dict) or any(
                        not event.get(key) or not str(event[key]).strip() for key in EVENT_COLUMNS
                    ):
                        raise ValueError("Incomplete event")
                    stamp = parse_datetime(event["ts"])
                    eid = event["event_id"]
                    if eid in seen:
                        stats["duplicates"] += 1
                        continue
                    seen.add(eid)
                    rows.append((eid, event["shipment_id"], event["type"], stamp))
                except (ValueError, TypeError, OverflowError):
                    stats["bad_lines"] += 1
    stats["events"] = len(rows)
    frame = pd.DataFrame(rows, columns=EVENT_COLUMNS)
    return frame.sort_values(["ts", "event_id"], ignore_index=True), stats


def delivery_metrics(clean: pd.DataFrame, events: pd.DataFrame) -> pd.DataFrame:
    starts = {r.shipment_id: r.created_at for r in clean.itertuples() if r.status != "cancelled"}
    earliest = {}
    for event in events.itertuples():
        sid = event.shipment_id
        if event.type == "delivered" and sid in starts and event.ts >= starts[sid]:
            if sid not in earliest or event.ts < earliest[sid]:
                earliest[sid] = event.ts

    rows = []
    for row in clean.sort_values("shipment_id").itertuples():
        end = earliest.get(row.shipment_id)
        hours = on_time = None
        if end is not None:
            hours = round((end - row.created_at).total_seconds() / 3600, 2)
            if pd.notna(row.promised_date):
                promise = row.promised_date
                if isinstance(promise, pd.Timestamp):
                    promise = promise.date()
                on_time = end.date() <= promise
        rows.append((row.shipment_id, end, hours, on_time))
    return pd.DataFrame(rows, columns=METRIC_COLUMNS, dtype=object)
