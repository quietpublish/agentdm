"""Bounded wait cycles, terminal snapshots, and explicit session briefings."""
import json
from acceptance_support import AcceptanceCase, StdioPeer
from agentdm.store import resolve_store


class Coordination(AcceptanceCase):
    def setUp(self):
        super().setUp()
        self.a = self.peer("alpha", "session-a")
        self.b = self.peer("beta", "session-b")
        self.ca = self.call(self.a, 2, "claim", paths=["file-a"])["claim_id"]
        self.cb = self.call(self.b, 2, "claim", paths=["file-b"])["claim_id"]
        self.store = resolve_store(str(self.project), str(self.state))

    def call(self, peer, rid, name, **args):
        peer.call(rid, name, **args)
        reply = peer.response(rid, timeout=4)
        self.assertFalse(reply["result"].get("isError"), reply)
        return StdioPeer.payload(reply)

    def ping(self, peer, rid):
        peer.send({"jsonrpc": "2.0", "id": rid, "method": "ping"})
        self.assertEqual(peer.response(rid)["result"], {})

    def wait_on(self, peer, cid):
        peer.call(10, "wait", claim_id=cid, timeout_s=2)
        self.ping(peer, 11)
        self.assertNotIn(10, [m["id"] for m in peer.messages])

    def test_cycle(self):
        """Three live transports close a loop. Only the last wait returns cycle, without a release."""
        c = self.peer("gamma", "session-c")
        cc = self.call(c, 2, "claim", paths=["file-c"])["claim_id"]
        self.wait_on(self.a, self.cb)
        self.wait_on(self.b, cc)
        result = self.call(c, 3, "wait", claim_id=self.ca, timeout_s=0.5)
        self.assertEqual(result["status"], "cycle")
        self.assertEqual([edge["claim_id"] for edge in result["cycle"]], [self.ca, self.cb, cc])
        self.assertEqual([edge["waiter"] for edge in result["cycle"]], ["gamma", "alpha", "beta"])
        self.assertEqual([row["state"] for row in self.store.claims()], ["held"] * 3)
        self.call(c, 4, "release", claim_id=cc)
        self.assertEqual(StdioPeer.payload(self.b.response(10))["status"], "released")
        self.call(self.b, 12, "release", claim_id=self.cb)
        self.assertEqual(StdioPeer.payload(self.a.response(10))["status"], "released")

    def test_watch(self):
        """Watching discloses no text, offers nothing and clears the dependency on cancellation."""
        mid = self.call(self.b, 3, "send", to="alpha", subject="PRIVATE_SUBJECT", body="PRIVATE_BODY",
                        kind="claim", about_claim=self.ca)["message_id"]
        self.wait_on(self.a, self.cb)
        before = {p: p.stat().st_mtime_ns for p in self.state.rglob("*") if p.is_file()}
        view = self.cli("watch", "--once")
        self.assertEqual(view.returncode, 0, view.stderr)
        for word in ("alpha", "beta", "online", "file-a", "file-b", self.ca, self.cb, "pending", "waiting"):
            self.assertIn(word, view.stdout)
        self.assertNotIn("PRIVATE", view.stdout)
        self.assertIn("beta -> alpha", view.stdout)
        self.assertIn("queued", view.stdout)
        self.assertIn("alpha", next(s for s in view.stdout.splitlines() if "waiting" in s))
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.state.rglob("*") if p.is_file()})
        self.assertEqual(self.store.status(mid)["state"], "queued")
        self.a.send({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 10}})
        self.ping(self.a, 12)
        self.assertNotIn("waiting", self.cli("watch").stdout)
        self.assertEqual(self.call(self.b, 4, "wait", claim_id=self.ca, timeout_s=0.05)["status"], "timeout")

    def test_dead_waiter_and_doctor(self):
        self.wait_on(self.a, self.cb)
        self.a.close()
        self.assertNotIn("waiting", self.cli("watch", "--once").stdout)
        report = self.cli("doctor")
        self.assertEqual(report.returncode, 0, report.stderr)
        self.assertIn("offline", report.stdout)
        self.assertIn(self.ca, report.stdout)
        self.assertIn("stale", report.stdout)
        self.assertIn("alpha", report.stdout)
        self.assertNotIn("session-a", report.stdout)
        self.assertEqual(self.call(self.b, 4, "wait", claim_id=self.ca, timeout_s=0.05)["status"], "timeout")

    def test_released_edge(self):
        """A released target no longer counts even before its waiter polls again."""
        self.wait_on(self.a, self.cb)
        self.call(self.b, 3, "release", claim_id=self.cb)
        self.assertEqual(self.call(self.b, 4, "wait", claim_id=self.ca, timeout_s=0.05)["status"], "timeout")

    def test_brief(self):
        """Resume after an explicit checkpoint, retaining pending work without taking old claims."""
        pending, accepted = [self.call(self.b, rid, "send", to="alpha", subject="PRIVATE_SUBJECT",
                                     body="PRIVATE_BODY", kind="handoff")["message_id"] for rid in (3, 4)]
        self.a.call(3, "inbox")
        self.a.response(3)
        self.call(self.a, 4, "accept", message_id=accepted, note="PRIVATE_NOTE")
        prior = self.call(self.a, 5, "whoami", brief=True)
        self.assertNotIn("reclaim_token", prior)
        self.assertIn("as_of", prior)
        self.a.close()
        self.call(self.b, 5, "release", claim_id=self.cb)
        resumed = self.peer("alpha", "session-a")
        brief = self.call(resumed, 2, "whoami", brief=True, since=prior["as_of"])
        self.assertNotIn("PRIVATE", json.dumps(brief))
        self.assertEqual([r["message_id"] for r in brief["pending"]], [pending])
        self.assertEqual([r["message_id"] for r in brief["accepted"]], [accepted])
        self.assertEqual([r["id"] for r in brief["releases"]], [self.cb])
        self.assertEqual(brief["claims"], [{"id": self.ca, "state": "stale", "mine": False}])
        self.assertEqual(self.store.status(pending)["state"], "offered")
        resumed.close()
        different = self.peer("alpha", "session-other")
        self.assertEqual(self.call(different, 2, "whoami", brief=True)["accepted"], [])

    def test_brief_args(self):
        for i, args in enumerate((dict(brief=1), dict(since="today"), dict(brief=True, since="bad")), 3):
            self.a.call(i, "whoami", **args)
            self.assertTrue(self.a.response(i)["result"].get("isError"))

    def test_doctor_mail_failure(self):
        """A failed mailbox scan has no clean count and does not prevent other diagnostics."""
        self.call(self.a, 3, "send", to="beta", subject="subject", body="body")
        from pathlib import Path
        mail = Path(self.store.path, "mail", "beta", "new")
        next(mail.iterdir()).write_text("bad")
        view = self.cli("doctor")
        self.assertIn("unread=? pending=?", view.stdout)
        self.assertIn("Mailbox unavailable", view.stdout)
        self.assertIn(self.ca, view.stdout)

    def test_safe_terminal(self):
        self.call(self.a, 3, "claim", paths=["odd\n\033[2J"])
        view = self.cli("watch", "--once")
        self.assertEqual(view.returncode, 0)
        self.assertNotIn("\033", view.stdout)
        self.assertIn(r"odd\n\u001b", view.stdout)


class NoState(AcceptanceCase):
    def test_views(self):
        for cmd in ("watch", "doctor"):
            r = self.cli(cmd)
            self.assertEqual(r.returncode, 1)
            self.assertIn("no agentdm store", r.stderr)
            self.assertFalse(self.state.exists())
