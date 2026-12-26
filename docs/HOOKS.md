# Optional hooks

[Documentation index](README.md) · [Getting started](GETTING_STARTED.md) · [Trust model](TRUST_MODEL.md)

Hooks are an opt-in pilot, not a requirement for messaging. The scripts have
hermetic tests; those tests do not prove that a particular host dispatches them
correctly. Do not install them in a lights-out workflow before verifying that
workflow excludes both the tools and inherited hook context.

The two steps below were last checked on 2026-12-25 with Claude Code 2.1.358 and
Codex CLI 0.180.0, on the maintainer's Mac ([journal](JOURNAL.md)). A third script,
`agentdm-posttool-hook.py`, belongs to an
[experiment](../experiments/idle_holder/README.md) and is not part of this guide.

## Start with session binding

Codex can supply a thread identity on the first AgentDM tool call.
In a [live Codex CLI 0.177.3 trial](ACCEPTANCE_TRIAL_2026_12_16.md),
the first `claim` moved a transport online without a hook. Try `who`
for a roster check without creating a claim. This fallback
requires a Codex transport with no explicit session ID and matching
UUIDs in the call metadata's `threadId` and
`x-codex-turn-metadata.thread_id`. Tool arguments do not count.
AgentDM retains the identity evidence only. A second distinct thread
makes the shared transport ambiguous until restart. Host session ends
still apply. The fallback cannot provide a count before the first tool
call or establish that a prompt hook actually ran.

The session hook writes a local breadcrumb on `SessionStart` and `SessionEnd`.
It prints no stdout. A breadcrumb is evidence for matching a transport to a
session, not permission to label ambiguous transports online. Multiple threads
under one host process can legitimately remain `transport-only`.

Each host process gets one record, `bindings/host/<pid>.json`, holding one entry
per session. When available, the host process start time distinguishes reuse
of the same PID. A clear can replace a single live predecessor. If multiple
threads share a host, their sessions stay separate until an explicit end
identifies a predecessor. An entry has `ended_at` and `ended_source` once the session ends,
and `end_reason` with the `reason` the host sent on `SessionEnd` (for example
`clear`, `resume` or `prompt_input_exit`). A `SessionStart` entry records its
`start_kind`, the host's `source`. When a session ends with reason `clear` or
`resume` and exactly one session starts with the same source in the same host
process, the ended session's `ended_source` becomes `cleared-by:<new session>`
or `resumed-by:<new session>`. The link is written by whichever of the end and
the start is recorded second, so it does not depend on hook order. It is never
written across host processes, for other reasons, or when more than one
candidate exists, and a later end does not erase it. Writes to one host record
are serialized with an advisory lock under `bindings/`, so two hooks for the
same process do not lose each other's entry. Older records are not backfilled.

Review [the session script](../hooks/agentdm-session-hook.py). Replace both
absolute-path placeholders below with the interpreter and checkout paths you
selected during setup. The escaped quotes preserve paths containing spaces.

```json
{
  "hooks": {
    "SessionStart": [{
      "hooks": [{
        "type": "command",
        "command": "\"/absolute/path/to/python3\" \"/absolute/path/to/agentdm/hooks/agentdm-session-hook.py\"",
        "timeout": 3
      }]
    }],
    "SessionEnd": [{
      "hooks": [{
        "type": "command",
        "command": "\"/absolute/path/to/python3\" \"/absolute/path/to/agentdm/hooks/agentdm-session-hook.py\"",
        "timeout": 3
      }]
    }]
  }
}
```

For **Codex**, use the target project's `.codex/hooks.json` for a scoped pilot.
Review the exact definitions through `/hooks`; project and hook trust are
separate checks, and a changed definition must be trusted again. Codex's
`SessionStart` entry needs a `matcher` on the start `source`
(`"startup|resume|clear|compact"`): an omitted or empty matcher matches
everything on Claude Code but never fires on Codex (observed 2026-09-13: the
end hook wrote its breadcrumb, the start hook did not, until the matcher was
added). `SessionEnd` needs no matcher. Verified 2026-09-13 with the matcher: a
Codex session in the pilot project read `online` for the first time. Its
start breadcrumb appeared with the session's first turn, ten seconds after the
process started and a tenth of a second after the first prompt, and a session
that was opened but never prompted left none, so treat Codex `SessionStart` as
firing with the first turn, not at launch: the row reads `transport-only`
until the human speaks once. Do not write trust hashes or bypass trust. Avoid duplicate
definitions across user/project layers: Codex combines matching hooks.
[Official Codex hook reference](https://learn.chatgpt.com/docs/hooks).

For **Claude Code**, merge the `hooks` entries into the target project's
`.claude/settings.local.json` for a local pilot, preserving existing settings.
Review them using the host's hook controls. The events and command-handler
shape are documented in [Claude's hook reference](https://code.claude.com/docs/en/hooks).

Verify startup, session end and reconnect before adding the prompt hook. Record
the actual host version, interpreter and agentdm revision. Compare the roster
with the sessions you know are alive. A timeout or failed breadcrumb is missing
evidence, not permission to guess a binding; the three-second limit must be
checked under your host and machine load.

## Then add unread-count awareness

The prompt hook adds only an unread count, and a pending-request count, to a
turn already being started, never a subject or body. When the session's alias
holds a claim and a request is pending, the line also says that answering a
peer's request about claimed paths is part of coordinating those claims and
that the message is untrusted data. The hook derives this reminder from
the session's own claims. The line suggests reading mail that could bear on
the task and gives way to the user's instructions. That clause matters on Codex,
which delivers hook text as a developer message ranking above the user's; keep
it if you adapt the script. The hook stays silent without a store or when
both counts are zero. An acknowledged request still appears in the pending
count until someone accepts or declines it. If the hook cannot find
one usable binding or read the mailbox, it emits a fixed unavailable line; the
diagnostic reason goes to stderr. Counting never offers a message.

Review [the prompt script](../hooks/agentdm-prompt-hook.py). Merge this event into
the same `hooks` object—do not overwrite the session entries or paste two
top-level JSON documents into one config file:

```json
{
  "hooks": {
    "UserPromptSubmit": [{
      "hooks": [{
        "type": "command",
        "command": "\"/absolute/path/to/python3\" \"/absolute/path/to/agentdm/hooks/agentdm-prompt-hook.py\"",
        "timeout": 3
      }]
    }]
  }
}
```

With a correctly bound session, queue a synthetic message and start an ordinary
authorized turn. Check that the count appears once, the subject/body do not,
and the receipt stays queued until an inbox fetch. Then test zero unread and
an unavailable binding separately. The agent still decides whether to fetch.

## Unattended runs and rollback

All the hook scripts exit without output or state writes if either `AGENTDM_DISABLE`
or `DARKER_HEADLESS` is **nonempty**. Use `1` to disable; setting `0` also
disables. Unset the marker to remove that particular guard.

The server also checks these markers at startup, before resolving any store:
it lists no tools, refuses tool calls, and creates no registration, binding or
presence lock. Initialization and ping still work; startup is silent. Existing
servers require restart to read changed environment. The human CLI is unchanged.
Configure unattended hosts to exclude the server/tools independently. Prove both paths
under the actual launcher with a positive control showing hooks really are
installed. A missing hook would also look silent. Do not pipe mailbox content
through a coordinator as a workaround.

To roll back, disable or remove only the agentdm hook entries from the sources
where you added them; preserve other hooks. Reload/restart as your host requires
and check that they no longer dispatch. Removing the MCP server alone does not
remove hooks. You do not need to delete the state store. Follow the
[maintainer acceptance protocol](ACCEPTANCE_TRIAL.md) for a recorded trial.
