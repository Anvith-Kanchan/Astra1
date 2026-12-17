# Implementation log

17 December 2026, IST. Post-event decisions by Codex, separate from the simulated claims clock.

- 23:33 — Reuse the synthetic reference files and checker from the owner’s public ClaimDesk repository so the API sees the supplied claim shape.
- 23:34 — Keep depreciation in paise and round once to prevent small line items accumulating rounding errors.
- 23:35 — Serialize writes with BEGIN IMMEDIATE so simultaneous filings see prior approvals and every audit entry commits with its change.
- 23:37 — Keep the supplied status on seeded files. CL-0115 is in manual review even though recalculation suggests R7. Show both to staff.
- 23:40 — Preview the renewal discount and estimated payout before filing so the customer can avoid a poor trade.
- 23:45 — Give the reviewer assistant four read-only tools and constrain the model to evidence-backed options. A human chooses whether to share the draft.
- 23:47 — Persist the demo clock origin. Reset starts at 18:00 IST on the scenario date and elapsed time carries across midnight and restarts so reminders can mature.
