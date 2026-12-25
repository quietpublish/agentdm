"""`agentdm setup`: link the human command and register the server with installed hosts.

Every change is listed before it is made. A registration is replaced only when it is a plain agentdm
entry setup could have written; anything customised or unrecognised belongs to its owner.
"""
import json
import os
import shlex
import shutil
import subprocess
import sys
from . import version_text
from .store import AgentdmError, git_root

ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
COMMAND = os.path.join(ROOT, "bin", "agentdm")
SERVER = os.path.join(ROOT, "bin", "agentdm-server")
HOSTS = {"claude": "Claude Code", "codex": "Codex"}


def parse(args):
    """(hosts, yes) for valid arguments, else None."""
    hosts, yes, args = [], False, list(args)
    while args:
        flag = args.pop(0)
        if flag == "--yes":
            yes = True
        elif flag == "--host" and args and args[0] in HOSTS:
            hosts.append(args.pop(0))
        else:
            return None
    return hosts, yes


def _run(command, cwd):
    """(exit status, stdout). Host stderr is dropped: it may repeat configured secrets."""
    try:
        done = subprocess.run(command, cwd=cwd, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        return done.returncode, done.stdout
    except (OSError, subprocess.TimeoutExpired):
        return None, ""


def _claude_entry(text):
    """Claude Code has no JSON form, so read only the labelled lines and refuse when any is missing."""
    fields = {}
    for line in text.splitlines():
        label, colon, value = line.strip().partition(":")
        if colon:
            fields.setdefault(label, value.strip())
    return {"command": fields["Command"], "server": fields["Args"],
            "plain": fields["Scope"].startswith("Local") and "Environment" not in fields}


def _codex_entry(text):
    entry = json.loads(text)
    transport = entry.pop("transport")
    extras = [value for key, value in {**entry, **transport}.items()
              if key not in ("name", "enabled", "type", "command", "args")]
    return {"command": transport["command"], "server": " ".join(transport["args"]),
            "plain": entry["enabled"] is True and not any(extras)}


def _link_step(path):
    if os.path.realpath(path) == COMMAND:
        return "ok", "already linked", []
    if not os.path.lexists(path):
        return "do", f"link {path} -> {COMMAND}", []
    target = os.readlink(path) if os.path.islink(path) else ""
    if target.endswith("/bin/agentdm"):
        return "do", f"link {path} -> {COMMAND}\n      (replaces the link to {target})", []
    return "left", f"{path} exists and is not a link to agentdm; left alone", []


def _host_step(host, project):
    add = {"claude": ["claude", "mcp", "add", "--scope", "local", "--transport", "stdio", "agentdm", "--"],
           "codex": ["codex", "mcp", "add", "agentdm", "--"]}[host] + [sys.executable, SERVER]
    reach = f"for this project ({project})" if host == "claude" else "for all your projects"
    status, text = _run([host, "mcp", "get", "agentdm"] + (["--json"] if host == "codex" else []), project)
    if status is None:
        return "left", "did not answer `mcp get`; left alone", []
    if status:
        return "do", f"register {reach}\n      {shlex.join(add)}", [add]
    try:
        entry = _claude_entry(text) if host == "claude" else _codex_entry(text)
    except (ValueError, KeyError, TypeError, AttributeError):
        return "left", "has an agentdm registration this version cannot read; left alone", []
    if os.path.realpath(entry["server"]) == SERVER and shutil.which(entry["command"]):
        return "ok", "already registered", []
    if not entry["plain"] or not entry["server"].endswith("/bin/agentdm-server"):
        return "left", ("has an agentdm registration in another scope or with its own settings,\n"
                        "      and it does not start this copy; left alone.\n"
                        f"      See it with: {host} mcp get agentdm"), []
    # Codex overwrites on add; Claude Code refuses until the old entry is gone.
    remove = [["claude", "mcp", "remove", "--scope", "local", "agentdm"]] if host == "claude" else []
    old = entry["server"] + (", which still exists" if os.path.exists(entry["server"]) else "")
    return "do", f"re-register {reach}\n      {shlex.join(add)}\n      (replaces {old})", remove + [add]


def _server_starts():
    """One real handshake. The unattended marker keeps it from recording a session."""
    hello = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
    try:
        done = subprocess.run([sys.executable, SERVER], input=json.dumps(hello) + "\n", capture_output=True, text=True,
                              timeout=30, env=dict(os.environ, AGENTDM_DISABLE="1"))
        return json.loads(done.stdout.splitlines()[0])["result"]["serverInfo"]["name"] == "agentdm"
    except (OSError, subprocess.TimeoutExpired, ValueError, LookupError, TypeError):
        return False


def _confirmed(yes):
    if yes:
        return True
    if not sys.stdin.isatty():
        print("\nNothing changed. Run again with --yes to make these changes.")
        return False
    try:
        answer = input("\nMake these changes? [y/N] ")
    except EOFError:
        answer = ""
    if answer.strip().lower() in ("y", "yes"):
        return True
    print("Nothing changed.")
    return False


def setup(project, chosen, yes):
    project = git_root(project)
    if not _server_starts():
        raise AgentdmError(f"the server does not start with {sys.executable}; nothing changed")
    link = os.path.expanduser("~/.local/bin/agentdm")
    print(f"{version_text()}\nProject: {project}\n")
    if project == ROOT:
        print("This is agentdm's own checkout. To coordinate another project, run setup from that project.\n")
    steps = [("Command", link, _link_step(link))]
    unfinished = False
    for host in chosen or HOSTS:
        if shutil.which(host):
            steps.append((HOSTS[host], host, _host_step(host, project)))
        else:
            print(f"  {HOSTS[host]}: not installed (no `{host}` on PATH)")
            unfinished |= bool(chosen)
    for label, _, (_, text, _) in steps:
        print(f"  {label}: {text}")
    unfinished |= len(steps) == 1 or any(step[0] == "left" for _, _, step in steps)
    todo = [step for step in steps if step[2][0] == "do"]
    if not todo:
        print("\nNothing to change.")
    elif not _confirmed(yes):
        return 1
    else:
        print()
    for label, target, (_, _, commands) in todo:
        if target == link:
            try:
                os.makedirs(os.path.dirname(link), exist_ok=True)
                if os.path.islink(link):
                    os.remove(link)
                os.symlink(COMMAND, link)            # refuses if a file appeared since the plan was shown
                done = True
            except OSError:
                done = False
            by_hand = f"ln -s {shlex.quote(COMMAND)} {shlex.quote(link)}"
        else:
            left = list(commands)
            while left and _run(left[0], project)[0] == 0:
                left.pop(0)
            done = not left
            by_hand = " && ".join(shlex.join(command) for command in left)
        print(f"  {label}: " + ("done" if done else f"FAILED. To finish by hand, from {project}:\n      {by_hand}"))
        unfinished |= not done
    if shutil.which("agentdm") is None:
        print('\nTo use `agentdm` in new terminals, add this line to ~/.zshrc or ~/.bashrc:\n'
              '  export PATH="$HOME/.local/bin:$PATH"')
    if len(steps) > 1 and not unfinished:
        print("\nStart a new agent session in this project, then ask it to call agentdm's whoami tool.")
    return int(unfinished)
