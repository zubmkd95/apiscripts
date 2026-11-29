# Spec: list Aruba Central access points by uptime

## Goal
A Python script, list_aps.py, that logs into Aruba Central, gets every
online access point (AP), and prints them sorted by uptime, shortest first.
Every run also saves the list to a new CSV file.

## Inputs
From environment variables, never hard-coded:
- CENTRAL_API_BASE (example: https://us5.api.central.arubanetworks.com)
- CENTRAL_CLIENT_ID
- CENTRAL_CLIENT_SECRET

No command-line options.

## Must do
1. Get a token: POST https://sso.common.cloud.hpe.com/as/token.oauth2 with
   form data {grant_type: client_credentials, client_id, client_secret}.
   Use access_token from the reply.
2. Get APs: GET <CENTRAL_API_BASE>/network-monitoring/v1/aps with header
   "Authorization: Bearer <token>" and limit 100.
3. The APs are in the reply under items.
4. If the reply has a next value, ask again with next set to it. Stop when
   there is no next value.
5. Keep only online APs. Offline APs are left out of the screen and the CSV.
   (Check the real status value, for example "Online" or "Up", against
   live data before coding.)
6. An online AP whose uptime is missing, empty or not a number counts as
   0 seconds.
7. Sort by uptime (seconds), shortest first. APs counted as 0 come first.
8. Show uptime like this:
   - Under 60 seconds: seconds only, for example 0s, 45s.
   - 60 seconds or more: always days, hours and minutes, for example
     0d 0h 5m, 2d 0h 0m, 12d 3h 45m.
   - Round to the nearest minute. 30 seconds or more rounds up
     (1m 30s shows 0d 0h 2m; 2m 30s shows 0d 0h 3m; 5m 50s shows 0d 0h 6m).
9. Print one line per AP: name, serial number, status and uptime.
10. At the end, print the total count of online APs.
11. Write the same APs, in the same order, to a new CSV file in the current
    folder, named aps_by_uptime_<YYYY-MM-DD>_<HHMM>.csv using local time
    (example: aps_by_uptime_2026-11-28_1430.csv).
    Columns, with a header row: name, serial, status, uptime_seconds,
    uptime (the text from line 8).
12. After writing the CSV, print the file path.

## Errors
- Missing environment variable: print which one, exit code 1.
- Login fails (not 200): print "Login failed" and the status code, exit 1.
- AP request fails (not 200): print the status code, exit 1.
- Every request has a 10 second timeout.
- Error messages never include the response body.
- CSV file cannot be written (no permission, file open in Excel): print the
  path and the problem, exit 1.
- CENTRAL_API_BASE does not start with https://: print a message, exit 1,
  before any request is sent.
- Network failures (timeout, connection refused, DNS failure, TLS
  certificate failure): print one short line naming the problem, exit 1.
  No traceback.
- Login reply is 200 but is not JSON, has no access_token, or the
  access_token is not text: print a message, exit 1.
- AP reply is 200 but is not JSON, or items is missing or not a list, or
  an item in it is not an AP record: print a message, exit 1. Never treat
  this as an empty page.
- Page cap: stop after 1000 pages (100,000 APs). If page 1000 still has a
  next value, print an error and exit 1. Exactly 1000 pages is fine.
- An AP whose name, serial or status is missing, null or empty: show
  "blank" for that column, on screen and in the CSV, and keep going.

## Known limitations
- The file name goes down to the minute. Two runs in the same minute write
  the same file, and the second overwrites the first.

## Review findings left as they are (owner's decision)
- Online check is an exact match on "Online". Reason: will check the real
  status value against live data.
- Odd uptime values (numbers sent as text, decimals, negative, NaN) are not
  handled specially. Reason: trust Central to send good uptime values.
- A failed CSV write can leave a half-written file. Reason: the script can
  simply be rerun.
- The 10 second timeout is per wait, not for the whole request. Reason:
  fine at this size.
- Network error messages show the full address, so a password inside
  CENTRAL_API_BASE would be printed. Reason: fine at this size.
- Style notes (non-range for loops, main() doing several jobs, repeated
  test setup, small naming notes). Reason: fine at this size.

## Safety
- Read only on Aruba Central. The script never creates, changes or deletes
  anything there.
- The only file it writes is the new CSV file in the current folder.
- TLS certificate checking stays ON.
- Never print the client secret or the token.

## Out of scope
- Filtering by site, group or status.
- Listing offline APs.
- Choosing where the CSV goes (no --csv option).
- Saving to other formats (JSON, Excel).

## Code style
- Loops use a count variable or while loop, not for ... in range(...).
- Update variables the long way: count = count + 1, not count += 1.
- Secrets come from environment variables, never hard-coded, never printed.
- Keep TLS certificate checking on. Add timeouts to network calls.
