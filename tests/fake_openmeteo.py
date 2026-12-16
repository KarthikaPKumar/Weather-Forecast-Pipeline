"""Deterministic stand-in for the Open-Meteo API, shaped exactly like real responses.

Used by unit tests (via ``responses``) and by the end-to-end test that drives the
whole pipeline without network access.
"""

from __future__ import annotations

import math
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlparse

UNITS = {
    "time": "iso8601",
    "temperature_2m": "°C",
    "relative_humidity_2m": "%",
    "apparent_temperature": "°C",
    "precipitation": "mm",
    "precipitation_probability": "%",
    "weather_code": "wmo code",
    "cloud_cover": "%",
    "wind_speed_10m": "km/h",
    "wind_gusts_10m": "km/h",
    "wind_direction_10m": "°",
}

WEATHER_CODES = [0, 1, 2, 3, 45, 51, 61, 63, 80, 95]


def _value(var: str, ts: datetime, lat: float, bias: float = 0.0) -> float | int | None:
    h = ts.hour + ts.day * 24
    phase = math.sin((ts.hour - 6) / 24 * 2 * math.pi)
    base_temp = 20 - (abs(lat) - 30) * 0.4
    # A slow day-to-day swing so "same as N days ago" (persistence) is not a perfect guess.
    synoptic = 2.5 * math.sin(ts.timetuple().tm_yday / 2.0)
    if var == "temperature_2m":
        return round(base_temp + 6 * phase + synoptic + bias, 1)
    if var == "apparent_temperature":
        return round(base_temp + 6 * phase + synoptic - 1.5 + bias, 1)
    if var == "relative_humidity_2m":
        return int(60 - 20 * phase)
    if var == "precipitation":
        return round(max(0.0, 2.0 * math.sin(h / 7.0) - 1.2 + bias / 5), 1)
    if var == "precipitation_probability":
        return int(max(0, min(100, 50 + 50 * math.sin(h / 7.0))))
    if var == "weather_code":
        return WEATHER_CODES[h % len(WEATHER_CODES)]
    if var == "cloud_cover":
        return int(50 + 40 * math.sin(h / 11.0))
    if var == "wind_speed_10m":
        return round(15 + 8 * math.sin(h / 5.0) + abs(bias), 1)
    if var == "wind_gusts_10m":
        return round(28 + 12 * math.sin(h / 5.0), 1)
    if var == "wind_direction_10m":
        return int((h * 13) % 360)
    raise KeyError(var)


def _hours(start: date, end_inclusive: date) -> list[datetime]:
    t = datetime(start.year, start.month, start.day, tzinfo=UTC)
    stop = datetime(end_inclusive.year, end_inclusive.month, end_inclusive.day, tzinfo=UTC)
    stop += timedelta(days=1)
    out = []
    while t < stop:
        out.append(t)
        t += timedelta(hours=1)
    return out


def build_payload(url: str, params: dict[str, Any], today: date) -> dict[str, Any]:
    lat = float(params["latitude"])
    lon = float(params["longitude"])
    variables = str(params["hourly"]).split(",")

    if "archive" in url:
        start = date.fromisoformat(params["start_date"])
        end = date.fromisoformat(params["end_date"])
    elif "previous-runs" in url:
        start = today - timedelta(days=int(params["past_days"]))
        end = today + timedelta(days=int(params.get("forecast_days", 1)) - 1)
    else:
        start = today - timedelta(days=int(params.get("past_days", 0)))
        end = today + timedelta(days=int(params.get("forecast_days", 7)) - 1)

    hours = _hours(start, end)
    hourly: dict[str, list[Any]] = {"time": [h.strftime("%Y-%m-%dT%H:%M") for h in hours]}
    units: dict[str, str] = {"time": "iso8601"}
    for var in variables:
        if "_previous_day" in var:
            base, lead = var.rsplit("_previous_day", 1)
            lead_days = int(lead)
            # Error grows with lead time; the last day has no forecast yet (null).
            vals = [
                None
                if h.date() > today - timedelta(days=lead_days - 1) and lead_days > 1
                else _value(base, h, lat, bias=0.4 * lead_days * (1 if h.hour % 2 else -1))
                for h in hours
            ]
            hourly[var] = vals
            units[var] = UNITS[base]
        else:
            hourly[var] = [_value(var, h, lat) for h in hours]
            units[var] = UNITS[var]

    return {
        "latitude": round(lat, 4),
        "longitude": round(lon, 4),
        "generationtime_ms": 0.42,
        "utc_offset_seconds": 0,
        "timezone": "GMT",
        "timezone_abbreviation": "GMT",
        "elevation": 31.0,
        "hourly_units": units,
        "hourly": hourly,
    }


def responses_callback(today: date):
    """Return a ``responses`` callback that serves fake payloads for any endpoint."""
    import json

    def _cb(request):
        parsed = urlparse(request.url)
        params = {k: v[0] for k, v in parse_qs(parsed.query).items()}
        base = f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
        body = build_payload(base, params, today)
        return 200, {"Content-Type": "application/json"}, json.dumps(body)

    return _cb
