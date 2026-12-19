"""Represent each actual UK meter hour by its UTC start."""

from datetime import UTC, datetime, time, timedelta
from math import isfinite
from zoneinfo import ZoneInfo

UK = ZoneInfo("Europe/London")
HOUR = timedelta(hours=1)
DAY = timedelta(days=1)


def hours(day):
    start = datetime.combine(day, time.min, UK).astimezone(UTC)
    end = datetime.combine(day + DAY, time.min, UK).astimezone(UTC)
    while start < end:
        yield start
        start += HOUR


def parse_day(day, rows, now):
    slots = {}
    for stamp in hours(day):
        slots.setdefault(stamp.astimezone(UK).hour, []).append(stamp)
    values = {}
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError("invalid line")
        label = time.fromisoformat(str(row.get("Label")).strip().zfill(5))
        if label.minute or label.second or label.microsecond or label.tzinfo:
            raise ValueError("invalid hour")
        amount = row.get("Usage")
        valid = None
        if (
            amount is not None
            and not isinstance(amount, bool)
            and row.get("IsEstimated", False) is False
        ):
            number = float(amount)
            if isfinite(number) and number >= 0:
                valid = number
        values.setdefault(label.hour, []).append(valid)
    result = {}
    for hour, stamps in slots.items():
        entries = values.get(hour, [])
        if len(entries) != len(stamps):
            continue  # Never guess the missing occurrence of the repeated hour.
        for stamp, value in zip(stamps, entries):
            if value is not None and stamp + HOUR <= now:
                result[int(stamp.timestamp())] = value
    return result


def summary(readings, now, price):
    today = now.astimezone(UK).date()
    end = today - DAY
    result = {"latest": None, "hour": None}
    if readings:
        last = max(readings)
        result.update(latest=datetime.fromtimestamp(last, UTC), hour=readings[last])

    def total(slots):
        vals = [readings.get(int(s.timestamp())) for s in slots]
        if not vals or None in vals:
            return None
        return round(sum(vals), 5)

    for key, count in (("day", 1), ("week", 7), ("month", 30)):
        amount = total(s for i in range(count) for s in hours(end - i * DAY))
        result[key] = amount
        result[key + "_cost"] = None if amount is None or not price else round(amount * price, 2)

    night = today if now.astimezone(UK).hour >= 5 else end
    slots = [s for s in hours(night) if 1 <= s.astimezone(UK).hour < 5]
    result["overnight"] = total(slots)
    result["night_date"] = night.isoformat()
    run = longest = 0
    for stamp in slots:
        run = run + 1 if readings.get(int(stamp.timestamp()), 0) > 0 else 0
        longest = max(run, longest)
    result["possible_leak"] = (
        True if longest >= 3 else (False if result["overnight"] is not None else None)
    )
    result["missing"] = result["latest"] is None or now - result["latest"] > DAY * 2
    return result


def plan(today, depth, cursor, readings=None):
    # Revisit delayed days and advance through older history in small batches.
    days = [today - i * DAY for i in range(4)]
    for i in range(3):
        days.append(today - (4 + (cursor + i) % (depth - 3)) * DAY)
    if readings:
        days = [
            day
            for day in days
            if not all(int(stamp.timestamp()) in readings for stamp in hours(day))
        ]
    return days, (cursor + 3) % (depth - 3)


def series(readings, earliest):
    running = 0.0
    for stamp, amount in sorted(readings.items()):
        running += amount
        if stamp >= earliest:
            yield {
                "start": datetime.fromtimestamp(stamp, UTC),
                "state": amount,
                "sum": round(running, 6),
            }
