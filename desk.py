"""Atomic claim workflows. SQLite owns mutable state, including the outbox."""
from contextlib import contextmanager, closing
from datetime import date, datetime, timedelta
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import time

import rules

ROOT = Path(__file__).resolve().parent
DB = os.getenv("ASTRA_DB", str(ROOT / "astra.sqlite"))
TODAY = "2026-12-12"


def load(name, key):
    return json.loads((ROOT / "data" / f"{name}.json").read_text(encoding="utf8"))[key]


POLICIES = {p["policy_no"]: p for p in load("policies", "policies")}
GARAGES = {g["garage_id"]: g for g in load("garages", "garages")}


class Problem(Exception):
    def __init__(self, message, code=400):
        self.code = code
        super().__init__(message)


def require(test, message, code=400):
    if not test:
        raise Problem(message, code)


def stamp(db):
    # Simulated IST advances with elapsed time, including after a restart.
    start = db.execute("SELECT started FROM clock").fetchone()[0]
    elapsed = max(0, time.time() - start)
    now = datetime.fromisoformat(TODAY + "T18:00:00") + timedelta(seconds=elapsed)
    return now.isoformat(timespec="seconds")


@contextmanager
def transaction(write=True):
    with closing(sqlite3.connect(DB, timeout=10)) as db, db:
        db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
        yield db


def init():
    with transaction() as db:
        db.execute("CREATE TABLE IF NOT EXISTS claims(id TEXT PRIMARY KEY, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS events(id TEXT, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS outbox(id TEXT, body TEXT NOT NULL)")
        db.execute("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, policy TEXT)")
        db.execute("CREATE TABLE IF NOT EXISTS clock(started REAL)")
        db.execute("INSERT INTO clock SELECT ? WHERE NOT EXISTS (SELECT 1 FROM clock)", (time.time(),))
        if not db.execute("SELECT 1 FROM claims LIMIT 1").fetchone():
            reset(db)


def records(db, table, cid=None):
    query = f"SELECT body FROM {table}"
    rows = db.execute(query) if cid is None else db.execute(query + " WHERE id=?", (cid,))
    return [json.loads(r[0]) for r in rows]


def get(db, cid):
    found = records(db, "claims", cid)
    require(found, "Claim not found.", 404)
    return found[0]


def save(db, c, actor, at, note="", public=True, **extra):
    c["version"] = c.get("version", 0) + 1
    cid = c["claim_id"]
    db.execute("INSERT OR REPLACE INTO claims VALUES (?,?)", (cid, json.dumps(c)))
    event = dict(at=at, actor=actor, status=c["status"], note=note, public=public,
                 version=c["version"], **extra)
    db.execute("INSERT INTO events VALUES (?,?)", (cid, json.dumps(event)))


def notify(db, c, template, at):
    message = dict(template=template, at=at, to="Ops lead" if template == "SLA_BREACH" else "Customer")
    if template in ("DOCS_MISSING", "REMINDER"):
        message["missing_documents"] = c["missing_documents"]
    if template == "APPROVED":
        message["amount_inr"] = c["approved_amount_inr"]
    if template == "NCB_ADVISORY":
        message.update(payout_inr=c["estimated_payable_inr"], ncb_inr=c["ncb_inr"])
    if template == "REJECTED":
        message["reason"] = c["decision_note"]
    db.execute("INSERT INTO outbox VALUES (?,?)", (c["claim_id"], json.dumps(message)))


def calculate(db, c):
    return rules.evaluate(c, POLICIES[c["policy_no"]], GARAGES.get(c["garage_id"]),
                          records(db, "claims"))


def reset(db):
    db.execute("UPDATE clock SET started=?", (time.time(),))
    for table in ("events", "outbox", "claims", "sessions"):
        db.execute(f"DELETE FROM {table}")
    seeds = load("seed_claims", "claims")
    for seed in sorted(seeds, key=lambda x: x["reported_at"]):
        result = calculate(db, seed)
        c = {**result, **seed, "triaged_as": result["status"], "seed": True}
        save(db, c, "Seed", c["status_updated_at"])
    return {"claims": len(seeds)}


def parse_time(value):
    require(isinstance(value, str) and re.fullmatch(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", value),
            "Use YYYY-MM-DDTHH:MM:SS in IST.")
    return datetime.fromisoformat(value)


def clean(db, body, policy=None):
    p = body["policy_no"]
    require(p in POLICIES and (not policy or p == policy), "Check the policy number.")
    kind = body["claim_type"]
    require(kind in rules.DOCS, "Choose a claim type.")
    incident = date.fromisoformat(body["incident_date"])
    at = stamp(db) if policy else body["reported_at"]
    require(incident <= parse_time(at).date(), "The incident cannot be after the report.")
    garage = body.get("garage_id")
    require(garage in GARAGES or (kind == "theft" and not garage), "Choose a listed garage.")
    docs = body["documents_submitted"]
    require(isinstance(docs, list) and set(docs) <= set(sum(rules.DOCS.values(), [])),
            "Check the document names.")
    lines = body.get("estimate", [])
    require(isinstance(lines, list) and len(lines) <= 100, "Check the repair estimate.")
    estimate = []
    for line in lines:
        amount, part, item = line["amount_inr"], line["part_type"], line["item"]
        require(type(amount) is int and 0 < amount <= 100000000, "Enter a positive whole rupee amount.")
        require(part in rules.RATES or part == "metal" or (part == "total" and kind == "theft"),
                "Choose a valid part type.")
        require(isinstance(item, str) and 0 < len(item.strip()) <= 100, "Name each estimate item.")
        estimate.append(dict(item=item.strip(), amount_inr=amount, part_type=part))
    if policy and kind != "theft" and not estimate:
        require("REPAIR_ESTIMATE" not in docs, "Add estimate lines or leave the estimate unchecked.")
    d = body["declarations"]
    require(isinstance(d, dict) and isinstance(d.get("cause"), str) and 0 < len(d["cause"]) <= 80
            and all(type(d.get(k)) is bool for k in
                    ("driver_had_valid_licence", "alcohol_involved", "commercial_use")),
            "Complete all incident declarations.")
    desc = body["description"]
    require(isinstance(desc, str) and 0 < len(desc.strip()) <= 2000, "Describe what happened.")
    return dict(policy_no=p, incident_date=incident.isoformat(), reported_at=at, garage_id=garage,
                claim_type=kind, documents_submitted=list(dict.fromkeys(docs)), estimate=estimate,
                description=desc.strip(), declarations=d)


def file_claim(db, body, policy=None, preview=False):
    c = clean(db, body, policy)
    result = calculate(db, c)
    if preview:
        return customer_view({**c, **result})
    cid = body.get("claim_id") if not policy else None
    if cid is None:
        ids = [int(x["claim_id"][3:]) for x in records(db, "claims")
               if re.fullmatch(r"CL-\d+", x["claim_id"])]
        cid = f"CL-{max(ids, default=100)+1:04d}"
    require(isinstance(cid, str) and re.fullmatch(r"[\w.-]{1,64}", cid), "Invalid claim ID.")
    require(not records(db, "claims", cid), "Claim ID already exists.", 409)
    c.update(result, claim_id=cid, status_updated_at=c["reported_at"], reminders_sent=0,
             last_reminder_at=None, triaged_as=result["status"])
    if c["status"] == "FAST_TRACK_APPROVED":
        c["approved_amount_inr"] = c["estimated_payable_inr"]
    save(db, c, "Filed", c["reported_at"])
    for template in result["notifications"]:
        notify(db, c, template, c["reported_at"])
    if policy:
        return {"claim_id": cid}
    return {k: c[k] for k in ("claim_id", "status", "flags", "estimated_payable_inr",
                              "missing_documents", "notifications")}


def transition(db, c, status, at):
    if status == c["status"]:
        return
    c.update(status=status, status_updated_at=at, breached=False)
    if status == "DOCS_PENDING":
        c.update(reminders_sent=0, last_reminder_at=None)
    if status in ("APPROVED", "FAST_TRACK_APPROVED"):
        c["approved_amount_inr"] = c["estimated_payable_inr"]
    if status in rules.TEMPLATES:
        notify(db, c, rules.TEMPLATES[status], at)


def sla(db, at):
    now = parse_time(at)
    actions = []
    for c in records(db, "claims"):
        action = rules.due(c, now)
        if not action:
            continue
        if action == "AUTO_CLOSED":
            transition(db, c, action, at)
        elif action == "REMINDER_SENT":
            c.update(reminders_sent=c["reminders_sent"]+1, last_reminder_at=at)
            notify(db, c, "REMINDER", at)
        else:
            notify(db, c, action, at)
            c["breached"] = True
        save(db, c, "Scheduler", at, action, action != "SLA_BREACH")
        actions.append({"claim_id": c["claim_id"], "action": action})
    return {"actions": actions}


def login(db, body):
    p = POLICIES.get(body["policy_no"].strip().upper())
    normalize = lambda s: re.sub(r"[-\s]", "", s.upper())
    require(p and normalize(p["vehicle"]["reg_no"]) == normalize(body["reg_no"]),
            "Those details don’t match. Check both numbers and try again.", 403)
    token = secrets.token_urlsafe(32)
    db.execute("INSERT INTO sessions VALUES (?,?)", (token, p["policy_no"]))
    return {"token": token}


def session(db, token):
    row = db.execute("SELECT policy FROM sessions WHERE token=?", (token,)).fetchone()
    require(row, "Please find your policy again.", 401)
    return row[0]


def customer_view(c):
    result = {k: v for k, v in c.items() if k not in {
        "reason", "flags", "rule", "notifications", "triaged_as", "breached", "outbox",
        "prior_approvals", "seed", "copilot"}}
    if c["status"] == "REJECT_RECOMMENDED":
        result.update(status="MANUAL_REVIEW", estimated_payable_inr=None)
    return result


def dashboard(db, policy=None):
    items = []
    for c in records(db, "claims"):
        if policy and policy != c["policy_no"]:
            continue
        cid = c["claim_id"]
        events = records(db, "events", cid)
        if policy:
            c = customer_view(c)
            c["events"] = [customer_view(e) for e in events if e["public"]]
        else:
            c["events"] = events
            c["outbox"] = records(db, "outbox", cid)
            c["policy"] = POLICIES[c["policy_no"]]
            c["options"] = options(c)
        items.append(c)
    return dict(now=stamp(db), garages=GARAGES, required=rules.DOCS, policy=POLICIES.get(policy),
                claims=sorted(items, key=lambda c: c["reported_at"], reverse=True))


def current(db, body):
    c = get(db, body["claim_id"])
    require(c["version"] == body["version"], "This claim has changed. Refresh and try again.", 409)
    return c


def respond(db, body, policy):
    c = current(db, body)
    require(c["policy_no"] == policy, "Claim not found.", 404)
    at = stamp(db)
    if c["status"] == "CUSTOMER_CONFIRMATION_PENDING":
        require(body["choice"] in ("continue", "withdraw"), "Choose how to proceed.")
        status = "MANUAL_REVIEW" if body["choice"] == "continue" else "WITHDRAWN"
        c["confirmed"] = status == "MANUAL_REVIEW"
        note = "Continue with claim" if status == "MANUAL_REVIEW" else "Claim withdrawn"
    else:
        require(c["status"] == "DOCS_PENDING", "No documents are pending.")
        added = body["documents"]
        require(isinstance(added, list) and added and set(added) <= set(c["missing_documents"]),
                "Choose the missing documents you have.")
        c["documents_submitted"].extend(added)
        if "REPAIR_ESTIMATE" in added and not c["estimate"]:
            c["estimate"] = body["estimate"]
            clean(db, c, policy)
        result = calculate(db, c)
        status = result.pop("status")
        c.update(result, triaged_as=status)
        note = "Added " + ", ".join(added)
    transition(db, c, status, at)
    save(db, c, "Customer", at, note)
    return {"status": customer_view(c)["status"]}


def options(c):
    if c["status"] in rules.CLOSED:
        return []
    if c["status"] in rules.APPROVED:
        return ["SETTLED"]
    allowed = ["MANUAL_REVIEW", "SENIOR_REVIEW", "REJECTED"]
    if c["missing_documents"]:
        allowed.append("DOCS_PENDING")
    elif c["status"] in rules.REVIEW and c["rule"] not in ("R1", "R2", "R6"):
        allowed.append("APPROVED")
    elif c.get("confirmed") and c["status"] in rules.REVIEW:
        allowed.append("APPROVED")
    if c["status"] == "CUSTOMER_CONFIRMATION_PENDING":
        return []
    return [s for s in allowed if s != c["status"]]


def review(db, body):
    c = current(db, body)
    at = stamp(db)
    note = body.get("note", "").strip()
    target = body.get("status") or c["status"]
    changed = target != c["status"]
    require(not changed or target in options(c), "That transition is unavailable.")
    require(0 < len(note) <= 1500, "Include a short note about your decision.")
    if changed:
        c["decision_note"] = note
        transition(db, c, target, at)
    share = body.get("share") is True
    if share and not changed:
        db.execute("INSERT INTO outbox VALUES (?,?)", (c["claim_id"], json.dumps(
            dict(template="UPDATE", at=at, to="Customer", message=note))))
    save(db, c, "Claims team", at, note, changed or share)
    return {"status": target}
