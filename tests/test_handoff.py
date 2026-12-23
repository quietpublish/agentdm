"""Two stdio sessions, separate Git checkpoints and real release receipts."""
import json
import subprocess
from acceptance_support import AcceptanceCase, StdioPeer
from agentdm.store import resolve_store


class GitHandoff(AcceptanceCase):
    def setUp(self):
        super().setUp()
        self.a = self.peer("editor", "one")
        self.b = self.peer("reviewer", "two")
        self.f = self.project / "src"
        self.f.mkdir()
        self.seq = 1

    def call(self, peer, name, **args):
        self.seq += 1
        peer.call(self.seq, name, **args)
        reply = peer.response(self.seq, timeout=5)
        self.assertFalse(reply["result"].get("isError"), reply)
        return StdioPeer.payload(reply)

    def git(self, *args):
        return subprocess.run(["git", "-c", "user.name=Fixture", "-c", "user.email=test@example.invalid",
                               *args], cwd=self.project, env=self.env, timeout=5, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit(self):
        self.git("add", ".")
        self.git("commit", "-qm", "PRIVATE_LOG")
        return self.git("rev-parse", "HEAD")

    def test_negotiated_edit(self):
        """A release reports the two commits and outstanding edits only within the original scope."""
        f = self.f / "guide"
        f.write_text("before")
        before = self.commit()
        f.write_text("already dirty")
        opts = dict(paths=["src/guide"], if_clear=True)
        cid = self.call(self.a, "claim", paths=["src/"], if_clear=True, track_changes=True)["claim_id"]
        conflict = self.call(self.b, "claim", **opts)["conflicts"][0]
        mid = self.call(self.b, "send", to=conflict["request_to"], kind="claim", about_claim=cid,
                        subject="Guide", body="Release after edits?")["message_id"]
        self.a.call(100, "inbox")
        self.assertIn(mid, self.a.response(100)["result"]["content"][0]["text"])
        self.call(self.a, "accept", message_id=mid)
        self.assertEqual(self.call(self.b, "wait", timeout_s=0, claim_id=cid)["status"], "timeout")
        f.write_text("PRIVATE_CONTENT")
        (self.project / "PRIVATE_OTHER").write_text("other")
        self.commit()
        (self.f / "new\nname").write_text("more")
        after = self.commit()
        (self.f / "scratch").write_text("pending")
        self.call(self.a, "release", claim_id=cid)
        (self.f / "PRIVATE_LATER").write_text("after release")
        self.assertEqual(self.cli("release", cid).returncode, 0)
        result = self.call(self.b, "wait", timeout_s=0, claim_id=cid)
        self.assertEqual(result["status"], "released")
        self.assertIn("changes", result["claim"])
        changes = result["claim"]["changes"]
        self.assertEqual(changes["status"], "ok")
        self.assertEqual((changes["base"], changes["head"], changes["commits_ahead"]), (before, after, 2))
        self.assertEqual(changes["dirty_before"], [[" M", "src/guide"]])
        self.assertEqual(changes["dirty_after"], [["??", "src/scratch"]])
        self.assertEqual(changes["committed"], [["M", "src/guide"], ["A", "src/new\nname"]])
        self.assertNotIn("PRIVATE", json.dumps(result))
        self.assertNotEqual(result["claim"]["released"]["by"], "human")
        self.assertEqual(self.call(self.b, "claim", **opts)["status"], "claimed")

    def test_literal_paths(self):
        """Literal wildcard, deleted path, staged edit and a rewritten HEAD with no forward count."""
        (self.f / "*").write_text("old")
        (self.f / "extra").write_text("unrelated")
        base = self.commit()
        (self.f / "*").unlink()
        self.commit()
        (self.f / "*").write_text("an existing file keeps its literal name")
        cid = self.call(self.a, "claim", paths=["src/*"], track_changes=True)["claim_id"]
        (self.f / "*").unlink()
        self.git("checkout", "--detach", base)
        for name in ("*", "extra"):
            (self.f / name).write_text("new")
        self.git("add", ".")
        self.call(self.a, "release", claim_id=cid)
        done = self.call(self.b, "wait", claim_id=cid, timeout_s=0)["claim"]
        self.assertIn("changes", done)
        self.assertIsNone(done["changes"]["commits_ahead"])
        self.assertEqual(done["changes"]["committed"], [["A", "src/*"]])
        self.assertEqual(done["changes"]["dirty_after"], [["M ", "src/*"]])

    def test_wrong_worktree(self):
        """A human releasing from another linked worktree cannot supply the holder's Git snapshot."""
        (self.f / "file").write_text("test")
        self.commit()
        cid = self.call(self.a, "claim", paths=["."], track_changes=True)["claim_id"]
        other = self.scratch / "other"
        self.git("worktree", "add", "--detach", str(other))
        resolve_store(str(other), str(self.state)).release(cid, by_human=True)
        result = self.call(self.b, "wait", timeout_s=0, claim_id=cid)
        self.assertEqual(result["status"], "released")
        self.assertEqual(result["claim"].get("changes", {}).get("status"), "unavailable")

    def test_no_head_and_default(self):
        """An unborn HEAD degrades only the summary. Default claims expose no Git metadata."""
        for opts in ({}, {"track_changes": True}):
            cid = self.call(self.a, "claim", paths=["src"], **opts)["claim_id"]
            self.call(self.a, "release", claim_id=cid)
            result = self.call(self.b, "wait", timeout_s=0, claim_id=cid)
            self.assertEqual(result["status"], "released")
            if opts:
                self.assertEqual(result["claim"].get("changes", {}).get("status"), "unavailable")
            else:
                self.assertNotIn("changes", result["claim"])

    def test_configured_filter(self):
        """Optional observation never needs the checkout's external clean program."""
        (self.f / "guide").write_text("original")
        self.commit()
        (self.project / ".gitattributes").write_text("src/guide filter=fixture\n")
        self.git("config", "filter.fixture.clean", "touch FILTER_RAN && cat")
        (self.f / "guide").write_text("modified")
        cid = self.call(self.a, "claim", paths=["src"], track_changes=True)["claim_id"]
        self.call(self.a, "release", claim_id=cid)
        self.assertFalse((self.project / "FILTER_RAN").exists())

    def test_bounded(self):
        (self.f / "guide").write_text("base")
        self.commit()
        cid = self.call(self.a, "claim", paths=["src"], track_changes=True)["claim_id"]
        for i in range(51):
            (self.f / str(i)).write_text("pending")
        self.call(self.a, "release", claim_id=cid)
        done = self.call(self.b, "wait", claim_id=cid, timeout_s=0)["claim"]
        self.assertTrue(done["changes"]["truncated"])
        self.assertEqual(len(done["changes"]["dirty_after"]), 50)
        self.assertNotIn("changes", self.call(self.b, "claims", all=True)["claims"][0])

    def test_invalid(self):
        for rid, opts in enumerate((dict(track_changes=1, paths=["src"]),
                                    dict(track_changes=True, paths=["../outside"])), 2):
            self.a.call(rid, "claim", **opts)
            self.assertTrue(self.a.response(rid)["result"].get("isError"))
        self.assertEqual(self.call(self.b, "claims")["claims"], [])
