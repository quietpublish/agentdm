"""Typed intents, the outcome receipt and its completion. IDs map to docs/TEST_CONTRACT.md (IN-*).

Acknowledging a request is not accepting it; accepting is not completion; one outcome per message.
"""
import json
from acceptance_support import AcceptanceCase, StdioPeer


class IntentAcceptance(AcceptanceCase):
    def exchange(self, kind, subject="synthetic", body="synthetic body"):
        """One sender, one receiver, one message of `kind`, fetched once. Aliases are pinned, so
        each test may open this pair only once; later messages reuse the returned peers."""
        sender = self.peer("sender", "sender-session")
        receiver = self.peer("receiver", "receiver-session")
        sender.call(2, "send", to="receiver", subject=subject, body=body, kind=kind)
        sent = StdioPeer.payload(sender.response(2))
        receiver.call(2, "inbox")
        return sender, receiver, sent["message_id"], receiver.response(2)["result"]["content"][0]["text"]

    def test_in01_decline_is_a_receipt_separate_from_ack_and_replies_to_the_sender(self):
        """Given an offered handoff; when the recipient declines; then status shows the outcome, the
        sender's inbox holds the reply, ack stays separate, and a second decision is refused."""
        sender, receiver, mid, _ = self.exchange("handoff")
        receiver.call(3, "decline", message_id=mid, reason="already mid-refactor here")
        decided = StdioPeer.payload(receiver.response(3))
        self.assertEqual(decided["outcome"], "declined")
        sender.call(3, "status", message_id=mid)
        status = StdioPeer.payload(sender.response(3))
        self.assertEqual(status["state"], "offered", "declining must not invent an acknowledgement")
        self.assertEqual(status["outcome"]["outcome"], "declined")
        self.assertEqual(status["outcome"]["reply_message_id"], decided["reply_message_id"])
        sender.call(4, "wait", timeout_s=0, from_alias="receiver")
        self.assertEqual(StdioPeer.payload(sender.response(4))["status"], "ready")
        sender.call(5, "inbox")
        text = sender.response(5)["result"]["content"][0]["text"]
        self.assertIn("already mid-refactor here", text)
        self.assertIn('"in_reply_to": "%s"' % mid, text)
        self.assertIn('"kind": "ack"', text)
        for rid, tool in ((6, "accept"), (7, "decline")):
            receiver.call(rid, tool, message_id=mid)
            self.assertTrue(receiver.response(rid)["result"].get("isError"), "the first decision stands")
        receiver.call(8, "ack", message_id=mid)
        receiver.response(8)
        sender.call(9, "status", message_id=mid)
        status = StdioPeer.payload(sender.response(9))
        self.assertEqual((status["state"], status["outcome"]["outcome"]), ("acknowledged", "declined"))

    def test_in02_outcomes_need_an_offered_request_kind(self):
        """Given a note and an unfetched handoff; when accept/decline is attempted; then both are
        refused, no outcome exists, and no reply is queued."""
        sender, receiver, note_mid, _ = self.exchange("note")
        sender.call(3, "send", to="receiver", subject="synthetic", body="synthetic", kind="handoff")
        unfetched = StdioPeer.payload(sender.response(3))["message_id"]
        for rid, (tool, mid) in enumerate((("accept", note_mid), ("decline", note_mid),
                                           ("accept", unfetched), ("decline", unfetched)), 4):
            # Only the argument each tool declares: a schema refusal would hide the outcome rule under test.
            receiver.call(rid, tool, message_id=mid, **{"note" if tool == "accept" else "reason": "x"})
            result = receiver.response(rid)["result"]
            self.assertTrue(result.get("isError"), (tool, mid))
            self.assertNotIn("argument", result["content"][0]["text"])
        for rid, mid in ((8, note_mid), (9, unfetched)):
            sender.call(rid, "status", message_id=mid)
            self.assertNotIn("outcome", StdioPeer.payload(sender.response(rid)))
        sender.call(10, "wait", timeout_s=0)
        self.assertEqual(StdioPeer.payload(sender.response(10))["status"], "timeout")

    def test_in03_inbox_marks_requests_and_explains_that_ack_is_not_acceptance(self):
        """Given a review-request and a note; when fetched; then only the request expects an
        outcome and the frame says how to answer it."""
        sender, receiver, _, text = self.exchange("review-request")
        self.assertIn('"expects_outcome": true', text)
        self.assertIn("accept or decline", text)
        self.assertIn("not proof of completion", text)
        sender.call(3, "send", to="receiver", subject="synthetic", body="synthetic", kind="note")
        self.assertFalse(StdioPeer.payload(sender.response(3))["expects_outcome"])
        receiver.call(3, "inbox")
        text = receiver.response(3)["result"]["content"][0]["text"]
        self.assertIn('"expects_outcome": false', text)
        self.assertEqual(text.count('"expects_outcome": true'), 1)

    def test_in04_unknown_kind_is_refused_before_anything_is_stored(self):
        """Given a live sender; when kind is outside the vocabulary; then refused and nothing queued."""
        sender = self.peer("sender", "sender-session")
        receiver = self.peer("receiver", "receiver-session")
        sender.call(2, "send", to="receiver", subject="synthetic", body="synthetic", kind="order")
        self.assertTrue(sender.response(2)["result"].get("isError"))
        receiver.call(2, "wait", timeout_s=0)
        self.assertEqual(StdioPeer.payload(receiver.response(2))["status"], "timeout")

    def test_in05_human_answers_a_request_from_the_cli(self):
        """Given an agent's question to the human; when the human accepts from the CLI; then the
        agent's inbox carries the reply and status shows accepted; a note cannot be answered."""
        agent = self.peer("agent", "agent-session")
        agent.call(2, "send", to="human", subject="synthetic question", body="synthetic", kind="question")
        mid = StdioPeer.payload(agent.response(2))["message_id"]
        agent.call(3, "send", to="human", subject="synthetic note", body="synthetic", kind="note")
        note_mid = StdioPeer.payload(agent.response(3))["message_id"]
        fetched = self.cli("inbox")
        self.assertIn("(request: accept or decline)", fetched.stdout)
        self.assertEqual(fetched.stdout.count("(request"), 1)
        refused = self.cli("decline", note_mid, "not a request")
        self.assertEqual(refused.returncode, 1)
        accepted = self.cli("accept", mid, "yes, go ahead")
        self.assertEqual(accepted.returncode, 0, accepted.stderr)
        self.assertIn("accepted", accepted.stdout)
        status = json.loads(self.cli("status", mid).stdout)
        self.assertEqual(status["outcome"]["outcome"], "accepted")
        agent.call(4, "inbox")
        text = agent.response(4)["result"]["content"][0]["text"]
        self.assertIn("yes, go ahead", text)
        self.assertIn('"in_reply_to": "%s"' % mid, text)
        sent = self.cli("send", "agent", "synthetic", "synthetic", "--kind", "handoff")
        self.assertEqual(sent.returncode, 0, sent.stderr)
        agent.call(5, "inbox")
        self.assertIn('"kind": "handoff"', agent.response(5)["result"]["content"][0]["text"])
        self.assertEqual(self.cli("send", "agent", "s", "b", "--kind", "order").returncode, 2)


class AwarenessAcceptance(AcceptanceCase):
    def pair(self):
        return self.peer("alpha", "alpha-session"), self.peer("beta", "beta-session")

    def test_in06_every_response_carries_counts_and_the_claims_sentence_only_when_earned(self):
        """Given beta holds a claim and alpha queued a request; when beta calls any tool; then the
        result carries unread and pending_requests counts and the claims-linked sentence, never a
        subject or body; without a claim, counts only; after the outcome, pending drops to zero."""
        alpha, beta = self.pair()
        beta.call(2, "claims")
        env = StdioPeer.payload(beta.response(2))["awareness"]
        self.assertEqual((env["unread"], env["pending_requests"]), (0, 0))
        self.assertNotIn("note", env)
        alpha.call(2, "send", to="beta", subject="PRIVATE_SUBJECT", body="PRIVATE_BODY", kind="claim")
        mid = StdioPeer.payload(alpha.response(2))["message_id"]
        beta.call(3, "whoami")
        text = beta.response(3)["result"]["content"][0]["text"]
        env = StdioPeer.payload(beta.response(3))["awareness"]
        self.assertEqual((env["unread"], env["pending_requests"]), (1, 1))
        self.assertNotIn("note", env, "no claim held: counts only")
        self.assertNotIn("PRIVATE_", text)
        beta.call(4, "claim", paths=["docs/x.md"], ttl_s=600)
        env = StdioPeer.payload(beta.response(4))["awareness"]
        self.assertIn("part of coordinating those claims", env["note"])
        self.assertIn("untrusted", env["note"])
        beta.call(5, "inbox")
        text = beta.response(5)["result"]["content"][0]["text"]
        self.assertIn("awareness:", text)
        beta.call(6, "decline", message_id=mid, reason="mid-edit")
        env = StdioPeer.payload(beta.response(6))["awareness"]
        self.assertEqual(env["pending_requests"], 0)
        self.assertEqual(env["unread"], 0, "an answered request has been read")
        alpha.call(20, "status", message_id=mid)
        self.assertEqual(StdioPeer.payload(alpha.response(20))["state"], "offered", "declining is not acknowledging")
        alpha.call(3, "send", to="beta", subject="synthetic", body="synthetic", kind="note")
        alpha.response(3)
        beta.call(7, "claims")
        env = StdioPeer.payload(beta.response(7))["awareness"]
        self.assertEqual((env["unread"], env["pending_requests"]), (1, 0))
        self.assertNotIn("note", env, "a note is not a request: no sentence")

    def test_in07_unreadable_mailbox_reads_unavailable_never_zero(self):
        """Given beta's mailbox cannot be listed; when beta calls a tool; then awareness is
        `unavailable`, the tool itself still answers, and no count is invented."""
        alpha, beta = self.pair()
        alpha.call(2, "send", to="beta", subject="synthetic", body="synthetic", kind="note")
        alpha.response(2)
        mail = self.state / "agentdm"
        beta_new = next(mail.glob("*/mail/beta/new"))
        beta_new.chmod(0o000)
        self.addCleanup(beta_new.chmod, 0o700)
        beta.call(2, "claims")
        payload = StdioPeer.payload(beta.response(2))
        self.assertEqual(payload["awareness"], "unavailable")
        self.assertIn("claims", payload)
        beta.call(3, "claim", paths=["a.py"], ttl_s=600); beta.response(3)
        beta.call(4, "claims")
        c = StdioPeer.payload(beta.response(4))["claims"][0]
        self.assertEqual(c["requests_unreadable_mailboxes"], ["beta"], "an unlistable mailbox is named, not treated as empty")

    def test_in08_wait_timeout_diagnoses_the_peer_and_the_request(self):
        """Given alpha sent beta a request and waits on beta; when the wait times out; then the
        result names beta's presence and availability and the request's receipt and outcome, and
        says the request was never offered rather than that beta is gone."""
        alpha, beta = self.pair()
        alpha.call(2, "send", to="beta", subject="synthetic", body="synthetic", kind="handoff")
        mid = StdioPeer.payload(alpha.response(2))["message_id"]
        alpha.call(3, "wait", timeout_s=0, from_alias="beta", message_id=mid)
        r = StdioPeer.payload(alpha.response(3))
        self.assertEqual(r["status"], "timeout")
        self.assertIn("peer", r, "a timeout with from_alias must diagnose the peer")
        self.assertIn("request", r, "a timeout with message_id must report the receipt")
        self.assertEqual(r["peer"]["alias"], "beta")
        self.assertIn(r["peer"]["presence"], ("online", "transport-only"))
        self.assertEqual(r["peer"]["availability"], "accepting")
        self.assertEqual((r["request"]["state"], r["request"]["outcome"]), ("queued", None))
        self.assertIn("no inbox call has offered it", r["request"]["meaning"])
        alpha.call(4, "wait", timeout_s=0, from_alias="nobody", message_id=mid)
        r = StdioPeer.payload(alpha.response(4))
        self.assertEqual(r["peer"], {"alias": "nobody", "presence": "unknown", "availability": None})
        alpha.call(5, "wait", timeout_s=0, from_alias="beta", message_id="<not-a-message@agentdm>")
        self.assertEqual(StdioPeer.payload(alpha.response(5))["request"]["state"], "unknown")
        alpha.call(6, "wait", timeout_s=0)
        self.assertNotIn("peer", StdioPeer.payload(alpha.response(6)))

    def test_in09_outcome_replies_name_the_receipt_they_carry(self):
        """Given beta accepts alpha's request; when alpha fetches the reply; then the reply's
        metadata names the decided message and outcome, so the reply's kind cannot be misread."""
        alpha, beta = self.pair()
        alpha.call(2, "send", to="beta", subject="synthetic", body="synthetic", kind="handoff")
        mid = StdioPeer.payload(alpha.response(2))["message_id"]
        beta.call(2, "inbox"); beta.response(2)
        beta.call(3, "accept", message_id=mid, note="on it"); beta.response(3)
        alpha.call(3, "inbox")
        text = alpha.response(3)["result"]["content"][0]["text"]
        import re
        self.assertRegex(text, r'"outcome_for": \{\s*"message_id": "%s",\s*"outcome": "accepted"' % re.escape(mid))
        self.assertIn("outcome accepted is recorded on", text)


class ContestedClaimAcceptance(AcceptanceCase):
    def test_in10_a_request_about_a_claim_marks_it_contested_until_answered(self):
        """Given beta holds claim C; when alpha sends a request about C; then claims shows C contested
        with alpha's message and receipt, the human CLI names the sender, the envelope stays
        counts-only, an unknown claim id is refused, and answering clears contested but keeps the record."""
        alpha = self.peer("alpha", "alpha-session")
        beta = self.peer("beta", "beta-session")
        beta.call(2, "claim", paths=["docs/x.md"], ttl_s=600)
        claim = StdioPeer.payload(beta.response(2))["claim_id"]
        alpha.call(2, "send", to="beta", subject="PRIVATE_SUBJECT", body="PRIVATE_BODY", kind="claim", about_claim="000000000000")
        self.assertTrue(alpha.response(2)["result"].get("isError"), "unknown claim id must be refused")
        alpha.call(3, "send", to="beta", subject="PRIVATE_SUBJECT", body="PRIVATE_BODY", kind="claim", about_claim=claim)
        mid = StdioPeer.payload(alpha.response(3))["message_id"]
        alpha.call(4, "claims")
        payload = StdioPeer.payload(alpha.response(4))
        c = next(c for c in payload["claims"] if c["id"] == claim)
        self.assertTrue(c["contested"])
        self.assertEqual(c["requests"], [{"message_id": mid, "from": "alpha", "kind": "claim", "state": "queued", "outcome": None}])
        self.assertNotIn("contested", payload["awareness"], "the envelope stays counts-only")
        self.assertNotIn("PRIVATE_", json.dumps(payload))
        out = self.cli("claims").stdout
        self.assertIn(claim, out)
        self.assertIn("contested by alpha", out)
        self.assertNotIn("PRIVATE_", out)
        alpha.call(5, "send", to="beta", subject="synthetic", body="synthetic", kind="note", about_claim=claim)
        alpha.response(5)
        alpha.call(6, "claims")
        c = next(c for c in StdioPeer.payload(alpha.response(6))["claims"] if c["id"] == claim)
        self.assertEqual(len(c["requests"]), 1, "a note about a claim is not a request and does not contest it")
        beta.call(3, "inbox"); beta.response(3)
        beta.call(4, "decline", message_id=mid, reason="mid-edit"); beta.response(4)
        beta.call(5, "claims")
        c = next(c for c in StdioPeer.payload(beta.response(5))["claims"] if c["id"] == claim)
        self.assertFalse(c["contested"])
        self.assertEqual((c["requests"][0]["state"], c["requests"][0]["outcome"]), ("offered", "declined"))
        self.assertNotIn("contested", self.cli("claims").stdout)
        sent = self.cli("send", "beta", "synthetic", "synthetic", "--kind", "claim", "--about-claim", claim)
        self.assertEqual(sent.returncode, 0, sent.stderr)
        self.assertIn("contested by human", self.cli("claims").stdout)


class CompletionAcceptance(AcceptanceCase):
    def setUp(self):
        super().setUp()
        self.alpha, self.beta = self.peer("alpha", "alpha-session"), self.peer("beta", "beta-session")
        self.rid = 1

    def text(self, peer, name, **arguments):
        self.rid += 1
        peer.call(self.rid, name, **arguments)
        return peer.response(self.rid)["result"]["content"][0]["text"]

    def do(self, peer, name, **arguments):
        text = self.text(peer, name, **arguments)
        self.assertTrue(text.startswith("{"), text)     # a refusal is prose; fail on it, not on decoding it
        return json.loads(text)

    def request(self, kind="handoff", answer="accept"):
        mid = self.do(self.alpha, "send", to="beta", subject="synthetic", body="synthetic", kind=kind)["message_id"]
        self.text(self.beta, "inbox")
        if answer:
            self.do(self.beta, answer, message_id=mid)
        return mid

    def outcome(self, mid):
        return self.do(self.alpha, "status", message_id=mid).get("outcome")

    def test_in11_completing_an_accepted_request_is_recorded_once_and_tells_the_sender(self):
        """Given beta accepted alpha's handoff; when beta completes it with a note; then status keeps the
        acceptance and adds the completion, alpha is sent the note, and a second completion changes nothing."""
        mid = self.request()
        self.assertNotIn("completed", self.outcome(mid), "accepting is not completing")
        self.text(self.alpha, "inbox")
        done = self.do(self.beta, "complete", message_id=mid, note="merged in parser.py")
        status = self.do(self.alpha, "status", message_id=mid)
        self.assertEqual(status["state"], "offered", "completing must not invent an acknowledgement")
        self.assertEqual(status["outcome"]["outcome"], "accepted")
        self.assertEqual(status["outcome"]["completed"]["note"], "merged in parser.py")
        self.assertTrue(done["reply_message_id"])
        self.assertEqual(status["outcome"]["completed"]["reply_message_id"], done["reply_message_id"])
        seen = self.text(self.alpha, "inbox")
        self.assertIn("completion is recorded in the accepted outcome of " + mid, seen)
        self.assertIn("merged in parser.py", seen)
        self.assertIn("already completed", self.text(self.beta, "complete", message_id=mid, note="again"))
        self.assertEqual(self.outcome(mid), status["outcome"])

    def test_in12_only_an_accepted_request_can_be_completed(self):
        """Given a note, an unanswered request, a declined one and another agent's; when beta completes each;
        then all are refused and no completion exists."""
        for kind, answer in (("note", None), ("handoff", None), ("handoff", "decline")):
            with self.subTest(kind=kind, answer=answer):
                mid = self.request(kind, answer)
                self.assertIn("only a request you accepted", self.text(self.beta, "complete", message_id=mid))
                self.assertNotIn("completed", self.outcome(mid) or {})
        mid = self.request()
        self.assertIn("no message with that ID", self.text(self.alpha, "complete", message_id=mid))
        self.assertNotIn("completed", self.outcome(mid))

    def test_in13_a_promise_outlives_a_reconnect_but_not_its_session(self):
        """Given beta accepted and its transport was replaced; when another session holds the alias, it
        cannot complete the request; when the same session reconnects, it can, and its briefing says so."""
        mine, other = self.request(), self.request()
        self.beta.close()
        self.beta = self.peer("beta", "beta-session")
        rows = {r["message_id"]: r["completed_at"] for r in self.do(self.beta, "whoami", brief=True)["accepted"]}
        self.assertEqual(rows, {mine: None, other: None})
        self.do(self.beta, "complete", message_id=mine)
        rows = {r["message_id"]: r["completed_at"] for r in self.do(self.beta, "whoami", brief=True)["accepted"]}
        self.assertEqual((rows[mine], rows[other]), (self.outcome(mine)["completed"]["at"], None))
        self.beta.close()
        self.beta = self.peer("beta", "different-session")
        self.assertIn("different session accepted", self.text(self.beta, "complete", message_id=other))
        self.assertNotIn("completed", self.outcome(other))

    def test_in14_the_human_completes_and_reads_completions_in_the_log(self):
        """Given the human accepted a question; when they complete it from the CLI; then the agent is told,
        and log marks that request completed and an accepted one not."""
        mid = self.do(self.alpha, "send", to="human", subject="synthetic", body="synthetic", kind="question")["message_id"]
        self.cli("inbox")
        self.assertEqual(self.cli("complete", mid).returncode, 1, "not accepted yet")
        self.assertEqual(self.cli("accept", mid).returncode, 0)
        done = self.cli("complete", mid, "PRIVATE_NOTE", "sent")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("completed; reply ", done.stdout)
        self.assertEqual(json.loads(self.cli("status", mid).stdout)["outcome"]["completed"]["note"], "PRIVATE_NOTE sent")
        self.assertIn("PRIVATE_NOTE sent", self.text(self.alpha, "inbox"))
        promised = self.request()
        log = self.cli("log").stdout
        self.assertRegex(log.split(mid, 1)[1].splitlines()[0], r"outcome=accepted completed \d\d:\d\d:\d\dZ")
        self.assertNotIn("completed", log.split(promised, 1)[1].splitlines()[0])
        self.assertNotIn("PRIVATE_NOTE", log)
        self.assertEqual(self.cli("complete").returncode, 2)

    def test_in15_an_unreadable_sender_cannot_undo_a_recorded_answer(self):
        """Given the sender's record is damaged; when beta completes one request and accepts another; then
        both calls succeed, both receipts stand, and neither claims a reply."""
        requests = [(self.request(), self.request(answer=None)) for _ in range(2)]
        store = next((self.state / "agentdm").glob("*/incarnations")).parent
        record = next(p for p in store.glob("incarnations/*.json") if json.loads(p.read_text())["alias"] == "alpha")
        for (promised, asked), path, damage in zip(requests, (record, store / "aliases" / "alpha.json"), ("{", '["bad"]')):
            intact = path.read_text()
            path.write_text(damage)
            for name, mid in (("complete", promised), ("accept", asked)):
                with self.subTest(tool=name, damaged=path.parent.name):
                    self.assertIsNone(self.do(self.beta, name, message_id=mid)["reply_message_id"])
            path.write_text(intact)
            for mid, completed in ((promised, True), (asked, False)):
                outcome = self.outcome(mid)
                self.assertEqual((outcome["outcome"], "completed" in outcome), ("accepted", completed))
