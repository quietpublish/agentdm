"""The host record carries an explicit, order-independent succession link for in-process
/resume and /clear, written from SessionEnd's documented reason. Drives the real store and hook."""
import importlib.util, inspect, io, json, os, subprocess, sys, tempfile, unittest
from unittest import mock
from acceptance_support import isolated_environment

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
PY = sys.executable
P = 424242


class Base(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="agentdm-succ-")
        self.addCleanup(self.temporary.cleanup)
        self.state = os.path.join(self.temporary.name, "state")
        self.repo = os.path.join(self.temporary.name, "repo")
        os.makedirs(self.repo)
        env = isolated_environment(None, ROOT)
        subprocess.run(["git", "init", "-q"], cwd=self.repo, env=env, check=True)
        subprocess.run(["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-q", "--allow-empty",
                        "-m", "i"], cwd=self.repo, env=env, check=True)
        from agentdm.store import resolve_store
        self.store = resolve_store(self.repo, state_home=self.state)

    def start(self, sid, kind, pid=P):
        self.store.host_bind(pid, sid, source=f"hook:SessionStart:{kind}", clears_others=(kind == "clear"))

    def end(self, sid, reason, pid=P):
        from agentdm.store import Store
        self.assertIn("reason", inspect.signature(Store.host_bind).parameters)
        self.store.host_bind(pid, sid, source="hook:SessionEnd", ended=True, reason=reason)

    def rec(self, sid, pid=P):
        return self.store.host_binding(pid)["sessions"][sid]


class EndReasonAndLinks(Base):
    def test_sc1_end_records_its_reason_next_to_ended_at(self):
        self.start("A", "startup")
        self.end("A", "resume")
        r = self.rec("A")
        self.assertIsNotNone(r["ended_at"])
        self.assertEqual(r.get("end_reason"), "resume")

    def test_sc2_resume_end_then_start_links(self):
        self.start("A", "startup")
        self.end("A", "resume")
        self.start("B", "resume")
        self.assertEqual(self.rec("A").get("ended_source"), "resumed-by:B")

    def test_sc3_resume_start_then_end_links(self):
        self.start("A", "startup")
        self.start("B", "resume")
        self.end("A", "resume")
        self.assertEqual(self.rec("A").get("ended_source"), "resumed-by:B")
        self.assertIsNone(self.rec("B")["ended_at"])

    def test_sc4_clear_links_in_both_orders_and_a_later_end_keeps_it(self):
        self.start("A", "startup")
        self.end("A", "clear")
        self.start("B", "clear")
        self.assertEqual(self.rec("A").get("ended_source"), "cleared-by:B")
        self.start("C", "startup", pid=P + 1)
        self.start("D", "clear", pid=P + 1)
        self.end("C", "clear", pid=P + 1)                      # the end lands after the start
        self.assertEqual(self.rec("C", P + 1).get("ended_source"), "cleared-by:D")
        self.assertEqual(self.rec("C", P + 1).get("end_reason"), "clear")
        self.end("A", "clear")                                  # a repeated end does not erase the link
        self.assertEqual(self.rec("A").get("ended_source"), "cleared-by:B")

    def test_sc5_no_link_for_other_reasons_other_pids_or_ambiguity(self):
        self.start("A", "startup")
        self.end("A", "prompt_input_exit")
        self.start("B", "resume")
        self.assertFalse((self.rec("A").get("ended_source") or "").endswith(":B"))
        self.start("C", "startup", pid=P + 1)
        self.end("C", "resume", pid=P + 1)
        self.start("D", "resume", pid=P + 2)                    # a different host pid
        self.assertFalse((self.rec("C", P + 1).get("ended_source") or "").startswith("resumed-by"))
        self.start("E", "startup", pid=P + 3)
        self.end("E", "other", pid=P + 3)
        self.start("F", "fork", pid=P + 3)
        self.assertFalse((self.rec("E", P + 3).get("ended_source") or "").startswith(("resumed-by", "cleared-by")))
        for sid in ("G", "H"):                                  # two unlinked predecessors
            self.start(sid, "startup", pid=P + 4)
            self.end(sid, "resume", pid=P + 4)
        self.start("I", "resume", pid=P + 4)
        for sid in ("G", "H"):
            self.assertFalse((self.rec(sid, P + 4).get("ended_source") or "").startswith("resumed-by"))
        self.start("J", "startup", pid=P + 5)                   # two live candidate successors
        self.start("K", "resume", pid=P + 5)
        self.start("L", "resume", pid=P + 5)
        self.end("J", "resume", pid=P + 5)
        self.assertFalse((self.rec("J", P + 5).get("ended_source") or "").startswith("resumed-by"))


class Concurrency(Base):
    def test_sc6_concurrent_writers_for_one_pid_both_survive(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1])\n"
                "from agentdm.store import resolve_store\n"
                "s = resolve_store(sys.argv[2], state_home=sys.argv[3])\n"
                "if sys.argv[4] == 'end':\n"
                "    s.host_bind(int(sys.argv[5]), 'A', source='hook:SessionEnd', ended=True, reason='resume')\n"
                "else:\n"
                "    s.host_bind(int(sys.argv[5]), 'B', source='hook:SessionStart:resume')\n")
        for round_ in range(6):
            pid = P + 100 + round_
            self.start("A", "startup", pid=pid)
            procs = [subprocess.Popen([PY, "-c", code, ROOT, self.repo, self.state, mode, str(pid)],
                                      stderr=subprocess.PIPE, text=True) for mode in ("end", "start")]
            for p in procs:
                _, err = p.communicate(timeout=60)
                self.assertEqual(p.returncode, 0, err)
            sessions = self.store.host_binding(pid)["sessions"]
            self.assertEqual(sorted(sessions), ["A", "B"])
            self.assertEqual(sessions["A"].get("ended_source"), "resumed-by:B")


class HookPassesReason(Base):
    def test_hook_forwards_sessionend_reason_to_the_store(self):
        path = os.path.join(ROOT, "hooks", "agentdm-session-hook.py")
        spec = importlib.util.spec_from_file_location("agentdm_session_hook", path)
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        self.start("A", "startup", pid=P + 7)
        payload = json.dumps({"session_id": "A", "cwd": self.repo, "hook_event_name": "SessionEnd",
                              "reason": "resume"})
        env = {k: v for k, v in os.environ.items() if k not in hook.UNATTENDED_MARKERS}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(hook, "host_pid", return_value=P + 7), \
                mock.patch("agentdm.store.resolve_store", return_value=self.store), \
                mock.patch("sys.stdin", io.StringIO(payload)):
            self.assertEqual(hook.main(), 0)
        self.assertEqual(self.rec("A", P + 7).get("end_reason"), "resume")


if __name__ == "__main__":
    unittest.main()
