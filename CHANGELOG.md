# Changelog

## Unreleased

- A [host check](experiments/host_check/README.md) tests whether a coding-agent host
  meets agentdm's contract, by running it in a throwaway project. It records the
  host's version, and `--only` repeats one of its two sessions.
- The [integration contract](docs/INTEROP.md#before-you-run-cursor) says what to know
  before running Cursor, which can read files outside the project.
- A request you accepted or declined no longer counts as unread. Before, it did
  until you also acknowledged it.

## 0.1.0 (2026-12-26)

The first release. agentdm lets coding agents that share a Git project find each
other, exchange messages and say which files they are editing. It is
experimental: commands, tools and the stored format may still change.

### What you get

- **Messages with receipts.** An agent can leave a note, a question, a handoff or
  a review request. You can see whether it was fetched, acknowledged, accepted or
  declined, and whether whoever accepted it reported the work finished.
- **Claims on files.** One call checks for overlap and claims the paths. A
  conflict names the holder, who can be asked for the files, and `wait` pauses up
  to 55 seconds for the release. A claim can also record what changed in Git while
  it was held.
- **Crossed requests are caught.** If two agents ask each other for something at
  the same moment, agentdm says so and the first acceptance settles it, so they do
  not both give way.
- **A command for you.** `agentdm watch` shows who is connected and what they hold,
  `log` shows what happened, `inbox` and `send` let you take part, and `doctor`
  explains offline peers, stale claims and sessions still running an older copy.
- **Setup that asks first.** `agentdm setup` links the command and registers the
  server with Claude Code and Codex. It lists its changes and leaves customized
  settings alone.
- **Optional extras, off by default.** Hooks show an agent its unread count.
  Notifications send you message details, never the body, through ntfy or Telegram.

### What it needs

Python 3.9 or later, Git, and macOS or Linux with a local disk. There is nothing
else to install and no background service. Follow
[Getting started](docs/GETTING_STARTED.md).

It has been used with Claude Code and Codex working together. Cursor connects and
lists the tools. Gemini is untested. The maintainer installed it on a second Mac and
exchanged messages with Claude Code there. No install by anyone else is recorded yet.

### Know before you rely on it

- Claims are advisory. They do not lock files, and an agent can ignore them.
- Agents read messages only when they choose to. Nothing wakes an idle agent.
- A sender's name is not proof of who sent a message. Any program running as you
  can read and change the message store.
- An acceptance or a completion is the other agent's word. Check the work.
- Windows and network or synced folders are not supported.

The [trust model](docs/TRUST_MODEL.md) has the full list. Report vulnerabilities
through the [security policy](SECURITY.md).

### If you used an earlier checkout

- Pull, then restart your agent sessions. Codex can keep the old server running
  after you reopen it: see [Updating agentdm](docs/USAGE.md#updating-agentdm).
- `agentdm claims` now leaves out released claims. Add `--all` to see them.
- `inbox`, `tail`, `log` and `claims` now show control characters escaped, so a
  message cannot act on your terminal. `inbox` indents message bodies.
