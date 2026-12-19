import datetime as dt
import json
import os
from decimal import Decimal
from unittest.mock import Mock, patch

import pandas as pd
import psycopg
import pytest
import requests

from shipfast.api import ApiClient, ApiError
from shipfast.cleaning import CLEAN_COLUMNS, clean_shipments
from shipfast.events import delivery_metrics, read_events
from shipfast.load import load_shipments
from shipfast.parsing import normalize_phone, parse_amount, parse_date, parse_datetime, parse_weight
from shipfast.report import carrier_report


@pytest.mark.parametrize("raw,expected", [
    ("1.250,50", "1250.50"), ("-1,250.50", "-1250.50"), ("1.250.000", "1250000.00"),
    ("12,5", "12.50"), ("125,000", "125000.00"), ("1\u202f500 so'm", "1500.00"),
    (0, "0.00"), (Decimal("12.4"), "12.40"), ("usd 5", "5.00"), ("1\u2009000 KZT", "1000.00")
])
def test_money(raw, expected):
    amount = parse_amount(raw)
    assert isinstance(amount, Decimal) and str(amount) == expected


@pytest.mark.parametrize("raw", ["12,34,000", "1,000.123", "1234,000", "abc", "1.", True, Decimal("1.234")])
def test_bad_money(raw):
    with pytest.raises(ValueError):
        parse_amount(raw)


@pytest.mark.parametrize("raw", [None, "", "  ", "-", "N/a", "NA", "NULL", "None"])
def test_empty(raw):
    assert parse_amount(raw) is None


def test_time():
    assert parse_datetime("2026-12-31T23:00+03:00") == dt.datetime(2027, 1, 1, 1)
    assert parse_datetime("1000000000") == dt.datetime(2001, 9, 9, 6, 46, 40)
    assert parse_date("12/03/2026") == dt.date(2026, 12, 3)
    for bad in ("31.11.2026 12:00", "2026-11-01", "2026-11-01 25:00"):
        with pytest.raises(ValueError):
            parse_datetime(bad)


def test_units():
    assert normalize_phone("8 90 123-45-67") == "+998901234567"
    assert normalize_phone("123") is None
    assert parse_weight("1250 G") == 1.25
    assert parse_weight("1,2556KG") == 1.256
    with pytest.raises(ValueError):
        parse_weight("5 lb")


CARRIERS = [{"code": "A", "name": "Alpha", "active": False}, {"code": "B", "name": "Beta"}]
BASE = dict(zip(CLEAN_COLUMNS, ["X", "bad", " a ", " TOSH ", "City", "2026-11-01 10:00",
                               "2026-11-01", "1kg", "100", " uzs ", "In-Transit", "2026-11-01 12:00:00"]))


def clean_rows(*rows):
    return clean_shipments(pd.DataFrame(rows), CARRIERS, {"City": ["tosh"]})


def test_tie_and_first_failure():
    clean, rejects = clean_rows(BASE, dict(BASE, shipment_id=" X ", cost="-1", status="bad"),
                                dict(BASE, shipment_id=" "), dict(BASE, shipment_id="Y"))
    assert rejects.values.tolist() == [[2, "X", "BAD_COST"], [3, "", "MISSING_ID"]]
    assert clean.iloc[0].origin_city == "City" and clean.iloc[0].customer_phone is None


def test_event_order_and_metrics(tmp_path):
    event = dict(event_id="E", shipment_id="X", type="delivered", ts="2026-11-01T06:00Z")
    (tmp_path / "b.jsonl").write_text(json.dumps(dict(event, ts="2026-11-01T05:00Z")))
    (tmp_path / "a.jsonl").write_text("\n{\n[]\n" + json.dumps(event) + "\n" +
                                      json.dumps(dict(event, event_id="F", ts="2026-11-01T04:00Z")))
    events, stats = read_events(tmp_path)
    assert stats == dict(files=2, lines=5, bad_lines=2, duplicates=1, events=2)
    clean, _ = clean_rows(BASE, dict(BASE, shipment_id="Y", status="Canceled"))
    metrics = delivery_metrics(clean, events)
    assert metrics.transit_hours.tolist() == [1, None]
    report = carrier_report(clean, metrics, CARRIERS, lambda day, code: 2)
    assert report.iloc[0].tolist() == ["A", "Alpha", 1, 1, 1.0, 1.0, 50.0]
    assert report.iloc[1].tolist() == ["B", "Beta", 0, 0, None, None, 0.0]


def response(code, data=None, **headers):
    return Mock(status_code=code, headers=headers, json=Mock(return_value=data))


def test_retries_cache_and_fallback():
    waits = []
    api = ApiClient("http://localhost", "key", sleep=waits.append)
    day = dt.date(2026, 11, 1)
    with patch("shipfast.api.requests.get", side_effect=[
        requests.Timeout(), response(429, **{"Retry-After": "3"}), response(404),
        response(200, {"rates": {"UZS": 12500}})]) as get:
        assert api.get_rate(day, "USD") == 1
        assert api.get_rate(day, "UZS") == api.get_rate(day, "UZS") == 12500
        assert get.call_count == 4 and waits == [0.5, 3]
        assert get.call_args.kwargs["params"]["date"] == "2026-10-31"


def test_retry_limit_and_pages():
    api = ApiClient("http://localhost", "test", max_retries=1, sleep=lambda _: None)
    with patch("shipfast.api.requests.get", side_effect=[response(503), requests.ConnectionError()]):
        with pytest.raises(ApiError) as error:
            api.get_json("/rates")
        assert error.value.status is None
    with patch.object(api, "get_json", side_effect=[dict(items=[1], next_page=4), dict(items=[2], next_page=None)]) as get:
        assert api.get_all_customers() == [1, 2]
        assert get.call_args.kwargs["params"]["page"] == 4


def test_postgres_versions():
    dsn = os.getenv("SHIPFAST_TEST_DSN")
    if not dsn:
        pytest.skip("Set SHIPFAST_TEST_DSN to a disposable test database")
    from uuid import uuid4
    sid = str(uuid4())
    clean, _ = clean_rows(dict(BASE, shipment_id=sid))
    load_shipments(clean, dsn)
    try:
        with psycopg.connect(dsn, autocommit=True) as db:
            sql = "SELECT cost FROM shipfast.shipments WHERE shipment_id=%s"
            for day, expected in [(1, 100), (0, 100), (2, 200)]:
                clean["updated_at"] = dt.datetime(2026, 11, 1, 12) + dt.timedelta(days=day - 1)
                clean["cost"] = Decimal("200")
                load_shipments(clean, dsn)
                assert db.execute(sql, (sid,)).fetchall() == [(expected,)]
    finally:
        with psycopg.connect(dsn) as db:
            db.execute("DELETE FROM shipfast.shipments WHERE shipment_id=%s", (sid,))


def test_cli(tmp_path):
    from shipfast.main import main
    data = tmp_path / "data"
    out = tmp_path / "output"
    (data / "events").mkdir(parents=True)
    (data / "carriers.json").write_text(json.dumps({"carriers": CARRIERS}))
    (data / "cities.json").write_text(json.dumps({"City": ["tosh"]}))
    pd.DataFrame([BASE]).to_csv(data / "shipments.csv", index=False)
    event = dict(event_id="e", shipment_id="X", type="delivered", ts="2026-11-01T06:30Z")
    (data / "events" / "x.jsonl").write_text(json.dumps(event))
    with patch("shipfast.main.ApiClient") as api:
        api.return_value.get_rate.return_value = 10
        api.return_value.get_all_customers.return_value = [1, 2]
        assert main(["--data", str(data), "--out", str(out), "--api-url", "local", "--api-key", "demo"]) == 0
    assert len(list(out.iterdir())) == 5
    assert "1.000,100.00" in (out / "clean_shipments.csv").read_text()
    assert (out / "delivery_metrics.csv").read_text().splitlines()[1] == "X,2026-11-01 11:30:00,1.50,true"
    assert (out / "carrier_report.csv").read_text().splitlines()[1] == "A,Alpha,1,1,1.0000,1.50,10.00"
    assert json.loads((out / "summary.json").read_text())["customers"] == 2
