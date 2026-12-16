"""Codex turn metadata is fallback evidence for a single transport."""
import json
from pathlib import Path

from acceptance_support import AcceptanceCase
from agentdm.awareness import unread_for_session
from agentdm.server import Server

A = "11111111-1111-4111-8111-111111111111"
B = "22222222-2222-4222-8222-222222222222"


def meta(tid):
    return {"threadId": tid, "x-codex-turn-metadata": {"thread_id": tid, "turn_id": "PRIVATE_TURN"}}


class CodexBinding(AcceptanceCase):
    def server(self, family="codex", **env):
        self.responses = []
        self.s = Server(dict(self.env, AGENTDM_PROJECT_DIR=str(self.project),
                             AGENTDM_FAMILY=family, AGENTDM_ALIAS="reviewer", **env),
                        send=self.responses.append)
        self.addCleanup(self.s.hold.close)
        self.store = self.s.store

    def request(self, metadata, name="whoami", **args):
        self.s.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call",
                                      "params": {"name": name, "arguments": args, "_meta": metadata}}))
        result = self.responses.pop()["result"]
        self.assertFalse(result.get("isError"))
        return json.loads(result["content"][0]["text"])

    def test_first_call(self):
        self.server()
        self.assertEqual(self.store.presence_state(self.s.inc), "transport-only")
        roster = self.request(meta(A), "who")["roster"]
        self.assertEqual(roster[-1]["presence"], "online")
        self.assertEqual(unread_for_session(self.store, A)["alias"], "reviewer")
        path = Path(self.store.path, "bindings", self.s.inc + ".json")
        self.assertNotIn("PRIVATE_TURN", path.read_text())
        stamp = path.stat().st_mtime_ns
        self.assertEqual(self.request(meta(A))["session_binding"]["session_id"], A)
        self.assertEqual(path.stat().st_mtime_ns, stamp)
        self.assertEqual(self.request(meta(A), "register", alias="editor")["presence"], "online")

    def test_ambiguous(self):
        self.server()
        self.assertEqual(self.request(meta(A))["presence"], "online")
        for tid in (B, A, B):
            result = self.request(meta(tid))
            self.assertEqual(result["presence"], "transport-only")
            self.assertEqual(result["session_binding"]["ambiguous"], [A, B])
            self.assertEqual(unread_for_session(self.store, tid)["status"], "unavailable")
        self.assertEqual(self.request(meta(B), "register", alias="other")["presence"], "transport-only")

    def test_untrusted_input(self):
        self.server()
        for invalid in (None, [], {}, {"threadId": A}, meta(23), meta("bad"), meta(""),
                        {"threadId": A, "x-codex-turn-metadata": {"thread_id": B}}):
            self.assertEqual(self.request(invalid)["presence"], "transport-only")
        self.assertEqual(self.request({}, _meta=meta(A))["presence"], "transport-only")
        self.s.handle_line(json.dumps({"jsonrpc": "2.0", "method": "tools/call",
                                      "params": {"name": "who", "_meta": meta(A)}}))
        self.assertEqual(self.store.presence_state(self.s.inc), "transport-only")

    def test_other_family(self):
        self.server("other")
        self.assertEqual(self.request(meta(A))["presence"], "transport-only")

    def test_explicit_identity(self):
        self.server(AGENTDM_SESSION_ID="pinned")
        self.assertEqual(self.request(meta(A))["session_binding"]["session_id"], "pinned")

    def test_hook_evidence(self):
        self.server()
        self.assertEqual(self.request(meta(A))["presence"], "online")
        self.store.host_bind(self.s.ppid, A, source="hook:SessionStart:startup")
        self.assertEqual(self.request(meta(A))["presence"], "online")
        self.store.host_bind(self.s.ppid, A, source="hook:SessionEnd", ended=True)
        self.assertEqual(self.request(meta(A))["presence"], "transport-only")
        self.assertEqual(self.request(meta(A))["session_binding"]["ended"], [A])
