"""Wait for one explicit claim release using the existing bounded stdio wait."""
import json
from pathlib import Path

from acceptance_support import AcceptanceCase, StdioPeer
from agentdm.store import resolve_store


class WaitRelease(AcceptanceCase):
    def setUp(self):
        super().setUp()
        self.holder = self.peer("holder", "first")
        self.waiter = self.peer("editor", "second")
        self.cid = self.call(self.holder, 2, "claim", paths=["docs"], if_clear=True)["claim_id"]
        self.store = resolve_store(str(self.project), str(self.state))

    def call(self, peer, rid, name, **args):
        peer.call(rid, name, **args)
        return self.result(peer, rid)

    def result(self, peer, rid):
        reply = peer.response(rid, timeout=3)
        self.assertFalse(reply["result"].get("isError"), reply)
        return StdioPeer.payload(reply)

    def ping(self, rid):
        self.waiter.send({"jsonrpc": "2.0", "id": rid, "method": "ping"})
        self.assertEqual(self.waiter.response(rid)["result"], {})

    def test_negotiation(self):
        """Acceptance and unrelated releases leave the wait active until the named holder releases."""
        opts = {"paths": ["docs/guide.md"], "if_clear": True}
        conflict = self.call(self.waiter, 2, "claim", **opts)["conflicts"][0]
        mid = self.call(self.waiter, 3, "send", to=conflict["request_to"], kind="claim",
                        about_claim=conflict["claim_id"], subject="Guide", body="Release when done?")["message_id"]
        self.holder.call(3, "inbox")
        self.assertIn(mid, self.holder.response(3)["result"]["content"][0]["text"])
        accepted = self.call(self.holder, 4, "accept", message_id=mid, note="PRIVATE_NOTE")
        reply = accepted["reply_message_id"]
        probe = self.call(self.waiter, 4, "wait", claim_id=self.cid, timeout_s=0)
        self.assertEqual(probe["status"], "timeout")
        self.assertEqual(probe["claim"]["state"], "held")
        self.assertEqual(probe["awareness"]["unread"], 1)
        self.assertNotIn("unread", probe)
        other = self.call(self.holder, 5, "claim", paths=["scratch"])["claim_id"]
        self.waiter.call(5, "wait", claim_id=self.cid, timeout_s=2)
        self.ping(6)
        self.call(self.holder, 6, "release", claim_id=other)
        self.store.rename_alias("holder", "reviewer")
        self.ping(7)
        self.assertNotIn(5, [m["id"] for m in self.waiter.messages])
        self.call(self.holder, 7, "release", claim_id=self.cid)
        result = self.result(self.waiter, 5)
        self.assertEqual(result["status"], "released")
        claim = result["claim"]
        self.assertEqual((claim["id"], claim["state"], claim["alias"]), (self.cid, "released", "reviewer"))
        row = next(c for c in self.store.claims() if c["id"] == self.cid)
        self.assertEqual(claim["released"], row["released"])
        self.assertNotIn("paths", claim)
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertEqual(self.store.status(reply)["state"], "queued")
        self.assertEqual(len(self.store.claims()), 2, "a wait must not claim paths")
        self.assertEqual(self.call(self.waiter, 8, "claim", **opts)["status"], "claimed")

    def test_stale_then_human_release(self):
        """A dead holder leaves a stale claim, which a human can explicitly release during the wait."""
        self.holder.close()
        stale = self.call(self.waiter, 2, "wait", claim_id=self.cid, timeout_s=0)
        self.assertEqual(stale["status"], "timeout")
        self.assertEqual(stale.get("claim", {}).get("state"), "stale")
        self.assertIsNone(stale["claim"]["released"])
        self.waiter.call(3, "wait", claim_id=self.cid, timeout_s=2)
        self.ping(4)
        self.assertNotIn(3, [m["id"] for m in self.waiter.messages])
        self.assertEqual(self.cli("release", self.cid).returncode, 0)
        done = self.result(self.waiter, 3)
        self.assertEqual(done["status"], "released")
        self.assertEqual(done["claim"]["released"]["by"], "human")

    def test_already_released_and_reclaimed(self):
        """A release receipt survives another overlapping claim and confers no priority on the waiter."""
        self.call(self.holder, 3, "release", claim_id=self.cid)
        replacement = self.call(self.holder, 4, "claim", paths=["docs"], if_clear=True)["claim_id"]
        done = self.call(self.waiter, 2, "wait", claim_id=self.cid, timeout_s=0)
        self.assertEqual(done["status"], "released")
        self.assertEqual(done["claim"]["id"], self.cid)
        blocked = self.call(self.waiter, 3, "claim", paths=["docs/new"], if_clear=True)
        self.assertEqual(blocked["conflicts"][0]["claim_id"], replacement)

    def test_expiry_is_not_release(self):
        """An expired claim still times out while its owner is live, even with unrelated store damage."""
        expired = self.call(self.holder, 3, "claim", paths=["lib"], ttl_s=0.01)["claim_id"]
        Path(self.store.path, "claims", self.cid + ".json").write_text("{")
        result = self.call(self.waiter, 2, "wait", claim_id=expired, timeout_s=0.15)
        self.assertEqual(result["status"], "timeout")
        self.assertGreaterEqual(result["waited_s"], 0.15)
        self.assertEqual(result["claim"]["state"], "stale")
        self.assertIsNone(result["claim"]["released"])

    def test_unavailable(self):
        """Missing, unreadable or inconsistent records cannot be mistaken for a release."""
        path = Path(self.store.path, "claims", self.cid + ".json")
        original = json.loads(path.read_text())
        for rid, raw in enumerate((None, "{", "[]", json.dumps(dict(original, id="bad")),
                                   json.dumps(dict(original, released=True)),
                                   json.dumps(dict(original, released={"by": "someone", "at": original["since"]})),
                                   json.dumps(dict(original, released={"by": "human", "at": "now"}))), 2):
            if raw is None:
                path.unlink()
            else:
                path.write_text(raw)
            with self.subTest(record=rid):
                result = self.call(self.waiter, rid, "wait", claim_id=self.cid, timeout_s=0)
                self.assertEqual(result["status"], "unavailable")
                self.assertIn(self.cid, result["reason"])

    def test_invalid_args_and_discovery(self):
        """Only one well-formed claim ID may select release mode. Bad selectors spend no budget."""
        owner = self.call(self.waiter, 2, "whoami")["incarnation_id"]
        for rid, opts in enumerate(({"claim_id": None}, {"claim_id": []}, {"claim_id": "../aliases/holder"},
                                    {"claim_id": "abc"}, {"claim_id": self.cid, "from_alias": "holder"},
                                    {"claim_id": self.cid, "message_id": "unrelated"}), 3):
            with self.subTest(case=rid):
                self.waiter.call(rid, "wait", timeout_s=0, **opts)
                self.assertTrue(self.waiter.response(rid)["result"].get("isError"))
        self.assertEqual(self.store.wait_budget(owner)["used_s"], 0)
        self.waiter.send({"jsonrpc": "2.0", "id": 10, "method": "tools/list"})
        tools = self.waiter.response(10)["result"]["tools"]
        schema = next(t for t in tools if t["name"] == "wait")["inputSchema"]
        self.assertIn("claim_id", schema["properties"])

    def test_cancellation_and_budget(self):
        """A claim wait and a mail wait share one active slot, cancellation and the same budget."""
        owner = self.call(self.waiter, 2, "whoami")["incarnation_id"]
        self.waiter.call(3, "wait", claim_id=self.cid, timeout_s=2)
        self.ping(4)
        self.assertEqual(self.call(self.waiter, 5, "wait", timeout_s=0)["status"], "refused")
        self.waiter.call(6, "register", alias="other")
        self.assertTrue(self.waiter.response(6)["result"].get("isError"))
        self.waiter.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 3}})
        self.ping(7)
        self.assertNotIn(3, [m["id"] for m in self.waiter.messages])
        self.assertGreater(self.store.wait_budget(owner)["used_s"], 0)
        self.store.wait_budget(owner, spend_s=2)
        for rid, opts in ((8, {}), (9, {"claim_id": self.cid})):
            result = self.call(self.waiter, rid, "wait", timeout_s=0, **opts)
            self.assertEqual(result["status"], "budget_exhausted")
