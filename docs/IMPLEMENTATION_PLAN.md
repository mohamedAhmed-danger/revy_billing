
Batch 3 is approved.

Proceed with Batch 4 — Sales Commission Engine.

Follow AGENTS.md, BUSINESS_RULES.md and
IMPLEMENTATION_PLAN.md.

Business requirements:

- Calculate commissions only on actual collected
  one-time implementation fees.

- Exclude monthly subscriptions from commissions.

- Use the historical commission rate snapshot
  associated with each project agreement.

- Support commissions earned through partial collections.

- Use accurate cumulative rounding so splitting a payment
  into multiple installments does not change the total
  earned commission.

- Aggregate earned commissions by salesperson and
  calendar month using the actual collection date.

- Admin approval is mandatory before payout.

- Support standalone commission payouts and commissions
  integrated into employee payroll.

- Prevent paying the same commission through both methods.

- Integrate actual payouts with Treasury and LedgerService.

- Preserve commission history after employee rate changes.

- Handle approved collection corrections and reversals
  without silently changing already paid commissions.

- Add role-based access, audit events, database migrations,
  and automated integration tests.

Inspect existing collections, payment corrections,
payroll and ledger implementations before editing.

Preserve all working Batch 1–3 functionality.

Ask me about unresolved financial business decisions.

Implement directly in the repository, run tests,
fix integration issues and update the implementation plan.
# Five implementation batches
1. Review identity, payroll, treasury and migration chain through eff1bd543ff4. Repair integration tests, finalize payroll, add partial payments and categorized expenses with atomic ledger posting. Test migration consistency, permissions, duplicate and balance checks.
2. Build clients, projects, attachments, agreement snapshots and approvals. Reconcile project expense references with project IDs. Add installment collections, correction approvals, audit history and treasury account mapping including InstaPay.
3. Implement anchored monthly subscriptions, grace and suspension processing, new-period payments and read-only remote monitoring with synchronization history.
4. Aggregate eligible commissions and implement approved standalone and payroll payouts with duplicate protection.
5. Reconcile earned revenue, collections, receivables, recurring revenue, project profitability, margins, operating costs, payroll, commissions, treasury and cash flow. Verify security, audit coverage and recovery.
Each batch reports files, migrations, tests, open issues and next steps. This sequence supersedes docs/roadmap.md.

### Batch 2 clarification
Version the Sales-defined installment schedule with each agreement. Support default 50/50, 70/30, upfront and arbitrary custom schedules with exact totals and partial or early collections. Preserve prior allocations and commission snapshot. Cover corrections for incoming project payments, outgoing expense and payroll payments, transfers and advances. Reconcile legacy references and isolate legacy InstaPay balances.

### Batch 2 approved installment revisions
Carry the original installment ID across versioned rows with collections. Preserve the receipt's original agreement and installment foreign keys. Check identity, name, sequence, condition, date and collected amount under the project write lock at submission and both approval stages. Test unpaid restructuring, boundary amounts, intervening payments, historical allocations and migration of existing schedules.


### Batch 3 subscriptions and monitoring
Revisions 9fdb97cad0f0 and ca8c6fc55d31 follow b031ee45c812. Use per-project billing periods, unpaid balance waivers, carried credit, separate ledger allocations and billing events with actor or worker attribution. Process due dates before payment and fee revision, and run the periodic worker described in docs/MONITORING.md. Keep monitoring GET-only and require explicit endpoint configuration. Test against temporary databases and stub adapters. Batch 4 should count eligible project collections only.
