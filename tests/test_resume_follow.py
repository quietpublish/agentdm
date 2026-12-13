"""Store.binding() follows a recorded resume link (`resumed-by:`) exactly as it follows
`cleared-by:`, so an env-bound transport whose session was left by an in-process /resume resolves to
the live successor. Every other shape stays fail-closed (DM-04, DM-05)."""
import importlib.util, io, json, os, subprocess, sys, unittest
from unittest import mock

from test_failures import Base as FailuresBase, PY, ROOT

PID = os.getpid()                                   # the holder's ppid is this test process
UNAVAILABLE = "agentdm: inbox unavailable for this session."


class ResumeFollow(FailuresBase):
    def start(self, sid, kind, pid=PID):
        self.store.host_bind(pid, sid, source=f"hook:SessionStart:{kind}", clears_others=(kind == "clear"))

    def end(self, sid, reason, pid=PID):
        self.store.host_bind(pid, sid, source="hook:SessionEnd", ended=True, reason=reason)

    def binding(self, reg):
        return self.store.binding(reg["incarnation_id"])

    def test_sc1_resume_link_moves_binding_presence_and_prompt_lookup_to_b(self):
        from agentdm.awareness import unread_for_session
        p, reg = self.holder("rs", session="A")
        self.start("A", "startup")
        self.end("A", "resume")
        self.start("B", "resume")
        self.assertEqual(self.store.host_binding(PID)["sessions"]["A"]["ended_source"], "resumed-by:B")
        self.assertEqual(self.binding(reg)["session_id"], "B")
        self.assertEqual(self.presence_of("rs")["presence"], "online")
        r = unread_for_session(self.store, "B")
        self.assertEqual(r["status"], "ok")
        self.assertEqual(r["alias"], "rs")

    def test_sc2_chain_of_resume_and_clear_resolves_to_the_live_head(self):
        p, reg = self.holder("chain", session="A")
        self.start("A", "startup")
        self.end("A", "resume")
        self.start("B", "resume")
        self.end("B", "clear")
        self.start("C", "clear")
        self.assertEqual(self.binding(reg)["session_id"], "C")

    def test_sc3_other_shapes_are_unchanged(self):
        # own session ended for another reason / no link: ended, not re-homed
        p, reg = self.holder("plain", session="A")
        self.start("A", "startup")
        self.end("A", "prompt_input_exit")
        self.start("B", "resume")
        b = self.binding(reg)
        self.assertIsNone(b["session_id"])
        self.assertEqual(b["ended"], ["A"])
        self.assertEqual(self.presence_of("plain")["presence"], "transport-only")

    def test_sc3_a_link_in_another_host_pid_is_not_followed(self):
        p, reg = self.holder("elsewhere", session="A")
        self.start("A", "startup")
        self.end("A", "resume")
        self.start("B", "resume", pid=PID + 1)                   # a different host pid: no link
        b = self.binding(reg)
        self.assertIsNone(b["session_id"])
        self.assertEqual(self.presence_of("elsewhere")["presence"], "transport-only")

    def test_sc3_no_identity_transport_never_adopts_through_a_resume_link(self):
        p, reg = self.holder("anon")                              # no env session of its own
        self.start("A", "startup")
        self.end("A", "resume")
        self.start("B", "resume")
        b = self.binding(reg)
        self.assertIsNone(b["session_id"])                        # DM-05: not re-homed by a resume link
        self.assertEqual(self.presence_of("anon")["presence"], "transport-only")

    def test_sc3_legacy_record_without_a_link_stays_ended(self):
        p, reg = self.holder("legacy", session="A")
        path = self.store._p("bindings", "host", f"{PID}.json")
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:                                # written before succession links: no end_reason, no link
            json.dump({"sessions": {
                "A": {"source": "hook:SessionStart", "bound_at": "t", "ended_at": "t", "ended_source": "hook:SessionEnd"},
                "B": {"source": "hook:SessionStart", "bound_at": "t", "ended_at": None}}}, f)
        b = self.binding(reg)
        self.assertIsNone(b["session_id"])
        self.assertEqual(b["ended"], ["A"])

    def _session_hook(self, event, session, **extra):
        path = os.path.join(ROOT, "hooks", "agentdm-session-hook.py")
        spec = importlib.util.spec_from_file_location("agentdm_session_hook_rf", path)
        hook = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(hook)
        payload = json.dumps({"session_id": session, "cwd": self.repo, "hook_event_name": event, **extra})
        env = {k: v for k, v in os.environ.items() if k not in hook.UNATTENDED_MARKERS}
        with mock.patch.dict(os.environ, env, clear=True), mock.patch.object(hook, "host_pid", return_value=PID), \
                mock.patch("agentdm.store.resolve_store", return_value=self.store), \
                mock.patch("sys.stdin", io.StringIO(payload)):
            self.assertEqual(hook.main(), 0)

    def _prompt_line(self, session):
        env = dict(self.env)
        out = subprocess.run([PY, os.path.join(ROOT, "hooks", "agentdm-prompt-hook.py")],
                             input=json.dumps({"session_id": session, "cwd": self.repo}),
                             env=env, capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        return out.stdout.strip()

    def _run_sc4(self, resume_end_first):
        p, reg = self.holder("hk", session="A")
        self._session_hook("SessionStart", "A", source="startup")
        if resume_end_first:
            self._session_hook("SessionEnd", "A", reason="resume")
            self._session_hook("SessionStart", "B", source="resume")
        else:
            self._session_hook("SessionStart", "B", source="resume")
            self._session_hook("SessionEnd", "A", reason="resume")
        self.assertNotEqual(self._prompt_line("B"), UNAVAILABLE)

    def test_sc4_real_hooks_end_then_start(self):
        self._run_sc4(True)

    def test_sc4_real_hooks_start_then_end(self):
        self._run_sc4(False)


if __name__ == "__main__":
    unittest.main()
