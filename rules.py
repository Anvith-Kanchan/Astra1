"""SureDrive Parts A and B. Pure functions, integer paise until final rounding."""
from datetime import date, datetime, timedelta

DOCS = {
    "accident": ["RC", "DRIVING_LICENCE", "REPAIR_ESTIMATE", "PHOTOS"],
    "theft": ["RC", "DRIVING_LICENCE", "FIR", "BOTH_KEYS"],
    "flood": ["RC", "PHOTOS", "REPAIR_ESTIMATE"],
    "glass": ["RC", "PHOTOS", "REPAIR_ESTIMATE"],
}
RATES = {"plastic": 50, "rubber": 50, "fibreglass": 30, "glass": 0, "paint": 25, "labour": 0}
APPROVED = {"APPROVED", "FAST_TRACK_APPROVED", "SETTLED"}
REVIEW = {"MANUAL_REVIEW", "SENIOR_REVIEW"}
CLOSED = {"REJECTED", "AUTO_CLOSED", "WITHDRAWN", "SETTLED"}
TEMPLATES = {"DOCS_PENDING": "DOCS_MISSING", "FAST_TRACK_APPROVED": "APPROVED",
             "CUSTOMER_CONFIRMATION_PENDING": "NCB_ADVISORY", "APPROVED": "APPROVED",
             "REJECTED": "REJECTED", "SETTLED": "SETTLED", "AUTO_CLOSED": "AUTO_CLOSED"}


def age_months(start, end):
    return (end.year - start.year) * 12 + end.month - start.month - (end.day < start.day)


def metal_rate(age):
    for limit, rate in [(6, 0), (12, 5), (24, 10), (36, 15), (48, 25), (60, 35)]:
        if age <= limit:
            return rate
    return 40


def exclusion(d):
    if not d["driver_had_valid_licence"]:
        return "no valid driving licence"
    if any(d.get(k) for k in ("alcohol_involved", "drugs_involved", "alcohol_or_drugs_involved")):
        return "alcohol or drugs involved"
    if d["commercial_use"]:
        return "commercial use"
    if d["cause"] in {"mechanical_breakdown", "electrical_breakdown", "wear_and_tear", "wear_tear"}:
        return d["cause"].replace("_", " ")
    return None


def evaluate(c, policy, garage, history):
    """History contains other claims only. Nothing here can issue a final rejection."""
    incident = date.fromisoformat(c["incident_date"])
    reported = datetime.fromisoformat(c["reported_at"]).date()
    start, end = map(date.fromisoformat, (policy["start_date"], policy["end_date"]))
    age = age_months(date.fromisoformat(policy["vehicle"]["first_registration_date"]), incident)
    others = [x for x in history if x["policy_no"] == policy["policy_no"]
              and x.get("claim_id") != c.get("claim_id")]
    count = sum(x["status"] in APPROVED and start <= date.fromisoformat(x["incident_date"]) <= end
                for x in others)
    zero = policy["zero_dep_addon"] and count < 2
    theft = c["claim_type"] == "theft"
    idv = policy["idv_inr"]
    lines = []
    for line in ([] if theft else c["estimate"]):
        kind = line["part_type"]
        rate = 0 if zero else (metal_rate(age) if kind == "metal" else RATES[kind])
        lines.append({**line, "rate": rate, "net_paise": line["amount_inr"] * (100 - rate)})
    gross = idv if theft else sum(x["amount_inr"] for x in lines)
    net = idv * 100 if theft else sum(x["net_paise"] for x in lines)
    payout = min(idv, max(0, (net - 100000 + 50) // 100))
    ncb = (policy["ncb_percent"] * policy["base_od_premium_inr"] + 50) // 100
    missing = [d for d in DOCS[c["claim_type"]] if d not in c["documents_submitted"]]
    flags = []
    if 0 <= (incident - start).days < 15:
        flags.append("EARLY_CLAIM")
    if (reported - incident).days > 7:
        flags.append("LATE_INTIMATION")
    if any(x["status"] not in {"REJECTED", "AUTO_CLOSED"}
           and abs((incident - date.fromisoformat(x["incident_date"])).days) <= 3 for x in others):
        flags.append("DUPLICATE_SUSPECTED")
    if not theft and gross * 4 > idv * 3:
        flags.append("TOTAL_LOSS_CANDIDATE")
    if payout > 100000:
        flags.append("HIGH_VALUE")
    if policy["zero_dep_addon"] and count >= 2:
        flags.append("ZERO_DEP_EXHAUSTED")

    excluded = exclusion(c["declarations"])
    if not start <= incident <= end:
        rule, status, why = "R1", "REJECT_RECOMMENDED", "Incident outside policy dates (M-7)"
        flags.append("POLICY_INACTIVE")
        payout = 0
    elif excluded:
        rule, status, why = "R2", "REJECT_RECOMMENDED", f"Exclusion (M-6) · {excluded}"
        flags.append("EXCLUSION")
        payout = 0
    elif missing:
        rule, status, why = "R3", "DOCS_PENDING", "Missing " + ", ".join(missing) + " (B1)"
    elif theft or {"TOTAL_LOSS_CANDIDATE", "HIGH_VALUE"}.intersection(flags):
        why = "Theft (M-2)" if theft else ("Gross exceeds 75% of IDV" if gross*4 > idv*3
                                           else "Payout exceeds ₹1,00,000")
        rule, status = "R4", "SENIOR_REVIEW"
    elif {"EARLY_CLAIM", "LATE_INTIMATION", "DUPLICATE_SUSPECTED"}.intersection(flags):
        rule, status = "R5", "MANUAL_REVIEW"
        why = "Check timing (B2) · " + ", ".join(f for f in flags if f != "ZERO_DEP_EXHAUSTED")
    elif payout < ncb:
        flags.append("NCB_ADVISORY")
        rule, status = "R6", "CUSTOMER_CONFIRMATION_PENDING"
        why = f"₹{payout:,} payout below ₹{ncb:,} renewal discount (M-9)"
    elif payout <= 25000 and garage["network"]:
        rule, status, why = "R7", "FAST_TRACK_APPROVED", f"₹{payout:,} ≤ ₹25,000 at a network garage"
    else:
        rule, status = "R8", "MANUAL_REVIEW"
        why = "Non-network garage (M-8)" if not garage["network"] else f"₹{payout:,} above ₹25,000"

    return dict(rule=rule, reason=why, status=status, flags=flags, missing_documents=missing,
                estimated_payable_inr=payout, ncb_inr=ncb, gross_inr=gross, net_paise=net,
                lines=lines, age_months=age, zero_dep_applied=zero, prior_approvals=count,
                notifications=["ACK"] + ([TEMPLATES[status]] if status in TEMPLATES else []))


def due(c, now):
    elapsed = now - datetime.fromisoformat(c["status_updated_at"])
    if c["status"] == "DOCS_PENDING":
        last = datetime.fromisoformat(c["last_reminder_at"] or c["status_updated_at"])
        if c["reminders_sent"] < 3 and now - last >= timedelta(hours=72):
            return "REMINDER_SENT"
        if c["reminders_sent"] >= 3 and elapsed >= timedelta(days=15):
            return "AUTO_CLOSED"
    if c["status"] in REVIEW and elapsed > timedelta(hours=48) and not c.get("breached"):
        return "SLA_BREACH"
