import pytest
import responses

from weather_pipeline.client import OpenMeteoClient, OpenMeteoError, validate_payload

URL = "https://api.open-meteo.com/v1/forecast"
GOOD = {"hourly": {"time": ["2026-12-15T00:00"], "temperature_2m": [20.1]}}


def fast_client():
    client = OpenMeteoClient(max_attempts=3)
    client._get.retry.sleep = lambda _: None  # no real waiting in tests
    return client


@responses.activate
def test_retries_transient_errors_then_succeeds():
    responses.get(URL, status=503, body="busy")
    responses.get(URL, status=429, body="slow down")
    responses.get(URL, json=GOOD)
    status, payload, _ = fast_client().get(URL, {"latitude": 1})
    assert status == 200
    assert payload == GOOD
    assert len(responses.calls) == 3


@responses.activate
def test_gives_up_after_max_attempts():
    for _ in range(3):
        responses.get(URL, status=502)
    with pytest.raises(RuntimeError, match="HTTP 502"):
        fast_client().get(URL, {})
    assert len(responses.calls) == 3


@responses.activate
def test_client_error_is_not_retried():
    responses.get(URL, status=400, json={"error": True, "reason": "bad hourly variable"})
    with pytest.raises(OpenMeteoError, match="bad hourly variable"):
        fast_client().get(URL, {})
    assert len(responses.calls) == 1


@pytest.mark.parametrize(
    "payload, match",
    [
        ([GOOD], "JSON object"),
        ({"error": True, "reason": "nope"}, "nope"),
        ({"latitude": 1}, "no hourly"),
        ({"hourly": {"time": []}}, "empty"),
        ({"hourly": {"time": ["a", "b"], "temperature_2m": [1.0]}}, "mismatched"),
    ],
)
def test_validate_payload_rejects_bad_shapes(payload, match):
    with pytest.raises(OpenMeteoError, match=match):
        validate_payload(payload)
