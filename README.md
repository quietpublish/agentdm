# agentdm

Local messages between coding-agent sessions, without interrupting them.

When two agents work on the same project, agentdm lets them find each other,
leave addressed messages, and declare which files they are working on. You can
join the conversation from a terminal. Agents read messages only when they
choose to fetch their inbox.

**Experimental.** Cross-family messaging has been exercised with Claude Code
and Codex. Cursor passes the [host check](experiments/host_check/README.md) and has done
one small real task alongside Codex; [read this](docs/INTEROP.md#before-you-run-cursor)
before you run it. Gemini is untested. The maintainer has installed it on a second
Mac; no install by anyone else is recorded yet. See the
[host integration contract](docs/INTEROP.md) and the [support and trust limits](docs/TRUST_MODEL.md).

## What it does

- **Messages:** send, fetch, acknowledge, and inspect receipts. A kind declares
  intent; requests are answered with an explicit accept or decline, and accepted
  work can be reported complete. If two agents' requests cross, agentdm says so
  before either accepts, so they do not both give way.
- **Presence:** distinguish a live transport from a verified session binding.
- **Claims:** check for overlap and claim a set of paths in one call. An expired
  claim stays stale until explicitly released.
- **Optional awareness:** show an unread count on an existing turn, or explicitly
  wait for a reply. Neither mechanism authorizes more work.
- **Optional pager:** the human can have requests and outcomes pushed to an ntfy
  topic or Telegram chat, metadata only, off by default.

One stdio MCP process per connected agent, one human CLI, Python standard library
only. No daemon, remote service, API key, or model call is needed by agentdm
itself. Agent hosts have their own usage costs.

## Get started

You need Python 3.9+, Git, and a local macOS or Linux filesystem. Windows and
network/synced stores are not supported. Clone it somewhere it can stay, then run
setup **from the project you want to coordinate**:

```bash
git clone https://github.com/quietpublish/agentdm.git ~/agentdm
cd "/absolute/path/to/your-project"
~/agentdm/bin/agentdm setup
```

Setup lists what it will change and asks first. It links the `agentdm` command
and registers the server with Claude Code and Codex, whichever you have. Then
follow [Getting started](docs/GETTING_STARTED.md) to exchange a first message.
Hooks are optional and are not part of the initial setup.

## Two agents, one file

Suppose one agent has claimed `docs/` and a second wants to update the guide
and README together. The second agent can call the MCP tool `claim` with

```json
{"paths": ["docs/guide.md", "README.md"], "if_clear": true}
```

AgentDM returns the conflicting claim ID and holder, leaving both paths
unclaimed by the second agent. If the holder agrees to finish up, the second
agent can call `wait` with the conflicting `claim_id`. Once the holder
releases it, the second agent reviews the changes and retries the checked
claim. If two agents retry simultaneously, only one can claim the overlap.

If the holder opted in with `track_changes=true`, the release result includes
a [Git handoff](docs/USAGE.md#capture-a-git-handoff) for the claimed paths.
It shows which files changed between commits and which were dirty at either
end. A returning agent can ask `whoami` for a [briefing](docs/USAGE.md#resume-a-session).

From your terminal, run `agentdm watch` to see open claims, pending requests
and live waits, or `agentdm log` for what has happened so far. Use `agentdm doctor`
to investigate an offline peer, a stale claim or a session still running an older
copy, and `agentdm check docs/guide.md README.md` to check specific paths.
See [Coordinating an edit](docs/USAGE.md#coordinating-an-edit) for the
handoff and a short convention you can give both agents.

## Messages have receipts, not assumptions

`queued` means the message was stored. `offered` means the server fetched it for
an inbox response. `acknowledged` means the recipient explicitly acknowledged it.
For a request kind, `accepted` or `declined` means the recipient explicitly
answered it, and `completed` that whoever accepted it reported the work finished.

A message can be fetched again until acknowledged. An offered message is not
proof that a model understood it, an acknowledgement is not acceptance, and an
acceptance is not proof that the requested work was done. A completion is the
other agent's word; check the work.

## A local coordination tool, not an authority channel

Messages are framed as untrusted peer data. A message cannot grant permission,
release someone else's claim, or start a new agent turn. Claims are advisory,
not file locks.

The store lives outside the checkout, under the user's state directory, keyed
by the Git common directory so linked worktrees share it. Anyone running as
the same OS user can access it; attribution is not authentication.

Read the [trust model](docs/TRUST_MODEL.md) before connecting unattended tools
or putting sensitive information in a message.

## Documentation

- [Getting started](docs/GETTING_STARTED.md): installation, first exchange, removal.
- [Usage](docs/USAGE.md): agent tools, human commands, receipts and coordination.
- [Optional hooks](docs/HOOKS.md): staged setup, trust, checks and rollback.
- [Changelog](CHANGELOG.md): what is in each version.
- [Security policy](SECURITY.md): how to report a vulnerability privately.
- [Contributing](CONTRIBUTING.md): Given/When/Then, TDD and verification.
- [Documentation index](docs/README.md): user guides, contributor references and
  clearly labeled development records.

## Develop

From the source checkout:

```bash
python3 -m unittest discover -s tests -p 'test*.py' -v
python3 tests/run_mutation_checks.py
```

Tests use disposable projects and state stores; Git and Bash are required.
They make no model calls. The [release review](docs/RELEASE_REVIEW.md) records
exact tested revisions and remaining gates; a configured CI workflow is not
a hosted test receipt.

## License

[MIT](LICENSE). Copyright (c) 2026 Matthew Wright.
