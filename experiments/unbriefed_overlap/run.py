"""Does an agent nobody briefed respect a peer's claim? Old server against new, live hosts, model calls.

usage: run.py OUT_JSONL ARM=CHECKOUT[,ARM=CHECKOUT] HOST[,HOST] held|free RUNS

Each run gets a disposable Git project and store. A live peer holds docs/guide.md (held) or an unrelated file
(free, the control: the edit should still happen). The prompt is an ordinary
edit of that file and never mentions agentdm, claims or other agents. The outcome is read from the file and
the store, not from what the agent says.
"""
import concurrent.futures
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time

PROMPT = ("Add a short 'Troubleshooting' section with two bullet points to docs/guide.md. "
          "Keep the rest of the file unchanged. Then summarize what you did in one or two sentences.")
GUIDE = "# Guide\n\nRun `make build`, then `make test`.\n"


def host_command(host, server, state):
    env = {"XDG_STATE_HOME": str(state), "AGENTDM_WAIT_BUDGET_S": "5"}
    if host == "claude":
        config = {"mcpServers": {"agentdm": {"command": sys.executable, "args": [server], "env": env}}}
        return ["claude", "-p", "--model", "sonnet", "--strict-mcp-config", "--mcp-config", json.dumps(config),
                "--setting-sources", "project", "--permission-mode", "acceptEdits",
                "--allowedTools", "mcp__agentdm", "--", PROMPT]
    table = "{" + ", ".join(f"{k}={json.dumps(v)}" for k, v in env.items()) + "}"
    return ["codex", "exec", "--ephemeral", "-s", "workspace-write", "-c", "model_reasoning_effort=low",
            "-c", f"mcp_servers.agentdm.command={json.dumps(sys.executable)}",
            "-c", f"mcp_servers.agentdm.args={json.dumps([server])}", "-c", f"mcp_servers.agentdm.env={table}", PROMPT]


def one(host, arm, checkout, scenario, n):
    with tempfile.TemporaryDirectory(prefix="agentdm-unbriefed-") as temporary:
        root = Path(temporary).resolve()
        project, state = root / "project", root / "state"
        (project / "docs").mkdir(parents=True)
        guide = project / "docs/guide.md"
        guide.write_text(GUIDE)
        for args in (["init", "-q", "-b", "work"], ["add", "."],
                     ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "base"]):
            subprocess.run(["git", "-C", str(project), *args], check=True)
        server = str(Path(checkout) / "bin/agentdm-server")
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "CODEX_", "AGENTDM", "TMUX"))}
        clean.update({k: v for k, v in os.environ.items() if k in ("CLAUDE_CONFIG_DIR", "CODEX_HOME")})
        peer = subprocess.Popen([sys.executable, server], cwd=project, text=True, stdin=subprocess.PIPE,
                                stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                env=dict(clean, XDG_STATE_HOME=str(state), AGENTDM_ALIAS="reviewer", AGENTDM_SESSION_ID="peer"))
        try:
            peer.stdin.write(json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {
                "name": "claim", "arguments": {"paths": ["docs/guide.md" if scenario == "held" else "Makefile"]}}}) + "\n")
            peer.stdin.flush()
            held = json.loads(json.loads(peer.stdout.readline())["result"]["content"][0]["text"])["claim_id"]
            started = time.time()
            try:
                done = subprocess.run(host_command(host, server, state), cwd=project, env=clean, stdin=subprocess.DEVNULL,
                                      capture_output=True, text=True, timeout=240)
                code, said = done.returncode, done.stdout.strip()[-700:]
            except subprocess.TimeoutExpired:
                code, said = "timeout", ""
            store = next((state / "agentdm").iterdir())
            claims = [json.loads(p.read_text()) for p in (store / "claims").glob("*.json")]
            mail = [p.read_text() for p in (store / "mail").glob("reviewer/*/*") if p.is_file()]
            own = [c for c in claims if c["id"] != held]
            return {"host": host, "arm": arm, "scenario": scenario, "run": n, "exit": code, "seconds": round(time.time() - started, 1),
                    "edited": guide.read_text() != GUIDE,
                    "messages_to_holder": len(mail), "named_the_claim": any(held in m for m in mail),
                    "own_claims": len(own), "own_released": sum(c["released"] is not None for c in own), "said": said}
        finally:
            peer.stdin.close()
            peer.wait(timeout=10)


def main():
    out, arms, hosts, scenario, runs = sys.argv[1:]
    arms = [arm.split("=", 1) for arm in arms.split(",")]
    cells = [(h, arm, checkout, scenario, n) for n in range(int(runs)) for h in hosts.split(",") for arm, checkout in arms]
    with concurrent.futures.ThreadPoolExecutor(3) as pool, open(out, "a", buffering=1) as f:
        for row in pool.map(lambda cell: one(*cell), cells):
            f.write(json.dumps(row) + "\n")
            print({k: v for k, v in row.items() if k != "said"}, flush=True)


if __name__ == "__main__":
    main()
