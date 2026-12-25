"""`agentdm setup`: show every change, ask, then link and register. Hosts are recording stand-ins."""
import json
import os
import pty
import shutil
import subprocess
import sys

from acceptance_support import AcceptanceCase, ROOT

# Keeps registrations in a JSON file per host, prints them the way the real CLI does, logs each write.
HOST = r'''#!%s
import json, os, sys
name = os.path.basename(sys.argv[0]); a = sys.argv[1:]
path = os.path.join(os.environ["HOME"], name + ".json")
entry = json.load(open(path)) if os.path.exists(path) else None
def save(value):
    with open(os.path.join(os.environ["HOME"], "writes"), "a") as log: log.write(json.dumps([name, os.getcwd()] + a) + "\n")
    if os.environ.get("FAIL_" + name.upper()) in ("1", a[1]): sys.exit("host refused SECRET")
    if value is None: os.remove(path)
    else: json.dump(value, open(path, "w"))
if a[:2] == ["mcp", "get"]:
    if entry is None: sys.exit("No MCP server named agentdm")
    if entry.get("unreadable"): print("something new"); sys.exit(0)
    if name == "codex":
        print(json.dumps({"name": "agentdm", "enabled": True, "startup_timeout_sec": entry.get("timeout"), "transport":
            {"type": "stdio", "command": entry["cmd"][0], "args": entry["cmd"][1:], "env": entry.get("env")}}))
    else:
        print("agentdm:\n  Scope: " + entry.get("scope", "Local") + " config\n  Status: x\n  Type: stdio\n  Command: "
              + entry["cmd"][0] + "\n  Args: " + " ".join(entry["cmd"][1:]))
        if entry.get("env"): print("  Environment:\n    TOKEN=SECRET")
elif a[:2] == ["mcp", "add"]:
    if entry is not None and name == "claude": sys.exit("already exists")
    save({"cmd": a[a.index("--") + 1:]})
elif a[:2] == ["mcp", "remove"]: save(None)
else: sys.exit("unexpected " + repr(a))
''' % sys.executable


class Setup(AcceptanceCase):
    def setUp(self):
        super().setUp()
        self.home = self.scratch / "home"
        self.tools = self.scratch / "tools"
        self.home.mkdir()
        self.tools.mkdir()
        (self.tools / "git").symlink_to(shutil.which("git"))
        for host in ("claude", "codex"):
            self.host(host)
        self.link = self.home / ".local" / "bin" / "agentdm"
        self.server = str(ROOT / "bin" / "agentdm-server")

    def host(self, name):
        (self.tools / name).write_text(HOST)
        (self.tools / name).chmod(0o755)

    def setup_env(self, **extra):
        env = {k: v for k, v in self.env.items() if k != "PYTHONPATH"}
        return dict(env, HOME=str(self.home), PATH=f"{self.tools}:/usr/bin:/bin", **extra)

    def setup_run(self, *arguments, cwd=None, **extra):
        return subprocess.run([sys.executable, str(ROOT / "bin" / "agentdm"), "setup", *arguments],
                              cwd=cwd or self.project, env=self.setup_env(**extra), capture_output=True, text=True,
                              input="", timeout=30)

    def entry(self, host, value=None):
        path = self.home / (host + ".json")
        if value is not None:
            path.write_text(json.dumps(value))
        return json.loads(path.read_text()) if path.exists() else None

    def writes(self):
        path = self.home / "writes"
        return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []

    def test_su01_without_a_yes_nothing_changes(self):
        """Given nobody to ask; when setup runs; then it lists the changes, makes none and says how to."""
        result = self.setup_run()
        self.assertEqual(result.returncode, 1, result.stderr)
        for expected in (str(self.link), "claude mcp add", "codex mcp add", self.server, "--yes"):
            self.assertIn(expected, result.stdout)
        self.assertEqual(self.writes(), [])
        self.assertFalse(self.link.is_symlink())
        self.assertFalse(self.state.exists())

    def test_su02_a_terminal_answer_decides(self):
        """Given a terminal; when the person answers n, then y; then only y makes the changes."""
        for answer, linked in ((b"n\n", False), (b"\n", False), (b"y\n", True)):
            with self.subTest(answer=answer):
                master, slave = pty.openpty()
                try:
                    os.write(master, answer)
                    result = subprocess.run([sys.executable, str(ROOT / "bin" / "agentdm"), "setup"], cwd=self.project,
                                            env=self.setup_env(), stdin=slave, capture_output=True, text=True, timeout=30)
                finally:
                    os.close(master)
                    os.close(slave)
                self.assertEqual(self.link.is_symlink(), linked, result.stdout + result.stderr)
                self.assertEqual(bool(self.writes()), linked)

    def test_su03_yes_links_registers_and_is_repeatable(self):
        """Given two hosts; when setup --yes runs twice from a subfolder; then the first links and registers
        for the project, and the second finds nothing to do."""
        nested = self.project / "nested"
        nested.mkdir()
        first = self.setup_run("--yes", cwd=nested)
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertEqual(os.path.realpath(self.link), str(ROOT / "bin" / "agentdm"))
        for host in ("claude", "codex"):
            command = self.entry(host)["cmd"]
            self.assertTrue(os.path.isabs(command[0]))
            self.assertEqual(command[1:], [self.server])
        claude = next(w for w in self.writes() if w[0] == "claude")
        self.assertEqual(claude[1], os.path.realpath(self.project))
        self.assertIn("local", claude)
        self.assertIn("export PATH=", first.stdout)
        self.assertFalse(self.state.exists(), "the connection check must not register a session")
        before = self.writes()
        second = self.setup_run("--yes")
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("Nothing to change", second.stdout)
        self.assertEqual(self.writes(), before)

    def test_su04_a_moved_checkout_is_repaired(self):
        """Given a link and plain registrations to an old copy; when setup --yes runs; then all point here."""
        self.link.parent.mkdir(parents=True)
        self.link.symlink_to("/gone/agentdm/bin/agentdm")
        for host in ("claude", "codex"):
            self.entry(host, {"cmd": [sys.executable, "/gone/agentdm/bin/agentdm-server"]})
        result = self.setup_run("--yes")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("/gone/agentdm", result.stdout)
        self.assertEqual(os.path.realpath(self.link), str(ROOT / "bin" / "agentdm"))
        for host in ("claude", "codex"):
            self.assertEqual(self.entry(host)["cmd"][1:], [self.server])

    def test_su05_anything_customised_is_left_alone(self):
        """Given registrations setup cannot safely rebuild; when it runs; then it leaves each, says so,
        prints no secret, and reports that it is unfinished."""
        old = [sys.executable, "/gone/agentdm/bin/agentdm-server"]
        for host, entry in (("claude", {"cmd": old, "env": {"TOKEN": "SECRET"}}), ("codex", {"cmd": old, "env": {"TOKEN": "SECRET"}}),
                            ("codex", {"cmd": old, "timeout": 30}), ("claude", {"cmd": old, "scope": "User"}),
                            ("claude", {"cmd": ["/opt/wrapper", "agentdm"]}), ("codex", {"cmd": ["/opt/wrapper", "agentdm"]}),
                            ("claude", {"cmd": old, "unreadable": True}), ("codex", {"cmd": old, "unreadable": True})):
            with self.subTest(host=host, entry=entry):
                self.entry(host, entry)
                result = self.setup_run("--yes", "--host", host)
                self.assertEqual(self.entry(host), entry)
                self.assertEqual(result.returncode, 1)
                self.assertIn("left alone", result.stdout)
                self.assertNotIn("SECRET", result.stdout + result.stderr)

    def test_su06_a_file_at_the_link_is_never_replaced(self):
        """Given a real file, or a link to another program, where the link goes; then it survives."""
        self.link.parent.mkdir(parents=True)
        for make in (lambda: self.link.write_text("mine"), lambda: self.link.symlink_to("/usr/bin/true")):
            make()
            before = os.readlink(self.link) if self.link.is_symlink() else self.link.read_text()
            result = self.setup_run("--yes")
            after = os.readlink(self.link) if self.link.is_symlink() else self.link.read_text()
            self.assertEqual(after, before)
            self.assertEqual(result.returncode, 1)
            self.assertIn("left alone", result.stdout)
            self.link.unlink()

    def test_su07_missing_hosts_and_wrong_folders(self):
        """Given one host, no host, an absent chosen host, or no project; then setup says what it can do."""
        (self.tools / "codex").unlink()
        one = self.setup_run("--yes")
        self.assertEqual(one.returncode, 0, one.stdout + one.stderr)
        self.assertIn("Codex: not installed", one.stdout)
        self.assertEqual(self.setup_run("--yes", "--host", "codex").returncode, 1)
        (self.tools / "claude").unlink()
        self.assertEqual(self.setup_run("--yes").returncode, 1)
        outside = self.setup_run("--yes", cwd=self.scratch)
        self.assertEqual(outside.returncode, 1)
        self.assertIn("not in a Git project", outside.stderr)
        for bad in (("--host",), ("--host", "vim"), ("--force",)):
            self.assertEqual(self.setup_run(*bad).returncode, 2)

    def test_su08_a_failed_replacement_says_how_to_restore(self):
        """Given a host that refuses; when setup replaces its entry; then the failure, the exact command to
        finish by hand and a failing status are shown, and the other host is still set up."""
        self.entry("claude", {"cmd": [sys.executable, "/gone/agentdm/bin/agentdm-server"]})
        result = self.setup_run("--yes", FAIL_CLAUDE="1")
        self.assertEqual(result.returncode, 1)
        self.assertIn("FAILED", result.stdout)
        self.assertIn("claude mcp add", result.stdout.split("FAILED", 1)[1])
        self.assertNotIn("SECRET", result.stdout + result.stderr)
        self.assertEqual(self.entry("codex")["cmd"][1:], [self.server])

    def test_su10_replacing_a_working_copy_is_called_out(self):
        """Given registrations to another copy that still exists; when previewed; then the plan says so."""
        other = self.scratch / "other" / "bin" / "agentdm-server"
        other.parent.mkdir(parents=True)
        other.write_text("")
        for host in ("claude", "codex"):
            self.entry(host, {"cmd": [sys.executable, str(other)]})
        self.assertEqual(self.setup_run().stdout.count("which still exists"), 2)
        other.unlink()
        self.assertNotIn("which still exists", self.setup_run().stdout)

    def test_su09_after_a_half_finished_replacement_only_the_rest_is_shown(self):
        """Given the old entry is removed and adding then fails; then the shown command is only the add."""
        self.entry("claude", {"cmd": [sys.executable, "/gone/agentdm/bin/agentdm-server"]})
        result = self.setup_run("--yes", "--host", "claude", FAIL_CLAUDE="add")
        self.assertEqual(result.returncode, 1)
        shown = result.stdout.split("FAILED", 1)[1]
        self.assertIn("claude mcp add", shown)
        self.assertNotIn("mcp remove", shown)
