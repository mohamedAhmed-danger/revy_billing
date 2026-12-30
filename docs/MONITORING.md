# Project monitoring adapters

Each integration requires a dedicated HTTPS endpoint and token for one project. Set REVY_MONITOR_<project_id>_URL and REVY_MONITOR_<project_id>_TOKEN in the worker's private environment. Use the same environment for manual refreshes. The URL must exactly match the approved agreement. Never place credentials in an agreement, URL, source file or repository. A change of endpoint requires a matching operator configuration change.

The adapter serves GET on that exact URL over port 443. Use a public IPv4 address with a trusted certificate, no redirects, no URL credentials, no query string and no fragment. The client uses a bearer token, validates the DNS answers, connects directly to a validated IPv4 address and checks the original TLS hostname. Allowlist adapter destinations at the network boundary too. The client uses four-second socket timeouts and retries temporary failures up to twice. Return HTTP 200 with application/json and at most 16 KiB.

Example aggregate snapshot for project 42

```json
{
  "project_id": 42,
  "status": "active",
  "currency": "EGP",
  "usage_units": 150,
  "cost_minor": 3200
}
```

Status is active, suspended or offline. Report nonnegative integer usage and operational cost in piastres for the current period. Send aggregate data only. Do not include patient, conversation or user data. Repeated snapshots are observations of the same service. Never sum them as expenses or post them to the ledger. Missing or invalid responses leave the previous confirmed state intact.

See the [OWASP SSRF prevention guidance](https://cheatsheetseries.owasp.org/cheatsheets/Server_Side_Request_Forgery_Prevention_Cheat_Sheet.html).


## Running the cycle
After upgrading to ca8c6fc55d31, run one cycle with `myenv/Scripts/python -m flask --app app:create_app subscription-cycle`. Use `--interval 300` to run continuously every five minutes in a supervised worker, or schedule the one-shot command externally. Use the same database and business date as the web process. Run a single worker. No job starts merely by importing Flask.

Each cycle processes billing before refreshing project observations. An unconfigured endpoint records a failure without sending credentials. A one-shot failure returns a nonzero exit code. Review the monitoring page for each affected project. Only Admin can initiate a manual refresh. Accountants can review results and collect payments. Billing changes are local only. No remote write endpoints are used.
