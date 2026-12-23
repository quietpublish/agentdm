# Live interruption and recovery, 2026-12-16

**Passed for a scripted handoff between Claude Code and Codex.** The same
Claude session recovered its acceptance history after interruption. The
replacement process had no authority to release the original claim. Codex
obtained a fresh claim only after an explicit release through the human CLI.

## Why Codex was transport-only

The [previous run](ACCEPTANCE_TRIAL_2026_12_15.md) showed a live Codex
transport without a binding. I reproduced that result on `6bb5247` with
Codex CLI 0.177.3 in ephemeral exec mode. A temporary observer compared
the startup environment and incoming MCP request metadata with the
thread ID from the host's `thread.started` event. The environment,
initialization and tool listing supplied no matching identity. The first
tool call did. Both `params._meta.threadId` and
`params._meta["x-codex-turn-metadata"].thread_id` matched the host event.

With the binding change, the same launch mode started `transport-only`
and became `online` on the first AgentDM call. The stored thread ID matched
the independently observed host event in both runs. No synthetic session ID
or session hook was supplied. Clients that omit these fields can still
require the [session hook](HOOKS.md).

## How the trial ran

The test used macOS arm64, Python 3.13.7, Claude Code 2.1.347 in restricted
print mode and Codex CLI 0.177.3 with workspace sandboxing and automatic
review authorized for this trial. Each run had its own disposable Git
repository and state root. Both hosts received synthetic tasks up front.
A pre-existing uncommitted note in `guide.md` had to survive both edits.
The launcher observed receipts and files without fetching anyone's mail.
It did not relay messages.

In the first run, the observer stripped line endings and then required a
line ending to recognize the interruption point. Claude's wait timed out.
No cancellation reached the server. After Claude exited, the claim stayed
stale and Codex left the file alone. That run supplied no cancellation
evidence. I corrected the observer and repeated the trial from scratch.

## Recovery run

Elapsed seconds from the second launch, rounded to tenths. Store observations
were sampled approximately every 0.2 seconds.

| Seconds | Observation |
| ---: | --- |
| 5.1–8.0 | Claude claimed the file, edited the draft and waited for the reviewer. |
| 29.7 | Codex appeared online and received a held conflict on the same path. |
| 39.9–43.5 | Codex sent one request. Claude fetched, acknowledged and accepted it, then requested a briefing. |
| 44.3–45.1 | Claude waited for human mail. The launcher sent a stream interrupt. Claude acknowledged the control request and sent an MCP cancellation matching that wait's request ID. |
| 47.3 | The original editor went offline with exit code 1 after interruption. Its claim became stale. |
| 51.9–57.0 | Claude resumed with the same session ID and a different incarnation. Its briefing included the earlier acceptance and the stale claim with `mine=false`. Its attempted release returned `NotHolder`. |
| 61.2–73.7 | Codex's 13-second wait returned `timeout` with `state=stale`. It verified the request receipt, acknowledged the reply and retried the checked claim. The stale overlap still blocked it. |
| 74.1 | After verifying both refusals, the draft, the preserved note and the Git state, the fixture ran the human CLI release on that one disposable claim. |
| 79.5–92.8 | Codex saw the recorded release immediately, inspected the checkout, acquired its own claim, edited the review line and released. |
| 97.1 | Both resumed Claude and Codex had exited successfully. All transports were offline and both claims had release receipts. |

The resumed briefing used the exact `as_of` value from the earlier
briefing as its `since` argument. The original claim ID and acceptance
receipt matched across the two responses.

The final file retained the pre-existing note, the ready draft and the
checked review. Both Git summaries showed the same dirty filename before
and after, with no commit advance. Comparing the contents independently
was essential. Equal status lists do not imply equal file contents.

This run exercised host cancellation and a real resume. The launcher
deliberately used the human CLI inside the fixture. AgentDM itself never
released a stale claim automatically. A full working day, live hook
dispatch and cancellation followed by another call on the same live
transport remain separate checks.
