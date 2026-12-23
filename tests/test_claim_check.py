"""Opt-in conflict checks across independent stdio sessions and the human CLI."""
import json

from acceptance_support import AcceptanceCase, StdioPeer
from agentdm.store import resolve_store


class ClaimCheck(AcceptanceCase):
    def call(self, peer, rid, name, **args):
        peer.call(rid, name, **args)
        reply = peer.response(rid)
        self.assertFalse(reply["result"].get("isError"), reply)
        return StdioPeer.payload(reply)

    def test_two_contenders(self):
        """Given an empty store, when two sessions claim overlapping sets, then exactly one set lands."""
        a, b = self.peer("alpha", "a"), self.peer("beta", "b")
        a.call(2, "claim", paths=["src/", "alpha.txt"], if_clear=True)
        b.call(2, "claim", paths=["./src//api.py", "beta.txt"], if_clear=True)
        results = [StdioPeer.payload(p.response(2)) for p in (a, b)]
        self.assertCountEqual([r.get("status") for r in results], ["claimed", "conflict"])
        winner, loser = sorted(results, key=lambda r: r["status"])
        self.assertIsNone(loser["claim_id"])
        self.assertEqual([c["claim_id"] for c in loser["conflicts"]], [winner["claim_id"]])
        self.assertEqual([c["id"] for c in self.call(a, 3, "claims")["claims"]], [winner["claim_id"]])

    def test_negotiate_then_retry(self):
        """An accepted request leaves the overlap in place until the holder explicitly releases."""
        a, b = self.peer("alpha", "a"), self.peer("beta", "b")
        cid = self.call(a, 2, "claim", paths=["docs", "unrelated"], branch="main")["claim_id"]
        self.assertEqual(self.cli("name", "alpha", "reviewer").returncode, 0)
        opts = dict(paths=["docs/guide.md", "new.txt"], branch="feature", if_clear=True)
        result = self.call(b, 2, "claim", **opts)
        self.assertEqual(result.get("status"), "conflict")
        self.assertEqual(result["conflicts"], [{"claim_id": cid, "alias": "reviewer", "state": "held",
                                                "paths": ["docs"], "mine": False, "request_to": "reviewer"}])
        self.assertEqual(self.call(a, 3, "whoami")["awareness"]["unread"], 0)
        conflict = result["conflicts"][0]
        mid = self.call(b, 3, "send", to=conflict["request_to"], kind="claim", about_claim=conflict["claim_id"],
                        subject="Guide", body="Can you release after your edit?")["message_id"]
        a.call(4, "inbox")
        self.assertIn(mid, a.response(4)["result"]["content"][0]["text"])
        self.call(a, 5, "accept", message_id=mid)
        self.assertEqual(self.call(b, 4, "claim", **opts)["status"], "conflict")
        self.call(a, 6, "release", claim_id=cid)
        self.assertEqual(self.call(b, 5, "claim", **opts)["status"], "claimed")

    def test_stale_holder_and_reused_alias(self):
        """A new owner of the same alias cannot inherit a claim or a request intended for its predecessor."""
        with self.peer("worker", "old") as old:
            cid = self.call(old, 2, "claim", paths=["lib/x.py"])["claim_id"]
        new = self.peer("worker", "new")
        result = self.call(new, 2, "claim", paths=["lib"], if_clear=True)
        self.assertEqual(result.get("status"), "conflict")
        hit = result["conflicts"][0]
        self.assertEqual((hit["claim_id"], hit["state"], hit["mine"], hit["request_to"]), (cid, "stale", False, None))
        self.assertEqual(self.cli("release", cid).returncode, 0)
        self.assertEqual(self.call(new, 3, "claim", paths=["lib"], if_clear=True)["status"], "claimed")

    def test_component_boundaries_and_retry(self):
        """Path components decide overlap. A retry identifies one's existing claim, without duplicating it."""
        a = self.peer()
        options = dict(paths=["src/./app", "docs/old/../guide"], if_clear=True)
        first = self.call(a, 2, "claim", **options)
        self.assertEqual(first.get("status"), "claimed")
        self.assertEqual(self.call(a, 3, "claim", paths=["src/apple", "docs/guide2"], if_clear=True)["status"], "claimed")
        retry = self.call(a, 4, "claim", paths=["docs/guide/file", "src/app"], if_clear=True)
        self.assertEqual(retry["status"], "conflict")
        self.assertEqual(len(retry["conflicts"]), 1)
        self.assertTrue(retry["conflicts"][0]["mine"])
        self.assertIsNone(retry["conflicts"][0]["request_to"])
        self.assertEqual(retry["conflicts"][0]["claim_id"], first["claim_id"])
        self.assertEqual(len(self.call(a, 5, "claim", paths=["."], if_clear=True)["conflicts"]), 2)
        self.assertIn("claim_id", self.call(a, 6, "claim", paths=["src/app"]))
        self.assertEqual(len(self.call(a, 7, "claims")["claims"]), 3)

    def test_bad_options(self):
        """Malformed guards and paths escaping the project must fail without creating claims."""
        a = self.peer()
        for rid, (guard, path) in enumerate(((0, "x"), ("false", "x"), (None, "x"), (True, "../x"),
                                             (True, "dir/../../x"), (True, "/outside"), (True, "x\0y")), 2):
            with self.subTest(guard=guard, path=path):
                a.call(rid, "claim", paths=[path], if_clear=guard)
                self.assertTrue(a.response(rid)["result"].get("isError"))
        self.assertEqual(self.call(a, 20, "claims")["claims"], [])

    def test_human_check(self):
        """A read-only check explains overlaps without offering mail, touching claims or leaking unrelated paths."""
        self.assertEqual(self.cli("check").returncode, 2)
        empty = self.cli("check", "src")
        self.assertEqual(empty.returncode, 2)
        self.assertIn("unavailable", empty.stderr)
        self.assertFalse(self.state.exists())
        peer = self.peer()
        cid = self.call(peer, 2, "claim", paths=["src/a.py", "PRIVATE_OTHER"])["claim_id"]
        mid = self.call(peer, 3, "send", to="human", subject="PRIVATE_SUBJECT", body="PRIVATE_BODY")["message_id"]
        before = {p: p.stat().st_mtime_ns for p in self.state.rglob("*")}
        hit = self.cli("check", "src", "docs")
        self.assertEqual(hit.returncode, 1, hit.stderr)
        for part in (cid, "acceptance", "held", "src/a.py"):
            self.assertIn(part, hit.stdout)
        self.assertNotIn("PRIVATE", hit.stdout)
        clear = self.cli("check", "src/ab.py")
        self.assertEqual(clear.returncode, 0)
        self.assertIn("No overlapping", clear.stdout)
        self.assertEqual(self.cli("check", "../elsewhere").returncode, 2)
        self.assertEqual(before, {p: p.stat().st_mtime_ns for p in self.state.rglob("*")})
        self.assertEqual(json.loads(self.cli("status", mid).stdout)["state"], "queued")

    def test_unreadable_claims(self):
        """An uncomparable old claim must never produce a false all-clear."""
        a = self.peer()
        cid = self.call(a, 2, "claim", paths=["x"])["claim_id"]
        store = resolve_store(str(self.project), str(self.state))
        path = self.state / "agentdm" / store.project_key / "claims" / (cid + ".json")
        data = json.loads(path.read_text())
        data["paths"] = [123]
        path.write_text(json.dumps(data))
        a.call(3, "claim", paths=["z"], if_clear=True)
        self.assertTrue(a.response(3)["result"].get("isError"))
        result = self.cli("check", "z")
        self.assertEqual(result.returncode, 2)
        self.assertIn(cid, result.stderr)
        self.assertEqual(self.cli("release", cid).returncode, 0)
        self.assertEqual(self.cli("check", "z").returncode, 0)

    def test_live_reclaim(self):
        """A superseded process can still hold a claim, but its former name belongs to another peer."""
        old = self.peer("worker", "old")
        cid = self.call(old, 2, "claim", paths=["src/x"])["claim_id"]
        self.env["AGENTDM_RECLAIM_TOKEN"] = self.call(old, 3, "whoami")["reclaim_token"]
        new = self.peer("worker", "new")
        self.env.pop("AGENTDM_RECLAIM_TOKEN")
        result = self.call(new, 2, "claim", paths=["src/x"], if_clear=True)
        self.assertEqual(result.get("status"), "conflict")
        hit = result["conflicts"][0]
        self.assertEqual((hit["claim_id"], hit["state"], hit["mine"], hit["request_to"]), (cid, "held", False, None))

    def test_discovery_and_compatibility(self):
        """Clients can discover the guard, while old clients still get the original advisory result."""
        peer = self.peer()
        peer.send({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
        tools = peer.response(2)["result"]["tools"]
        schema = next(t for t in tools if t["name"] == "claim")["inputSchema"]
        self.assertNotIn("if_clear", schema["required"])
        self.assertIs(schema["properties"]["if_clear"]["default"], False)
        for rid, options, added in ((3, {}, set()), (4, {"if_clear": False}, {"overlaps"})):
            result = self.call(peer, rid, "claim", paths=["src/x"], **options)
            self.assertEqual(set(result), {"claim_id", "awareness"} | added)
        self.assertEqual(len(self.call(peer, 5, "claims")["claims"]), 2)

    def hand_over(self, holder, peer, *, outcome="accept"):
        """The holder claims two files, answers the peer's request about them, then releases."""
        cid = self.call(holder, 2, "claim", paths=["lib/a.py", "lib/b.py"], if_clear=True)["claim_id"]
        mid = self.call(peer, 2, "send", to="alpha", kind="claim", about_claim=cid, subject="Next", body="After you?")["message_id"]
        holder.call(3, "inbox"); holder.response(3)
        self.call(holder, 4, outcome, message_id=mid)
        self.call(holder, 5, "release", claim_id=cid)
        return mid

    def test_retaking_promised_paths_names_the_waiting_peer(self):
        """Given an accepted request and a release, when the holder claims again first, then the reply names who was promised."""
        a, b = self.peer("alpha", "a"), self.peer("beta", "b")
        mid = self.hand_over(a, b)
        expected = [{"alias": "beta", "message_id": mid, "paths": ["lib/a.py"]}]
        for rid, guard in ((6, True), (8, False)):
            with self.subTest(if_clear=guard):
                result = self.call(a, rid, "claim", paths=["lib/a.py", "other.txt"], if_clear=guard)
                self.assertTrue(result["claim_id"])
                self.assertEqual(result.get("promised"), expected)
                self.call(a, rid + 1, "release", claim_id=result["claim_id"])
        self.assertNotIn("promised", self.call(a, 10, "claim", paths=["other.txt"], if_clear=True))
        self.assertNotIn("promised", self.call(b, 3, "claim", paths=["lib/b.py"], if_clear=True))

    def assert_no_promise(self, a):
        result = self.call(a, 6, "claim", paths=["lib"], if_clear=True)
        self.assertEqual(result["status"], "claimed")
        self.assertNotIn("promised", result)

    def test_a_promise_ends_when_kept(self):
        a, b = self.peer("alpha", "a"), self.peer("beta", "b")
        self.hand_over(a, b, outcome="accept")
        cid = self.call(b, 3, "claim", paths=["lib"], if_clear=True)["claim_id"]
        self.call(b, 4, "release", claim_id=cid)
        self.assert_no_promise(a)

    def test_a_promise_ends_when_declined(self):
        a, b = self.peer("alpha", "a"), self.peer("beta", "b")
        self.hand_over(a, b, outcome="decline")
        self.assert_no_promise(a)

    def test_a_promise_ends_when_abandoned(self):
        a, b = self.peer("alpha", "a"), self.peer("beta", "b")
        self.hand_over(a, b, outcome="accept")
        b.close()
        self.assert_no_promise(a)
