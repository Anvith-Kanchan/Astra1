# Astra · ClaimDesk

[![ClaimDesk checks](https://github.com/Anvith-Kanchan/Astra1/actions/workflows/check.yml/badge.svg)](https://github.com/Anvith-Kanchan/Astra1/actions/workflows/check.yml)

A local motor insurance demo for the synthetic SureDrive rules. The customer sees the estimate and renewal discount before filing. The claims team can see the calculation, the rule that matched and the history of each decision.

## Start on Windows, macOS or Linux

Install Python 3.10+ with SQLite. No application packages, Node build, API key or Docker setup are required. On systems where Python is called `python3` or `py`, use that command in place of `python`.

```sh
git clone https://github.com/Anvith-Kanchan/Astra1.git
cd Astra1
python run.py
```

Open [Customer](http://127.0.0.1:3000) and [Operations](http://127.0.0.1:3001) in separate tabs. Both use [the shared API](http://127.0.0.1:8000/api/queue). Keep that terminal open. Ctrl+C stops all three listeners. The database survives a restart in `astra.sqlite`. Set `ASTRA_DB` before starting to use another file.

**Local synthetic use only.** The servers listen on loopback. Anyone with access to local HTTP can use the staff and judge APIs, including reset. The customer token scopes browser requests to a matching policy. Never expose this demo on a public network or use real personal data. Documents are checkboxes. Messages go to SQLite and no real payments or messages are sent.

## Try a claim

1. Click **Use demo policy** and **Continue** for Neha (MP-1006, KA-03-LM-4321). Choose **File a claim**. For an accident today, select Silk Board Motors, tick only the registration certificate and add a ₹30,000 plastic bumper.
2. Review the ₹14,000 estimate and file. Open the new ID in Operations. Add an internal note. Return to the customer claim and submit the three missing items. The estimate qualifies for fast-track approval on a fresh seed. Reopen the file in Operations, select **Settled**, write a message and confirm. The customer timeline updates within five seconds or on refresh.
3. To try an NCB decision, use a fresh seed or another date outside the three-day duplicate window. Choose glass on MP-1006 with all documents and one ₹2,500 glass line. The ₹1,500 payout is below the ₹4,000 renewal discount. Continue or withdraw.
4. In Operations, open CL-0116 and click **Review CL-0116**. Inspect the four tool calls. Edit or discard the draft. **Use draft** copies text into a form. **Review & send** requires a separate confirmation and leaves the review status unchanged.

## Architecture

```mermaid
flowchart TD
  C["Customer · port 3000"] -->|JSON| A["Python API · port 8000"]
  O["Operations · port 3001"] -->|JSON| A
  A --> D["Claim workflows"]
  S["Hourly SLA check"] --> D
  D --> R["Deterministic rules"]
  D --> B[("SQLite · claims, events, sessions, clock, outbox")]
  A --> T["Read-only review tools"]
  T --> R
  T --> M["Optional ACKO model"]
  T -->|Draft and evidence| O
```

The two frontends use separate HTML and JavaScript entry points with shared display helpers. A single Python process runs three threaded HTTP servers. Each request opens a SQLite transaction. Writes acquire the write lock before checking history so concurrent submissions see earlier approvals. A claim version protects reviewers from overwriting a newer change.

- [rules.py](rules.py) evaluates M-1 through M-9 and B1 through B5. Depreciation uses full months on the incident date, integer paise and one half-up rounding step. Theft uses IDV minus deductible. A total-loss **candidate** goes to senior review using the repair estimate. There is no confirmed total-loss field in the practice schema.
- [desk.py](desk.py) owns reset, filing, customer responses, human decisions and the outbox. Only the first matching rule determines triage. An exclusion or inactive policy triggers ACK only. Internal rejection recommendations are shown to customers as under review. Human decisions need a note.
- The reset clock starts at 18:00 IST on 12 December 2026 and advances across restarts. The job runs hourly and on demand. A breach is emitted once per uninterrupted review status. A reminder does not restart the 15-day closure timer. An explicit SLA timestamp evaluates that run only.
- Seeded statuses and approved amounts are preserved. Rule results on seed files are reconstructions using earlier filings. CL-0115 illustrates why an existing status can differ from a recalculation.
- [Product note](PRODUCT_NOTE.md) and [decision log](DECISIONS.md) record scope and assumptions.

## Level 3B · reviewer copilot

For live mode, supply the buildathon gateway key to the server as the **environment variable** `ACKO_API_KEY` before starting. Keep it out of source control. The app reads the process environment directly. A review makes at most one paid call to `vultr/glm-5.3-flash` at the supplied ACKO gateway. Levels 1 and 2 never call a model.

[The prompt and tool implementations](copilot.py) are public. Only manual or senior review files are eligible. The application calls `get_policy`, `get_history`, `calculate_payout` and `check_flags` on one snapshot. The model selects a supported next check and draft from a constrained set. The server renders amounts and clause references from tool results. Names, registration numbers, descriptions and free-text notes are excluded from the model request. The copilot has no database handle or action tools. Unknown model choices and gateway failures escalate to a reviewer. Without a key the screen explicitly labels the local rules-based checklist. That fallback makes no AI call.

## API reference

Base URL `http://127.0.0.1:8000`. Send JSON with `Content-Type: application/json`. Dates use YYYY-MM-DD. Times are IST to the second without an offset. Amounts are integer rupees unless named `*_paise`. Errors use `{"error":"..."}` with HTTP 400 for invalid input, 401 for an expired session, 403 for access denial, 404 for an unknown claim, or 409 for version conflicts and duplicate IDs. Reload the file after a conflict.

### Judge contract

The following example is a complete body for **POST /api/claims**. More examples are in [practice_claims.json](data/practice_claims.json).

```json
{
  "claim_id": "PC-1",
  "policy_no": "MP-1006",
  "claim_type": "accident",
  "incident_date": "2026-12-01",
  "reported_at": "2026-12-01T20:00:00",
  "garage_id": "G-01",
  "description": "Rear bumper cracked.",
  "declarations": {
    "driver_had_valid_licence": true,
    "alcohol_involved": false,
    "commercial_use": false,
    "cause": "collision"
  },
  "documents_submitted": ["RC","DRIVING_LICENCE","REPAIR_ESTIMATE","PHOTOS"],
  "estimate": [
    {"item":"Bumper","part_type":"plastic","amount_inr":7000},
    {"item":"Paint","part_type":"paint","amount_inr":3000},
    {"item":"Labour","part_type":"labour","amount_inr":2000}
  ]
}
```

| Method and path | Example input | Example response after reset |
| --- | --- | --- |
| POST /api/admin/reset | `{}` | `{"claims":13}` restores seeds, clears user claims, sessions, events and outbox, then creates seed events |
| POST /api/claims | Full object above | `{"claim_id":"PC-1","status":"FAST_TRACK_APPROVED","flags":[],"estimated_payable_inr":6750,"missing_documents":[],"notifications":["ACK","APPROVED"]}` |
| POST /api/admin/run-sla | `{"now":"2026-12-12T18:00:00"}` | `{"actions":[{"claim_id":"CL-0115","action":"SLA_BREACH"},{"claim_id":"CL-0113","action":"AUTO_CLOSED"},{"claim_id":"CL-0111","action":"REMINDER_SENT"}]}` |

### Browser API

Examples below are independent. For customer calls after policy lookup, set `Authorization: Bearer <token>`. Use the latest claim version returned by a dashboard. The browser draft has the same shape as the judge claim without `claim_id` and `reported_at`. Both are assigned by the server. The preview and filing examples use the object above with those two fields removed and the incident date changed to 2026-12-12.

| Method and path | Example request body | Success response and example |
| --- | --- | --- |
| POST /api/policy | `{"policy_no":"MP-1006","reg_no":"KA-03-LM-4321"}` | `{"token":"<token>"}` |
| GET /api/me | No body | Dashboard with policy, garages, required documents, clock and customer-safe claims, e.g. `{"claims":[{"claim_id":"CL-0116","version":1,"events":[...]}],...}` |
| POST /api/preview | Browser draft described above | Customer-safe calculation including `{"estimated_payable_inr":6750,"ncb_inr":4000,"missing_documents":[],...}`. No write. |
| POST /api/file | Same browser draft | `{"claim_id":"CL-0117"}` |
| POST /api/respond | `{"claim_id":"CL-0112","version":1,"documents":["PHOTOS"]}` or `{"claim_id":"CL-0117","version":1,"choice":"continue"}` | `{"status":"DOCS_PENDING"}` for that document update. Add an `estimate` array if supplying a missing estimate without existing lines. Choices are `continue` and `withdraw`. |
| POST /api/logout | `{}` | `{"ok":true}` |
| GET /api/queue | No body | Staff dashboard including policy, current status, rule, reasons, flags, calculation, options, history and outbox per claim, e.g. `{"claims":[{"claim_id":"CL-0115","status":"MANUAL_REVIEW","rule":"R7",...}],...}` |
| POST /api/review | `{"claim_id":"CL-0115","version":1,"status":"APPROVED","note":"Estimate checked."}` | `{"status":"APPROVED"}`. Omit status for an internal note. With no status and `"share":true`, post a customer update. |
| POST /api/copilot | `{"claim_id":"CL-0116","version":1}` | `{"choice":"theft","source":"Offline checklist · no API key","version":1,"recommendation":"...","reasons":[...],"draft":"...","tools":{...}}` |

## Verification

```sh
python -m unittest discover -s tests -v
python check_practice.py http://127.0.0.1:8000
```

The unit tests use temporary databases. **The practice checker resets the running database repeatedly** and ends with an SLA run. For a clean demo afterwards, run `python -c "from check_practice import post; print(post('http://127.0.0.1:8000','/api/admin/reset'))"`. The [Actions workflow](.github/workflows/check.yml) also runs [Playwright browser tests](tests/browser_flow.py) against a disposable instance with Chrome. Hidden judge cases are unavailable.

## Provenance

This is a post-event implementation built with OpenAI Codex using the two supplied PDFs. The synthetic reference data, practice cases, expected results and checker come from the owner's public [ClaimDesk repository](https://github.com/Anvith-Kanchan/ClaimDesk). No OpenCode session was used or fabricated. The scenario date is fictional. Repository timestamps reflect the actual implementation session.
