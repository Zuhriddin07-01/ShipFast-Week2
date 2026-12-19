"""T1–T3. Convert raw fields to the types defined in DATASET.md."""
from __future__ import annotations

import datetime as dt
import re
from decimal import Decimal

TASHKENT = dt.timezone(dt.timedelta(hours=5))


def parse_amount(value) -> Decimal | None:
    if value is None:
        return None
    if type(value) is int or isinstance(value, Decimal):
        amount = Decimal(value)
        if not amount.is_finite() or amount.as_tuple().exponent < -2:
            raise ValueError("Invalid amount")
        value = format(amount, "f")
    if not isinstance(value, str):
        raise ValueError("Invalid amount type")

    value = value.strip().lower()
    if value in ("", "-", "n/a", "na", "null", "none"):
        return None
    for currency in ("$", "usd", "uzs", "kzt", "so'm", "som"):
        value = value.replace(currency, "")
    value = "".join(value.split())
    sign = "-" if value.startswith("-") else ""
    value = value.removeprefix("-")

    dot = value.rfind(".")
    comma = value.rfind(",")
    decimal_sep = thousands_sep = None
    if dot != -1 and comma != -1:
        decimal_sep, thousands_sep = (".", ",") if dot > comma else (",", ".")
    elif dot != -1 or comma != -1:
        sep = "." if dot != -1 else ","
        parts = value.split(sep)
        if len(parts) == 2 and len(parts[1]) in (1, 2):
            decimal_sep = sep
        else:
            thousands_sep = sep

    integer_part, fractional_part = value, ""
    if decimal_sep:
        integer_part, fractional_part = value.split(decimal_sep)
        if not fractional_part.isdecimal() or len(fractional_part) > 2:
            raise ValueError("Invalid fractional part")
    if thousands_sep:
        groups = integer_part.split(thousands_sep)
        if not 1 <= len(groups[0]) <= 3:
            raise ValueError("Invalid first group")
        for group in groups[1:]:
            if len(group) != 3:
                raise ValueError("Invalid thousands grouping")
        integer_part = "".join(groups)
    if not integer_part.isdecimal():
        raise ValueError("Invalid integer part")
    return Decimal(sign + integer_part + "." + fractional_part.ljust(2, "0"))


def parse_date(value) -> dt.date | None:
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return dt.date.fromisoformat(text)
    if re.fullmatch(r"\d{2}\.\d{2}\.\d{4}", text):
        return dt.datetime.strptime(text, "%d.%m.%Y").date()
    if re.fullmatch(r"\d{2}/\d{2}/\d{4}", text):
        return dt.datetime.strptime(text, "%m/%d/%Y").date()
    raise ValueError("Invalid date")


def parse_datetime(value) -> dt.datetime | None:
    text = "" if value is None else str(value).strip()
    if not text:
        return None
    if re.fullmatch(r"[0-9]{9,11}", text):
        return dt.datetime.fromtimestamp(int(text), TASHKENT).replace(tzinfo=None)

    match = re.fullmatch(
        r"(.{10})([ T])(\d{2}:\d{2}(?::\d{2})?)(Z|[+-]\d{2}:[0-5]\d)?", text
    )
    if not match:
        raise ValueError("Expected date and time")
    day, separator, clock, zone = match.groups()
    if separator == "T" and "-" not in day:
        raise ValueError("T requires ISO date")
    date = parse_date(day)
    if date is None:
        raise ValueError("Missing date")
    stamp = dt.datetime.combine(date, dt.time.fromisoformat(clock + (zone or "")))
    if stamp.tzinfo:
        stamp = stamp.astimezone(TASHKENT).replace(tzinfo=None)
    return stamp


def parse_weight(value) -> float | None:
    text = "" if value is None else str(value).strip().lower()
    if not text:
        return None
    match = re.fullmatch(r"(-?\d+(?:[.,]\d+)?)\s*(kg|g)?", text)
    if not match:
        raise ValueError("Invalid weight")
    number, unit = match.groups()
    kg = float(number.replace(",", "."))
    if unit == "g":
        kg /= 1000
    return round(kg, 3)


def normalize_phone(value) -> str | None:
    digits = re.sub(r"\D", "", str(value))
    if len(digits) == 12 and digits.startswith("998"):
        return "+" + digits
    if len(digits) == 10 and digits.startswith("8"):
        digits = digits[1:]
    if len(digits) == 9:
        return "+998" + digits
    return None
