# Live Claude Code and Codex handoff, 2026-12-15

**Passed for one scripted conflict in a disposable Git repository.**
Two live model sessions negotiated an edit through AgentDM. Codex kept
waiting after Claude accepted the request. It edited the file only after
the holder released its claim and Codex acquired a new one.

## Setup

Both hosts ran `bin/agentdm-server` from `952205b` with Python 3.13.7 on
macOS arm64. They shared a fresh local state root. Each received its own
alias and a synthetic task in advance. The launcher started the reviewer
once the editor held the claim. It observed store state without offering
mail and relayed no messages. Neither session was given a synthetic session ID.

| Role | Host | Presence during overlap |
| --- | --- | --- |
| Editor | Claude Code 2.1.347, restricted print mode | `online` with a binding from `CLAUDE_CODE_SESSION_ID` |
| Reviewer | Codex CLI 0.177.3, ephemeral exec with workspace sandboxing | `transport-only` with a live presence lock and no session binding |

The default Claude profile failed two attempts with an OAuth 401 before
making a claim. The operator selected a signed-in alternate profile.
The first Codex preflight could not present an interactive approval prompt.
After the operator authorized automatic review for the isolated trial,
a roster check succeeded. The trial used temporary MCP configuration.

## Handoff

Elapsed seconds are relative to the successful launch at about 23:53 CST.
Store snapshots were sampled roughly four times a second. Host events and
the duration in the wait response were recorded separately.

| Seconds | Observation |
| ---: | --- |
| 4.86 | Claude held a checked claim on `guide.md` with Git tracking enabled. |
| 17.04 | Codex received `conflict` for the same path. The response named Claude's claim. |
| 23.62 | The store showed one queued claim request naming that ID. |
| 24.89–26.45 | Claude fetched, acknowledged and accepted the request. The reply was queued while Codex was waiting for the claim. |
| 32.82 | Claude had changed the draft line, committed and released. |
| 33.03 | Codex received `released` after 7.54 seconds of server wait time. The reply was still unread. |
| 45.58 | Codex had verified the request receipt, fetched the reply and acknowledged it. |
| 51.53–53.77 | After checking the file and Git, Codex acquired a new checked claim, edited the review line and released. |
| 57.87 | Both CLIs had exited successfully. Both transports were offline. |

## Independent checks

- The stored request named the editor's claim. Its outcome linked to the
  acknowledged reply, which referenced the original request.
- The summary in the reviewer's wait response matched the stored release
  and Git. HEAD advanced by one commit modifying only `guide.md`. Both
  endpoint status lists were empty.
- The committed checklist contained `Draft: ready` and `Review: pending`.
  The only working-tree difference was `Review: checked`, intentionally
  left uncommitted. The second summary reported zero new commits and one
  unstaged modification to `guide.md`.
- Each claim was explicitly released by its original holder. No claim
  remained open. No operator relay or additional task was needed.

The missing Codex binding limits session-specific awareness in this launch
mode. Addressed mail, waits and claim ownership worked throughout. This
exercise did not test hook delivery, cancellation, reconnects or ordinary
unscripted work. Those remain separate [acceptance gates](ACCEPTANCE_TRIAL.md).
