"""Optional, bounded Git observations. No content, patch, commit log or author data."""
import hashlib
import os
import re
import subprocess
import tempfile
import time

MAX_ROWS = 50
MAX_BYTES = 1024 * 1024


def observe(root, paths, start=None):
    """Sample one checkout before a claim or at release. A failed sample cannot veto release."""
    deadline = time.monotonic() + 3
    checkout = hashlib.sha256(os.fsencode(os.path.realpath(root))).hexdigest()

    overrides = []

    def git(*args):
        env = dict(os.environ, GIT_ALLOW_PROTOCOL="", GIT_NO_LAZY_FETCH="1", GIT_TERMINAL_PROMPT="0")
        cmd = ["git", "--no-optional-locks", "--literal-pathspecs", "-c", "core.fsmonitor=false",
               "-C", root, *overrides, *args]
        with tempfile.TemporaryFile() as output:
            subprocess.run(cmd, env=env, stdin=subprocess.DEVNULL, stdout=output,
                           stderr=subprocess.DEVNULL, timeout=max(0, deadline - time.monotonic()), check=True)
            if output.tell() > MAX_BYTES:
                raise ValueError("Git observation too large")
            output.seek(0)
            return output.read().decode("utf-8")

    def head():
        return git("rev-parse", "--verify", "HEAD^{commit}").strip()

    try:
        if start is not None and start.get("checkout") != checkout:
            return {"status": "unavailable"}
        current = head()
        # A status scan can otherwise start a clean or process filter. Fail if conversion is needed.
        keys = git("config", "--null", "--name-only", "--list").split("\0")
        for driver in sorted({k.rsplit(".", 1)[0] for k in keys
                              if k.startswith("filter.") and k.endswith((".clean", ".process"))}):
            overrides.extend(["-c", driver + ".clean=", "-c", driver + ".process=", "-c", driver + ".required=true"])
        raw = git("status", "--porcelain=v1", "-z", "--no-renames", "--untracked-files=all",
                  "--ignore-submodules=all", "--", *paths)
        dirty = [[row[:2], row[3:]] for row in raw.split("\0") if row]
        if head() != current:
            return {"status": "unavailable"}
        if start is None:
            return {"checkout": checkout, "base": current, "dirty_before": dirty[:MAX_ROWS],
                    "truncated": len(dirty) > MAX_ROWS}
        base = start["base"]
        if not re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", base):
            return {"status": "unavailable"}
        behind, ahead = map(int, git("rev-list", "--left-right", "--count", base + "..." + current).split())
        fields = git("diff-tree", "-r", "--no-renames", "--no-ext-diff", "--no-textconv",
                     "--name-status", "-z", base, current, "--", *paths).split("\0")[:-1]
        changes = [list(pair) for pair in zip(fields[::2], fields[1::2])]
        return {"status": "ok", "base": base, "head": current,
                "commits_ahead": ahead if behind == 0 else None,
                "committed": changes[:MAX_ROWS], "dirty_before": start["dirty_before"],
                "dirty_after": dirty[:MAX_ROWS],
                "truncated": start["truncated"] or max(len(dirty), len(changes)) > MAX_ROWS}
    except (OSError, subprocess.SubprocessError, ValueError, TypeError, KeyError, AttributeError):
        return {"status": "unavailable"}
