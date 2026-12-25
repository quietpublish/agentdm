"""What a newcomer meets first: links on PATH, wrong folders, versions, a server started by hand."""
import os
import pty
import signal
import subprocess
import sys
import time

from acceptance_support import AcceptanceCase, ROOT


class FirstRun(AcceptanceCase):
    def run_script(self, script, *arguments, cwd=None):
        return subprocess.run([sys.executable, str(script), *arguments], cwd=cwd or self.project, env=self.bare_env(),
                              capture_output=True, text=True, input="", timeout=10)

    def bare_env(self):
        # PYTHONPATH would hide a launcher that cannot find its own package.
        return {key: value for key, value in self.env.items() if key != "PYTHONPATH"}

    def test_fr01_launchers_work_through_a_link(self):
        """Given links to both launchers in another folder; when run; then each finds its own package."""
        for name in ("agentdm", "agentdm-server"):
            with self.subTest(name=name):
                link = self.scratch / name
                link.symlink_to(ROOT / "bin" / name)
                result = self.run_script(link, "--help")
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(name, result.stdout)

    def test_fr02_every_view_names_the_wrong_folder(self):
        """Given a folder outside Git; when a command needs a project; then it says so and what to do."""
        for arguments in (("who",), ("watch", "--once"), ("doctor",), ("check", "a")):
            with self.subTest(arguments=arguments):
                result = self.run_script(ROOT / "bin" / "agentdm", *arguments, cwd=self.scratch)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn("not in a Git project", result.stderr)
                self.assertIn("AGENTDM_PROJECT_DIR", result.stderr)
                self.assertNotIn("rev-parse", result.stderr)
        self.assertFalse(self.state.exists())

    def test_fr03_version_identifies_the_checkout(self):
        """Given no project; when asked its version; then both launchers name the version and location."""
        for name in ("agentdm", "agentdm-server"):
            with self.subTest(name=name):
                result = self.run_script(ROOT / "bin" / name, "--version", cwd=self.scratch)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertRegex(result.stdout, r"^agentdm \d+\.\d+\.\d+")
                self.assertIn(str(ROOT), result.stdout)
        self.assertFalse(self.state.exists())

    def test_fr04_server_help_registers_nobody(self):
        """Given a project; when a person asks the server for help; then no session is recorded."""
        self.run_script(ROOT / "bin" / "agentdm-server", "--help")
        self.assertFalse(self.state.exists())

    def test_fr05_server_started_by_hand_explains_itself_and_stops_cleanly(self):
        """Given a terminal on stdin; when a person starts the server then presses Ctrl-C; then it says
        what it is waiting for and ends without a traceback."""
        log = self.scratch / "stderr"
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        with log.open("w") as stderr:
            process = subprocess.Popen([sys.executable, str(ROOT / "bin" / "agentdm-server")], cwd=self.project,
                                       env=self.bare_env(), stdin=slave, stdout=subprocess.DEVNULL, stderr=stderr,
                                       # a shell's background job ignores Ctrl-C and would pass that on
                                       preexec_fn=lambda: signal.signal(signal.SIGINT, signal.SIG_DFL))
        try:
            deadline = time.monotonic() + 5
            while "Ctrl-C" not in log.read_text() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertIn("Ctrl-C", log.read_text())
            time.sleep(0.2)                               # past the hint and into the read
            process.send_signal(signal.SIGINT)
            self.assertEqual(process.wait(timeout=5), 130)
            self.assertNotIn("Traceback", log.read_text())
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()

    def test_fr06_an_unknown_message_id_is_called_unknown(self):
        """Given an ID no mailbox holds; when it is acknowledged or accepted; then the ID is the problem."""
        for command in ("ack", "accept"):
            with self.subTest(command=command):
                result = self.run_script(ROOT / "bin" / "agentdm", command, "<nope@agentdm>")
                self.assertEqual(result.returncode, 1)
                self.assertIn("no message with that ID", result.stderr)
