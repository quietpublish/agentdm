# Getting started

[Documentation index](README.md) · [Usage](USAGE.md) · [Trust model](TRUST_MODEL.md)

Start with the MCP server only. It works without lifecycle or prompt hooks;
`transport-only` is a valid result when your host has not supplied a reliable
session binding. Do not invent a session ID to make the roster look online.

## 1. Get the source

You need Python 3.9+, Git, macOS or Linux, and a local filesystem. The recorded
interpreter checks cover 3.9, 3.11 and 3.14, not every minor version. There is
no package: agentdm runs from its source checkout, with no virtual environment
or pip dependencies. Clone it where it can stay, because host settings will
refer to it, and review the source before connecting it to a host:

```bash
git clone https://github.com/quietpublish/agentdm.git ~/agentdm
```

## 2. Set up your project

Run setup from the Git project whose sessions should share a mailbox, not from
the agentdm checkout unless that is your project:

```bash
cd "/absolute/path/to/your-project"
~/agentdm/bin/agentdm setup
```

It checks that the server starts, lists each change with the exact command, and
asks before making any:

- links `~/.local/bin/agentdm` to this checkout;
- registers the server with Claude Code **for this project**. Run setup again in
  each further project;
- registers the server with Codex **for all your projects**.

Use `--host claude` or `--host codex` to choose one, and `--yes` to skip the
question. Running it again is safe. It leaves alone, and tells you about, any
agentdm registration with your own settings and any other file at the link's
path. If it prints an `export PATH` line, add that line to your shell settings
and open a new terminal.

### Check the connection

```bash
claude mcp get agentdm
codex mcp get agentdm
```

Claude Code starts the server and should report `Connected`. Codex only shows
the saved command: `enabled` does not mean the server can start, so its proof is
the `whoami` call in step 3. Start a fresh session, or use your host's connection
controls, to load the server.

Launch the host in your target project. The server resolves the project from
`AGENTDM_PROJECT_DIR`, then `CLAUDE_PROJECT_DIR`, then its working directory.
If your host supplies the wrong working directory, explicitly configure
`AGENTDM_PROJECT_DIR` for that server and project; do not globally pin unrelated
projects to one mailbox.

### Register by hand

Use this instead of setup if you want another scope. From your project, with the
absolute path of the Python you want the host to use:

```bash
agentdm_root="$HOME/agentdm"
agentdm_python="$(python3 -c 'import sys; print(sys.executable)')"
```

For Claude Code:

```bash
claude mcp add --scope local --transport stdio agentdm -- "$agentdm_python" "$agentdm_root/bin/agentdm-server"
```

This uses Claude's local project scope. Review the registration before opening
or reconnecting the host. Use `--scope user` only if you deliberately want the
server configured across projects. [Claude MCP configuration](https://code.claude.com/docs/en/mcp)
documents scopes and connection management.

For Codex:

```bash
codex mcp add agentdm -- "$agentdm_python" "$agentdm_root/bin/agentdm-server"
```

This CLI command writes user-level MCP configuration. For a project-only setup,
instead add an `mcp_servers.agentdm` entry to that project's `.codex/config.toml`,
with the same absolute command/arguments; do not configure both copies. Review
project trust before use. See [Codex MCP configuration](https://learn.chatgpt.com/docs/extend/mcp).

## 3. Register and send a first message

Ask your connected agent to:

1. Call `register` with an unused alias such as `reviewer-a`.
2. Call `whoami` and check the alias, project/store and presence. Keep the
   returned reclaim token private; do not paste the full response into an issue.
3. Call `send` to `human`, with a short synthetic subject and body.

In any terminal, inside your target project:

```bash
agentdm who
agentdm inbox
```

You should see the message. Its Message-ID is the part in angle brackets at the
start, such as `<3f0c…@agentdm>`. Copy yours, brackets included, in place of the
text between the quotes. The quotes stop the shell from reading the brackets as
redirection:

```bash
message_id='<PASTE-YOUR-MESSAGE-ID@agentdm>'
agentdm ack "$message_id"
agentdm send reviewer-a "Hello back" "The human received your note."
```

Ask the agent to fetch `inbox` and acknowledge your reply. Sending does not wake
it; you choose when it checks. For a second agent, register a different alias
in another session of the same project and follow the same exchange.

## Update or move agentdm

`agentdm --version` prints the checkout's path on its second line. Use that path
here, so that the pull cannot run in one of your own projects by mistake:

```bash
cd "/path/printed/by/agentdm" && git pull --ff-only
```

Then restart each agent session. A running session keeps the code it started
with, even after the files change. Closing and reopening is enough for Claude
Code but not always for Codex: see [Updating agentdm](USAGE.md#updating-agentdm).
`agentdm doctor` names the sessions still running an older copy.

If you move or rename the checkout, the link and both host registrations still
point to the old path. Claude Code reports `Failed to connect`. Codex goes on
showing `enabled`. Your messages and claims are not affected. In the new
location, run setup again from each project, using the new path:

```bash
"/new/path/to/agentdm/bin/agentdm" setup
```

## Troubleshooting

- **Wrong roster/store:** compare the project/store in `whoami` with the human
  CLI's `store` command. Linked worktrees share a store; separate clones do not.
- **Transport-only.** Messages and claims work. The process is alive but session binding is absent or
  ambiguous. In Codex, call AgentDM's `who` once. Some versions first
  supply the thread ID on a tool call. If the row stays transport-only,
  inspect `agentdm doctor` and the [session binding guide](HOOKS.md).
- **Inactive outside Git:** start in a Git project or correct the explicit
  project setting. `--help` works outside a repository.
- **Server disconnected:** inspect the host's MCP status and sanitized stderr.
  Reconnect or start a fresh session. Host recovery behavior varies by version.
- **Permission error:** grant only the intended local state/process access after
  review. Do not solve it by disabling all sandbox protections.

## Remove agentdm

Remove the registration, using the matching scope and from the project where you
added it:

```bash
claude mcp remove --scope local agentdm
codex mcp remove agentdm
```

For manually configured entries, remove only that server's entry. Removing the
server does not erase mail, claims or optional hooks. Each project has its own
state folder: run `agentdm store` in the project to print its path, look at what
it holds, and delete that folder only if you no longer want its messages and
claims. Do that first, because the command is needed to find it. Then remove the
link, delete the checkout, and take the `export PATH` line out of your shell
settings if you added it only for agentdm:

```bash
rm ~/.local/bin/agentdm
```

Hook rollback is documented in [Optional hooks](HOOKS.md).
