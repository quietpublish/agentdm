"""An update does not reach servers that are already running. Doctor names the sessions left behind."""
import json
from pathlib import Path
import shutil
import subprocess
import sys

from acceptance_support import AcceptanceCase, ROOT
from agentdm.store import resolve_store


class StaleSessions(AcceptanceCase):
    """Uses a disposable agentdm checkout, so an update is a real commit under a real running server."""

    def setUp(self):
        super().setUp()
        self.copy = self.scratch / "install"
        for part in ("agentdm", "bin"):
            shutil.copytree(ROOT / part, self.copy / part, ignore=shutil.ignore_patterns("__pycache__"))
        self.env["PYTHONPATH"] = str(self.copy)
        self.git("init", "-q")
        self.first = self.commit("first")

    def git(self, *arguments):
        return subprocess.run(["git", "-C", str(self.copy), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                               "-c", "commit.gpgsign=false", *arguments],
                              check=True, capture_output=True, text=True, timeout=5, env=self.env).stdout.strip()

    def commit(self, message):
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)
        return self.git("rev-parse", "HEAD")

    def update(self, name="agentdm/cli.py"):
        with open(self.copy / name, "a") as changed:
            changed.write("\n# a later change\n")
        return self.commit("change " + name)

    def doctor(self):
        """The line under each session that says something about its agentdm, by alias."""
        report = subprocess.run([sys.executable, str(self.copy / "bin" / "agentdm"), "doctor"], cwd=self.project,
                                env=self.env, capture_output=True, text=True, timeout=10)
        self.assertEqual(report.returncode, 0, report.stderr)
        self.report, found, alias = report.stdout, {}, None
        for line in report.stdout.splitlines():
            if "unread=" in line:
                alias = line.split()[0]
            elif "agentdm" in line and line.startswith("    "):
                found[alias] = line.strip()
        return found

    def rewrite(self, alias, change):
        store = resolve_store(str(self.project), str(self.state))
        path = Path(store.path, "incarnations", store._alias_current(alias) + ".json")
        record = json.loads(path.read_text())
        change(record)
        path.write_text(json.dumps(record))

    def test_st01_only_the_session_left_behind_is_named(self):
        """Given a running server; when agentdm is updated and another session starts; then only the first is older."""
        self.peer("before", "session-a")
        self.assertEqual(self.doctor(), {})
        new = self.update()
        self.peer("after", "session-b")
        found = self.doctor()
        self.assertEqual(list(found), ["before"], self.report)
        self.assertIn("older agentdm", found["before"])
        self.assertIn(self.first[:7], found["before"])
        self.assertIn(new[:7], self.report.splitlines()[1])

    def test_st02_a_later_registration_keeps_the_startup_revision(self):
        """Given an update; when the old server registers a new alias; then it still counts as older."""
        peer = self.peer("before", "session-a")
        self.update()
        peer.call(2, "register", alias="renamed")
        self.assertFalse(peer.response(2)["result"].get("isError"))
        self.assertIn("older agentdm", self.doctor().get("renamed", ""), self.report)

    def test_st03_a_server_that_recorded_nothing_is_older(self):
        """Servers from before this record existed are the ones already open when it first ships."""
        self.peer("before", "session-a")
        self.rewrite("before", lambda record: record.pop("source"))
        self.assertIn("older agentdm", self.doctor().get("before", ""), self.report)

    def test_st04_an_update_that_leaves_the_code_alone_needs_no_restart(self):
        self.peer("before", "session-a")
        self.update("README.md")
        self.assertEqual(self.doctor(), {}, self.report)

    def test_st05_offline_and_newer_sessions_are_not_named(self):
        gone = self.peer("gone", "session-a")
        gone.close()
        self.update()
        self.peer("newer", "session-b")
        self.git("checkout", "-q", self.first)
        self.assertEqual(self.doctor(), {}, self.report)

    def test_st06_an_unrelated_revision_is_not_called_older(self):
        """Without a shared history the order is unknown. Text from the record never reaches Git or the terminal."""
        self.peer("before", "session-a")
        for revision in ("0" * 40, "--output=pwned", "\033[2J", 7):
            with self.subTest(revision=revision):
                self.rewrite("before", lambda record: record["source"].update(revision=revision))
                found = self.doctor()
                self.assertIn("different agentdm", found.get("before", ""), self.report)
                self.assertNotIn("older agentdm", found["before"])
                self.assertNotIn("\033", self.report)

    def test_st07_without_git_the_version_number_decides(self):
        shutil.rmtree(self.copy / ".git")
        self.peer("before", "session-a")
        self.assertEqual(self.doctor(), {}, self.report)
        self.rewrite("before", lambda record: record["source"].update(version="0.0.1"))
        self.assertIn("older agentdm", self.doctor().get("before", ""), self.report)
