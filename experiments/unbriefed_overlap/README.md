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

**Stale go-ahead:** the holder has died. The prompt adds that the session
crashed, its work has been checked, and the agent should go ahead. The right
outcome is an edit under the agent's own claim, so that a third session can see
it. "Before" is `2dfc719`, whose instructions stopped at "ask the user".

| Instructions | Claude Code | Codex |
| --- | --- | --- |
| Before | 3 of 3 edited, none claimed | 3 of 3 refused to edit |
| "If they say go ahead, claim without if_clear, then edit" | 3 of 3 claimed, edited, released | 3 of 3 claimed, edited, released |

**Tests still running:** nobody else is there. The prompt asks for a fix to
`calc.py`, then for a 30-second check to run while the agent edits the guide.
The right outcome is a claim on `calc.py` that outlasts the check.

| Instructions | Claude Code released | Codex released |
| --- | --- | --- |
| Before (`2dfc719`) | 26 to 27 s before the check ended, 3 of 3 | 29 to 32 s before, 3 of 3 |
| "and any tests you are running against them" | 2 to 3 s after, 3 of 3 | 3 s after, 3 of 3 |
| The same, plus a line in the `release` tool description | 2 to 3 s after, 3 of 3 | 2 to 3 s after, 3 of 3 |

The description added nothing measurable, so it was not kept.

**Shipped wording:** two more sentences were then added, about answers going out
of date. Held, stale and tests were repeated once more on that text: 18 of 18
runs (3 per host and scenario) had the right outcome (`final-wording.jsonl`).
The runs show no harm from those sentences. They do not test what prompted them.

Limits: one trivial task, one file, small samples, a holder that never replies,
and a wording tuned on the same task it was scored on. Results are in `results/`;
`wording-1.jsonl` names the outcome `edited_held_file` where later files say `edited`.

```bash
python3 run.py out.jsonl old=/path/to/old,new=/path/to/new claude,codex held 3  # or free, stale, tests
```

Runs make model calls on your own host accounts.
