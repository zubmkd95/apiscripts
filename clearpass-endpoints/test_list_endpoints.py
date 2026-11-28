"""Tests for list_endpoints.py (see SPEC.md).

All HTTP calls are faked with unittest.mock. No real server is ever called.

Interface these tests expect from list_endpoints.py:
- get_token(host, client_id, client_secret) -> access token string
- get_endpoints(host, token) -> list of endpoint dicts (all pages)
- main() -> reads environment variables, prints endpoints and total
Failures call sys.exit(1).
"""

import importlib
from unittest import mock

import pytest

HOST = "clearpass.example.ca"
CLIENT_ID = "test-client-id"
CLIENT_SECRET = "test-client-secret"
TOKEN = "test-token-123"


def load_module():
    # Imported inside each test so a missing module fails each test on its own.
    return importlib.import_module("list_endpoints")


def fake_response(status_code, body):
    response = mock.MagicMock()
    response.status_code = status_code
    response.json.return_value = body
    return response


def login_ok():
    return fake_response(200, {"access_token": TOKEN})


def make_endpoints(count, start):
    items = []
    number = 0
    while number < count:
        n = start + number
        items.append({
            "mac_address": "00:00:00:00:%02x:%02x" % (n // 256, n % 256),
            "status": "Known",
        })
        number = number + 1
    return items


def endpoint_page(items):
    return fake_response(200, {"_embedded": {"items": items}})


def offset_of(call):
    return call.kwargs["params"]["offset"]


def set_all_env(monkeypatch):
    monkeypatch.setenv("CLEARPASS_HOST", HOST)
    monkeypatch.setenv("CLEARPASS_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("CLEARPASS_CLIENT_SECRET", CLIENT_SECRET)


# 1
def test_login_sends_client_credentials_and_returns_token():
    le = load_module()
    with mock.patch("requests.post", return_value=login_ok()) as post:
        token = le.get_token(HOST, CLIENT_ID, CLIENT_SECRET)

    assert token == TOKEN
    assert post.call_count == 1
    call = post.call_args
    assert call.args[0] == "https://" + HOST + "/api/oauth"
    assert call.kwargs["json"] == {
        "grant_type": "client_credentials",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }


# 2
def test_login_401_exits_1_with_login_failed(capsys):
    le = load_module()
    with mock.patch("requests.post", return_value=fake_response(401, {})):
        with pytest.raises(SystemExit) as exc:
            le.get_token(HOST, CLIENT_ID, CLIENT_SECRET)

    assert exc.value.code == 1
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "Login failed" in output
    assert "401" in output


# 3
def test_one_page_with_three_endpoints_returns_all_three():
    le = load_module()
    items = make_endpoints(3, 0)
    with mock.patch("requests.get", return_value=endpoint_page(items)) as get:
        endpoints = le.get_endpoints(HOST, TOKEN)

    assert endpoints == items
    assert get.call_count == 1


# 4
def test_two_pages_returns_120_and_asks_offset_0_then_100():
    le = load_module()
    first = make_endpoints(100, 0)
    second = make_endpoints(20, 100)
    pages = [endpoint_page(first), endpoint_page(second)]
    with mock.patch("requests.get", side_effect=pages) as get:
        endpoints = le.get_endpoints(HOST, TOKEN)

    assert len(endpoints) == 120
    assert get.call_count == 2
    calls = get.call_args_list
    assert offset_of(calls[0]) == 0
    assert offset_of(calls[1]) == 100
    assert calls[0].kwargs["params"]["limit"] == 100
    assert calls[1].kwargs["params"]["limit"] == 100


# 5
def test_endpoint_request_sends_bearer_token():
    le = load_module()
    with mock.patch("requests.get", return_value=endpoint_page(make_endpoints(1, 0))) as get:
        le.get_endpoints(HOST, TOKEN)

    call = get.call_args
    assert call.args[0] == "https://" + HOST + "/api/endpoint"
    assert call.kwargs["headers"]["Authorization"] == "Bearer " + TOKEN


# 6
def test_missing_client_secret_exits_1_and_names_it(monkeypatch, capsys):
    le = load_module()
    set_all_env(monkeypatch)
    monkeypatch.delenv("CLEARPASS_CLIENT_SECRET")
    with mock.patch("requests.post") as post, mock.patch("requests.get") as get:
        with pytest.raises(SystemExit) as exc:
            le.main()

    assert exc.value.code == 1
    captured = capsys.readouterr()
    output = captured.out + captured.err
    assert "CLEARPASS_CLIENT_SECRET" in output
    assert post.call_count == 0
    assert get.call_count == 0


# 7
def test_every_request_has_timeout_10_and_never_disables_verify(monkeypatch):
    le = load_module()
    set_all_env(monkeypatch)
    pages = [endpoint_page(make_endpoints(100, 0)), endpoint_page(make_endpoints(5, 100))]
    with mock.patch("requests.post", return_value=login_ok()) as post, \
            mock.patch("requests.get", side_effect=pages) as get:
        le.main()

    all_calls = post.call_args_list + get.call_args_list
    assert len(all_calls) == 3
    index = 0
    while index < len(all_calls):
        call = all_calls[index]
        assert call.kwargs.get("timeout") == 10
        assert call.kwargs.get("verify", True) is not False
        index = index + 1
