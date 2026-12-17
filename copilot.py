"""Level 3B. Four read-only tools over a single snapshot. No DB or mutation API."""
from dataclasses import dataclass
import json
import os
import urllib.request

import rules

URL = "https://lpu-hack.ackodev.com/openai/chat/completions"
MODEL = "vultr/glm-5.3-flash"
PROMPT = """You are the SureDrive reviewer assistant. Use only the supplied tool results.
Choose the best next check and a matching customer draft from the allowed options.
Prefer a specific outstanding evidence check over a general escalation. If information
is insufficient or conflicts, choose escalate. Never issue a decision or promise money.
Return only a JSON object with one field, "choice", containing an allowed option ID."""


@dataclass(frozen=True)
class Tools:
    claim: dict
    policy: dict
    garage: dict | None
    others: list
    events: list

    def get_policy(self):
        p = self.policy
        return {k: p[k] for k in ("start_date", "end_date", "idv_inr", "zero_dep_addon",
                                  "ncb_percent", "base_od_premium_inr")}

    def get_history(self):
        return {"events": [{"status": e["status"], "at": e["at"]} for e in self.events],
                "other_claims": [{"incident_date": x["incident_date"], "status": x["status"]}
                                 for x in self.others]}

    def calculate_payout(self):
        r = rules.evaluate(self.claim, self.policy, self.garage, self.others)
        return {k: r[k] for k in ("gross_inr", "net_paise", "estimated_payable_inr",
                                   "ncb_inr", "prior_approvals", "zero_dep_applied", "age_months")}

    def check_flags(self):
        r = rules.evaluate(self.claim, self.policy, self.garage, self.others)
        return dict(claim_type=self.claim["claim_type"], incident=self.claim["incident_date"],
                    filed=self.claim["reported_at"], flags=r["flags"], missing=r["missing_documents"],
                    rule=r["rule"], reason=r["reason"], network=bool(self.garage and self.garage["network"]))


def choose(key, evidence, choices):
    payload = {"model": MODEL, "temperature": 0, "max_tokens": 300,
               "messages": [{"role": "system", "content": PROMPT},
                            {"role": "user", "content": json.dumps({"tools": evidence, "options": choices})}]}
    request = urllib.request.Request(URL, data=json.dumps(payload).encode(),
                                     headers={"Authorization": "Bearer "+key, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=15) as response:
        answer = json.load(response)["choices"][0]["message"]["content"]
    choice = json.loads(answer)["choice"]
    if choice not in choices:
        raise ValueError("Unknown action")
    return choice


def investigate(tools):
    # Keep untrusted descriptions and free-text notes outside the model context.
    trace = {tool.__name__: tool() for tool in
             (tools.get_policy, tools.get_history, tools.calculate_payout, tools.check_flags)}
    f, calc = trace["check_flags"], trace["calculate_payout"]
    rule, flags = f["rule"], f["flags"]
    options = {"escalate": ["Keep in review and ask a senior reviewer to verify the file.",
                            "Your claim is still under review. We’ll update you once the checks are complete."]}
    default = "escalate"
    why = [f"{rule} · {f['reason']}", "M-2 to M-5 · Calculated estimate ₹{:,} after the deductible.".format(
        calc["estimated_payable_inr"])]
    if calc["estimated_payable_inr"] != tools.claim["estimated_payable_inr"]:
        why.append("Recalculation differs from the stored estimate. Reconcile prior approvals before deciding.")
    elif rule in ("R1", "R2"):
        why.append("Coverage needs human confirmation. No rejection was sent.")
    elif f["missing"]:
        default = "documents"
        options[default] = ["Request the missing documents under B1.",
                            "Please add the missing documents listed on your claim page so we can continue."]
    elif rule == "R4":
        if f["claim_type"] == "theft":
            default = "theft"
            options[default] = ["Verify the FIR and both keys before senior sign-off (B1, M-2).",
                                "Our senior team is checking the theft report and key records. We’ll let you know if we need more information."]
        else:
            default = "survey"
            options[default] = ["Request a senior valuation check against the insured value (M-2, B2).",
                                "We’re reviewing the vehicle valuation and repair estimate before confirming coverage."]
    elif "DUPLICATE_SUSPECTED" in flags:
        default = "overlap"
        options[default] = ["Compare incident dates and damage against nearby claims (B2, R5).",
                            "We’re checking the incident details against earlier reports. We’ll contact you if we need clarification."]
    elif rule == "R5":
        default = "timing"
        options[default] = ["Verify incident and reporting dates before deciding (B2, R5).",
                            "We’re checking the dates in your report and will update you here."]
    elif rule == "R6":
        why.append("M-9 · Verify the policyholder’s renewal discount choice before proceeding.")
    elif rule in ("R7", "R8"):
        default = "estimate"
        options[default] = ["Compare the itemised estimate with the photos. Consider approval after verification (M-3 to M-5, M-8).",
                            "We’re checking your repair estimate against the damage photos. We’ll post your decision here."]
    if tools.claim["status"] != tools.claim["triaged_as"]:
        why.append("Current status differs from the rule outcome. Check history before changing it.")

    key = os.getenv("ACKO_API_KEY")
    choice, source = default, "Offline checklist · no API key"
    if key:
        try:
            choice = choose(key, trace, options)
            source = MODEL
        except (OSError, ValueError, KeyError, TypeError, IndexError, AttributeError):
            choice, source = "escalate", "Offline checklist · model unavailable or invalid response"
    recommendation, draft = options[choice]
    return dict(source=source, recommendation=recommendation, reasons=why, draft=draft,
                tools=trace, choice=choice, version=tools.claim["version"])
