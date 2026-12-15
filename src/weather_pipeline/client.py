"""Thin HTTP client for Open-Meteo with retries and response validation."""

from __future__ import annotations

import logging
from typing import Any

import requests
from tenacity import (
    before_sleep_log,
    retry,
    retry_if_exception,
    stop_after_attempt,
    wait_exponential_jitter,
)

log = logging.getLogger(__name__)

RETRYABLE_STATUS = {429, 500, 502, 503, 504}
USER_AGENT = "weather-forecast-pipeline/0.1 (+local data engineering exercise)"


class OpenMeteoError(RuntimeError):
    """Raised for non-retryable API failures or malformed responses."""


class RetryableHTTPError(RuntimeError):
    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:200]}")
        self.status = status


def _is_retryable(exc: BaseException) -> bool:
    return isinstance(exc, RetryableHTTPError | requests.ConnectionError | requests.Timeout)


class OpenMeteoClient:
    def __init__(
        self,
        session: requests.Session | None = None,
        timeout: float = 30.0,
        max_attempts: int = 5,
    ) -> None:
        self.session = session or requests.Session()
        self.session.headers.setdefault("User-Agent", USER_AGENT)
        self.timeout = timeout
        self._get = retry(
            reraise=True,
            stop=stop_after_attempt(max_attempts),
            wait=wait_exponential_jitter(initial=1, max=30),
            retry=retry_if_exception(_is_retryable),
            before_sleep=before_sleep_log(log, logging.WARNING),
        )(self._get_once)

    def _get_once(self, url: str, params: dict[str, Any]) -> tuple[int, dict[str, Any], str]:
        resp = self.session.get(url, params=params, timeout=self.timeout)
        if resp.status_code in RETRYABLE_STATUS:
            raise RetryableHTTPError(resp.status_code, resp.text)
        if resp.status_code >= 400:
            # Open-Meteo returns {"error": true, "reason": "..."} for bad requests.
            raise OpenMeteoError(f"HTTP {resp.status_code} from {url}: {resp.text[:500]}")
        try:
            payload = resp.json()
        except ValueError as exc:
            raise OpenMeteoError(f"Non-JSON response from {url}") from exc
        return resp.status_code, payload, resp.url

    def get(self, url: str, params: dict[str, Any]) -> tuple[int, dict[str, Any], str]:
        """Return ``(status_code, payload, final_url)`` after retries and validation."""
        status, payload, final_url = self._get(url, params)
        validate_payload(payload)
        return status, payload, final_url


def validate_payload(payload: Any) -> None:
    """Fail fast on structurally broken payloads, before anything lands in bronze."""
    if not isinstance(payload, dict):
        raise OpenMeteoError("Expected a JSON object (single-location request)")
    if payload.get("error"):
        raise OpenMeteoError(f"API error: {payload.get('reason')}")
    hourly = payload.get("hourly")
    if not isinstance(hourly, dict) or not isinstance(hourly.get("time"), list):
        raise OpenMeteoError("Payload has no hourly.time array")
    n = len(hourly["time"])
    if n == 0:
        raise OpenMeteoError("Payload has an empty hourly.time array")
    ragged = {k: len(v) for k, v in hourly.items() if isinstance(v, list) and len(v) != n}
    if ragged:
        raise OpenMeteoError(f"Hourly arrays have mismatched lengths (time={n}): {ragged}")
