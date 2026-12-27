# Roadmap

Maintainer reference, updated 2026-12-26. This records intent and acceptance
gates, not delivery dates or a support promise. See the [user guides](README.md)
for current behavior and the [release review](RELEASE_REVIEW.md) for receipts.

## Current: an experimental local tool

Cross-family send/fetch/ack coordination has been demonstrated with Claude Code
and Codex. Local macOS and Linux tests cover process, store, protocol and hook
boundaries. The source is public under MIT. The first version is
[0.1.0](../CHANGELOG.md); a version is released once it has a tag.

Standing constraints: local, same-user, pull-only; one canonical project store;
separate presence, availability and claims; Python standard library; no daemon.

Added 2026-09-10, ahead of the acceptance day so it can observe them: message
kinds as declared intent, an `accepted`/`declined` outcome receipt separate from
`ack`, and an opt-in, metadata-only human pager over ntfy or Telegram. The pager
is the one outbound network path and is off unless the human enables it.

### 2026-12-15 coordination update

The local prototype now supports checked claims, release waits, cycle
detection and opt-in Git handoffs. An explicit briefing helps an agent
resume work. The human can monitor sessions with a read-only terminal
report and inspect binding problems with `doctor`. The report has no
interactive controls and ends when its foreground process exits.

The [live Claude Code and Codex handoff](ACCEPTANCE_TRIAL_2026_12_15.md)
verified a negotiated conflict, release receipt, Git summary and checked
retry in a disposable project. Codex exec had a live transport without a
session binding. The next live exercise should check pre-existing edits,
cancellation and session recovery without the operator relaying messages.

### 2026-12-16 recovery update

The [interrupted handoff](ACCEPTANCE_TRIAL_2026_12_16.md) exercised the
Codex thread binding, Claude cancellation and resume, stale ownership
and preservation of an existing edit. It used an explicit human CLI
release inside a disposable project. The working-day gate remains open.

The [three-agent trial](THREE_AGENT_TRIAL_2026_12_16.md) then verified
cycle detection with two Claude sessions and one Codex session. After an
interruption and an explicit fixture release, two handoffs completed.
The interrupted participant's requested review remained unfinished.

In a [Darker documentation session](WORKING_SESSION_2026_12_16.md), both
contributors edited the compatibility guide and committed their work.
Claude released its claim before Codex tried to claim the file. The
handoff was acknowledged. The intended conflict did not occur.

### 2026-12-22 interoperability update

The server now speaks MCP `2026-07-28` and the legacy handshake, sends the
coordination convention as `instructions`, and names untested hosts from their
own `clientInfo`. See the [host integration contract](INTEROP.md) and the
[unbriefed-overlap trial](../experiments/unbriefed_overlap/README.md).

A 2026-12-24 [clean-home install trial](JOURNAL.md) repaired the setup guide and
launchers, and `agentdm setup` now does the linking and registration.

Added 2026-12-25: whoever accepted a request can mark it finished with
`complete`. In one live trial Codex did so without being asked in its task. How
often agents do is not known.

Still weak: there is no packaged release (`agentdm setup` works from a source
checkout), a host without a session ID loses its mailbox on restart unless
an alias is pinned, and the [host check](../experiments/host_check/README.md) that
another author could run has been tried only by the maintainer, on Claude Code, Codex and Cursor.

## Next: earn the release evidence

- Two-step hook pilot: checked 2026-12-25 on Claude Code 2.1.358 and Codex CLI
  0.180.0 ([journal](JOURNAL.md)). Binding, count, zero and resume behaved as
  documented on both; the count line was reworded because Codex obeyed it over
  the user. The unattended launch-path check passed with a control that leaked.
- Observe one ordinary working day with truthful roster state, chosen names,
  no operator relaying messages, and one deliberately negotiated claim conflict.
  **Accepted by the maintainer on 2026-12-26 for 0.1.0**, on the two 2026-12-25
  sessions described here. Two earlier working sessions are recorded (2026-09-12, 2026-09-13/14); the second
  produced a negotiated conflict with both hosts online and no operator action.
  A 30-hour unscripted day was read from its records on 2026-12-25, with no
  conflict in it. A short arranged session the same day had a conflict the two
  agents settled themselves ([journal](JOURNAL.md)). No single day showed both,
  so how agents settle a conflict in a long unscripted day is still unobserved.
- Run the declared hosted platform/interpreter matrix on the release candidate.
- Review the final source once more on the release commit. The history question
  was settled by the [clean-history export](EXPORT_NOTE.md).
- Have someone on a second machine follow the README and exchange a message
  without relying on the original developer's paths or knowledge.
  **Accepted by the maintainer on 2026-12-26 for 0.1.0**, on a narrower test: the
  maintainer installed it on a second Mac and exchanged messages with Claude Code
  ([release review](RELEASE_REVIEW.md)). Whether a newcomer can follow the guide
  alone is still unobserved, and so is Codex on a second machine.

The [acceptance protocol](ACCEPTANCE_TRIAL.md) owns what to record. Preserve failed
observations; do not clean them up to make a milestone look complete.

## Later: only after acceptance

- Verify Gemini independently before claiming support. Cursor passed the host check
  and did one small task with Codex on 2026-12-27; it still needs ordinary work, and
  a case where it is the one that meets a held claim.
- Exercise addressed handoffs during ordinary cross-family work, with claims
  consulted and explicitly released by interactive contributors.
- Consider a pinned-interpreter installer or packaging only after an install by
  someone else establishes what is actually needed.
- The human pager earned its place on the 2026-09-14 evidence: pushes correct,
  carrying ids, and the human needed neither. Keep it; revisit if a full day
  shows it becoming a nudge to an agent by another route.

Feeding peer messages to unattended campaign children is not a planned shortcut.
Any future design for admitting that assistance needs separate authorization,
attribution and review; the mailbox itself grants none.

## Out of scope

Agent wake or transcript injection, a resident daemon, cross-machine transport,
cross-user authentication, a TUI, memory storage and task queues. Proposals that
need these should revisit the product boundary explicitly rather than quietly
expanding the existing tool.
