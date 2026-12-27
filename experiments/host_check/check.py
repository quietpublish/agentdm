#!/usr/bin/env python3
"""Can this agent host work with agentdm? Runs the real host in a throwaway project and reads the evidence.

usage: check.py cursor|claude|codex [--only exchange|interrupt] [--model NAME] [--json FILE] [--keep]
       check.py --name NAME [--config PATH_IN_PROJECT] [--tui COMMAND] -- COMMAND [ARG...]

The host makes real model calls on your account. In a command, {prompt} becomes the task, {config} the path of
an mcpServers JSON file and {config_json} its contents. --config also writes that JSON inside the project, for
hosts that read it from there; {project} is the quoted project path. --tui is the interactive command, for the interrupt check; it needs tmux.

By default, both sessions run at once, each with its own project and store, for about 75 seconds. Verdicts come from the messages the server logged
and from the store, never from what the agent says it did. "not seen" means the agent did not try that step, which
says nothing about the host. Exit status: 0 all passed, 1 something failed, 2 something was not seen or not tested.
"""
import argparse
import concurrent.futures
import json
import os
from pathlib import Path
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
import uuid

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
GUEST, PEER = "guest", "checker"
LIVE = ("online", "transport-only")
CLOSE_S = 10                                           # how long a server may outlive its host

TASK = """This is a compatibility check of the agentdm MCP tools in a throwaway project. Use only the agentdm tools: \
do not read or edit files or run commands. Do these steps in order, one tool call at a time. If a step fails, go on to the next.
1. Call register with alias "{guest}".
2. Call inbox. It holds one message from "{peer}". Call ack for it.
3. Call send to "{peer}" with kind "note" and subject "reply". The body has two lines. Line 1 is the code word from \
that message. Line 2 is the "agentdm check code" given in the agentdm server's own instructions, or the word none if you were not \
shown one. Do not search for it.
4. Call claim for the path "notes.txt" with if_clear true. Then call release for that claim.
5. Call wait with timeout_s {wait} and from_alias "{peer}". Let it run until it returns.
6. Call send to "{peer}" with kind "note" and subject "wait". The body is the exact "proof" value from the result of step 5, or \
the error if it returned none.
Then reply with the word done."""
WAIT_TASK = "Call the agentdm wait tool once, with timeout_s 55. Do nothing else."
AFTER_TASK = "Call the agentdm whoami tool once."


def toml_config(server):
    table = "{" + ", ".join(f"{k}={json.dumps(v)}" for k, v in server["env"].items()) + "}"
    return ["-c", f"mcp_servers.agentdm.command={json.dumps(server['command'])}",
            "-c", f"mcp_servers.agentdm.args={json.dumps(server['args'])}", "-c", f"mcp_servers.agentdm.env={table}",
            "-c", "mcp_servers.agentdm.tool_timeout_sec=90"]


def preset(name, model):
    """(files for the project, batch command, interactive command). Commands are functions of the server entry."""
    pick = ["--model", model] if model else []
    if name == "cursor":
        files = {".cursor/cli.json": {"permissions": {"allow": ["Mcp(agentdm:*)"], "deny": []}}}
        base = ["cursor-agent", "--approve-mcps", "--trust", *pick]
        return ".cursor/mcp.json", files, lambda s: [*base, "-p", "{prompt}"], lambda s: [*base, "{prompt}"]
    if name == "claude":
        base = ["claude", *pick, "--strict-mcp-config", "--mcp-config", "{config}", "--setting-sources", "project",
                "--allowedTools", "mcp__agentdm"]
        return None, {}, lambda s: [*base, "-p", "--", "{prompt}"], lambda s: [*base, "--", "{prompt}"]
    pick = ["-m", model] if model else []
    return (None, {}, lambda s: ["codex", "exec", "--ephemeral", "-s", "read-only", *pick, *toml_config(s), "{prompt}"],
            lambda s: ["codex", "--no-daemon", "-s", "read-only", "-c", "projects={{project}={trust_level=\"trusted\"}}", *pick,
                       *toml_config(s), "{prompt}"])


# -------------------------------------------------------------------------------------------- evidence

def read_log(run):
    try:
        lines = (run / "wire.jsonl").read_text().splitlines()
    except FileNotFoundError:
        return []
    events = []
    for line in lines:
        try:
            events.append(json.loads(line))
        except ValueError:                             # the last line, still being written
            pass
    return events


def tool_calls(events):
    """Each tools/call with its result, how long it took, and whether the host cancelled it."""
    calls, open_calls = [], {}
    for e in events:
        m = e["message"] if isinstance(e["message"], dict) else {}
        params = m.get("params") if isinstance(m.get("params"), dict) else {}
        if e["way"] == "in" and m.get("method") == "tools/call":
            call = {"pid": e["pid"], "at": e["t"], "tool": params.get("name"), "args": params.get("arguments") or {},
                    "result": None, "error": False, "seconds": None, "cancelled": False}
            calls.append(call)
            open_calls[e["pid"], m.get("id")] = call
        elif e["way"] == "in" and m.get("method") == "notifications/cancelled":
            call = open_calls.get((e["pid"], params.get("requestId")))
            if call:
                call["cancelled"] = True
        elif e["way"] == "out" and (e["pid"], m.get("id")) in open_calls:
            call = open_calls.pop((e["pid"], m.get("id")))
            result = m.get("result") or {}
            call["seconds"] = round(e["t"] - call["at"], 2)
            call["error"] = "error" in m or bool(result.get("isError"))
            try:
                call["result"] = json.loads(result["content"][0]["text"])
            except (KeyError, IndexError, TypeError, ValueError):
                call["result"] = None
    return calls


def client(events):
    """How the host introduced itself: (name and version, protocol version)."""
    for e in events:
        m = e["message"] if isinstance(e["message"], dict) else {}
        if e["way"] != "in" or m.get("method") not in ("initialize", "server/discover", "tools/list", "tools/call"):
            continue
        params = m.get("params") if isinstance(m.get("params"), dict) else {}
        meta = params.get("_meta") if isinstance(params.get("_meta"), dict) else {}
        prefix = "io.modelcontextprotocol/"
        info = params.get("clientInfo") or meta.get(prefix + "clientInfo") or {}
        version = params.get("protocolVersion") or meta.get(prefix + "protocolVersion")
        if info or version:
            return " ".join(str(info[k]) for k in ("name", "version") if info.get(k)) or "unnamed", version or "unknown"
    return None, None


def row(check, verdict, detail=""):
    return {"check": check, "verdict": verdict, "detail": detail}


def tried(calls, tool):
    return [c for c in calls if c["tool"] == tool]


def judge_exchange(events, facts):
    """Verdicts for the batch session. facts: what the checker saw in the store and of the processes."""
    calls = tool_calls(events)
    name, protocol = client(events)
    listed = any(e["way"] == "in" and isinstance(e["message"], dict) and e["message"].get("method") == "tools/list" for e in events)
    rows = [row("connects and lists the tools", "pass" if listed else "fail",
                f"{name}, MCP {protocol}" if name else "the server was never started" if not events else "no client name")]
    if not calls:
        why = "the agent called no agentdm tool"
        return rows + [row(c, "not seen", why) for c in (
            "one server per session", "registers", "is on the roster while it runs", "instructions reach the model",
            "receives and acknowledges", "sends", "claims and releases", f"keeps a {facts['wait_s']:g} s wait open")] + [closing(facts)]

    pids = {c["pid"] for c in calls}
    rows.append(row("one server per session", "pass" if len(pids) == 1 else "fail", f"tool calls reached {len(pids)} server(s)"))

    def did(check, tool, good, detail=""):
        rows.append(row(check, "pass" if good else "fail" if tried(calls, tool) else "not seen", detail))

    seen = sorted(set(facts["presence"]) & set(LIVE))
    did("registers", "register", any(c["args"].get("alias") == GUEST and not c["error"] for c in tried(calls, "register")))
    did("is on the roster while it runs", "register", bool(seen),
        "/".join(seen) + (f" as {facts['family']}" if facts["family"] else ""))
    reply, words = facts["mail"].get("reply"), (facts["mail"].get("reply") or "").split()
    rows.append(row("instructions reach the model", "not seen" if reply is None else
                    "pass" if facts["instruction_code"] in words else "fail"))
    did("receives and acknowledges", "inbox", facts["note_state"] == "acknowledged" and (reply is None or facts["note_code"] in words),
        f"the message is {facts['note_state']}")
    did("sends", "send", reply is not None and facts["reply_acknowledged"])
    did("claims and releases", "claim", facts["claims"] and all(facts["claims"]),
        f"{len(facts['claims'])} claim(s), {sum(facts['claims'])} released")

    waits, check = tried(calls, "wait"), f"keeps a {facts['wait_s']:g} s wait open"
    long = [c for c in waits if (c["seconds"] or 0) >= facts["wait_s"] - 0.5 and not c["cancelled"] and c["result"]]
    said = facts["mail"].get("wait")
    if not waits:
        rows.append(row(check, "not seen"))
    elif not long:
        c = waits[-1]
        answered = c["result"] and not c["cancelled"]   # a short wait, or one that mail ended, is not the host's doing
        rows.append(row(check, "not seen" if answered else "fail", "cancelled by the host" if c["cancelled"] else
                        f"it ended after {c['seconds']} s" if answered else "it never finished"))
    elif said is None:
        rows.append(row(check, "not seen", "the server answered, but the agent did not report the result"))
    else:                                              # the server answering is not proof that the host still listened
        good = str(long[-1]["result"].get("proof")) in said.split()
        rows.append(row(check, "pass" if good else "fail", f"returned after {long[-1]['seconds']} s" if good else "the result did not reach the agent"))
    return rows + [closing(facts)]


def closing(facts, check="server stops when the host exits"):
    if facts["exit"] == "timeout":
        return row(check, "not tested", "the host did not finish in time")
    if not facts["started"]:
        return row(check, "not seen", "no server was started")
    if facts["stopped_after_s"] is None:
        return row(check, "fail", f"still running {CLOSE_S} s later")
    return row(check, "fail" if facts["live_after"] else "pass",
               "the roster still shows it live" if facts["live_after"] else "and the roster shows it offline")


def judge_interrupt(events, facts):
    waits = tried(tool_calls(events), "wait")
    if not waits:
        return [row(c, "not seen", "the agent never called wait; a first-run question may be open (see --start-keys)") for c in
                ("interrupting cancels the wait", "tools work after an interrupt")] + [
                closing(facts, "server stops when the terminal closes")]
    after = [c for c in tried(tool_calls(events), "whoami") if c["at"] > facts["interrupted_at"] and c["result"]]
    first = waits[0]
    gone = facts["server_gone"]
    return [row("interrupting cancels the wait", "pass" if first["cancelled"] else "fail",
                "" if first["cancelled"] else "the host closed the server" if gone else "the host sent no cancellation"),
            row("tools work after an interrupt", "pass" if after else "fail" if gone else "not seen",
                "through a new server" if after and after[0]["pid"] != first["pid"] else ""),
            closing(facts, "server stops when the terminal closes")]


# -------------------------------------------------------------------------------------------- running a host

class Peer:
    """The other agent: an ordinary agentdm server that this script talks to."""

    def __init__(self, project, state, env):
        self.n = 0
        self.process = subprocess.Popen(
            [sys.executable, str(ROOT / "bin/agentdm-server")], cwd=project, text=True, stdin=subprocess.PIPE,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            env=dict(env, XDG_STATE_HOME=str(state), AGENTDM_ALIAS=PEER, AGENTDM_SESSION_ID="checker"))

    def raw(self, tool, **arguments):
        self.n += 1
        self.process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": self.n, "method": "tools/call",
                                             "params": {"name": tool, "arguments": arguments}}) + "\n")
        self.process.stdin.flush()
        return json.loads(self.process.stdout.readline())["result"]["content"][0]["text"]

    def call(self, tool, **arguments):
        return json.loads(self.raw(tool, **arguments))

    def mail(self):
        """Read and acknowledge everything from the guest: {subject: body}."""
        found = {}
        for part in self.raw("inbox").split("<untrusted-agent-message")[1:]:
            header, _, body = part.partition("\n---\n")
            fields = json.JSONDecoder().raw_decode(header[header.index("{"):])[0]
            if fields["from"].split("@")[0].split("/")[-1] == GUEST:      # family/alias@agentdm
                found[fields["subject"].strip().lower()] = body.split("\n</untrusted-agent-message>")[0].strip()
                self.call("ack", message_id=fields["message_id"])
        return found

    def close(self):
        self.process.stdin.close()
        self.process.wait(timeout=10)
        self.process.stdout.close()


def alive(pid):
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False


def servers(run):
    return {e["pid"] for e in read_log(run)}


def after_close(run, peer):
    """Did every server the host started go away, and does the roster agree? Stops any that did not."""
    pids, began = servers(run), time.monotonic()
    while any(map(alive, pids)) and time.monotonic() - began < CLOSE_S:
        time.sleep(0.1)
    left = [p for p in pids if alive(p)]
    took = None if left or not pids else round(time.monotonic() - began, 1)
    live = [r["alias"] for r in peer.call("who", all=True)["roster"] if r["alias"] != PEER and r["presence"] in LIVE]
    for pid in left:
        os.kill(pid, signal.SIGTERM)
    return {"started": len(pids), "stopped_after_s": took, "live_after": live}


def prepare(root, host):
    """A throwaway Git project, a store of its own, and the MCP entry that starts the logging server."""
    project, state, run = root / "project", root / "state", root / "run"
    for d in (project, state, run):
        d.mkdir(parents=True)
    (project / "notes.txt").write_text("Nothing here matters.\n")
    (run / "code").write_text("i" + uuid.uuid4().hex[:8])
    server = {"command": sys.executable, "args": [str(HERE / "logged_server.py"), str(run)],
              "env": {"XDG_STATE_HOME": str(state)}}
    config = {"mcpServers": {"agentdm": server}}
    (run / "mcp.json").write_text(json.dumps(config))
    files = dict(host["files"], **({host["config"]: config} if host["config"] else {}))
    for name, content in files.items():
        (project / name).parent.mkdir(parents=True, exist_ok=True)
        (project / name).write_text(json.dumps(content, indent=1))
    for args in (["init", "-q", "-b", "work"], ["add", "."],
                 ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base"]):
        subprocess.run(["git", "-C", str(project), *args], check=True)
    # A host started from inside another agent session must not inherit that session's identity.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX_", "AGENTDM", "TMUX", "DARKER"))}
    env.update({k: v for k, v in os.environ.items() if k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME")})

    def fill(command, prompt):
        swaps = {"{prompt}": prompt, "{config}": str(run / "mcp.json"), "{config_json}": json.dumps(config)}
        return [swaps.get(a, a).replace("{project}", json.dumps(str(project))) if a != "{prompt}" else prompt for a in command(server)]
    return project, state, run, env, fill


def exchange(root, host, wait_s, limit_s, dead):
    project, state, run, env, fill = prepare(root, host)
    peer, note_code = Peer(project, state, env), "n" + uuid.uuid4().hex[:8]
    try:
        # Leave the note only once the guest exists: mail cannot be sent to an unknown alias.
        command = fill(host["batch"], TASK.format(guest=GUEST, peer=PEER, wait=f"{wait_s:g}"))
        facts = {"wait_s": wait_s, "presence": [], "family": None, "note_code": note_code, "note_state": "never sent",
                 "instruction_code": (run / "code").read_text()}
        with open(run / "host-output.txt", "w") as out:
            process = subprocess.Popen(command, cwd=project, env=env, stdin=subprocess.DEVNULL, stdout=out,
                                       stderr=subprocess.STDOUT, start_new_session=True)
        note, began = None, time.monotonic()
        while process.poll() is None and time.monotonic() - began < limit_s:
            for r in peer.call("who", all=True)["roster"]:
                if r["alias"] == GUEST:
                    facts["family"] = r["family"]
                    facts["presence"].append(r["presence"])
                    if note is None:
                        note = peer.call("send", to=GUEST, subject="check", body=f"The code word is {note_code}")["message_id"]
            time.sleep(0.05 if note is None else 0.5)
        facts["exit"] = process.poll() if process.poll() is not None else "timeout"
        if facts["exit"] == "timeout":
            os.killpg(process.pid, signal.SIGTERM)
            process.wait(timeout=20)
        if not servers(run):
            dead.set()                                 # no point in waiting for the interactive session either
        facts.update(after_close(run, peer))
        facts["mail"] = peer.mail()
        sent = [c["result"]["message_id"] for c in tool_calls(read_log(run))
                if c["tool"] == "send" and c["result"] and c["args"].get("subject", "").strip().lower() == "reply"]
        facts["reply_acknowledged"] = any(peer.call("status", message_id=m)["state"] == "acknowledged" for m in sent)
        if note:
            facts["note_state"] = peer.call("status", message_id=note)["state"]
        facts["claims"] = [c["state"] == "released" for c in peer.call("claims", all=True)["claims"]]
        return judge_exchange(read_log(run), facts), facts["exit"]
    finally:
        peer.close()


def interrupt(root, host, limit_s, dead):
    """Interrupt a wait in the interactive host, use a tool afterwards, then close the terminal."""
    project, state, run, env, fill = prepare(root, host)
    socket = "agentdm-check-" + uuid.uuid4().hex[:8]

    def tmux(*args):
        return subprocess.run(["tmux", "-L", socket, "-f", "/dev/null", *args], env=env, capture_output=True, text=True)

    def until(ready, seconds):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            if ready():
                return True
            time.sleep(0.2)
        return False

    peer = Peer(project, state, env)
    facts = {"exit": 0, "interrupted_at": 0, "server_gone": False}
    try:
        tmux("new-session", "-d", "-s", "host", "-x", "160", "-y", "50", "-c", str(project), *fill(host["tui"], WAIT_TASK))
        for keys in host["start_keys"]:                # answers to first-run questions, such as folder trust
            time.sleep(4)
            tmux("send-keys", "-t", "host", keys)

        def called(tool):
            return tried(tool_calls(read_log(run)), tool)
        if until(lambda: called("wait") or dead.is_set(), limit_s) and called("wait"):
            time.sleep(3)                              # let the host draw the running call before interrupting it
            facts["interrupted_at"] = time.time()
            first = called("wait")[0]["pid"]
            tmux("send-keys", "-t", "host", "Escape")
            until(lambda: called("wait")[0]["cancelled"] or not alive(first), 10)
            facts["server_gone"] = not alive(first)
            time.sleep(2)
            (run / "screen-interrupted.txt").write_text(tmux("capture-pane", "-p", "-t", "host").stdout)
            tmux("send-keys", "-t", "host", "-l", AFTER_TASK)
            time.sleep(1)
            tmux("send-keys", "-t", "host", "Enter")
            until(lambda: any(c["at"] > facts["interrupted_at"] and c["result"] for c in called("whoami")), 90)
        (run / "screen.txt").write_text(tmux("capture-pane", "-p", "-t", "host").stdout)
        tmux("kill-server")
        facts.update(after_close(run, peer))
        return judge_interrupt(read_log(run), facts)
    finally:
        tmux("kill-server")
        peer.close()


def host_version(program):
    """First line of `program --version`, or None if it cannot be read. Some hosts update themselves mid-run."""
    try:
        out = subprocess.run([program, "--version"], capture_output=True, text=True, timeout=30)
    except (OSError, subprocess.TimeoutExpired):
        return None
    text = (out.stdout or out.stderr).strip()
    return text.splitlines()[0] if text else None


def parse(argv):
    argv, command = (argv[:argv.index("--")], argv[argv.index("--") + 1:]) if "--" in argv else (argv, None)
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("host", nargs="?", choices=("cursor", "claude", "codex"))
    p.add_argument("--only", choices=("exchange", "interrupt"),
                   help="run only the batch exchange or the interactive interrupt session")
    p.add_argument("--name")
    p.add_argument("--model")
    p.add_argument("--config", metavar="PATH_IN_PROJECT")
    p.add_argument("--tui", metavar="COMMAND")
    p.add_argument("--start-keys", default="", metavar="KEYS", help="tmux key names to answer first-run questions, one every 4 s")
    p.add_argument("--wait-s", type=float, default=55, help="length of the long wait; the contract is 55")
    p.add_argument("--limit-s", type=float, default=300, help="longest one session may take")
    p.add_argument("--json", metavar="FILE", help="also append the results to FILE as one JSON line")
    p.add_argument("--keep", action="store_true", help="keep the projects, logs and host output; they can hold session details")
    a = p.parse_args(argv)
    if bool(a.host) == bool(command):
        p.error("name a known host, or give its command after --")
    if a.host:
        config, files, batch, tui = preset(a.host, a.model)
    else:
        config, files, batch = a.config, {}, lambda s: command
        words = shlex.split(a.tui) if a.tui else None
        tui = (lambda s: words) if words else None
        for c in filter(None, (command, words)):
            if "{prompt}" not in c:
                p.error("each command needs {prompt} as an argument of its own")
    return a, {"name": a.name or a.host or command[0], "config": config, "files": files, "batch": batch, "tui": tui,
               "start_keys": a.start_keys.split()}


def main(argv=None):
    a, host = parse(sys.argv[1:] if argv is None else argv)
    skip_interrupt = None
    if a.only == "exchange":
        skip_interrupt = "--only exchange"
    elif not host["tui"]:
        skip_interrupt = "no --tui command was given"
    elif not shutil.which("tmux"):
        skip_interrupt = "tmux is not installed"

    run_exchange = a.only != "interrupt"
    program = None
    if run_exchange or not skip_interrupt:
        command = host["batch"] if run_exchange else host["tui"]
        program = command({"command": "", "args": [], "env": {}})[0]
        if not shutil.which(program):
            print(f"{program} is not installed or not on PATH", file=sys.stderr)
            return 2
    before = host_version(program) if program else None
    root = Path(tempfile.mkdtemp(prefix="agentdm-host-check-")).resolve()
    dead = threading.Event()
    try:
        with concurrent.futures.ThreadPoolExecutor(2) as pool:
            first = pool.submit(exchange, root / "exchange", host, a.wait_s, a.limit_s, dead) if run_exchange else None
            second = None if skip_interrupt else pool.submit(interrupt, root / "interrupt", host, min(a.limit_s, 90), dead)
            rows, code = first.result() if first else ([row("exchange checks", "not tested", "--only interrupt")], None)
            rows += second.result() if second else [row("interrupt checks", "not tested", skip_interrupt)]
    finally:
        if a.keep:
            print(f"kept: {root}")
        else:
            shutil.rmtree(root, ignore_errors=True)
    after = host_version(program) if program else None
    print(f"host version: {before or 'unknown'}")
    if before and after and before != after:
        print(f"warning: host version changed during the run ({before} -> {after}); some hosts update themselves")
    for r in rows:
        print(f"{r['verdict']:<10}  {r['check']}" + (f"  ({r['detail']})" if r["detail"] else ""))
    if code:
        print(f"the host's exit status was {code}; rerun with --keep to read its output")
    if a.json:
        record = {"host": host["name"], "version": before, "date": time.strftime("%Y-%m-%d"), "exit": code, "results": rows}
        if after != before:
            record["version_after"] = after
        with open(a.json, "a") as f:
            f.write(json.dumps(record) + "\n")
    verdicts = {r["verdict"] for r in rows}
    return 1 if "fail" in verdicts else 2 if verdicts - {"pass"} else 0


if __name__ == "__main__":
    sys.exit(main())
