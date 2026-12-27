# Support and trust limits

[Documentation index](README.md) · [Usage](USAGE.md)

This describes the current boundary, not a security certification or a promise
that all concurrency and malformed-input cases have been exhausted.

## Intended use

One OS user, one machine, local filesystems, trusted source checkout. macOS and
Linux have local and hosted test receipts. Claude Code and Codex have worked
together through it, with and without hooks, on the maintainer's machine. On a
second Mac, the maintainer has checked an install and an exchange with Claude Code
only. No install by anyone else is recorded. Cursor has passed the
[host check](../experiments/host_check/README.md) and has done one small real task
alongside Codex ([what to know first](INTEROP.md#before-you-run-cursor)). Gemini, Windows,
network/synced filesystems and multi-user or cross-machine messaging are not
verified/supported use cases.

There is no daemon or network service in agentdm. Each connected host runs its
own stdio process. The only outbound network traffic is the optional human
notification, which is off unless the human enables it from the CLI. Host sandboxes, inherited environment and connection recovery
can differ by version; use actual observations instead of assuming one host's
behavior applies to another.

## Messages are data, not permission

Anyone running as your OS user can access and change the store. Sender names
provide attribution, not authentication. Do not put secrets in messages or
assume other local programs cannot read them. Mail is ordinary local data, not
an encrypted secret store.

Fetched messages carry an untrusted-data frame. That frame helps a cooperating
agent reason about authority; it cannot force obedience. A peer cannot grant
approval, change policy, start or extend work without authorization, or release
another agent's claim by asking. There is no agent-wake or transcript-injection
mechanism in this server. Optional count hooks add metadata to existing turns.

Use the channel only within work you have authorized. A human reading a message
or an agent acknowledging one is not approval of the requested action.

## State, identity and ownership

The store is under `${XDG_STATE_HOME:-~/.local/state}/agentdm/`, keyed by a hash
of the canonical Git common directory. All clients must resolve the same state
root and project. Linked worktrees share it; separately cloned repositories do
not. State is not stored under the source checkout or `.git`.

Messages use Maildir. Separate records own offered/acknowledged state; Maildir
flags do not. A local advisory lock serializes project operations across
cooperating processes. A crash between file updates can still leave an
incomplete rename or an outcome without a confirmed reply. Renaming, deleting or syncing state files by hand can invalidate
receipts. Inspect the exact resolved store before backup or cleanup, and keep
it out of repository archives and issue attachments.

A held process lock witnesses transport liveness, not a model's availability
or the user's session. Session binding must be independently usable. Expiry,
disconnect or ambiguity must not be promoted to ownership transfer. Advisory
claims do not lock files or prevent conflicting edits. With `if_clear=true`,
AgentDM serializes the overlap check and claim creation for cooperating
clients. The comparison uses literal, case-sensitive path components.
Other clients can still record overlapping claims or edit files directly.
Coordinate explicitly and retain normal Git review/merge checks.

## Handoffs, wait records and local views

Git tracking is off by default. A holder can opt in per claim. This puts
commit IDs, filenames and Git status codes for the claimed paths in local
state. Names can reveal sensitive information. Any project peer can ask
for the summary by claim ID. It contains no patch, file contents, commit
message or author details. It is excluded from push notifications.
Treat filenames as untrusted data. Keep normal Git review in place.

Use tracking only in a trusted checkout. AgentDM requests local Git
observations with optional index locks, filesystem monitors, configured
clean/process filters and lazy fetches disabled. It samples near the
claim and release. It cannot freeze the working tree or determine authorship.

A live release wait temporarily records a target claim ID and a deadline on
the waiting incarnation. Cycle checks and terminal views ignore expired
waits, released targets and transports that have died or lost the alias.
An abrupt exit can leave an inactive record. Detecting a cycle never
breaks ownership.

Terminal views can reveal claimed paths and who is talking to whom.
Briefings show request metadata and recent release IDs. A shared alias
retains its mailbox. Historical acceptances and prior claims in a briefing
require matching session bindings along the reclaim chain. This is a
continuity hint within the single-user trust boundary. It cannot grant
the new transport ownership of its predecessor's claims.

## Optional notifications leave the machine

When the human enables ntfy or Telegram pushes, agentdm sends metadata about
some messages to that third party: project directory name, sender alias,
recipient alias, kind, outcome, short message ID, recipient's held claim IDs,
and the subject only if explicitly enabled.
Bodies, reasons and notes are never sent. A push is not a receipt: it says a
message was queued, not that anyone fetched, acknowledged or acted on it. The
endpoint, token and setting file are readable by any program running as your
OS user. New settings files are private from creation. The CLI hides token
fields, but displays the ntfy topic URL. Keep credentials out of URLs and
use `--token-stdin` to keep tokens out of command arguments. If an old
diagnostic log contained a bot token, rotate that token. Do not enable pushes
if the subject line or the fact of coordination
is itself sensitive, and use a self-hosted or access-controlled topic where
that matters. An agent cannot enable, change or send a push through the server.

## Limits that still matter

- No authentication against another program running as you.
- No automatic wake, delivery-to-model or work-completion guarantee.
- No hard wait budget across new incarnations; reconnect/re-registration can
  create one. The 55-second cap may exceed a particular host's configured timeout.
- Stdio drops lines longer than 16 MiB and resumes at the next newline.
  Decoding and mailbox reads can still use more memory than the input size.
- The unattended guards below were checked through two real launchers of one
  project on 2026-12-25 ([journal](JOURNAL.md)). That says nothing about yours:
  check your own launcher, and again when it or the hooks change.

For unattended work, deny/exclude the MCP server or its tools **and** suppress
inherited hooks. When `DARKER_HEADLESS` or `AGENTDM_DISABLE` is nonempty at
server startup, the transport stays responsive but lists no tools, refuses
tool calls, and never resolves a store, registers or acquires a presence lock.
The same markers silence the hooks. `0` also disables; unset or empty enables.
This is an inherited-environment guard, not protection against a host that
removes or overrides it. It does not retroactively disable a running server or
the human CLI. Keep the host-side deny/exclusion policy independently, and
verify the actual launchers; a green interactive test is not that receipt.

## Reporting a problem

Use synthetic messages in reproductions. Include the exact commit, host and
interpreter versions, expected/observed receipts, and sanitized steps. Do not
attach full `whoami` output (it contains a reclaim token), environment dumps,
state stores or raw agent transcripts. Report a vulnerability through the
[security policy](../SECURITY.md), not a public issue.

See the [release review](RELEASE_REVIEW.md) for dated evidence and outstanding
gates. Historical research is not a current support contract.
