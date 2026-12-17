# Astra • ClaimDesk product note

17 December 2026 · Post-event implementation for the synthetic 12 December scenario. Prepared with OpenAI Codex.

**Who**  
Neha has a cracked bumper and needs to decide whether claiming will save her money. A reviewer starting a shift has a queue of files, including one that has already waited two days.

**Bet**  
Show Neha the actual estimate, deductions and renewal discount before she commits. If the discount exceeds the payout, give her an explicit choice. The reviewer should see the same calculation alongside the first rule that matched.

**Two screens**

| Policyholder | Claims desk |
| --- | --- |
| Vehicle and policy · File claim | Review backlog · Overdue count |
| Incident → documents and estimate → review | Filter and sort → open claim |
| **Expected payout and what to do next** | **Reason for routing and next decision** |
| Timeline · Supply missing items | Evidence · Action · History |

**Assumptions**  
A potential total loss is still a repair estimate until confirmed. A recommendation to reject stays internal. One overdue alert is enough per review period. The checklist records availability of synthetic documents without collecting files.

**Plan and cuts**  
Connect both screens to one persistent API, verify the rules with resettable fixtures and test the handoff in a browser. Keep notifications in a local outbox. Exclude real insurance transactions, real documents and production identity checks. Keep any post-event reviewer experiment separate from the scored automation.
