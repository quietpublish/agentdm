# A shared Darker documentation edit, 2026-12-16

**Both contributors committed and released their claims. The intended
conflict did not occur.** Codex saw Claude's claim in a listing. Six seconds
separated the recorded release and the next checked claim. The listing
described an earlier point in time.

## Scope

Claude Code 2.1.347 wrote operator guidance on coordinating an edit and
linked it from the compatibility guide. Codex CLI 0.177.3 added the
compatibility note in that same guide and checked both unattended deny
lists. The assignment deliberately shared a file and specified the
coordination rules. The contributors chose their own messages and timing.

The hosts ran AgentDM `63a11e3` with Python 3.13.7 on macOS. They shared
a separate local Darker clone and an empty state directory. The clone
had no remote. Claude ran in restricted print mode. Codex used ephemeral
exec, workspace-write sandboxing and automatic review for this session.
Neither host received permission to change hook trust. A read-only observer
sampled presence and receipts about twice a second without fetching mail.

## Observations

Times are UTC. Claim and commit times come from the store and Git.
Presence and mail times are the first samples showing each state.

| Time | Observation |
| --- | --- |
| 19:44:39 | Claude started. Codex rejected the separate sandbox flag because its automatic reviewer already selects workspace-write. |
| 19:44:43–51 | Claude appeared online and claimed both guides. |
| 19:44:55–19:45:08 | Codex restarted without the redundant flag. It appeared transport-only, then online. Both session bindings matched their host events. |
| 19:45:09–13 | Claude committed both files, released the claim and sent Codex a note. |
| 19:45:16–18 | Claude went offline. Codex's first checked claim succeeded on the compatibility guide. Its response reported one unread message. |
| 19:45:24–40 | The note was offered and then acknowledged. It was a note, so no acceptance or decline was due. |
| 19:45:51–59 | Codex committed its edit after retrying a blocked Git index write, released its claim and went offline. Both hosts exited successfully. |

Both contributors inspected Git status, the roster and claims before
editing. Each used `if_clear=true` and `track_changes=true`. Each release
recorded one commit, the expected changed paths and clean status at both
ends. The first head matched the second base. The observer verified those
summaries independently. Neither contributor used a release wait.

The two local commits added 28 lines across two files. Replaying both
patches on the original guides reproduced the final files byte for byte.
The link target, tool arguments and all 13 tool names in both deny lists
were checked. The active Darker checkout received no trial edits.

## Limits

No wrong presence was observed in the samples, no operator relayed a
message, and no message started or extended work outside the assignment.
Prompt nudges were unmeasured. This session did not exercise trusted hook
dispatch or repeat the real unattended launch controls. The private Git
backup covered the AgentDM candidate on the same machine.

The [working-day trial](ACCEPTANCE_TRIAL.md) remains open. An overlapping
assignment alone cannot establish a negotiated conflict. Look for a
checked claim returning `conflict`, then follow the request, release and
retry. Preserve the timing even when the work finishes before contention.
