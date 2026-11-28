# Spec: list ClearPass endpoints

## Goal
A Python script, list_endpoints.py, that logs into ClearPass and prints every endpoint.

## Inputs (from environment variables, never hard-coded)
- CLEARPASS_HOST (example: clearpass.example.ca)
- CLEARPASS_CLIENT_ID
- CLEARPASS_CLIENT_SECRET

## Must do
1. Get a token: POST https://<host>/api/oauth with JSON
   {grant_type: client_credentials, client_id, client_secret}.
   Use access_token from the reply.
2. Get endpoints: GET https://<host>/api/endpoint with header
   "Authorization: Bearer <token>", using offset and limit (limit 100).
3. The endpoints are in the reply under _embedded.items.
4. Keep asking for the next page (offset = offset + limit) until a page
   comes back with fewer items than the limit.
5. Print one line per endpoint: mac_address and status.
6. At the end, print the total count.

## Errors
- Missing environment variable: print which one, exit code 1.
- Login fails (not 200): print "Login failed" and the status code, exit 1.
- Endpoint request fails: print the status code, exit 1.
- Every request has a 10 second timeout.
- Page cap: stop after 1000 pages (100,000 endpoints). If the cap is hit,
  print an error and exit 1.
- Login reply is 200 but has no access_token, or is not JSON: print a clear
  message and exit 1.
- Endpoint reply is 200 but has no _embedded.items, or is not JSON: print a
  clear message and exit 1. Never treat this as an empty page.
- An endpoint missing mac_address or status: print "unknown" for that field,
  keep going, and count it as usual.
- Error messages never include the response body.
- Network failures (timeout, connection refused, DNS failure): print one
  short line naming the host and the problem, exit 1. No traceback.
- TLS certificate failure: print one short line, plus the hint
  "Point REQUESTS_CA_BUNDLE at your CA cert. Do not disable verification."
  Exit 1.

## Known limitations
- If endpoints are added or removed while the script is paging, some may be
  skipped or listed twice, and the total may be off. The output is a
  best-effort snapshot.

## Safety
- Read only. The script never creates, changes or deletes anything.
- TLS certificate checking stays ON.
- Never print the client secret or the token.

## Code style
- Loops use a count variable or while loop, not for ... in range(...).
- Update variables the long way: offset = offset + limit, not offset += limit.
