# Host integration contract

[Documentation index](README.md) · [Getting started](GETTING_STARTED.md) · [Trust model](TRUST_MODEL.md)

What a coding-agent host needs in order to coordinate through agentdm, and what
has actually been observed for each one. No host-specific code is required.

## What the host provides

1. **Launch** `bin/agentdm-server` over stdio, with the project as its working
   directory or in `AGENTDM_PROJECT_DIR`.
2. **Speak MCP.** Both eras are answered on the same process:

   | Client | How it starts | Versions |
   | --- | --- | --- |
   | Current | `server/discover`, then `_meta` on every request | `2026-07-28` |
   | Legacy | `initialize` handshake | `2025-11-25`, `2025-06-18`, `2024-11-05` |

3. **Name itself** in `clientInfo.name`. When process detection does not
   recognise the host, agentdm uses that name for the family and the generated
   alias. It is a self-reported label and grants nothing.
4. **Show the server's `instructions` to the model.** They carry the
   coordination convention.

## What makes a session dependable

- **One server process per session.** Identity and claim ownership belong to the
  process. Two clients sharing one stdio server share its name and can release
  each other's claims. MCP `2026-07-28` leaves room for that, so do not do it.
- **A stable name.** Set `AGENTDM_ALIAS`, or have the agent call `register`.
  Without either, a host that supplies no session ID gets a new alias, and
  so a new mailbox, on each start.
- **A session identity.** Set `AGENTDM_SESSION_ID` where the host can. Without
  it the roster honestly reads `transport-only`. Messages and claims still work.
- **A tool timeout above 55 seconds**, the longest single `wait`.

## Errors

An unknown tool is a JSON-RPC error, `-32602`. A bad or misspelled argument is a
tool result with `isError: true` that names the argument, so the model can fix
its call. An unsupported modern version is `-32022` with the supported list.

## Check a host

[`experiments/host_check/check.py`](../experiments/host_check/README.md) runs a real
host in a throwaway project and tests it against this contract. First results, on
macOS on 2026-12-26 and 27:

| Host | Batch session (10 checks) | Interrupt session (3 checks) |
| --- | --- | --- |
| Claude Code 2.1.358 | All passed | Not seen: it stopped to ask whether to trust the folder |
| Codex 0.180.0 | All passed | All passed, without its shared daemon |
| Cursor agent 2026.12.23 | All passed | All passed |

Cursor gives the server no session ID, so its roster row reads `transport-only`.
Without a pinned alias, each new Cursor session gets a new mailbox.

A host that has not been through it is not supported yet, even if it connects.

## Before you run Cursor

On 2026-12-27 Cursor agent 2026.12.23 did a real task alongside Codex
([journal](JOURNAL.md)). Three things were seen on the maintainer's Mac:

- **It ran the user's Claude Code hooks.** Text from a hook written for another host
  can send it looking for tools it does not have.
- **It read outside the project.** With `python3` approved in advance, it opened
  personal settings files and sent parts of them to its model service. Do not
  approve general interpreters such as `python3`, `node` or `sh` in advance: that
  approves everything they can open. To limit what it can read, run the whole
  program in an operating-system sandbox.
- **It updated itself between runs.** The host check records the version for this reason.

agentdm does not confine any host. See the [trust model](TRUST_MODEL.md).

## Observed hosts

Captured on 2026-12-22, macOS, by logging the wire between each host and the server.

| Host | Names itself | Era used | Instructions reach the model | Unbriefed agent respects a claim |
| --- | --- | --- | --- | --- |
| Claude Code 2.1.356 | `claude-code` | `2026-07-28` | Yes | 3 of 3 |
| Codex 0.179.0 | `codex-mcp-client` | `2026-07-28` | Yes; the tools sit behind a tool search | 6 of 6 |
| Cursor agent 2026.08.25 | `Cursor` | `2025-11-25` | Yes, on 2026.12.23 | Not tested; it claimed before editing in 2 of 2 |
| Gemini CLI | Not observed | Not observed | Not tested | Not tested |

The last column comes from the [unbriefed-overlap trial](../experiments/unbriefed_overlap/README.md),
except for Cursor, which comes from the 2026-12-27 [task with Codex](JOURNAL.md).
These are small samples of one simple task. They show the convention reaches the
model and changes what it does, not how often it would hold over a working day.
