"""Tests for list_aps.py (see SPEC.md).

All HTTP calls are faked with unittest.mock. No real server is ever called.

Interface these tests expect from list_aps.py:
- get_token(client_id, client_secret) -> access token string
- get_aps(api_base, token) -> list of AP dicts (all pages)
- format_uptime(seconds) -> text such as "45s" or "0d 0h 5m"
- csv_name(when) -> file name for a datetime, such as
  "aps_by_uptime_2026-11-28_1430.csv"
- main() -> reads environment variables, prints the APs and total,
  writes the CSV file in the current folder
Failures call sys.exit(1).

Field names assumed for each AP (check against live data, see SPEC.md):
name, serial, status, uptime (seconds). Online status is "Online".
"""

import csv
import datetime
import importlib
import os
import re
from unittest import mock

import pytest
import requests

API_BASE = "https://central.example.com"
CLIENT_ID = "test-client-id"
CLIENT_SECRET = "test-client-secret"
TOKEN = "test-token-123"
TOKEN_URL = "https://sso.common.cloud.hpe.com/as/token.oauth2"
CSV_PATTERN = r"aps_by_uptime_\d{4}-\d{2}-\d{2}_\d{4}\.csv"


def load_module():
    # Imported inside each test so a missing module fails each test on its own.
    return importlib.import_module("list_aps")


def fake_response(status_code, body):
    response = mock.MagicMock()
    response.status_code = status_code
    response.json.return_value = body
    response.text = str(body)
    return response


def login_ok():
    return fake_response(200, {"access_token": TOKEN})


def ap(name, uptime, status="Online"):
    return {"name": name, "serial": "SN-" + name, "status": status, "uptime": uptime}


def ap_page(items, next_value=None):
    body = {"items": items}
    if next_value is not None:
        body["next"] = next_value
    return fake_response(200, body)


def set_all_env(monkeypatch):
    monkeypatch.setenv("CENTRAL_API_BASE", API_BASE)
    monkeypatch.setenv("CENTRAL_CLIENT_ID", CLIENT_ID)
    monkeypatch.setenv("CENTRAL_CLIENT_SECRET", CLIENT_SECRET)


def run_main(monkeypatch, tmp_path, items):
    """Run main() in an empty folder with one page of fake APs.

    Returns (CSV rows as dicts, CSV file name). Read the screen output
    with capsys.
    """
    la = load_module()
    set_all_env(monkeypatch)
    monkeypatch.chdir(tmp_path)
    with mock.patch("requests.post", return_value=login_ok()), \
            mock.patch("requests.get", return_value=ap_page(items)):
        la.main()
    files = os.listdir(tmp_path)
    assert len(files) == 1
    with open(tmp_path / files[0], newline="") as handle:
        rows = list(csv.DictReader(handle))
    return rows, files[0]


def screen_names(output, names):
    """Return the given AP names in the order they appear on screen."""
    lines = output.splitlines()
    found = []
    count = 0
    while count < len(lines):
        for name in names:
            if name in lines[count].split():
                found.append(name)
        count = count + 1
    return found


# Must do 1
def test_login_sends_client_credentials_and_returns_token():
    la = load_module()
    with mock.patch("requests.post", return_value=login_ok()) as post:
        token = la.get_token(CLIENT_ID, CLIENT_SECRET)

    assert token == TOKEN
    assert post.call_count == 1
    call = post.call_args
    assert call.args[0] == TOKEN_URL
    assert call.kwargs["data"] == {
        "grant_type": "client_credentials",
        "client_id": CLIENT_ID,
        "client_secret": CLIENT_SECRET,
    }


# Errors: login fails
def test_login_401_exits_1_with_login_failed_and_no_body(capsys):
    la = load_module()
    bad = fake_response(401, {"error": "secret-body-text"})
    with mock.patch("requests.post", return_value=bad):
        with pytest.raises(SystemExit) as exit_info:
            la.get_token(CLIENT_ID, CLIENT_SECRET)

    assert exit_info.value.code == 1
    output = capsys.readouterr()
    text = output.out + output.err
    assert "Login failed" in text
    assert "401" in text
    assert "secret-body-text" not in text


# Must do 2
def test_ap_request_url_bearer_token_and_limit_100():
    la = load_module()
    with mock.patch("requests.get", return_value=ap_page([ap("a1", 100)])) as get:
        la.get_aps(API_BASE, TOKEN)

    call = get.call_args
    assert call.args[0] == API_BASE + "/network-monitoring/v1/aps"
    assert call.kwargs["headers"]["Authorization"] == "Bearer " + TOKEN
    assert call.kwargs["params"]["limit"] == 100


# Must do 3
def test_one_page_returns_all_items():
    la = load_module()
    items = [ap("a1", 100), ap("a2", 200), ap("a3", 300)]
    with mock.patch("requests.get", return_value=ap_page(items)) as get:
        result = la.get_aps(API_BASE, TOKEN)

    assert result == items
    assert get.call_count == 1


# Must do 4
def test_follows_next_until_there_is_none():
    la = load_module()
    pages = [
        ap_page([ap("a1", 100)], next_value="cursor-2"),
        ap_page([ap("a2", 200)], next_value="cursor-3"),
        ap_page([ap("a3", 300)]),
    ]
    with mock.patch("requests.get", side_effect=pages) as get:
        result = la.get_aps(API_BASE, TOKEN)

    assert [item["name"] for item in result] == ["a1", "a2", "a3"]
    assert get.call_count == 3
    calls = get.call_args_list
    assert "next" not in calls[0].kwargs["params"]
    assert calls[1].kwargs["params"]["next"] == "cursor-2"
    assert calls[2].kwargs["params"]["next"] == "cursor-3"


# Errors: AP request fails
def test_ap_request_500_exits_1_with_status_and_no_body(capsys):
    la = load_module()
    bad = fake_response(500, {"error": "secret-body-text"})
    with mock.patch("requests.get", return_value=bad):
        with pytest.raises(SystemExit) as exit_info:
            la.get_aps(API_BASE, TOKEN)

    assert exit_info.value.code == 1
    output = capsys.readouterr()
    text = output.out + output.err
    assert "500" in text
    assert "secret-body-text" not in text


# Errors: missing environment variable
@pytest.mark.parametrize("missing", [
    "CENTRAL_API_BASE", "CENTRAL_CLIENT_ID", "CENTRAL_CLIENT_SECRET",
])
def test_missing_env_var_exits_1_and_names_it(monkeypatch, capsys, missing):
    la = load_module()
    set_all_env(monkeypatch)
    monkeypatch.delenv(missing)
    with mock.patch("requests.post") as post, mock.patch("requests.get") as get:
        with pytest.raises(SystemExit) as exit_info:
            la.main()

    assert exit_info.value.code == 1
    output = capsys.readouterr()
    assert missing in output.out + output.err
    assert post.call_count == 0
    assert get.call_count == 0


# Errors: timeout. Safety: TLS stays on.
def test_every_request_has_timeout_10_and_never_disables_verify(monkeypatch, tmp_path):
    la = load_module()
    set_all_env(monkeypatch)
    monkeypatch.chdir(tmp_path)
    with mock.patch("requests.post", return_value=login_ok()) as post, \
            mock.patch("requests.get", return_value=ap_page([ap("a1", 100)])) as get:
        la.main()

    calls = post.call_args_list + get.call_args_list
    assert len(calls) == 2
    for call in calls:
        assert call.kwargs["timeout"] == 10
        assert call.kwargs.get("verify", True) is not False


# Must do 5
def test_offline_aps_are_left_out_of_screen_and_csv(monkeypatch, tmp_path, capsys):
    items = [ap("up1", 100), ap("down1", 50, status="Offline"), ap("up2", 200)]
    rows, _ = run_main(monkeypatch, tmp_path, items)
    out = capsys.readouterr().out

    assert "down1" not in out
    assert [row["name"] for row in rows] == ["up1", "up2"]


# Must do 6
def test_missing_empty_or_bad_uptime_counts_as_zero_and_goes_first(
        monkeypatch, tmp_path, capsys):
    no_uptime = {"name": "nofield", "serial": "SN-nofield", "status": "Online"}
    items = [ap("normal", 500), no_uptime, ap("empty", ""), ap("words", "abc"),
             ap("none", None)]
    rows, _ = run_main(monkeypatch, tmp_path, items)
    out = capsys.readouterr().out

    assert rows[-1]["name"] == "normal"
    zero_rows = rows[:-1]
    assert sorted(row["name"] for row in zero_rows) == ["empty", "nofield", "none", "words"]
    for row in zero_rows:
        assert row["uptime_seconds"] == "0"
        assert row["uptime"] == "0s"
    assert screen_names(out, ["nofield", "empty", "words", "none", "normal"])[-1] == "normal"


# Must do 7
def test_sorted_by_uptime_shortest_first(monkeypatch, tmp_path, capsys):
    items = [ap("long", 900000), ap("short", 30), ap("middle", 7200)]
    rows, _ = run_main(monkeypatch, tmp_path, items)
    out = capsys.readouterr().out

    assert [row["name"] for row in rows] == ["short", "middle", "long"]
    assert screen_names(out, ["long", "short", "middle"]) == ["short", "middle", "long"]


# Must do 8
@pytest.mark.parametrize("seconds, expected", [
    (0, "0s"),
    (45, "45s"),
    (59, "59s"),
    (60, "0d 0h 1m"),
    (89, "0d 0h 1m"),          # 1m 29s rounds down
    (90, "0d 0h 2m"),          # 1m 30s rounds up
    (150, "0d 0h 3m"),         # 2m 30s rounds up (not to even)
    (300, "0d 0h 5m"),
    (350, "0d 0h 6m"),         # 5m 50s
    (3570, "0d 1h 0m"),        # 59m 30s rounds up into the next hour
    (86370, "1d 0h 0m"),       # 23h 59m 30s rounds up into the next day
    (172800, "2d 0h 0m"),
    (1050300, "12d 3h 45m"),
])
def test_format_uptime(seconds, expected):
    la = load_module()
    assert la.format_uptime(seconds) == expected


# Must do 9
def test_each_ap_line_shows_name_serial_status_and_uptime(monkeypatch, tmp_path, capsys):
    rows, _ = run_main(monkeypatch, tmp_path, [ap("lobby", 350)])
    out = capsys.readouterr().out

    lines = [line for line in out.splitlines() if "lobby" in line]
    assert len(lines) == 1
    line = lines[0]
    assert "SN-lobby" in line
    assert "Online" in line
    assert "0d 0h 6m" in line


# Must do 10
def test_total_counts_only_online_aps(monkeypatch, tmp_path, capsys):
    items = [ap("a1", 100), ap("a2", 200), ap("off", 300, status="Offline")]
    run_main(monkeypatch, tmp_path, items)
    out = capsys.readouterr().out

    lines = out.strip().splitlines()
    assert any(re.search(r"\b[Tt]otal\b.*\b2\b", line) for line in lines)
    assert not any(re.search(r"\b[Tt]otal\b.*\b3\b", line) for line in lines)


# Must do 11: file name
def test_csv_name_uses_date_and_hour_minute():
    la = load_module()
    when = datetime.datetime(2026, 11, 28, 14, 30, 59)
    assert la.csv_name(when) == "aps_by_uptime_2026-11-28_1430.csv"


def test_csv_name_pads_single_digits():
    la = load_module()
    when = datetime.datetime(2026, 1, 5, 9, 7)
    assert la.csv_name(when) == "aps_by_uptime_2026-01-05_0907.csv"


# Must do 11: file contents
def test_csv_is_written_in_current_folder_with_header_and_sorted_rows(
        monkeypatch, tmp_path):
    items = [ap("b", 1050300), ap("a", 45)]
    rows, name = run_main(monkeypatch, tmp_path, items)

    assert re.fullmatch(CSV_PATTERN, name)
    with open(tmp_path / name, newline="") as handle:
        header = next(csv.reader(handle))
    assert header == ["name", "serial", "status", "uptime_seconds", "uptime"]
    assert rows == [
        {"name": "a", "serial": "SN-a", "status": "Online",
         "uptime_seconds": "45", "uptime": "45s"},
        {"name": "b", "serial": "SN-b", "status": "Online",
         "uptime_seconds": "1050300", "uptime": "12d 3h 45m"},
    ]


# Must do 12
def test_prints_the_csv_path(monkeypatch, tmp_path, capsys):
    _, name = run_main(monkeypatch, tmp_path, [ap("a1", 100)])
    out = capsys.readouterr().out
    assert name in out


# Errors: CSV cannot be written
def test_csv_write_failure_exits_1_with_path_and_problem(monkeypatch, tmp_path, capsys):
    la = load_module()
    set_all_env(monkeypatch)
    monkeypatch.chdir(tmp_path)
    with mock.patch("requests.post", return_value=login_ok()), \
            mock.patch("requests.get", return_value=ap_page([ap("a1", 100)])), \
            mock.patch("builtins.open", side_effect=PermissionError("Permission denied")):
        with pytest.raises(SystemExit) as exit_info:
            la.main()

    assert exit_info.value.code == 1
    output = capsys.readouterr()
    text = output.out + output.err
    assert re.search(CSV_PATTERN, text)
    assert "Permission denied" in text


# Safety: never print the secret or the token
def test_secret_and_token_never_printed(monkeypatch, tmp_path, capsys):
    run_main(monkeypatch, tmp_path, [ap("a1", 100)])
    output = capsys.readouterr()
    text = output.out + output.err
    assert CLIENT_SECRET not in text
    assert TOKEN not in text


# Errors: CENTRAL_API_BASE must use https://
@pytest.mark.parametrize("base", [
    "http://central.example.com", "central.example.com", "ftp://central.example.com",
])
def test_api_base_without_https_exits_1_before_any_request(monkeypatch, capsys, base):
    la = load_module()
    set_all_env(monkeypatch)
    monkeypatch.setenv("CENTRAL_API_BASE", base)
    with mock.patch("requests.post") as post, mock.patch("requests.get") as get:
        with pytest.raises(SystemExit) as exit_info:
            la.main()

    assert exit_info.value.code == 1
    output = capsys.readouterr()
    assert "https://" in output.out + output.err
    assert post.call_count == 0
    assert get.call_count == 0


# Errors: network failures print one short line, exit 1, no traceback
NETWORK_ERRORS = [
    requests.exceptions.Timeout("timed out " + TOKEN),
    requests.exceptions.ConnectionError("refused " + TOKEN),
    requests.exceptions.SSLError("certificate verify failed " + TOKEN),
]


def assert_one_short_line(capsys):
    output = capsys.readouterr()
    text = output.out + output.err
    lines = text.strip().splitlines()
    assert len(lines) == 1
    assert "Traceback" not in text
    assert TOKEN not in text
    assert CLIENT_SECRET not in text


@pytest.mark.parametrize("error", NETWORK_ERRORS)
def test_network_failure_on_login_prints_one_line_and_exits_1(capsys, error):
    la = load_module()
    with mock.patch("requests.post", side_effect=error):
        with pytest.raises(SystemExit) as exit_info:
            la.get_token(CLIENT_ID, CLIENT_SECRET)

    assert exit_info.value.code == 1
    assert_one_short_line(capsys)


@pytest.mark.parametrize("error", NETWORK_ERRORS)
def test_network_failure_on_ap_request_prints_one_line_and_exits_1(capsys, error):
    la = load_module()
    with mock.patch("requests.get", side_effect=error):
        with pytest.raises(SystemExit) as exit_info:
            la.get_aps(API_BASE, TOKEN)

    assert exit_info.value.code == 1
    assert_one_short_line(capsys)


# Errors: 200 replies that are not what we expect
def not_json_response():
    response = fake_response(200, None)
    response.json.side_effect = ValueError("Expecting value")
    response.text = "<html>secret-body-text</html>"
    return response


def assert_clean_error(capsys):
    output = capsys.readouterr()
    text = output.out + output.err
    assert text.strip() != ""
    assert "Traceback" not in text
    assert "secret-body-text" not in text
    assert TOKEN not in text


@pytest.mark.parametrize("reply", [
    "not json",
    {"token_type": "Bearer", "note": "secret-body-text"},
    ["secret-body-text"],
])
def test_login_200_but_bad_reply_exits_1(capsys, reply):
    la = load_module()
    response = not_json_response() if reply == "not json" else fake_response(200, reply)
    with mock.patch("requests.post", return_value=response):
        with pytest.raises(SystemExit) as exit_info:
            la.get_token(CLIENT_ID, CLIENT_SECRET)

    assert exit_info.value.code == 1
    assert_clean_error(capsys)


@pytest.mark.parametrize("reply", [
    "not json",
    {"note": "secret-body-text"},
    {"items": None},
    {"items": "secret-body-text"},
    ["secret-body-text"],
])
def test_ap_reply_200_but_bad_reply_exits_1(capsys, reply):
    la = load_module()
    response = not_json_response() if reply == "not json" else fake_response(200, reply)
    with mock.patch("requests.get", return_value=response):
        with pytest.raises(SystemExit) as exit_info:
            la.get_aps(API_BASE, TOKEN)

    assert exit_info.value.code == 1
    assert_clean_error(capsys)


def test_ap_reply_with_empty_items_list_is_fine():
    la = load_module()
    with mock.patch("requests.get", return_value=ap_page([])):
        assert la.get_aps(API_BASE, TOKEN) == []


# Errors: missing, null or empty name/serial show "blank" and the run keeps going
def test_blank_name_and_serial_show_blank_on_screen_and_in_csv(
        monkeypatch, tmp_path, capsys):
    items = [
        {"name": None, "serial": "", "status": "Online", "uptime": 100},
        {"serial": None, "status": "Online", "uptime": 200},
        {"name": "  ", "serial": "SN-ok", "status": "Online", "uptime": 300},
        ap("good", 400),
    ]
    rows, _ = run_main(monkeypatch, tmp_path, items)
    out = capsys.readouterr().out

    assert [(row["name"], row["serial"]) for row in rows] == [
        ("blank", "blank"),
        ("blank", "blank"),
        ("blank", "SN-ok"),
        ("good", "SN-good"),
    ]
    ap_lines = [line for line in out.splitlines() if "Online" in line]
    assert len(ap_lines) == 4
    assert ap_lines[0].split()[:2] == ["blank", "blank"]
    assert ap_lines[2].split()[:2] == ["blank", "SN-ok"]


# Errors: page cap at 1000 pages
def pages_with_next(total_pages):
    """Fake replies: every page has a next value, except page total_pages."""
    state = {"page": 0}

    def reply(*args, **kwargs):
        state["page"] = state["page"] + 1
        number = state["page"]
        if total_pages is not None and number >= total_pages:
            return ap_page([ap("a" + str(number), number)])
        return ap_page([ap("a" + str(number), number)], next_value="c" + str(number))
    return reply


def test_page_cap_hit_exits_1_after_1000_requests(capsys):
    la = load_module()
    with mock.patch("requests.get", side_effect=pages_with_next(None)) as get:
        with pytest.raises(SystemExit) as exit_info:
            la.get_aps(API_BASE, TOKEN)

    assert exit_info.value.code == 1
    assert get.call_count == 1000
    output = capsys.readouterr()
    assert "1000" in output.out + output.err


def test_exactly_1000_pages_is_fine():
    la = load_module()
    with mock.patch("requests.get", side_effect=pages_with_next(1000)) as get:
        result = la.get_aps(API_BASE, TOKEN)

    assert get.call_count == 1000
    assert len(result) == 1000


# Errors: an item in the AP list that is not an AP record
@pytest.mark.parametrize("items", [["secret-body-text"], [None], [ap("ok", 100), 42]])
def test_ap_reply_with_bad_item_exits_1(capsys, items):
    la = load_module()
    with mock.patch("requests.get", return_value=ap_page(items)):
        with pytest.raises(SystemExit) as exit_info:
            la.get_aps(API_BASE, TOKEN)

    assert exit_info.value.code == 1
    assert_clean_error(capsys)


# Errors: access_token that is not text
@pytest.mark.parametrize("token", [123, True, ["secret-body-text"], {"t": "x"}, "   "])
def test_login_token_that_is_not_text_exits_1(capsys, token):
    la = load_module()
    with mock.patch("requests.post", return_value=fake_response(200, {"access_token": token})):
        with pytest.raises(SystemExit) as exit_info:
            la.get_token(CLIENT_ID, CLIENT_SECRET)

    assert exit_info.value.code == 1
    assert_clean_error(capsys)
