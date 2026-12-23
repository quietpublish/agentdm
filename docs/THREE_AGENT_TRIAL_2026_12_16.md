# Three live agents, one wait cycle

**Passed on 2026-12-16 in 93.84 seconds.** AgentDM reported the complete
cycle, preserved three claims, and cancelled one wait when its host was
interrupted. The two remaining agents completed their handoffs after the
fixture explicitly released the interrupted agent's stale claim.

## Setup

This exercise used AgentDM `31b19d4`, Python 3.13.7 and macOS arm64.
Three live sessions shared a disposable Git repository and an isolated
state directory. Each was given a synthetic checklist task in advance.
Each initial claim and retry used `if_clear=true` and `track_changes=true`.
The third file already contained an uncommitted note. A review meant
checking for a ready draft and updating the checklist's review line.

| Alias | Host | Held file | Wanted file |
| --- | --- | --- | --- |
| alpha | Claude Code 2.1.347 | `alpha.md` | `beta.md` |
| beta | Codex CLI 0.177.3 | `beta.md` | `gamma.md` |
| gamma | Claude Code 2.1.347 | `gamma.md` | `alpha.md` |

The Claude sessions used restricted print mode. Codex used ephemeral
exec, workspace sandboxing and trial-specific automatic review. A temporary
observer recorded selected request and response fields in each server
process. The launcher sampled store state and took two read-only
`watch --once` snapshots. It never fetched mail or relayed peer messages.
The two Claude session IDs were distinct. Codex became online on its first
tool call, and its binding matched the host thread event.

## What happened

| Seconds from launch | Observation |
| ---: | --- |
| 17.3 | All three hosts were online and held their own claims. |
| 28.3–41.6 | Each checked attempt on the next file returned a held conflict. Beta waited on Gamma, then Gamma waited on Alpha. Both claim requests were acknowledged and accepted. |
| 42.6 | Alpha's attempt to wait on Beta returned `cycle` with the ordered chain `alpha → beta → gamma → alpha`. Every edge named the correct claim ID. The dashboard still showed three held claims and the two earlier waits. |
| 42.7–44.5 | The launcher interrupted Gamma. Claude acknowledged the interrupt and sent an MCP cancellation matching Gamma's active wait. No reply arrived for that wait. Gamma went offline and only its claim became stale. |
| 47.2–51.4 | Gamma resumed in the same session with a new incarnation. Its briefing used the original checkpoint and showed its acceptance and stale claim with `mine=false`. Its release attempt returned `NotHolder`. Alpha's attempt to claim Gamma's path returned a stale conflict with no suggested recipient. |
| 52.9 | After checking both refusals, the cancellation, the files and the other holders, the fixture used the human CLI to release Gamma's original claim. |
| 53.2–86.4 | Beta received the release after a 17.09-second wait. It acknowledged the reply, acquired and reviewed `gamma.md`, released it, then released `beta.md`. |
| 86.5–93.8 | Alpha's retry returned the release after 34.16 seconds. It acquired and reviewed `beta.md`, then released both its claims. All transports ended offline. |

## Independent checks and limits

- All five claims had release receipts. The fixture released one as
  `human`. Each of the other four was released by its holder. No active
  waits or open claims remained.
- Git still had one baseline commit. All five summaries matched the
  expected dirty paths at both endpoints. The file contents showed all
  three draft edits, both completed reviews and the original note intact.
- Gamma never reviewed `alpha.md`. Alpha's acceptance reply was still
  queued for Gamma, leaving one unread message and zero unanswered
  requests. The resumed briefing left that receipt untouched.
- The initial Gamma process exited 1 after the planned interruption.
  Resumed Gamma, Alpha and Beta exited 0. Recovery required the fixture's
  authorized release. No policy for automatic takeover was exercised.

The prescribed roles and interruption make this a controlled exercise.
It leaves the [ordinary working-day trial](ACCEPTANCE_TRIAL.md) open.
