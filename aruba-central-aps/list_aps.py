"""List online Aruba Central access points, sorted by uptime (shortest first).

See SPEC.md. Set these environment variables first (PowerShell):
    $env:CENTRAL_API_BASE = "https://us5.api.central.arubanetworks.com"
    $env:CENTRAL_CLIENT_ID = "..."
    $env:CENTRAL_CLIENT_SECRET = "..."
Then run:
    python list_aps.py
"""

import csv
import datetime
import os
import sys

import requests

TOKEN_URL = "https://sso.common.cloud.hpe.com/as/token.oauth2"
AP_PATH = "/network-monitoring/v1/aps"
PAGE_LIMIT = 100
MAX_PAGES = 1000
TIMEOUT = 10
ONLINE = "Online"
CSV_COLUMNS = ["name", "serial", "status", "uptime_seconds", "uptime"]


def fail(message):
    # Print a short error and stop with exit code 1.
    print("Error: " + message, file=sys.stderr)
    sys.exit(1)


def send(method, url, **kwargs):
    # Send one request. Network problems print one short line and exit 1,
    # instead of a long traceback. The error text is not printed, so nothing
    # from the request can leak.
    try:
        return method(url, timeout=TIMEOUT, **kwargs)
    except requests.exceptions.SSLError:
        fail("TLS certificate check failed for " + url)
    except requests.exceptions.Timeout:
        fail("Request timed out after " + str(TIMEOUT) + " seconds: " + url)
    except requests.exceptions.RequestException:
        fail("Could not connect to " + url)


def read_json(response, what):
    # Turn the reply into a dictionary. Anything else is an error. The reply
    # text is never printed.
    try:
        data = response.json()
    except ValueError:
        fail(what + " reply was not JSON")
    if not isinstance(data, dict):
        fail(what + " reply was not in the expected format")
    return data


def get_token(client_id, client_secret):
    # Trade the client ID and secret for a short-lived access token.
    response = send(
        requests.post,
        TOKEN_URL,
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        },
    )
    if response.status_code != 200:
        fail("Login failed (status " + str(response.status_code) + ")")
    token = read_json(response, "Login").get("access_token")
    if not isinstance(token, str) or token.strip() == "":
        fail("Login reply had no usable access_token")
    return token


def get_aps(api_base, token):
    # Ask for APs one page at a time until the reply has no "next" value.
    headers = {"Authorization": "Bearer " + token}
    url = api_base + AP_PATH
    aps = []
    next_value = None
    more = True
    pages = 0
    while more:
        # Safety stop: page 1000 still said "there is more".
        if pages == MAX_PAGES:
            fail("Stopped after " + str(MAX_PAGES) + " pages; the AP list is "
                 "too long or the server keeps sending a next value")
        pages = pages + 1
        params = {"limit": PAGE_LIMIT}
        if next_value:
            params["next"] = next_value
        response = send(requests.get, url, headers=headers, params=params)
        if response.status_code != 200:
            fail("AP request failed (status " + str(response.status_code) + ")")
        data = read_json(response, "AP")
        items = data.get("items")
        if not isinstance(items, list):
            fail("AP reply had no items list")
        count = 0
        while count < len(items):
            if not isinstance(items[count], dict):
                fail("AP reply had an item that is not an AP record")
            count = count + 1
        aps.extend(items)
        next_value = data.get("next")
        more = bool(next_value)
    return aps


def uptime_seconds(ap):
    # Missing, empty or non-number uptime counts as 0 seconds.
    value = ap.get("uptime")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return 0
    return int(value)


def text_or_blank(ap, key):
    # A missing, null or empty value shows as "blank", so one odd AP can't
    # stop the whole run.
    value = ap.get(key)
    if value is None or str(value).strip() == "":
        return "blank"
    return str(value)


def format_uptime(seconds):
    # Under a minute: "45s". Otherwise "Xd Yh Zm", rounded to the nearest
    # minute, with 30 seconds or more rounding up.
    if seconds < 60:
        return str(seconds) + "s"
    minutes = (seconds + 30) // 60
    days = minutes // (24 * 60)
    minutes = minutes - days * 24 * 60
    hours = minutes // 60
    minutes = minutes - hours * 60
    return str(days) + "d " + str(hours) + "h " + str(minutes) + "m"


def csv_name(when):
    return "aps_by_uptime_" + when.strftime("%Y-%m-%d_%H%M") + ".csv"


def read_env(name):
    value = os.getenv(name)
    if not value:
        fail("Missing environment variable " + name)
    return value


def main():
    api_base = read_env("CENTRAL_API_BASE")
    client_id = read_env("CENTRAL_CLIENT_ID")
    client_secret = read_env("CENTRAL_CLIENT_SECRET")
    # Refuse plain http://, which would send the token unencrypted.
    if not api_base.lower().startswith("https://"):
        fail("CENTRAL_API_BASE must start with https://")

    token = get_token(client_id, client_secret)
    all_aps = get_aps(api_base, token)

    # Keep online APs only, then sort shortest uptime first.
    online = [ap for ap in all_aps if ap.get("status") == ONLINE]
    online.sort(key=uptime_seconds)

    rows = []
    count = 0
    while count < len(online):
        ap = online[count]
        seconds = uptime_seconds(ap)
        rows.append({
            "name": text_or_blank(ap, "name"),
            "serial": text_or_blank(ap, "serial"),
            "status": text_or_blank(ap, "status"),
            "uptime_seconds": seconds,
            "uptime": format_uptime(seconds),
        })
        count = count + 1

    count = 0
    while count < len(rows):
        row = rows[count]
        print(row["name"] + "  " + row["serial"] + "  " + row["status"]
              + "  " + row["uptime"])
        count = count + 1
    print("Total online APs: " + str(len(rows)))

    path = os.path.join(os.getcwd(), csv_name(datetime.datetime.now()))
    try:
        with open(path, "w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
            writer.writeheader()
            writer.writerows(rows)
    except OSError as error:
        fail("Could not write " + path + ": " + str(error))
    print("Saved CSV: " + path)


if __name__ == "__main__":
    main()
