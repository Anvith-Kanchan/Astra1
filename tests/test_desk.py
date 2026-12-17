import copy
from datetime import date, datetime
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor

import desk
import rules
from run import dispatch, CUSTOMER

CASES = desk.load("practice_claims", "claims")


class Workflows(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        previous = desk.DB
        self.addCleanup(setattr, desk, "DB", previous)
        desk.DB = Path(temp.name) / "tests.sqlite"
        desk.init()

    @patch("desk.time.time")
    def test_scenario_clock_survives_midnight_and_restart(self, clock):
        clock.return_value = 100
        with desk.transaction() as db:
            desk.reset(db)
            c = dict(CASES[0], documents_submitted=[], incident_date="2026-12-12")
            cid = desk.file_claim(db, c, "MP-1006")["claim_id"]
        clock.return_value += 72 * 3600
        desk.init()
        with desk.transaction() as db:
            self.assertEqual(desk.stamp(db), "2026-12-15T18:00:00")
            self.assertIn(dict(claim_id=cid, action="REMINDER_SENT"),
                          desk.sla(db, desk.stamp(db))["actions"])

    def test_concurrent_duplicate_window(self):
        def file_one(index):
            with desk.transaction() as db:
                return desk.file_claim(db, dict(CASES[0], claim_id=f"CON-{index}"))
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(file_one, range(2)))
        self.assertCountEqual([x["status"] for x in results], ["FAST_TRACK_APPROVED", "MANUAL_REVIEW"])

    def test_practice_exact(self):
        for claim, expected in zip(CASES, desk.load("practice_expected", "expected"), strict=True):
            with self.subTest(claim=claim["claim_id"]), desk.transaction() as db:
                self.assertEqual(desk.reset(db), {"claims": 13})
                self.assertEqual(desk.file_claim(db, claim), expected)
                outbox = desk.records(db, "outbox", claim["claim_id"])
                self.assertEqual([x["template"] for x in outbox], expected["notifications"])

    def test_sla_and_replay(self):
        at = "2026-12-12T18:00:00"
        with desk.transaction() as db:
            result = desk.sla(db, at)
            self.assertEqual({a["claim_id"]: a["action"] for a in result["actions"]},
                             {"CL-0111": "REMINDER_SENT", "CL-0113": "AUTO_CLOSED",
                              "CL-0115": "SLA_BREACH"})
            self.assertEqual(desk.sla(db, at)["actions"], [])
            self.assertEqual(len(desk.records(db, "outbox")), 3)

    def test_persistence_and_duplicate_ids(self):
        with desk.transaction() as db:
            desk.file_claim(db, CASES[0])
        desk.init()
        with desk.transaction() as db:
            with self.assertRaises(desk.Problem):
                desk.file_claim(db, CASES[0])
            self.assertEqual(len(desk.records(db, "claims")), 14)
            self.assertEqual(len(desk.records(db, "outbox")), 2)

    def test_customer_handoff(self):
        def call(route, data=None, token="", origin=None):
            return dispatch("GET" if data is None else "POST", "/api/"+route, data, token, origin)

        token = call("policy", dict(policy_no="mp-1006", reg_no="KA03LM4321"))["token"]
        with self.assertRaises(desk.Problem):
            call("queue", None, token, CUSTOMER)
        draft = dict(CASES[0], incident_date="2026-12-12", documents_submitted=["RC"])
        preview = call("preview", draft, token)
        self.assertEqual(preview["status"], "DOCS_PENDING")
        cid = call("file", draft, token)["claim_id"]
        self.assertEqual(cid, "CL-0117")
        claim = next(x for x in call("queue")["claims"] if x["claim_id"] == cid)
        call("review", dict(claim_id=cid, version=claim["version"], note="Internal only"))
        with self.assertRaises(desk.Problem):
            call("review", dict(claim_id=cid, version=claim["version"], note="Obsolete"))
        me = call("me", None, token)
        self.assertNotIn("Internal only", str(me))
        self.assertTrue(all(c["policy_no"] == "MP-1006" for c in me["claims"]))
        self.assertEqual(call("respond", dict(claim_id=cid, version=2, documents=preview["missing_documents"]),
                              token)["status"], "FAST_TRACK_APPROVED")
        call("review", dict(claim_id=cid, version=3, status="SETTLED", note="Payment complete"))
        self.assertIn("Payment complete", str(call("me", None, token)))

    def test_ncb_confirmation(self):
        with desk.transaction() as db:
            desk.file_claim(db, CASES[6])
            self.assertFalse(desk.options(desk.get(db, "PC-7")))
            desk.respond(db, dict(claim_id="PC-7", version=1, choice="continue"), "MP-1011")
            self.assertIn("APPROVED", desk.options(desk.get(db, "PC-7")))

    def test_hidden_rejection(self):
        with desk.transaction() as db:
            desk.file_claim(db, CASES[5])
            me = desk.dashboard(db, "MP-1001")
            self.assertNotIn("REJECT_RECOMMENDED", str(me))
            self.assertNotIn("EXCLUSION", str(me))
            desk.review(db, dict(claim_id="PC-6", version=1, status="REJECTED", note="Breakdown"))
            self.assertEqual(desk.records(db, "outbox", "PC-6")[-1]["reason"], "Breakdown")

    def test_zero_dep(self):
        with desk.transaction() as db:
            c = dict(CASES[0], policy_no="MP-1008")
            r = desk.calculate(db, c)
            self.assertIn("ZERO_DEP_EXHAUSTED", r["flags"])
            self.assertFalse(r["zero_dep_applied"])
            self.assertEqual(r["estimated_payable_inr"], 6750)


class Boundaries(unittest.TestCase):
    def test_age(self):
        self.assertEqual(rules.age_months(date(2025, 1, 31), date(2025, 8, 30)), 6)
        for boundary, before, after in [(6,0,5), (12,5,10), (24,10,15), (36,15,25),
                                        (48,25,35), (60,35,40)]:
            self.assertEqual(rules.metal_rate(boundary), before)
            self.assertEqual(rules.metal_rate(boundary+1), after)

    def test_sla_thresholds(self):
        c = dict(status="MANUAL_REVIEW", status_updated_at="2026-12-01T10:00:00")
        self.assertIsNone(rules.due(c, datetime(2026,12,3,10)))
        self.assertEqual(rules.due(c, datetime(2026,12,3,10,0,1)), "SLA_BREACH")
        c.update(status="DOCS_PENDING", last_reminder_at=None, reminders_sent=0)
        self.assertEqual(rules.due(c, datetime(2026,12,4,10)), "REMINDER_SENT")
        c.update(reminders_sent=3)
        self.assertEqual(rules.due(c, datetime(2026,12,16,10)), "AUTO_CLOSED")

    def test_rules_and_thresholds(self):
        c = copy.deepcopy(CASES[0])
        p = dict(desk.POLICIES["MP-1006"], ncb_percent=0)
        def calc(history=()):
            return rules.evaluate(c, p, desk.GARAGES[c["garage_id"]], history)
        c["estimate"] = [dict(part_type="glass", amount_inr=26000)]
        self.assertEqual(calc()["rule"], "R7")
        c["estimate"][0]["amount_inr"] += 1
        self.assertEqual(calc()["rule"], "R8")
        c["estimate"][0]["amount_inr"] = 101000
        self.assertNotIn("HIGH_VALUE", calc()["flags"])
        c["estimate"][0]["amount_inr"] += 1
        self.assertEqual(calc()["rule"], "R4")
        c["estimate"][0]["amount_inr"] = p["idv_inr"] * 2
        self.assertEqual(calc()["estimated_payable_inr"], p["idv_inr"])
        self.assertIn("TOTAL_LOSS_CANDIDATE", calc()["flags"])
        c["documents_submitted"] = []
        self.assertEqual(calc()["rule"], "R3")
        c["declarations"]["drugs_involved"] = True
        self.assertEqual(calc()["rule"], "R2")
        c["incident_date"] = "2026-06-30"
        self.assertEqual(calc()["rule"], "R1")

    def test_duplicate_window(self):
        p = desk.POLICIES["MP-1006"]
        other = dict(policy_no="MP-1006", incident_date="2026-12-04", status="SETTLED")
        def match():
            return rules.evaluate(CASES[0], p, desk.GARAGES["G-01"], [other])["rule"]
        self.assertEqual(match(), "R5")
        other["status"] = "REJECTED"
        self.assertEqual(match(), "R7")
