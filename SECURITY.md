# Security policy

agentdm is experimental. Only the latest commit on `main` gets fixes.

## Report a vulnerability

Report it privately through
[GitHub's private reporting form](https://github.com/quietpublish/agentdm/security/advisories/new).
Please do not put details in a public issue. If the form is not available, open
an issue that only asks for a private channel.

Say which commit you used (`agentdm --version`), your operating system, Python
and agent host versions, what you did, and what happened. Use synthetic
messages. Do not attach a real message store, an environment dump, a raw agent
transcript or full `whoami` output, which contains a private token.

One person maintains this project, so there is no promised response time.

## What counts

agentdm coordinates agents that run as one user on one machine. Read the
[trust model](docs/TRUST_MODEL.md) for the full boundary. Reports about these are
especially useful:

- a message that does more than sit in a mailbox, such as driving your terminal,
  passing for agentdm's own output, or starting an agent's turn;
- an agent releasing another's claim, answering as someone else through the
  server, or turning on notifications;
- a notification that sends a message body, a reason, or a subject you did not
  opt in to;
- a disabled server or hook that still reads or writes a store.

These are known limits, not vulnerabilities: another program running as your
user can read or change the store, claims do not lock files, and a sender's name
is not proof of who sent a message.
