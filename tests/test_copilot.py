import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from io import BytesIO

import desk
from run import dispatch, OPS, CUSTOMER


class Reviewer(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        previous = desk.DB
        self.addCleanup(setattr, desk, "DB", previous)
        desk.DB = Path(temp.name) / "test.sqlite"
        desk.init()
        self.body = dict(claim_id="CL-0116", version=1)

    def ask(self, origin=OPS):
        return dispatch("POST", "/api/copilot", self.body, "", origin)

    @patch.dict(os.environ, {"ACKO_API_KEY": ""})
    def test_read_only_and_approval(self):
        before = desk.DB.read_bytes()
        result = self.ask()
        self.assertEqual(before, desk.DB.read_bytes())
        self.assertEqual(result["choice"], "theft")
        self.assertEqual(len(result["tools"]), 4)
        self.assertIn("M-2", result["recommendation"])
        with desk.transaction() as db:
            self.assertFalse(desk.records(db, "outbox"))
            desk.review(db, {**self.body, "share": True, "note": result["draft"]})
            self.assertIn(result["draft"], str(desk.dashboard(db, "MP-1006")))
            self.assertEqual(desk.get(db, "CL-0116")["status"], "SENIOR_REVIEW")
        with self.assertRaises(desk.Problem):
            self.ask()

    def test_scope(self):
        with self.assertRaises(desk.Problem):
            self.ask(CUSTOMER)
        self.body.update(claim_id="CL-0101")
        with self.assertRaises(desk.Problem):
            self.ask()

    @patch.dict(os.environ, {"ACKO_API_KEY": "test-only"})
    @patch("copilot.urllib.request.urlopen")
    def test_model_contract(self, send):
        def response(option):
            return BytesIO(json.dumps({"choices": [{"message": {"content": json.dumps(
                {"choice": option})}}]}).encode())
        send.return_value = response("theft")
        result = self.ask()
        self.assertEqual(result["source"], "vultr/glm-5.3-flash")
        request = send.call_args.args[0]
        self.assertNotIn(b"KA-03-LM", request.data)
        for bad in ("APPROVED", "REJECTED", "unknown"):
            send.return_value = response(bad)
            self.assertEqual(self.ask()["choice"], "escalate")
        send.side_effect = TimeoutError()
        self.assertEqual(self.ask()["choice"], "escalate")
