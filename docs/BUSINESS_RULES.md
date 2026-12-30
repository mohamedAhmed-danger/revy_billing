# Internal finance
No customer invoices. Use integer EGP minor units and basis points. Record actor, time and previous/new state for changes. Keep posted transactions immutable. Accountant records collections, Admin approves corrections by reversal and replacement.
- Cash, bank and collection balances derive from ledger entries. Never duplicate a bank balance through InstaPay. Serialize outgoing payments and transfers, reject duplicates, insufficient funds and overpayments.
- Admin and Accountant see payroll. Accountant processes it directly. Monthly fixed, variable and hybrid contracts retain effective history. Prorate from hire date inclusive by calendar days. Include variable pay, bonuses, overtime, allowances, deductions and partial advance allocations. Draft allocations reserve advances and finalization settles them. Freeze salary snapshots and retain full and partial payment history.
- Track company and project expenses by category including servers, cloud, APIs and software. Count each cost once, with its treasury payment linked.
- Sales creates client projects with name, price including implementation, subscription fee, status, endpoint and multiple attachments. Submitted data requires Accountant then Admin approval for changes. Only Admin changes operational status. Allow partial and advance collections against any agreed installment.
- Snapshot salesperson rates at agreement. Aggregate monthly on collected project fees only. Require Admin approval and pay once independently or with payroll.
- Separate fixed monthly subscriptions per delivered project, including projects for the same client, start and are due on delivery, then on the billing anchor. Default grace is seven days. Automatically suspend overdue subscriptions, skip suspended charges and reactivate on new-period payment. Separate billing from remote state. Never suspend unrelated or essential healthcare software.
- Validate remote status, usage and cost data. Protect credentials and prevent SSRF. Use bounded retries, timeouts and sync history. Separate earned revenue from collections and reconcile costs with payments.

## Batch 1 decisions
Accountants create categories, enter unpaid obligations and make partial or full payments. Admins can view them. Sales has no access. Use a unique supplier and bill reference per expense. A blank project reference denotes a company expense. Project references are text until Batch 2. The expense records the cost once. Payments reduce the outstanding amount and treasury balance without creating another cost. Each payment has a unique request token and a ledger entry with actor and time.

## Batch 2 decisions
The project price is the one-time implementation fee. Never add a second implementation charge. Monthly subscriptions are separate. Sales defines one or more installments per agreement, with a name, sequence, minor-unit amount and upfront, delivery, milestone or agreed-date condition. Track paid, remaining and payment status. Default to 50/50, also support 70/30, 100% upfront and custom milestones. Floor the initial percentage in piastres and give the entire remainder to the final installment. Require exact equality with the implementation fee.
Sales sees its own projects and the shared client directory. Require a linked active employee at creation. Retain the original commission rate for all versions. Only collected implementation fees count toward commission regardless of plan. Changes including plan revisions require Accountant then Admin approval. Preserve original agreements and receipt history.
Admin approves Accountant correction requests for project collections, expense and salary payments, transfers and salary advances. Preserve legacy InstaPay history, block new postings, flag for manual reconciliation and route new InstaPay receipts to selected banks.

Corrected advances retain their identity and payroll allocations. The replacement amount must cover all active allocations, including draft reservations. Reversal and replacement commit together. Legacy expense matching keeps the prior text for audit.
### Approved installment revisions (Option A)
Once an installment has collections, retain its identity, sequence, name, due condition and agreed date across agreement versions. The revised amount may equal or exceed its collected amount. Count unreversed receipts across versions once and leave every original receipt and allocation attached to its historical version. Never redistribute collections.
Sales may propose changes, replacements or restructuring of unpaid rows as long as collected rows retain their positions and the plan totals the exact implementation fee. Validate against current collections at submission, Accountant approval and final Admin approval. Keep every historical agreement.


## Batch 3 decisions
Each delivered project has its own subscription. Its first monthly fee is due on delivery. Clamp the renewal day to the end of a short month and return to the original anchor in longer months. Fee changes apply only on renewal or restart. Keep prior terms and receipts intact.

Allow partial receipts. Suspend locally when the fee is underfunded on the due date plus seven calendar days. Waive the unpaid charge, keep collected funds as credit and issue no charges for suspended periods. Apply later payments to the restart credit. Once the new fee is funded, begin a fresh month on that date with a new anchor. Carry any excess credit forward. Count cash once on receipt. Never include subscription receipts in project implementation collections or sales commissions.

Remote monitoring is read-only. Record actual remote status separately from operational project status and local billing status. Never send a remote command, including for healthcare services. Usage and EGP cost observations do not create ledger expenses.
