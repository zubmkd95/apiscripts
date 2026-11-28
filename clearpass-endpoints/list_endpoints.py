"""List every ClearPass endpoint (read only). See SPEC.md.

Environment variables:
    CLEARPASS_HOST, CLEARPASS_CLIENT_ID, CLEARPASS_CLIENT_SECRET
"""

import os
import sys

import requests

TIMEOUT = 10
LIMIT = 100
MAX_PAGES = 1000
ENV_NAMES = ["CLEARPASS_HOST", "CLEARPASS_CLIENT_ID", "CLEARPASS_CLIENT_SECRET"]
TLS_HINT = "Point REQUESTS_CA_BUNDLE at your CA cert. Do not disable verification."


def fail(message):
    # Errors go to stderr so they never end up in redirected endpoint output.
    print(message, file=sys.stderr)
    sys.exit(1)


def send(method, host, url, **kwargs):
    """Make one request. Network problems become one short line and exit 1.

    TLS verification is left at the requests default (ON) and never changed.
    """
    try:
        if method == "POST":
            return requests.post(url, timeout=TIMEOUT, **kwargs)
        return requests.get(url, timeout=TIMEOUT, **kwargs)
    except requests.exceptions.SSLError:
        fail("TLS certificate check failed for " + host + ". " + TLS_HINT)
    except requests.exceptions.Timeout:
        fail("Could not connect to " + host + ": timed out after " + str(TIMEOUT) + " seconds")
    except requests.exceptions.ConnectionError:
        fail("Could not connect to " + host + ": connection failed (check the host name and network)")
    except requests.exceptions.RequestException:
        fail("Request to " + host + " failed")


def read_json(response, what):
    # Never include the body in the message: it could echo the token or secret.
    try:
        return response.json()
    except ValueError:
        fail(what + " reply was not JSON")


def get_token(host, client_id, client_secret):
    url = "https://" + host + "/api/oauth"
    body = {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
    response = send("POST", host, url, json=body)
    if response.status_code != 200:
        fail("Login failed: status " + str(response.status_code))

    reply = read_json(response, "Login")
    token = None
    if isinstance(reply, dict):
        token = reply.get("access_token")
    if not isinstance(token, str) or token == "":
        fail("Login reply had no access_token")
    return token


def get_endpoints(host, token):
    url = "https://" + host + "/api/endpoint"
    headers = {"Authorization": "Bearer " + token}
    endpoints = []
    offset = 0
    pages = 0

    while True:
        params = {"offset": offset, "limit": LIMIT}
        response = send("GET", host, url, headers=headers, params=params)
        if response.status_code != 200:
            fail("Endpoint request failed: status " + str(response.status_code))

        reply = read_json(response, "Endpoint")
        items = None
        if isinstance(reply, dict):
            embedded = reply.get("_embedded")
            if isinstance(embedded, dict):
                items = embedded.get("items")
        if not isinstance(items, list):
            fail("Endpoint reply had no _embedded.items")

        # One extra request after MAX_PAGES full pages is allowed: an empty
        # page means exactly MAX_PAGES * LIMIT endpoints, which is fine.
        if pages >= MAX_PAGES and len(items) > 0:
            fail("Stopped after " + str(MAX_PAGES) + " pages; the server may be ignoring offset")

        endpoints.extend(items)
        pages = pages + 1

        if len(items) < LIMIT:
            break
        offset = offset + LIMIT

    return endpoints


def field(endpoint, name):
    value = None
    if isinstance(endpoint, dict):
        value = endpoint.get(name)
    if value is None or value == "":
        return "unknown"
    return str(value)


def clean_host(value):
    """Accept "clearpass.example.ca", "https://clearpass.example.ca/" and the like.

    The script always uses https, so a given scheme is dropped, never used.
    """
    host = value.strip()
    if host.lower().startswith("https://"):
        host = host[len("https://"):]
    elif host.lower().startswith("http://"):
        host = host[len("http://"):]
    host = host.rstrip("/")
    if host == "" or "/" in host or " " in host:
        fail("CLEARPASS_HOST must be a host name, for example clearpass.example.ca")
    return host


def main():
    values = {}
    index = 0
    while index < len(ENV_NAMES):
        name = ENV_NAMES[index]
        value = os.environ.get(name, "")
        if value == "":
            fail("Missing environment variable: " + name)
        values[name] = value
        index = index + 1

    host = clean_host(values["CLEARPASS_HOST"])
    token = get_token(host, values["CLEARPASS_CLIENT_ID"], values["CLEARPASS_CLIENT_SECRET"])
    endpoints = get_endpoints(host, token)

    index = 0
    while index < len(endpoints):
        endpoint = endpoints[index]
        print(field(endpoint, "mac_address") + " " + field(endpoint, "status"))
        index = index + 1

    print("Total: " + str(len(endpoints)))


if __name__ == "__main__":
    main()
