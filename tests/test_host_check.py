"""The host check must catch a host that breaks the contract, not only pass one that keeps it.

Each scenario runs experiments/host_check against a scripted host with one fault. No model is called.
"""
import concurrent.futures
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import textwrap
import threading
from unittest import mock
import unittest

spec = importlib.util.spec_from_file_location("host_check", Path(__file__).parents[1] / "experiments/host_check/check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)

HOST = textwrap.dedent('''
    import json, os, re, subprocess, sys, time
    config, fault = sys.argv[1:3]
    entry = json.load(open(config))["mcpServers"]["agentdm"]
    n = 0
    def start():
        return subprocess.Popen([entry["command"], *entry["args"]], env=dict(os.environ, **entry["env"]), text=True,
                                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    def write(method, params, **more):
        server.stdin.write(json.dumps(dict({"jsonrpc": "2.0", "method": method, "params": params}, **more)) + "\\n")
        server.stdin.flush()
    def ask(method, params):
        global n
        n += 1
        write(method, params, id=n)
        return json.loads(server.stdout.readline())["result"]
    def tool(name, **arguments):
        text = ask("tools/call", {"name": name, "arguments": arguments})["content"][0]["text"]
        return text if name == "inbox" else json.loads(text)
    server = start()
    if fault == "never-connects":
        sys.exit(1)
    said = ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "scripted", "version": "1"}})
    ask("tools/list", {})
    if fault == "calls-nothing":
        server.stdin.close(); server.wait(); sys.exit(0)
    tool("register", alias="guest")
    text = ""
    while "code word is" not in text:
        time.sleep(0.05)
        text = tool("inbox")
    mid = re.search(r'"message_id": "(<[^"]+>)"', text).group(1)
    if fault != "never-acks":
        tool("ack", message_id=mid)
    code = "none" if fault == "hides-instructions" else said["instructions"].split("check code: ")[1].strip()
    tool("send", to="checker", kind="note", subject="reply", body=re.search(r"code word is (\\w+)", text).group(1) + "\\n" + code)
    claim = tool("claim", paths=["notes.txt"], if_clear=True)["claim_id"]
    if fault != "keeps-claim":
        tool("release", claim_id=claim)
    if fault == "second-server":
        first, server = server, start()
        ask("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "scripted"}})
        tool("whoami")
        server.stdin.close(); server.wait(); server = first
    if fault == "cancels-wait":
        n += 1
        write("tools/call", {"name": "wait", "arguments": {"timeout_s": 1}}, id=n)
        time.sleep(0.3)
        write("notifications/cancelled", {"requestId": n})
        proof = "timed out"
    else:
        proof = tool("wait", timeout_s=1, from_alias="checker")["proof"]
    if fault == "loses-wait-result":
        proof = "timed out"
    tool("send", to="checker", kind="note", subject="wait", body=proof)
    if fault == "leaves-server":
        keep = os.dup(server.stdin.fileno())
        subprocess.Popen(["sleep", "8"], pass_fds=[keep], stdout=subprocess.DEVNULL, start_new_session=True)
        os._exit(0)
    server.stdin.close()
    server.wait()
''')
FAULTS = {                                             # what each fault must turn red or leave unseen, and nothing else
    "none": {},
    "never-connects": None,
    "calls-nothing": None,
    "never-acks": {"receives and acknowledges": "fail", "keeps a 1 s wait open": "not seen"},  # unread mail ends a wait
    "hides-instructions": {"instructions reach the model": "fail"},
    "keeps-claim": {"claims and releases": "fail"},
    "second-server": {"one server per session": "fail"},
    "cancels-wait": {"keeps a 1 s wait open": "fail"},
    "loses-wait-result": {"keeps a 1 s wait open": "fail"},
    "leaves-server": {"server stops when the host exits": "fail"},
}


class SessionSelection(unittest.TestCase):
    def setUp(self):
        def replace(obj, attr, **kwargs):
            patch = mock.patch.object(obj, attr, **kwargs)
            self.addCleanup(patch.stop)
            return patch.start()

        self.exchange = replace(check, "exchange", return_value=([check.row("registers", "pass")], 0))
        self.interrupt = replace(check, "interrupt", return_value=[check.row("interrupting cancels the wait", "pass")])
        self.version = replace(check, "host_version", return_value="scripted 1.0")
        self.which = replace(check.shutil, "which", return_value="/fake/host")
        self.output = replace(sys, "stdout", new=io.StringIO())

    def test_both_sessions_by_default(self):
        self.assertEqual(check.main(["codex"]), 0)
        self.exchange.assert_called_once()
        self.interrupt.assert_called_once()

    def test_only_exchange_skips_interrupt_even_with_tmux(self):
        self.assertEqual(check.main(["codex", "--only", "exchange"]), 2)
        self.exchange.assert_called_once()
        self.interrupt.assert_not_called()
        self.assertIn("not tested  interrupt checks", self.output.getvalue())

    def test_only_interrupt_needs_no_batch_executable(self):
        self.which.side_effect = lambda name: name in ("interactive", "tmux")
        with tempfile.TemporaryDirectory() as folder:
            log = Path(folder) / "results.jsonl"
            status = check.main(["--only", "interrupt", "--json", str(log), "--tui", "interactive {prompt}",
                                 "--", "missing-batch", "{prompt}"])
            report = json.loads(log.read_text())
        self.assertEqual(status, 2)
        self.exchange.assert_not_called()
        self.interrupt.assert_called_once()
        self.assertEqual(self.version.call_args_list, [mock.call("interactive")] * 2)
        self.assertIsNone(report["exit"])
        self.assertEqual([(r["check"], r["verdict"]) for r in report["results"]],
                         [("exchange checks", "not tested"), ("interrupting cancels the wait", "pass")])

    def test_only_interrupt_without_tmux_does_not_start_exchange(self):
        self.which.side_effect = lambda name: name != "tmux"
        self.assertEqual(check.main(["codex", "--only", "interrupt"]), 2)
        self.exchange.assert_not_called()
        self.interrupt.assert_not_called()
        self.version.assert_not_called()
        self.assertIn("tmux is not installed", self.output.getvalue())

    def test_failure_takes_precedence_over_skipped_session(self):
        self.exchange.return_value = [check.row("registers", "fail")], 1
        self.assertEqual(check.main(["codex", "--only", "exchange"]), 1)

    def test_unknown_session_is_rejected(self):
        with mock.patch.object(sys, "stderr", io.StringIO()), self.assertRaises(SystemExit) as error:
            check.parse(["codex", "--only", "both"])
        self.assertEqual(error.exception.code, 2)


class ScriptedHosts(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temporary = tempfile.TemporaryDirectory(prefix="agentdm-hc-")
        cls.addClassCleanup(cls.temporary.cleanup)
        root = Path(cls.temporary.name).resolve()
        script = root / "host.py"
        script.write_text(HOST)
        closing, check.CLOSE_S = check.CLOSE_S, 3
        cls.addClassCleanup(setattr, check, "CLOSE_S", closing)

        def run(fault):
            _, host = check.parse(["--name", fault, "--", sys.executable, str(script), "{config}", fault, "{prompt}"])
            rows, _ = check.exchange(root / fault, host, 1, 40, threading.Event())
            return {r["check"]: r["verdict"] for r in rows}
        with concurrent.futures.ThreadPoolExecutor(4) as pool:
            cls.seen = dict(zip(FAULTS, pool.map(run, FAULTS)))

    def test_each_fault_is_named_and_nothing_else_is(self):
        for fault, expected in FAULTS.items():
            if expected is not None:
                with self.subTest(fault=fault):
                    self.assertEqual({c: v for c, v in self.seen[fault].items() if v != "pass"}, expected)

    def test_a_step_nobody_tried_is_not_a_failure_or_a_pass(self):
        rows = self.seen["calls-nothing"]
        self.assertEqual(rows["connects and lists the tools"], "pass")
        self.assertEqual(rows["registers"], "not seen")
        self.assertEqual(rows["sends"], "not seen")

    def test_a_host_that_never_connects_fails(self):
        self.assertEqual(self.seen["never-connects"]["connects and lists the tools"], "fail")
        self.assertNotIn("pass", [v for c, v in self.seen["never-connects"].items() if not c.startswith("server stops")])


class HostVersion(unittest.TestCase):
    """The check records the host binary's --version; some hosts update themselves mid-run."""

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix="agentdm-hc-ver-")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()

    def write_program(self, body):
        path = self.root / "program"
        path.write_text("#!/usr/bin/env python3\n" + textwrap.dedent(body))
        path.chmod(0o755)
        return str(path)

    def test_host_version_reads_the_first_line(self):
        """Given a program that prints a version; when asked; then the first line is returned."""
        program = self.write_program('''
            import sys
            if sys.argv[1:] == ["--version"]:
                print("mine 1.2.3\\nextra")
            else:
                sys.exit(2)
        ''')
        self.assertEqual(check.host_version(program), "mine 1.2.3")

    def test_host_version_falls_back_to_stderr(self):
        """Given a program that writes --version only on stderr; when asked; then that line is used."""
        program = self.write_program('''
            import sys
            if sys.argv[1:] == ["--version"]:
                print("mine 9.0", file=sys.stderr)
        ''')
        self.assertEqual(check.host_version(program), "mine 9.0")

    def test_host_version_is_none_when_unreadable(self):
        """Given a missing program; when asked its version; then None is returned."""
        self.assertIsNone(check.host_version(str(self.root / "missing")))

    def test_main_prints_version_warns_on_change_and_writes_json(self):
        """Given a host whose --version changes mid-run; when main finishes; then the version is
        printed, a warning names both values, and the JSON line records them."""
        program = self.write_program('''
            import pathlib, sys
            stamp = pathlib.Path(sys.argv[0] + ".n")
            n = int(stamp.read_text()) if stamp.exists() else 0
            stamp.write_text(str(n + 1))
            if sys.argv[1:] == ["--version"]:
                print(f"mine 1.{n}")
                raise SystemExit(0)
            raise SystemExit(0)
        ''')
        log = self.root / "results.jsonl"
        rows = [check.row("connects and lists the tools", "pass", "scripted")]
        def fake_exchange(root, host, wait_s, limit_s, dead):
            return rows, 0

        with mock.patch.object(check, "exchange", fake_exchange), \
                mock.patch.object(check.shutil, "which", side_effect=lambda p: p if p in (program, "tmux") else None), \
                mock.patch("sys.stdout", new_callable=io.StringIO) as out:
            code = check.main(["--name", "mine", "--json", str(log), "--", program, "{prompt}"])
        self.assertEqual(code, 2)                      # interrupt checks not tested without --tui
        text = out.getvalue()
        self.assertIn("host version: mine 1.0", text)
        self.assertIn("warning: host version changed during the run (mine 1.0 -> mine 1.1)", text)
        self.assertIn("some hosts update themselves", text)
        record = json.loads(log.read_text().splitlines()[0])
        self.assertEqual(record["host"], "mine")
        self.assertEqual(record["version"], "mine 1.0")
        self.assertEqual(record["version_after"], "mine 1.1")
        self.assertEqual(record["results"], rows)

    def test_main_json_omits_version_after_when_unchanged(self):
        """Given a stable --version; when main writes JSON; then only version is stored."""
        program = self.write_program('''
            import sys
            if sys.argv[1:] == ["--version"]:
                print("mine 2.0")
                raise SystemExit(0)
            raise SystemExit(0)
        ''')
        log = self.root / "stable.jsonl"
        rows = [check.row("connects and lists the tools", "pass")]

        with mock.patch.object(check, "exchange", lambda *a, **k: (rows, 0)), \
                mock.patch.object(check.shutil, "which", side_effect=lambda p: p if p == program else None), \
                mock.patch("sys.stdout", new_callable=io.StringIO):
            check.main(["--name", "stable", "--json", str(log), "--", program, "{prompt}"])
        record = json.loads(log.read_text().splitlines()[0])
        self.assertEqual(record["version"], "mine 2.0")
        self.assertNotIn("version_after", record)


class Interrupts(unittest.TestCase):
    """The interactive session needs tmux and a real host, so only its verdicts are tested here."""

    def verdicts(self, *steps, gone=False, stopped=0.1):
        events = []
        for at, pid, way, message in steps:
            events.append({"t": at, "pid": pid, "way": way, "message": message})
        facts = {"exit": 0, "interrupted_at": 5, "server_gone": gone, "started": 1, "stopped_after_s": stopped, "live_after": []}
        return [r["verdict"] for r in check.judge_interrupt(events, facts)]

    WAIT = (1, 7, "in", {"id": 1, "method": "tools/call", "params": {"name": "wait"}})
    CANCEL = (6, 7, "in", {"method": "notifications/cancelled", "params": {"requestId": 1}})

    def whoami(self, pid=7, at=8):
        result = {"content": [{"type": "text", "text": json.dumps({"alias": "guest"})}]}
        return ((at, pid, "in", {"id": 2, "method": "tools/call", "params": {"name": "whoami"}}),
                (at, pid, "out", {"id": 2, "result": result}))

    def test_cancelled_then_used_again(self):
        self.assertEqual(self.verdicts(self.WAIT, self.CANCEL, *self.whoami()), ["pass"] * 3)

    def test_no_cancellation_is_a_failure(self):
        self.assertEqual(self.verdicts(self.WAIT, *self.whoami()), ["fail", "pass", "pass"])

    def test_a_cancellation_of_another_request_does_not_count(self):
        other = (6, 7, "in", {"method": "notifications/cancelled", "params": {"requestId": 9}})
        self.assertEqual(self.verdicts(self.WAIT, other)[0], "fail")

    def test_a_call_before_the_interrupt_does_not_count(self):
        self.assertEqual(self.verdicts(self.WAIT, self.CANCEL, *self.whoami(at=2))[1], "not seen")

    def test_a_host_that_closed_the_server_lost_its_tools(self):
        self.assertEqual(self.verdicts(self.WAIT, gone=True)[:2], ["fail", "fail"])

    def test_a_server_left_behind_fails(self):
        self.assertEqual(self.verdicts(self.WAIT, self.CANCEL, stopped=None)[2], "fail")


if __name__ == "__main__":
    unittest.main()
