# Implementation roadmap

0. Foundation — Flask, SQLite, migrations, Jinja2, tests.
1. Identity — Admin, Accountant, Sales; Employee and User separation; secure authentication.
2. Clients and projects — versioned financial agreements and attachments; Sales creates directly; Admin changes operational status.
3. Treasury and billing — 50% deposit, 50% delivery; implementation included; standalone payment allocations; atomic ledger posting. Integer minor currency units, decimal calculations. Never expose this to production before integrity controls are complete.
4. Approvals and audit — Sales edits require Accountant then Admin; accountant payment corrections require Admin; immutable history.
5. Payroll and basic expenses — fixed/variable pay, advances, partial payments, Accountant direct payment; salaries visible only to Accountant and Admin.
6. Sales commissions — earned on eligible project collection, employee rate snapshotted per project; monthly payout requires Admin approval, paid separately or with salary.
7. Fixed monthly subscriptions — prepaid from delivery; 7-day grace, stop billing during suspension; do not collect stale subscription periods on restart; preserve history and resolve partial credits explicitly. Reactivation starts a new cycle (proposed).
8. Monitoring — aggregate remote usage and costs, controlled suspend/resume commands, explicit remote confirmations, retries and idempotency.
9. Reporting — cash flow, cost allocation, project contribution, reconciled revenue/cost reporting.

Frontend integration progresses alongside each module. No invoices or patient/conversation data. SQLite on local persistent storage, not a network drive. Backups use SQLite's consistent backup mechanism, not raw live database copies. Future migration to PostgreSQL may be considered if concurrency grows.
