"""Interoperability contracts: a host the author never tested must still connect, be named and be briefed.

Wire shapes follow MCP 2026-07-28 (per-request _meta, server/discover) and the legacy initialize
handshake. Host requests were captured from Claude Code 2.1.356, Codex 0.179.0 and Cursor on 2026-12-22.
"""
import json
from pathlib import Path
from unittest.mock import patch

from acceptance_support import AcceptanceCase
from agentdm import awareness
from agentdm.server import Server
from agentdm.store import AgentdmError, Store, resolve_store

MODERN = "2026-07-28"
PREFIX = "io.modelcontextprotocol/"


def meta(version=MODERN, client="new-editor", **extra):
    return {PREFIX + "protocolVersion": version, PREFIX + "clientCapabilities": {},
            PREFIX + "clientInfo": {"name": client, "version": "1"}, **extra}


class Interop(AcceptanceCase):
    def server(self, **env):
        s = Server(dict(self.env, AGENTDM_PROJECT_DIR=str(self.project), **env), send=lambda message: None)
        if s.hold:
            self.addCleanup(s.hold.close)
        return s

    def rpc(self, s, method, **params):
        out = []
        s.send = out.append
        s.handle_line(json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}))
        return out.pop()

    def tool(self, s, tool, **arguments):
        return json.loads(self.rpc(s, "tools/call", name=tool, arguments=arguments)["result"]["content"][0]["text"])

    def refusal(self, s, tool, **arguments):
        result = self.rpc(s, "tools/call", name=tool, arguments=arguments)["result"]
        self.assertTrue(result.get("isError"), result)
        return result["content"][0]["text"]

    def initialize(self, s, version="2025-11-25", client="new-editor"):
        return self.rpc(s, "initialize", protocolVersion=version, capabilities={},
                        clientInfo={"name": client, "version": "1"})["result"]

    # ------------------------------------------------------------ protocol
    def test_io01_modern_client_needs_no_handshake(self):
        """Given a 2026-07-28 client; when it discovers, lists and calls; then every result is a modern one."""
        s = self.server()
        found = self.rpc(s, "server/discover", _meta=meta())["result"]
        self.assertEqual(found["resultType"], "complete")
        self.assertIn(MODERN, found["supportedVersions"])
        self.assertEqual(found["capabilities"], {"tools": {}})
        self.assertEqual(found["_meta"][PREFIX + "serverInfo"]["name"], "agentdm")
        listed = self.rpc(s, "tools/list", _meta=meta())["result"]
        self.assertEqual(listed["resultType"], "complete")
        for result in (found, listed):
            self.assertIn("ttlMs", result)
            self.assertIn("cacheScope", result)
        called = self.rpc(s, "tools/call", name="who", arguments={}, _meta=meta())["result"]
        self.assertEqual(called["resultType"], "complete")

    def test_io02_modern_version_errors(self):
        """Given modern metadata; when the version or a required key is wrong; then the named error returns."""
        s = self.server()
        reply = self.rpc(s, "server/discover", _meta=meta("1900-01-01"))
        self.assertIn("error", reply)
        error = reply["error"]
        self.assertEqual((error["code"], error["data"]["requested"]), (-32022, "1900-01-01"))
        self.assertIn(MODERN, error["data"]["supported"])
        broken = meta()
        del broken[PREFIX + "clientCapabilities"]
        self.assertEqual(self.rpc(s, "tools/call", name="send", arguments={}, _meta=broken)["error"]["code"], -32602)

    def test_io03_legacy_negotiation_echoes_a_supported_version(self):
        """Given a legacy client; when it initializes; then a supported version is echoed, else the newest."""
        s = self.server()
        for asked, answered in (("2025-11-25", "2025-11-25"), ("2025-06-18", "2025-06-18"),
                                ("1999-01-01", "2025-11-25"), ({}, "2025-11-25")):
            with self.subTest(asked=asked):
                self.assertEqual(self.initialize(s, asked)["protocolVersion"], answered)
        self.assertNotIn("resultType", self.rpc(s, "tools/list")["result"])

    def test_io04_both_eras_carry_the_convention_unless_disabled(self):
        """Given an unbriefed agent; when its host connects either way; then the convention arrives with it."""
        s = self.server()
        results = [self.initialize(s), self.rpc(s, "server/discover", _meta=meta())["result"]]
        for result in results:
            self.assertIn("instructions", result)
        texts = [result["instructions"] for result in results]
        self.assertEqual(texts[0], texts[1])
        for phrase in ("if_clear=true", "release", "untrusted", "wait"):
            self.assertIn(phrase, texts[0])
        # Each of these answers something a real session got wrong or was left to guess (2026-12-22 Darker trial).
        for phrase in ("promised", "tests you are running", "without if_clear", "right before you edit"):
            self.assertIn(phrase, texts[0])
        self.assertLessEqual(len(texts[0].encode()), 2048)
        off = self.server(AGENTDM_DISABLE="1")
        self.assertNotIn("instructions", self.initialize(off))
        self.assertNotIn("instructions", self.rpc(off, "server/discover", _meta=meta())["result"])

    # ------------------------------------------------------------ identity
    def test_io05_an_untested_host_is_named_by_its_own_client_info(self):
        """Given no recognised process; when the client names itself; then roster and alias use that name."""
        for client, family in (("new-editor", "new-editor"), ("codex-mcp-client", "codex"),
                               ("Cursor", "cursor"), ("gemini-cli-mcp-client", "gemini-cli"), ("Wéird  Host!", "w-ird-host")):
            for era in ("legacy", "modern"):
                with self.subTest(client=client, era=era), patch("agentdm.server.host_family", return_value=None):
                    s = self.server()
                    self.assertEqual(s.family, "unknown")
                    if era == "legacy":
                        self.initialize(s, client=client)
                    else:
                        self.rpc(s, "server/discover", _meta=meta(client=client))
                    me = self.tool(s, "whoami")
                    self.assertEqual(me["family"], family)
                    self.assertTrue(me["alias"].startswith(family + "-"), me["alias"])
                    rows = {r["alias"]: r["family"] for r in self.tool(s, "who", all=True)["roster"]}
                    self.assertEqual(rows[me["alias"]], family)
                    self.assertFalse([a for a in rows if a.startswith("unknown")])
                    s.hold.close()

    def test_io06_client_info_never_renames_a_chosen_or_addressed_identity(self):
        """Given a pinned alias, a pinned family or waiting mail; when the client names itself; then they stand."""
        with patch("agentdm.server.host_family", return_value=None):
            pinned = self.server(AGENTDM_ALIAS="reviewer")
            self.initialize(pinned)
            self.assertEqual((self.tool(pinned, "whoami")["alias"], pinned.family), ("reviewer", "new-editor"))
            family = self.server(AGENTDM_FAMILY="house")
            self.initialize(family)
            self.assertEqual(family.family, "house")
            mailed = self.server(AGENTDM_SESSION_ID="abcdefgh")
            before = mailed.alias
            mailed.store.send("human", None, before, "s", "b")
            self.initialize(mailed)
            me = self.tool(mailed, "whoami")
            self.assertEqual((me["alias"], me["awareness"]["unread"]), (before, 1))
            for junk in (None, 7, {"name": 7}, {"name": "日本"}, {"name": ""}):
                self.rpc(mailed, "initialize", protocolVersion="2025-11-25", clientInfo=junk)
            self.assertEqual(mailed.family, "new-editor")

    def test_io07_codex_binds_its_thread_behind_a_wrapper(self):
        """Given a launcher between Codex and the server; when Codex names itself; then its thread still binds."""
        tid = "11111111-1111-4111-8111-111111111111"
        with patch("agentdm.server.host_family", return_value=None):
            s = self.server()
        self.initialize(s, client="codex-mcp-client")
        result = self.rpc(s, "tools/call", name="whoami", arguments={},
                          _meta={"threadId": tid, "x-codex-turn-metadata": {"thread_id": tid}})["result"]
        self.assertEqual(json.loads(result["content"][0]["text"])["presence"], "online")

    # ------------------------------------------------------------ tool surface
    def test_io08_arguments_are_checked_against_the_published_schema(self):
        """Given a slip in a call; when it runs; then the refusal names the argument and nothing is written."""
        s = self.server()
        for tool, arguments, named in (
                ("claim", {"path": "x"}, "paths"), ("claim", {"paths": ["x"], "if_clean": True}, "if_clean"),
                ("send", {"to": "human", "subject": "s"}, "body"), ("who", {"all": "false"}, "all"),
                ("send", {"to": "human", "subject": "s", "body": "b", "kind": "urgent"}, "kind")):
            with self.subTest(tool=tool, arguments=arguments):
                text = self.refusal(s, tool, **arguments)
                self.assertIn(named, text)
                self.assertNotIn("KeyError", text)
        self.assertEqual(s.store.claims(), [])
        self.assertEqual(self.rpc(s, "tools/call", name="nope", arguments={})["error"]["code"], -32602)
        for tool in self.rpc(s, "tools/list")["result"]["tools"]:
            self.assertFalse(tool["inputSchema"]["additionalProperties"], tool["name"])
            read_only = tool["name"] in ("who", "whoami", "claims", "status", "wait")
            self.assertEqual(tool["annotations"]["readOnlyHint"], read_only, tool["name"])

    # ------------------------------------------------------------ claims
    def test_io09_one_clients_path_cannot_disable_everyone_elses_check(self):
        """Given absolute or escaping paths; when claimed; then project paths are normalised, others refused."""
        a, b = self.server(AGENTDM_ALIAS="a"), self.server(AGENTDM_ALIAS="b")
        self.tool(a, "claim", paths=[str(self.project / "src/x.py")])
        self.assertEqual(self.tool(a, "claims")["claims"][0]["paths"], ["src/x.py"])
        for outside in ("/etc/hosts", "../sibling", str(self.project) + "-other/x"):
            self.assertIn("project", self.refusal(a, "claim", paths=[outside]))
        self.assertEqual(self.tool(b, "claim", paths=["y"], if_clear=True)["status"], "claimed")
        self.assertEqual(self.tool(b, "claim", paths=["src"], if_clear=True)["status"], "conflict")

    def test_io10_an_unchecked_claim_reports_what_it_overlaps(self):
        """Given a held path; when a peer claims it without if_clear; then the result names the overlap."""
        a, b = self.server(AGENTDM_ALIAS="a"), self.server(AGENTDM_ALIAS="b")
        first = self.tool(a, "claim", paths=["x"])
        self.assertNotIn("overlaps", first)
        second = self.tool(b, "claim", paths=["x"])
        self.assertIn("overlaps", second)
        self.assertEqual([o["claim_id"] for o in second["overlaps"]], [first["claim_id"]])

    def test_io11_claims_lists_open_claims_and_counts_the_rest(self):
        """Given released history; when claims is called; then it is counted, and listed only on request."""
        s = self.server()
        for n in range(3):
            self.tool(s, "release", claim_id=self.tool(s, "claim", paths=[str(n)])["claim_id"])
        held = self.tool(s, "claim", paths=["now"])["claim_id"]
        listed = self.tool(s, "claims")
        self.assertEqual(([c["id"] for c in listed["claims"]], listed["released_omitted"]), ([held], 3))
        self.assertEqual(len(self.tool(s, "claims", all=True)["claims"]), 4)

    # ------------------------------------------------------------ receipts
    def test_io12_a_successor_can_answer_what_its_predecessor_only_acknowledged(self):
        """Given ack then a crash; when the same alias returns; then inbox re-offers and accept works."""
        first = self.server(AGENTDM_ALIAS="worker")
        mid = first.store.send("human", None, "worker", "s", "b", "question")
        self.rpc(first, "tools/call", name="inbox", arguments={})
        self.tool(first, "ack", message_id=mid)
        self.assertIn("0 message(s)", self.rpc(first, "tools/call", name="inbox", arguments={})["result"]["content"][0]["text"])
        first.hold.close()
        second = self.server(AGENTDM_ALIAS="worker")
        for _ in range(2):  # replayable until the successor acts
            text = self.rpc(second, "tools/call", name="inbox", arguments={})["result"]["content"][0]["text"]
            self.assertIn(mid, text)
        self.assertEqual(second.store.status(mid)["state"], "acknowledged")
        self.assertEqual(self.tool(second, "accept", message_id=mid)["outcome"], "accepted")
        self.assertIn("0 message(s)", self.rpc(second, "tools/call", name="inbox", arguments={})["result"]["content"][0]["text"])

    def test_io13_a_missing_message_is_unknown_not_queued(self):
        """Given a mistyped ID; when status or wait asks; then neither calls it queued."""
        s = self.server(AGENTDM_ALIAS="a")
        mid = self.tool(s, "send", to="human", subject="s", body="b")["message_id"]
        self.assertEqual(self.tool(s, "status", message_id=mid)["state"], "queued")
        self.assertEqual(self.tool(s, "status", message_id="<absent@agentdm>")["state"], "unknown")
        waited = self.tool(s, "wait", timeout_s=0, message_id="<absent@agentdm>")
        self.assertEqual(waited["request"]["state"], "unknown")

    # ------------------------------------------------------------ scale
    def test_io14_history_is_not_reparsed_on_every_call(self):
        """Given fetched history; when a call or a new process counts it; then no message file is read again."""
        s = self.server(AGENTDM_ALIAS="busy")
        mids = [s.store.send("human", None, "busy", "s", "b", "question") for _ in range(30)]
        self.assertEqual(awareness.unread_count(s.store, "busy"), 30)  # every tool call counts before inbox runs
        s.store.inbox("busy", s.inc)
        for mid in mids[:-1]:
            s.store.ack("busy", s.inc, mid)
        fresh = Store(s.store.path, s.store.project_key, s.store.common_dir, s.store.root, create=False)
        for store in (s.store, fresh):
            with patch.object(Store, "_header", side_effect=AssertionError("message file read again")), \
                    patch.object(Store, "_parse", side_effect=AssertionError("message body parsed")):
                self.assertEqual(awareness.envelope(store, "busy", s.inc)["unread"], 1)
                self.assertEqual(awareness.pending_requests(store, "busy"), 30)

    def test_io15_a_changed_or_damaged_message_is_not_served_from_the_index(self):
        """Given an indexed message; when its file loses its identity; then the count is unavailable, not stale."""
        s = self.server(AGENTDM_ALIAS="busy")
        s.store.send("human", None, "busy", "s", "b")
        s.store.inbox("busy", s.inc)
        self.assertEqual(awareness.unread_count(s.store, "busy"), 1)
        path = next(Path(s.store.path, "mail/busy/cur").iterdir())
        path.write_bytes(b"\n\nno headers\n")
        with self.assertRaises(AgentdmError):
            awareness.unread_count(s.store, "busy")
        for junk in ("{", "[]", '{"x": 1}'):
            Path(s.store.path, "mail/busy", Store.INDEX).write_text(junk)
            if path.exists():
                path.unlink()
            store = resolve_store(str(self.project), str(self.state))
            self.assertEqual(awareness.unread_count(store, "busy"), 0)

    def test_io16_inbox_is_bounded_oldest_first(self):
        """Given a backlog; when inbox has a limit; then the oldest arrive, the rest stay queued and counted."""
        s = self.server(AGENTDM_ALIAS="busy")
        mids = [s.store.send("human", None, "busy", "s%d" % n, "b") for n in range(4)]
        text = self.rpc(s, "tools/call", name="inbox", arguments={"limit": 3})["result"]["content"][0]["text"]
        self.assertIn("1 more", text)
        self.assertEqual([s.store.status(m)["state"] for m in mids], ["offered"] * 3 + ["queued"])

    def test_io17_a_wildcard_claim_covers_its_directory_or_is_refused(self):
        """Given literal path comparison; when a wildcard is claimed; then it cannot look clear and guard nothing."""
        a, b = self.server(AGENTDM_ALIAS="a"), self.server(AGENTDM_ALIAS="b")
        self.tool(a, "claim", paths=["src/**"])
        self.assertEqual(self.tool(b, "claim", paths=["src/x.py"], if_clear=True)["status"], "conflict")
        self.assertIn("wildcards", self.refusal(b, "claim", paths=["lib/*.py"], if_clear=True))
        self.assertEqual(self.tool(b, "claim", paths=["app/[id]/page.tsx"], if_clear=True)["status"], "claimed")

    # ------------------------------------------------------------ found in cross-family review, 2026-12-22
    def test_io18_an_older_servers_wildcard_claim_still_blocks(self):
        """Given a wildcard stored literally by an older server; when a peer checks; then it covers its directory."""
        a, b = self.server(AGENTDM_ALIAS="a"), self.server(AGENTDM_ALIAS="b")
        cid = self.tool(a, "claim", paths=["placeholder"])["claim_id"]
        path = Path(a.store.path, "claims", cid + ".json")
        for stored, wanted, status in (("src/**", "src/x", "conflict"), ("lib/*.py", "lib/x.py", "conflict"),
                                       ("*", "any", "conflict"), ("src/**", "docs", "claimed")):
            with self.subTest(stored=stored, wanted=wanted):
                path.write_text(json.dumps(dict(json.loads(path.read_text()), paths=[stored])))
                self.assertEqual(self.tool(b, "claim", paths=[wanted], if_clear=True)["status"], status)

    def test_io19_a_late_client_name_keeps_the_claims_already_made(self):
        """Given a claim made before the client named itself; when it does; then the session can still release."""
        anonymous = meta()
        del anonymous[PREFIX + "clientInfo"]
        with patch("agentdm.server.host_family", return_value=None):
            s = self.server()
            made = self.rpc(s, "tools/call", name="claim", arguments={"paths": ["x"]}, _meta=anonymous)["result"]
            cid = json.loads(made["content"][0]["text"])["claim_id"]
            released = self.rpc(s, "tools/call", name="release", arguments={"claim_id": cid}, _meta=meta())["result"]
        self.assertFalse(released.get("isError"), released)
        self.assertEqual(s.family, "new-editor")

    def test_io20_incomplete_metadata_and_hidden_typos_write_nothing(self):
        """Given half a modern envelope or an underscored typo; when claim is called; then nothing is recorded."""
        s = self.server()
        broken = meta()
        del broken[PREFIX + "protocolVersion"]
        reply = self.rpc(s, "tools/call", name="claim", arguments={"paths": ["x"]}, _meta=broken)
        self.assertEqual(reply.get("error", {}).get("code"), -32602)
        self.assertIn("_if_clear", self.refusal(s, "claim", paths=["x"], _if_clear=True))
        self.assertEqual(s.store.claims(), [])
        related = {PREFIX + "related-task": {"taskId": "t"}}  # legacy metadata under the same prefix
        self.assertIn("result", self.rpc(s, "tools/call", name="who", arguments={}, _meta=related))

    def test_io21_answering_a_request_lets_the_next_page_through(self):
        """Given two requests and a page of one; when the first is answered; then the second is offered next."""
        s = self.server(AGENTDM_ALIAS="busy")
        first, second = [s.store.send("human", None, "busy", "s", "b", "question") for _ in range(2)]
        page = lambda: self.rpc(s, "tools/call", name="inbox", arguments={"limit": 1})["result"]["content"][0]["text"]
        self.assertIn(first, page())
        self.tool(s, "accept", message_id=first)
        self.assertIn(second, page())

    def test_io22_a_recorded_claim_always_returns_its_id(self):
        """Given an unreadable claim record; when an unchecked claim is made; then its ID still comes back."""
        s = self.server()
        Path(s.store.path, "claims", "aaaaaaaaaaaa.json").write_text("{")
        made = self.tool(s, "claim", paths=["x"])
        self.assertEqual(made["overlaps"], "unavailable")
        self.assertTrue(Path(s.store.path, "claims", made["claim_id"] + ".json").exists())
        mid = s.store.send("human", None, "human", "s", "b")
        self.assertEqual(s.store.status(mid.replace("@", "!"))["state"], "unknown")
