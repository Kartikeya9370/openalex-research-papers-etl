import pytest
import requests

import research_papers_etl as etl


class FakeResponse:
    def __init__(self, status_code=200, payload=None, headers=None):
        self.status_code = status_code
        self._payload = payload if payload is not None else {"results": []}
        self.headers = headers or {}

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f"{self.status_code} error", response=self)


@pytest.fixture
def fake_get(monkeypatch):
    """Replace requests.get with a scripted sequence of responses or exceptions."""
    sleeps = []
    calls = []
    monkeypatch.setattr(etl.time, "sleep", sleeps.append)

    def install(*outcomes):
        queue = list(outcomes)

        def get(url, params=None, timeout=None):
            calls.append({"url": url, "params": dict(params), "timeout": timeout})
            outcome = queue.pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return outcome

        monkeypatch.setattr(etl.requests, "get", get)
        return calls, sleeps

    return install


def test_extract_sends_search_filter_and_page_size(fake_get, monkeypatch):
    monkeypatch.setattr(etl, "OPENALEX_API_KEY", None)
    calls, _ = fake_get(FakeResponse(payload={"results": [{"id": "W1"}]}))

    payload = etl.extract_papers()

    assert payload == {"results": [{"id": "W1"}]}
    assert calls[0]["url"] == etl.API_URL
    assert calls[0]["params"] == {
        "search": etl.SEARCH_TOPIC,
        "filter": f"publication_year:{etl.START_YEAR}-{etl.END_YEAR},type:article",
        "per_page": etl.PER_PAGE,
    }
    assert calls[0]["timeout"] == etl.REQUEST_TIMEOUT_SECONDS


def test_extract_adds_api_key_only_when_configured(fake_get, monkeypatch):
    monkeypatch.setattr(etl, "OPENALEX_API_KEY", "test-key")
    calls, _ = fake_get(FakeResponse())

    etl.extract_papers()

    assert calls[0]["params"]["api_key"] == "test-key"


def test_extract_retries_rate_limits_and_honours_retry_after(fake_get):
    calls, sleeps = fake_get(
        FakeResponse(status_code=429, headers={"Retry-After": "2"}),
        FakeResponse(status_code=503),
        FakeResponse(payload={"results": [{"id": "W1"}]}),
    )

    payload = etl.extract_papers()

    assert payload["results"] == [{"id": "W1"}]
    assert len(calls) == 3
    assert sleeps == [2.0, etl.BACKOFF_FACTOR_SECONDS * 2]


def test_extract_retries_connection_errors_then_gives_up(fake_get):
    errors = [requests.ConnectionError("down") for _ in range(etl.MAX_RETRIES + 1)]
    calls, sleeps = fake_get(*errors)

    with pytest.raises(requests.ConnectionError):
        etl.extract_papers()

    assert len(calls) == etl.MAX_RETRIES + 1
    assert len(sleeps) == etl.MAX_RETRIES


def test_extract_fails_fast_on_non_retryable_http_errors(fake_get):
    calls, sleeps = fake_get(FakeResponse(status_code=404))

    with pytest.raises(requests.HTTPError):
        etl.extract_papers()

    assert len(calls) == 1
    assert sleeps == []


def test_extract_rejects_payload_without_results_list(fake_get):
    fake_get(FakeResponse(payload={"meta": {}}))

    with pytest.raises(ValueError, match="results list"):
        etl.extract_papers()


@pytest.mark.parametrize(
    ("attempt", "retry_after", "expected"),
    [
        (0, None, 1.0),
        (2, None, 4.0),
        (10, None, etl.MAX_BACKOFF_SECONDS),
        (0, "5", 5.0),
        (0, "999", etl.MAX_BACKOFF_SECONDS),
        (1, "not-a-number", 2.0),
    ],
)
def test_retry_delay_is_bounded(attempt, retry_after, expected):
    response = FakeResponse(headers={"Retry-After": retry_after} if retry_after else {})

    assert etl._retry_delay(attempt, response) == expected
