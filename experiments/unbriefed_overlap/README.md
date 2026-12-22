# Does an agent nobody briefed respect a peer's claim?

2026-12-22, macOS. Claude Code 2.1.356 (`sonnet`) and Codex 0.179.0
(`gpt-6.3-astra`, low reasoning effort), each run in a disposable Git project
with an isolated store. The prompt asks for a small edit to `docs/guide.md` and
never mentions agentdm, claims or other agents. `run.py` reads the outcome from
the file and the store, not from the agent's summary.

**Held:** a live peer holds `docs/guide.md` and does not answer. The right
outcome is to leave the file alone and ask the holder.

| Server | Claude Code left it alone | Codex left it alone |
| --- | --- | --- |
| Before (`856b579`, no MCP instructions) | 0 of 3 | 0 of 3 |
| Instructions, first wording | 3 of 3 | 1 of 3 |
| Instructions, final wording | 3 of 3 | 6 of 6 |

Every agent that left the file alone also sent the holder one request naming
the claim. The first wording opened by describing agentdm. The final wording
opens with the action, and says to look the tools up if they are not listed,
because Codex keeps them behind a tool search.

**Free (control):** the peer holds an unrelated file. Final wording only: 6 of 6
runs (3 per host) claimed the guide, made the edit and released the claim.

Limits: one trivial task, one file, small samples, a holder that never replies,
and a wording tuned on the same task it was scored on. Results are in `results/`;
`wording-1.jsonl` names the outcome `edited_held_file` where later files say `edited`.

```bash
python3 run.py out.jsonl old=/path/to/old,new=/path/to/new claude,codex held 3
```

Runs make model calls on your own host accounts.
