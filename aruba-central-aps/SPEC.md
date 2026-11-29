# Spec: list Aruba Central access points by uptime

## Goal
A Python script, list_aps.py, that logs into Aruba Central, gets every
access point (AP), and prints them sorted by uptime, shortest first.
It also always saves the list to a CSV file.

## Inputs
From environment variables, never hard-coded:
- CENTRAL_API_BASE (example: https://us5.api.central.arubanetworks.com)
- CENTRAL_CLIENT_ID
- CENTRAL_CLIENT_SECRET

From the command line (optional):
- --csv <path>: where to save the CSV file. If not given, the file is
  aps_by_uptime.csv in the current folder.

## Must do
1. Get a token: POST https://sso.common.cloud.hpe.com/as/token.oauth2 with
   form data {grant_type: client_credentials, client_id, client_secret}.
   Use access_token from the reply.
2. Get APs: GET <CENTRAL_API_BASE>/network-monitoring/v1/aps with header
   "Authorization: Bearer <token>" and limit 100.
3. The APs are in the reply under items.
4. If the reply has a next value, ask again with next set to it. Stop when
   there is no next value.
5. Sort all APs by uptime (seconds), shortest first.
6. Print one line per AP: name, serial number, status, and uptime shown as
   days, hours and minutes (example: 12d 3h 45m).
7. At the end, print the total count.
8. Every run, also write the APs to the CSV file, in the same sorted order. Columns, with a header row: name, serial, status,
   uptime_seconds, uptime (the 12d 3h 45m text).
9. After writing the CSV, print the file path it was saved to.

## Errors
- Missing environment variable: print which one, exit code 1.
- Login fails (not 200): print "Login failed" and the status code, exit 1.
- AP request fails (not 200): print the status code, exit 1.
- Every request has a 10 second timeout.
- Error messages never include the response body.
- CSV file cannot be written (bad folder, no permission): print the path
  and the problem, exit 1.

## Safety
- Read only on Aruba Central. The script never creates, changes or deletes
  anything there.
- The only file it writes is the CSV file (aps_by_uptime.csv, or the path
  given with --csv).
- TLS certificate checking stays ON.
- Never print the client secret or the token.

## Out of scope
- Filtering by site, group or status.
- Saving to other formats (JSON, Excel).

## Code style
- Loops use a count variable or while loop, not for ... in range(...).
- Update variables the long way: count = count + 1, not count += 1.
- Secrets come from environment variables, never hard-coded, never printed.
- Keep TLS certificate checking on. Add timeouts to network calls.
