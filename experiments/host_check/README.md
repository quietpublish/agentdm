# Does this host work with agentdm?

[Host integration contract](../../docs/INTEROP.md)

`check.py` runs a real coding-agent host in a throwaway Git project and checks it
against the contract. Use it before claiming that a host is supported.

```sh
python3 experiments/host_check/check.py codex          # or claude, cursor
python3 experiments/host_check/check.py --name mine --config .mine/mcp.json \
    --tui 'mine-agent {prompt}' -- mine-agent --batch {prompt}
```

It takes about 75 seconds, makes real model calls on your account, and needs the
host signed in. The interrupt checks also need `tmux`. Run it with `--help` for the
options.

It records the host program's version (`--version`) before and after the sessions,
prints it with the results, and writes it on the `--json` line. If the version
changes during the run it prints a warning: some hosts update themselves.

By default, both sessions run together. To repeat just the session that failed,
add `--only exchange` for the batch session or `--only interrupt` for the
interactive session.

```sh
python3 experiments/host_check/check.py codex --only exchange
python3 experiments/host_check/check.py codex --only interrupt
```

The report marks the skipped session's checks as `not tested`. A partial run
exits with status 2 even if every selected check passes, or 1 if any check fails.

## What it checks

| Session | Checks |
| --- | --- |
| Batch | Connects and lists the tools; uses one server; registers; is on the roster; shows the server's instructions to the model; receives, acknowledges and sends; claims and releases; keeps a 55-second `wait` open; stops the server on exit |
| Interactive | Escape cancels a running `wait`; the tools work afterwards; closing the terminal stops the server |

The verdicts come from the messages that the server logged and from the store, not
from what the agent says. Two values cannot be guessed: a word added to the server's
instructions, and one added to each `wait` result. The agent has to send them back.

- `fail`: the host, or the agent in it, did something the contract rules out.
- `not seen`: the agent did not try that step. It says nothing about the host.
- `not tested`: the check was skipped by `--only` or could not run, for example without `tmux`.

Models vary, so repeat a run before you believe one odd result. A pass shows that the
host can do these things, not that its agents will coordinate without being asked.
The [unbriefed-overlap trial](../unbriefed_overlap/README.md) looks at that.

## What it leaves alone

The project and store are temporary and are deleted unless you pass `--keep`. Kept
logs can hold session details, so read them before sharing. The host still writes its
usual session history, and may remember the folder. For Cursor the check passes
`--trust` and `--approve-mcps`, which Cursor records for the temporary folder only.

Some hosts ask whether to trust a new folder before they start. Otherwise the check
does not answer, because the answer is saved in your settings, and the interactive checks then
read `not seen`. To answer, pass the keys, for example `--start-keys "Down Enter"`.
