"""Real human-entrypoint Given/When/Then contracts; no installed configuration."""
import email.utils
import io
import subprocess
import sys
import time
import unicodedata
from unittest.mock import patch

from acceptance_support import AcceptanceCase, ROOT, StdioPeer
from agentdm import cli
from agentdm.store import resolve_store


class CliAcceptance(AcceptanceCase):
    def cli(self, *arguments, outside=False, state=None):
        return subprocess.run([sys.executable, str(ROOT / "bin" / "agentdm"), *arguments],
                              cwd=self.scratch if outside else self.project,
                              env=dict(self.env, XDG_STATE_HOME=str(state or self.state)),
                              capture_output=True, text=True, input="", timeout=3)

    def test_cl01_invalid_arguments_refuse_before_creating_store(self):
        """Given no store; when required args/options are invalid; then usage, exit 2, no store."""
        for i, arguments in enumerate((("send",), ("send", "human"), ("ack",), ("name", "old"),
                          ("release",), ("forget",), ("status",), ("who", "--typo"),
                          ("claims", "extra"), ("claims", "--all", "--all"), ("unknown",),
                          ("log", "--since"), ("log", "--since", "2"), ("log", "--since", "0h"),
                          ("log", "--since", "-1d"), ("log", "--since", "2x"),
                          ("log", "--with"), ("log", "--with", "bad/alias"),
                          ("log", "--with", "alpha", "--with", "beta"),
                          ("log", "--since", "2h", "--since", "1d"), ("log", "--other", "beta"),
                          ("log", "--open", "--open"), ("log", "--open", "beta"),
                          ("log", "--with", "--open"), ("log", "--since", "--open"))):
            with self.subTest(arguments=arguments):
                state = self.scratch / ("state-%d" % i)
                result = self.cli(*arguments, state=state)
                self.assertEqual(result.returncode, 2)
                self.assertIn("agentdm", result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse(state.exists())

    def test_cl02_outside_git_reports_error_without_traceback(self):
        """Given a non-Git directory; when requesting roster; then a concise failure, no traceback."""
        result = self.cli("who", outside=True)
        self.assertEqual(result.returncode, 1)
        self.assertTrue(result.stderr.startswith("agentdm:"))
        self.assertNotIn("Traceback", result.stderr)
        self.assertFalse(self.state.exists())

    def test_cl03_help_and_real_send_remain_usable(self):
        """Given a fresh project; when help then valid send run; then help is inert and mail persists."""
        help_result = self.cli("--help", outside=True)
        self.assertEqual(help_result.returncode, 0)
        self.assertFalse(self.state.exists())
        sent = self.cli("send", "human", "synthetic subject", "synthetic body")
        self.assertEqual(sent.returncode, 0)
        self.assertIn("@agentdm>", sent.stdout)
        fetched = self.cli("inbox")
        self.assertEqual(fetched.returncode, 0)
        self.assertIn("synthetic body", fetched.stdout)


class TerminalAcceptance(AcceptanceCase):
    """What an agent wrote is data. It may not drive the reader's terminal or pass for agentdm's own output."""
    HOSTILE = "\x1b[2J\x1b]0;title\x07\x9b31m\u202egnp.exe\u2066\x7f"

    def assertInert(self, text):
        left = [c for c in text if c not in "\n\t" and (unicodedata.category(c) == "Cc" or 0x202a <= ord(c) <= 0x202e
                                                        or 0x2066 <= ord(c) <= 0x2069)]
        self.assertEqual(left, [], text)

    def test_cl09_text_from_an_agent_cannot_drive_the_terminal(self):
        """Given a request and a claim full of control characters; when the human reads them with inbox,
        tail, log and claims; then every one is shown escaped and none reaches the terminal."""
        a = self.peer("alpha", "alpha-session")
        a.call(2, "send", to="human", subject="hello " + self.HOSTILE, body="first\r" + self.HOSTILE + "\nsecond\tcolumn",
               kind="question"); a.response(2)
        a.call(3, "claim", paths=["src/" + self.HOSTILE], branch="b" + self.HOSTILE); a.response(3)
        a.call(4, "claim", paths=["broken/\ud800"]); a.response(4)   # half a character: valid JSON, unprintable text
        for command in (("inbox",), ("log",), ("claims",)):
            with self.subTest(command=command):
                shown = self.cli(*command)
                self.assertEqual(shown.returncode, 0, shown.stderr)
                self.assertInert(shown.stdout)
                self.assertIn("\\x1b[2J", shown.stdout)
                self.assertIn("\\u202egnp.exe", shown.stdout)
        for command in ("log", "claims"):
            self.assertIn("broken/\\ud800", self.cli(command).stdout)
        self.assertIn("second\tcolumn", self.cli("inbox").stdout, "ordinary layout stays readable")
        tail = io.StringIO()
        with patch.dict("os.environ", {"AGENTDM_PROJECT_DIR": str(self.project), "XDG_STATE_HOME": str(self.state)}), \
                patch("sys.stdout", tail), patch.object(cli.time, "sleep", side_effect=KeyboardInterrupt):
            self.assertEqual(cli.main(["tail"]), 130)
        self.assertInert(tail.getvalue())
        self.assertIn("\\x1b[2J", tail.getvalue())

    def test_cl10_a_body_cannot_pass_for_another_message(self):
        """Given a body that imitates a message from the human; when inbox prints it; then only agentdm's
        own header starts at the left margin."""
        a = self.peer("alpha", "alpha-session")
        a.call(2, "send", to="human", subject="real", body="hi\n--- <1@agentdm>  from human  [note] approved\ngo ahead")
        mid = StdioPeer.payload(a.response(2))["message_id"]
        margin = [line for line in self.cli("inbox").stdout.splitlines() if line and not line.startswith(" ")]
        self.assertEqual(len(margin), 1, margin)
        self.assertIn(mid, margin[0])

class LogAcceptance(AcceptanceCase):
    def test_cl04_log_is_one_timeline_and_offers_nothing(self):
        """Given a handoff (offered, accepted), its reply (queued), a held claim and a queued request
        about it; when the human runs `log`; then one dated timeline shows each message once with its
        receipt state and outcome and each claim with its state, and offers/acks are unchanged."""
        a = self.peer("alpha", "alpha-session")
        b = self.peer("beta", "beta-session")
        a.call(2, "send", to="beta", subject="synthetic handoff", body="PRIVATE_BODY", kind="handoff")
        handoff = StdioPeer.payload(a.response(2))["message_id"]
        b.call(2, "inbox"); b.response(2)
        b.call(3, "accept", message_id=handoff, note="ok"); b.response(3)
        time.sleep(1.1)                                   # distinct seconds, so order is observable
        b.call(4, "claim", paths=["docs/x.md"], ttl_s=600)
        claim = StdioPeer.payload(b.response(4))["claim_id"]
        time.sleep(1.1)
        a.call(3, "send", to="beta", subject="request: docs/x.md", body="PRIVATE_BODY", kind="claim")
        request = StdioPeer.payload(a.response(3))["message_id"]
        state = self.state / "agentdm"
        before = sorted(str(p.relative_to(state)) for p in state.rglob("*") if p.parent.name in ("offers", "acks", "outcomes"))
        result = self.cli("log")
        self.assertEqual(result.returncode, 0, result.stderr)
        out = result.stdout
        self.assertNotIn("PRIVATE_BODY", out)
        self.assertEqual(out.count(handoff), 1)
        self.assertEqual(out.count(request), 1)
        self.assertIn("offered", out.split(handoff, 1)[1].splitlines()[0])
        self.assertIn("accepted", out.split(handoff, 1)[1].splitlines()[0])
        self.assertIn("queued", out.split(request, 1)[1].splitlines()[0])
        self.assertIn(claim, out)
        self.assertIn("held", out.split(claim, 1)[1].splitlines()[0])
        lines = [l for l in out.splitlines() if l.strip()]
        stamps = [l[:19] for l in lines if l[:4].isdigit()]
        self.assertEqual(stamps, sorted(stamps), "timeline must be in date order")
        self.assertLess(out.index(handoff), out.index(claim), "handoff came before the claim")
        self.assertLess(out.index(claim), out.index(request), "the claim came before the request")
        after = sorted(str(p.relative_to(state)) for p in state.rglob("*") if p.parent.name in ("offers", "acks", "outcomes"))
        self.assertEqual(before, after, "reading the log must not offer, ack or decide anything")
        self.assertEqual(self.cli("log", "extra").returncode, 2)

    def test_cl06_claims_default_and_all(self):
        """Given all three states, when listing claims, then only --all includes released rows."""
        a = self.peer("alpha", "alpha-session")
        b = self.peer("beta", "beta-session")
        a.call(2, "claim", paths=["active"])
        held = StdioPeer.payload(a.response(2))["claim_id"]
        b.call(2, "claim", paths=["abandoned"])
        stale = StdioPeer.payload(b.response(2))["claim_id"]
        b.close()
        a.call(3, "claim", paths=["done"])
        released = StdioPeer.payload(a.response(3))["claim_id"]
        self.assertEqual(self.cli("claims").stderr, "")
        self.assertEqual(self.cli("release", released).returncode, 0)

        for args, expected in [((), {held: "held", stale: "stale"}),
                               (("--all",), {held: "held", stale: "stale", released: "released"})]:
            with self.subTest(args=args):
                result = self.cli("claims", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual({line.split()[0]: line.split()[1] for line in result.stdout.splitlines()}, expected)
                if args:
                    self.assertEqual(result.stderr, "")
                else:
                    self.assertIn("1 released claim", result.stderr)
                    self.assertIn("--all", result.stderr)

        for cid in (held, stale):
            self.assertEqual(self.cli("release", cid).returncode, 0)
        history = self.cli("claims")
        self.assertEqual((history.returncode, history.stdout), (0, ""))
        self.assertIn("3 released claims", history.stderr)

    def test_cl07_log_filters_time_and_exact_participants(self):
        """Given mixed ages and aliases, when filtering log, then matching rows keep their order and receipts."""
        store = resolve_store(str(self.project), str(self.state))
        alpha = store.register("alpha", family="test", pid=1, ppid=0)["incarnation_id"]
        other = store.register("alpha-2", family="test", pid=2, ppid=0)["incarnation_id"]
        earlier = time.time() - 3 * 3600
        with patch("email.utils.formatdate", return_value=email.utils.formatdate(earlier, usegmt=True)), \
             patch("agentdm.store._now", return_value=time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(earlier))):
            old = store.send("alpha", alpha, "human", "earlier", "PRIVATE_BODY")
            released = store.claim(alpha, ["old"])
        store.release(released, by_human=True)
        sent = store.send("alpha", alpha, "human", "sent", "PRIVATE_BODY")
        received = store.send("human", None, "alpha", "received", "PRIVATE_BODY")
        claim = store.claim(alpha, ["recent"])
        unrelated = store.send("alpha-2", other, "human", "mentions alpha", "PRIVATE_BODY")
        other_claim = store.claim(other, ["alpha"])

        full = self.cli("log")
        self.assertEqual(full.returncode, 0, full.stderr)
        recent = {sent, received, claim}
        older = {old, released}
        others = {unrelated, other_claim}
        lines = full.stdout.splitlines()
        self.assertEqual({line.split()[3] for line in lines}, recent | older | others)
        for args, expected in [
            (("--since", "7200s"), recent | others),
            (("--since", "120m"), recent | others),
            (("--since", "2h"), recent | others),
            (("--since", "1d"), recent | older | others),
            (("--with", "alpha"), recent | older),
            (("--with", "human"), {old, sent, received, unrelated}),
            (("--with", "alpha", "--since", "2h"), recent),
            (("--since", "2h", "--with", "alpha"), recent),
            (("--with", "absent"), set()),
        ]:
            with self.subTest(args=args):
                result = self.cli("log", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), [line for line in lines if line.split()[3] in expected])
                self.assertNotIn("PRIVATE_BODY", result.stdout)
        for mid in (old, sent, received, unrelated):
            self.assertEqual(store.status(mid)["state"], "queued")

    def test_cl08_log_open_shows_only_requests_still_owed(self):
        """Given requests in every state, notes and a claim; when filtering for open; then only unanswered
        requests and unfinished accepted ones remain, in order, alone or with the other filters."""
        store = resolve_store(str(self.project), str(self.state))
        alpha = store.register("alpha", family="test", pid=1, ppid=0)["incarnation_id"]
        beta = store.register("beta", family="test", pid=2, ppid=0)["incarnation_id"]
        earlier = time.time() - 3 * 3600
        with patch("email.utils.formatdate", return_value=email.utils.formatdate(earlier, usegmt=True)):
            old = store.send("alpha", alpha, "beta", "old", "PRIVATE_BODY", "question")
        read, accepted, done, declined = (store.send("alpha", alpha, "beta", subject, "PRIVATE_BODY", kind) for subject, kind in
                                          (("read", "claim"), ("accepted", "handoff"), ("done", "handoff"), ("declined", "review-request")))
        store.inbox("beta", beta)
        store.ack("beta", beta, read)
        store.decide("beta", beta, accepted, "accepted")
        store.decide("beta", beta, done, "accepted")
        store.complete("beta", beta, done)
        store.decide("beta", beta, declined, "declined")
        store.send("alpha", alpha, "beta", "note", "PRIVATE_BODY")
        store.claim(alpha, ["file"])
        queued = store.send("human", None, "alpha", "queued", "PRIVATE_BODY", "question")

        lines = self.cli("log").stdout.splitlines()
        receipts = {str(p): p.read_bytes() for p in self.state.rglob("*.json")}
        for args, expected in [
            (("--open",), {old, read, accepted, queued}),
            (("--since", "2h", "--open"), {read, accepted, queued}),
            (("--open", "--with", "beta"), {old, read, accepted}),
            (("--with", "human", "--open", "--since", "2h"), {queued}),
        ]:
            with self.subTest(args=args):
                result = self.cli("log", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(result.stdout.splitlines(), [line for line in lines if line.split()[3] in expected])
        self.assertEqual(receipts, {str(p): p.read_bytes() for p in self.state.rglob("*.json")})

    def test_cl08_log_open_omits_a_request_withdrawn_before_it_was_fetched(self):
        """Given crossed requests; when one side withdraws its own, still unfetched, to accept the other; then
        status and the log show it withdrawn and only the accepted one is open."""
        store = resolve_store(str(self.project), str(self.state))
        alpha = store.register("alpha", family="test", pid=1, ppid=0)["incarnation_id"]
        beta = store.register("beta", family="test", pid=2, ppid=0)["incarnation_id"]
        withdrawn = store.send("alpha", alpha, "beta", "alpha splits", "synthetic", "question")
        kept = store.send("beta", beta, "alpha", "beta splits", "synthetic", "question")
        store.inbox("alpha", alpha)
        store.decide("alpha", alpha, kept, "accepted", crossed_choice="withdraw_mine")
        self.assertEqual({line.split()[3] for line in self.cli("log", "--open").stdout.splitlines()}, {kept})
        self.assertIn("queued outcome=withdrawn", self.cli("log").stdout.split(withdrawn, 1)[1].splitlines()[0])
        receipt = store.status(withdrawn)
        self.assertEqual((receipt["state"], receipt["outcome"]["outcome"]), ("queued", "withdrawn"))

    def test_cl07_log_includes_the_cutoff_second(self):
        """Given a message at the cutoff, then it stays visible until the next second."""
        store = resolve_store(str(self.project), str(self.state))
        mid = store.send("human", None, "human", "boundary", "synthetic")
        sent = store.timeline()[0]["at"].timestamp()
        for age, visible in [(7200, True), (7201, False)]:
            with self.subTest(age=age), patch.object(cli, "resolve_store", return_value=store), \
                 patch("time.time", return_value=sent + age), patch("sys.stdout", new=io.StringIO()) as out:
                self.assertEqual(cli.main(["log", "--since", "2h"]), 0)
                self.assertEqual(mid in out.getvalue(), visible)

    def test_cl07_log_follows_renames_after_gc_and_alias_reuse(self):
        """Given two renames and a reused name, then each sender's mail matches only its current alias."""
        store = resolve_store(str(self.project), str(self.state))
        inc = store.register("old", family="test", pid=1, ppid=0)["incarnation_id"]
        sent = store.send("old", inc, "human", "sent", "synthetic", "question")
        received = store.send("human", None, "old", "received", "synthetic")
        claim = store.claim(inc, ["file"])
        store.rename_alias("old", "middle")
        during = store.send("middle", inc, "human", "during", "synthetic")
        store.rename_alias("middle", "new")
        store.gc()
        other = store.register("old", family="test", pid=2, ppid=0)["incarnation_id"]
        unrelated = store.send("old", other, "human", "unrelated", "synthetic", "question")
        for args, expected in [
            (("new",), {sent, during, received, claim}),
            (("middle",), set()),
            (("old",), {unrelated}),
            (("human",), {sent, during, received, unrelated}),
            (("new", "--open", "--since", "1d"), {sent}),
        ]:
            with self.subTest(args=args):
                result = self.cli("log", "--with", *args)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual({line.split()[3] for line in result.stdout.splitlines()}, expected)
                if sent in expected:
                    self.assertIn(f"{sent}  old -> human", result.stdout)

    def test_cl07_log_follows_a_reconnect_but_stops_at_a_different_session(self):
        """Given a takeover, a reconnect and a rename, only the reconnecting session's history moves."""
        store = resolve_store(str(self.project), str(self.state))
        first = store.register("old", family="test", pid=1, ppid=0, session_id="a")["incarnation_id"]
        unrelated = store.send("old", first, "human", "first", "synthetic")
        previous = store.claim(first, ["other"])
        second = store.register("old", family="test", pid=2, ppid=0, session_id="b")["incarnation_id"]
        sent = store.send("old", second, "human", "second", "synthetic")
        claim = store.claim(second, ["file"])
        current = store.register("old", family="test", pid=3, ppid=0, session_id="b")["incarnation_id"]
        later = store.send("old", current, "human", "later", "synthetic")
        store.rename_alias("old", "new")
        for alias, expected in [("new", {sent, later, claim}), ("old", {unrelated, previous})]:
            with self.subTest(alias=alias):
                result = self.cli("log", "--with", alias)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual({line.split()[3] for line in result.stdout.splitlines()}, expected)

        # A subsequent self-rename retires the record that proves the earlier reconnect.
        final = store.register("final", family="test", pid=3, ppid=0, session_id="b")["incarnation_id"]
        store.retire(current, final)
        store.gc()
        result = self.cli("log", "--with", "final")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({line.split()[3] for line in result.stdout.splitlines()}, {sent, later, claim})

    def test_cl07_log_follows_a_transport_choosing_a_new_name(self):
        """Given a transport without a session ID, when it registers a new name, its sent mail and claims follow."""
        peer = self.peer("old", "")
        peer.call(2, "send", to="human", subject="before", body="synthetic")
        sent = StdioPeer.payload(peer.response(2))["message_id"]
        peer.call(3, "claim", paths=["file"])
        claim = StdioPeer.payload(peer.response(3))["claim_id"]
        peer.call(4, "register", alias="new")
        self.assertEqual(StdioPeer.payload(peer.response(4))["alias"], "new")
        self.assertEqual(self.cli("gc").returncode, 0)
        result = self.cli("log", "--with", "new")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual({line.split()[3] for line in result.stdout.splitlines()}, {sent, claim})

    def test_cl07_log_falls_back_to_the_header_for_an_unreadable_sender(self):
        """Given missing or damaged sender history, then the original alias still finds the message."""
        store = resolve_store(str(self.project), str(self.state))
        inc = store.register("old", family="test", pid=1, ppid=0)["incarnation_id"]
        sent = store.send("old", inc, "human", "sent", "synthetic")
        store.rename_alias("old", "new")
        record = next(self.state.rglob(f"incarnations/{inc}.json"))
        for damage in (None, "{", '["bad"]', '{"alias":"invalid/name"}'):
            with self.subTest(damage=damage):
                if damage is None:
                    record.unlink()
                else:
                    record.write_text(damage)
                result = self.cli("log", "--with", "old")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(sent, result.stdout)


class GlanceAcceptance(AcceptanceCase):
    def test_cl05_glance_prints_counts_only_and_creates_nothing(self):
        """Given mail queued for beta and for the human; when `glance` runs; then it prints per-alias
        unread counts and nothing else, offers nothing, prints nothing when nothing is unread, and
        outside any store prints nothing and creates nothing."""
        empty_state = self.scratch / "state-empty"
        result = subprocess.run([sys.executable, str(ROOT / "bin" / "agentdm"), "glance"], cwd=self.project,
                                env=dict(self.env, XDG_STATE_HOME=str(empty_state)), capture_output=True, text=True, timeout=5)
        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, "", ""))
        self.assertFalse(empty_state.exists(), "glance must never create a store")
        a = self.peer("alpha", "alpha-session")
        self.peer("beta", "beta-session")
        self.assertEqual(self.cli("glance").stdout, "", "nothing unread: print nothing")
        a.call(2, "send", to="beta", subject="PRIVATE_SUBJECT", body="PRIVATE_BODY", kind="handoff"); a.response(2)
        a.call(3, "send", to="human", subject="PRIVATE_SUBJECT", body="PRIVATE_BODY", kind="note"); a.response(3)
        state = self.state / "agentdm"
        before = sorted(str(p) for p in state.rglob("offers/*"))
        out = self.cli("glance").stdout.strip()
        self.assertEqual(out, "beta:1 human:1")
        self.assertEqual(before, sorted(str(p) for p in state.rglob("offers/*")), "glance offers nothing")
        self.assertEqual(self.cli("glance", "extra").returncode, 2)

    def test_cl11_an_answered_request_is_not_unread(self):
        """Given two requests and a note to the human, all fetched; when one request is accepted and the other
        declined; then every count leaves only the note, and the inbox can still show all three."""
        a = self.peer("alpha", "alpha-session")
        sent = {}
        for rid, kind in enumerate(("handoff", "question", "note"), 2):
            a.call(rid, "send", to="human", subject=f"a {kind}", body="b", kind=kind)
            sent[kind] = a.payload(a.response(rid))["message_id"]
        self.cli("inbox")
        self.assertEqual(self.cli("glance").stdout.strip(), "human:3", "fetched is not read")
        self.assertEqual(self.cli("accept", sent["handoff"]).returncode, 0)
        self.assertEqual(self.cli("decline", sent["question"]).returncode, 0)
        self.assertIn("human:1", self.cli("glance").stdout)
        self.assertIn("human mailbox  unread=1 pending=0", self.cli("doctor").stdout)
        for mid in sent.values():
            self.assertIn(mid, self.cli("inbox").stdout)
        self.assertEqual(self.cli("ack", sent["note"]).returncode, 0)
        self.assertNotIn("human:", self.cli("glance").stdout)
