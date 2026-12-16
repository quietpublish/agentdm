"""Shared host identification for stdio startup and session breadcrumbs."""
import os
import shlex
import subprocess

FAMILIES = {"claude": "claude-code", "codex": "codex", "gemini": "gemini-cli", "cursor-agent": "cursor"}
RUNTIME_VALUE_OPTIONS = {
    "-r", "--require", "--preload", "--import", "--loader", "--experimental-loader",
    "--max-old-space-size", "--max_old_space_size", "--env-file", "--conditions", "-C",
}


def ps(pid, column):
    try:
        return subprocess.run(["ps", "-o", column + "=", "-p", str(int(pid))],
                              env=dict(os.environ, LC_ALL="C"), capture_output=True, text=True,
                              timeout=2).stdout.strip()
    except (OSError, ValueError, subprocess.TimeoutExpired):
        return ""


def process_start(pid):
    return ps(pid, "lstart") or None


def _entry_script(arguments):
    """Skip runtime flags without treating preloads or script arguments as hosts."""
    args = iter(arguments)
    for arg in args:
        if arg == "--":
            return next(args, "")
        if arg in ("-", "-e", "--eval", "-p", "--print"):
            return ""
        if arg in RUNTIME_VALUE_OPTIONS:
            next(args, None)
        elif not arg.startswith("-"):
            return arg
    return ""


def host_family(pid):
    command = ps(pid, "command")
    try:
        args = shlex.split(command)
    except ValueError:
        args = command.split()
    if not args:
        return None
    exe = os.path.basename(args[0])
    # ps can print paths containing spaces without quotes. comm identifies the executable.
    if exe not in FAMILIES and exe not in ("node", "bun"):
        exe = os.path.basename(ps(pid, "comm"))
    if exe in ("node", "bun"):
        script = _entry_script(args[1:])
        exe = os.path.basename(script).removesuffix(".js")
    return FAMILIES.get(exe)
