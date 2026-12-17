# Implementation log

17 December 2026, IST. Post-event decisions by Codex, separate from the simulated claims clock.

- 23:33 — Reuse the synthetic reference files and checker from the owner’s public ClaimDesk repository so the API sees the supplied claim shape.
- 23:34 — Keep depreciation in paise and round once to prevent small line items accumulating rounding errors.
