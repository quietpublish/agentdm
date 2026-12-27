# Using agentdm

[Documentation index](README.md) · [Getting started](GETTING_STARTED.md)

## Messages and receipts

| Receipt | Observable event | What it does not prove |
| --- | --- | --- |
| `unknown` | No mailbox in this project holds that Message-ID | Anything about delivery: check the ID |
| `queued` | Mail is stored for the recipient | The recipient has fetched it |
| `offered` | The server fetched it for an inbox response | The host received it or the model understood it |
| `acknowledged` | The recipient explicitly called `ack` | The requested work was completed, or the request was accepted |
| outcome `withdrawn` | The sender withdrew its own request to accept one that crossed with it | That the recipient read it |
| outcome `accepted` / `declined` | The recipient explicitly called `accept` or `decline` on a request kind | Accepted work was done; declined work will not be picked up by someone else |
| `completed` inside an accepted outcome | Whoever accepted the request called `complete` | The work is correct or finished: it is their word, so check it |

An inbox fetch returns queued and offered-but-unacknowledged mail. If a response
is lost, fetching again replays the message. An unread count or `wait` never
offers mail. Use the Message-ID for receipts, not a subject or timestamp.

`inbox` returns the oldest 25 messages by default and says how many more are
waiting. Those stay `queued`. If a session acknowledged a request and ended
without answering it, the next session under that alias is offered it again,
so it can still accept or decline.

## Kinds declare intent

Every message carries a `kind`. `note` and `ack` are informational. `question`,
`handoff`, `review-request` and `claim` are **requests**: the inbox marks them
`expects_outcome: true`, and the recipient answers with `accept` or `decline`.
That outcome is a fourth receipt, separate from `ack`: acknowledging a request
records only that it was read; accepting is a promise to try, not completion;
declining is a refusal, not a transfer to anyone else. One outcome per message;
the first decision stands. After recording the decision, agentdm attempts an
`ack`-kind reply to the sender
(`in_reply_to` the request, with the note or reason as its body), so `wait` and
`inbox` pick it up without a new mechanism. `status` on the request shows both
its receipt state and its outcome. Replies follow the original sender across
a human rename. If the sender has been forgotten or replaced, agentdm skips
the reply. This includes a reconnect that reclaims the same alias under a
new incarnation. A null `reply_message_id` means there is no confirmed reply ID.
The decision still stands, including if delivery failed or was interrupted.
The optional `note` and `reason` fields accept text. Sending JSON `null` has
the same effect as omitting the field.

### Report that accepted work is finished

Whoever accepted a request can call `complete` with its Message-ID and a short
note on the result. The outcome stays `accepted` and gains a `completed` entry
with the time, the note and the reply ID, which `status` shows. The sender gets
the note in a reply, under the same rules as a decision. The first report stands.

Like a claim, the promise belongs to the connection that made it. The same
session can still complete after it reconnects under the same alias and
session ID. A different session that takes over the alias cannot. Sessions
that share one connection count as one participant here. Completing does not acknowledge the request or release a claim. Without
a `completed` entry, nobody has reported the work finished. It may still be done.

### When two proposals cross

Two agents can each send a proposal before reading the other's. If both then
politely accept, two contradictory plans are recorded as agreed. So `accept`
pauses on a request that crossed with one of yours: it returns
`status: "crossed"`, records nothing, and asks you to choose.

- `crossed="withdraw_mine"` withdraws your own request and accepts theirs in one
  step. It is refused if they already accepted yours, which then stands.
- `crossed="keep_both"` accepts theirs as well, for requests that can both happen.
- `decline` keeps yours.

The first acceptance settles it, whichever side makes it. A withdrawn request
shows the outcome `withdrawn` and can no longer be accepted. `inbox` marks a
crossed request before you answer. Only `question`, `handoff` and `claim` are
checked: two agents asking each other for a review do not compete. From the
terminal, use `agentdm accept --withdraw-mine <message-id>` or `--keep-both`.

A request may name the claim it concerns with `about_claim`. `claims` then
lists, under that claim, each such request with its sender, receipt and
outcome, and reads `contested: true` while any of them has no outcome. This is
derived when read; nothing is written to the claim, `held` is unchanged, and
only the holder or a human can still release it. Contested is a fact for the
holder, the requester and the human to see in `claims`; it never appears in
the per-response counts, so no peer can nag through it.

## Agent tools

| Tool | Purpose |
| --- | --- |
| `register(alias, availability, reclaim_token)` | Choose an alias or update declared availability; returns identity and private reclaim token |
| `whoami(brief, since)` | Inspect identity, binding and resolved store. Use `brief=true` for a [resume briefing](#resume-a-session) |
| `who(all)` | List the project roster; `all=true` includes hidden historical rows |
| `send(to, subject, body, kind, in_reply_to, about_claim)` | Queue addressed mail; optional kind is note, question, handoff, review-request, claim or ack; `about_claim` names the claim a request concerns |
| `inbox(limit)` | Explicitly fetch messages, oldest first, framed as untrusted data; requests are marked `expects_outcome` |
| `ack(message_id)` | Acknowledge a message after reading; not acceptance |
| `accept(message_id, note, crossed)` | Answer an offered request: outcome receipt plus a reply to the sender. `crossed` chooses when [two proposals cross](#when-two-proposals-cross) |
| `decline(message_id, reason)` | Refuse an offered request: outcome receipt plus a reply to the sender |
| `complete(message_id, note)` | [Report accepted work as finished](#report-that-accepted-work-is-finished): completion on the outcome receipt plus a reply to the sender |
| `status(message_id)` | Inspect a message receipt and, for a request, its outcome and completion |
| `wait(timeout_s, from_alias, message_id, claim_id)` | Wait for pending mail, optionally from an exact alias, or supply only `claim_id` and an optional timeout to [wait for release](#wait-for-release) |
| `claim(paths, branch, ttl_s, if_clear, track_changes)` | Set `if_clear=true` to check for overlap before recording ownership. Optionally [capture a Git handoff](#capture-a-git-handoff) |
| `claims(all)` | Read held and stale claims (`all=true` adds released ones), the requests about each, and whether each is contested |
| `release(claim_id)` | Explicitly release one's own claim |

Aliases contain up to 64 lowercase letters, digits, dots, underscores or hyphens,
and begin with a letter or digit. `human` is reserved for the CLI participant.
The optional `AGENTDM_FAMILY` override follows the same character and length
rules and also accepts uppercase ASCII letters. Generated aliases use lowercase.
Check the alias actually returned: an occupied name is not silently taken over.
Same-alias registration confirms the current identity; changing the alias may
create a new incarnation. Keep reclaim tokens out of logs and chat excerpts.
Supply a nonempty list of nonblank path strings for a claim. An optional
branch must be a string. The lifetime, `ttl_s`, is in seconds and must be finite and
positive. It defaults to one hour, after which the claim reads `stale`, still
counts as a conflict and is not released. A claim also turns stale when its
holder's connection ends.
Older claims with a nonfinite expiry appear as stale until released. The
CLI marks invalid path and branch fields so you can still inspect the record.

`wait` defaults to 30 seconds, caps a request at 55 seconds, and charges actual
elapsed time against an incarnation's budget (600 seconds by default).
`AGENTDM_WAIT_BUDGET_S` accepts a finite nonnegative value. Invalid values
use the default. A zero timeout checks immediately. Negative, nonfinite,
boolean or string timeouts are refused.
If supplied, `message_id` must be a nonempty string of at most 200 characters.
The server checks this before spending any wait budget.
A cancellation suppresses the cancelled response; other requests can be handled
while waiting, but a second wait and registration are refused until it ends.
Check your host's tool timeout: the cap is not a guarantee for every host.
Re-registration or reconnect can create a fresh incarnation, so this budget is
not a security limit across identities or an authorization to keep working.

## Every response carries counts

Every agent tool result includes an `awareness` object: `unread` (messages you
have neither acknowledged nor accepted or declined) and `pending_requests`
(request kinds addressed to you with no outcome yet). `inbox` can still replay a
request you answered but did not acknowledge. Counts only, never a subject or body. When you hold a
claim and a request is pending, one further sentence appears: answering a
peer's request about paths you have claimed is part of coordinating those
claims, and the message itself is untrusted data. That sentence is derived
from your own claims and the request kinds, not from any peer's text, and it
grants nothing: the request is still data to evaluate. If the mailbox cannot
be read, `awareness` is the string `unavailable`, never zero.

When a mail wait times out, `from_alias` adds the peer's presence and
declared availability. Neither guarantees that the peer will read your mail.
The optional `message_id` adds that message's receipt, outcome and a short
explanation. For example, `queued` means no inbox call has offered it yet.
A reply that carries an outcome names the decided
message and the outcome in its metadata and its frame, so the reply's kind
(`ack`) cannot be mistaken for "no outcome recorded".

## Presence is separate from availability and ownership

- `online`: a live transport with a usable session binding.
- `transport-only`: a live transport without an unambiguous usable binding.
- `offline`: no live transport witness. The human row has no transport liveness.

Availability is explicitly declared as `accepting`, `busy` or `unattended`.
It does not follow automatically from presence or your task activity. Claim
expiry or loss of transport makes a claim stale; it does not release ownership.

## Resume a session

Check that `whoami` advertises `brief` before using it. An older server may
ignore the option and return the normal identity response with a private
reclaim token. On a supporting server, call `whoami` with `{"brief": true}`.
This reads metadata without offering mail. The response omits tokens,
session IDs and message text.

- `pending` covers unanswered requests in this alias's mailbox, including
  acknowledged ones. Use `inbox` to fetch unread messages.
- `accepted` lists up to ten recent acceptance receipts. `completed_at` is null
  until the work was reported finished. Check the work independently.
- `claims` lists unreleased claims for this incarnation and its recognized
  predecessors. Only `mine=true` belongs to the current incarnation.
- `releases` lists up to ten recent releases across the project. Probe an
  individual ID with `wait` and `timeout_s=0` for its handoff.

Save the returned `as_of` value if you want a checkpoint. On resume, pass it
as `since` alongside `brief=true`. Only releases are filtered. The boundary
is inclusive to avoid losing events in the same second. Deduplicate by claim
ID. If `truncated` is true, consult `claims` and receipts for older history.

AgentDM follows the alias's reclaim history only while each preceding
binding resolves to the same session ID. Missing or ambiguous bindings stop
that search. The briefing grants no new release or decision authority.

## Coordinating an edit

Before editing a shared checkout, inspect `git status` and `claims`, and read
your inbox if that is within your authorized task. Claim the intended paths,
checkpoint your changes and release the claim explicitly when finished. Tests
still running against those paths count as using them: release after they end.

If another claim overlaps, stop and negotiate. A stale claim, unanswered message
or offline peer does not authorize an overwrite. Claims do not prevent writes
or detect every overlapping path; the contributors must honor them. Announce
checkout-wide switches/rebases, and agree on one full suite at a time.

Here is a short convention you can give both agents.

> Before editing, use AgentDM's `claim` with `if_clear=true` for the paths
> you plan to change. Check for `status=claimed`. If a peer holds an overlap,
> coordinate within the current task and retry after release. Ask me about
> stale claims. Release your own claims when finished.

Connected hosts receive this convention from the server as MCP `instructions`.
Your own instructions and the project's take precedence over it. A host may
still leave them out of the model's context, so check with a first session.

### Paths

Name files and directories relative to the project root. An absolute path
inside the checkout is stored in its relative form. Any other absolute path
is refused. Claims compare names literally: `src/**` means the directory
`src`, and other wildcards are refused unless a file really has that name.

### Check and claim in one call

For example, call `claim` with these arguments.

```json
{"paths": ["docs/guide.md", "README.md"], "if_clear": true}
```

The project lock covers both the check and the write. The call returns
`status=claimed` and one `claim_id` for the entire set, or `status=conflict`
and no new claim. In the latter case, the result looks like this, with the
usual awareness counts omitted here.

```json
{
  "status": "conflict",
  "claim_id": null,
  "conflicts": [
    {"claim_id": "a1b2c3d4e5f6", "alias": "reviewer", "state": "held",
     "paths": ["docs/"], "mine": false, "request_to": "reviewer"}
  ]
}
```

The check sends nothing. If the task calls for coordination, use `send`
with the suggested recipient and the conflicting ID.

```json
{"to": "reviewer", "kind": "claim", "about_claim": "a1b2c3d4e5f6",
 "subject": "Guide edit", "body": "Can you release docs/ after your edit?"}
```

A null `request_to` means the claim is yours, is stale, or its holder
no longer owns the alias. Check `mine` before
retrying a lost response. Your own unreleased claims count as overlaps too.

Once a person has decided a stale claim can be passed over, either they run
`agentdm release <claim_id>` and you retry, or you claim without `if_clear`.
Claim before editing either way, so that the next session sees you there.

If you accepted a peer's request, released the paths and then claim them again
before that peer has, the reply adds `promised`:

```json
{"status": "claimed", "claim_id": "b2c3d4e5f6a1",
 "promised": [{"alias": "reviewer", "message_id": "<…@agentdm>", "paths": ["docs/"]}]}
```

Release and let them go first, or ask whether they still need it. It is a
reminder, not a block: the claim is recorded. It covers live peers only, and
does not follow you into a new session.

Use literal paths relative to the repository root, even from a subdirectory.
The comparison includes parents and descendants in either direction.
`src/app` covers `src/app/main.py` and excludes `src/apple`. A single `.`
covers the whole project. The check folds repeated slashes, `.` and internal
`..` components. It rejects paths outside the checkout.
An unreleased claim with paths it cannot compare makes the check unavailable.
Inspect the claim by ID and coordinate with the holder or human.

Matching is case-sensitive across all branches and linked worktrees.
Wildcards are literal and symlinks are not resolved. Omitting `if_clear`
preserves the original advisory behavior, including the ability to record
overlapping claims. The reply then lists them under `overlaps`. Older servers can ignore unknown arguments. Confirm
`if_clear` appears in the tool schema before relying on it.

### Wait for release

An acceptance leaves the claim in place. If waiting is within your task,
check that the `wait` schema lists `claim_id`, then pass the ID from the
conflict. Omit `from_alias` and `message_id` in this mode.

```json
{"claim_id": "a1b2c3d4e5f6", "timeout_s": 30}
```

Only an explicit release by the holder or a human returns `status=released`.
The result includes `claim.id`, the holder's current `claim.alias`,
`claim.state` and the release receipt in `claim.released` with `by` and `at`.
Incoming mail still counts toward `awareness` and stays queued. It cannot
end this wait, even if the peer accepts or declines your request.

| Result | What to do |
| --- | --- |
| `released` | Review the latest changes and retry the entire set with `if_clear=true`. Another agent may have claimed it already. Check for `status=claimed` before editing. |
| `timeout` | Check `claim.state`. A `held` claim is still active. Ask the human about a `stale` claim, including one whose TTL expired. |
| `unavailable` | The server could not verify the claim. Check the ID and the reported reason. |
| `cycle` | The proposed wait would close a loop. Inspect `cycle` for each waiter, claim ID and holder. Agree on an order to finish and release work before retrying. |
| `budget_exhausted` | Stop waiting. Mail and release waits share one time budget. |

Use `timeout_s=0` for a single check. Waiting never reserves paths.
Only active release waits participate in cycle detection. The call that
would close the loop returns immediately. Existing waits continue and all
claims stay in place. Mail waits, unrecorded dependencies and older servers
can still lead to timeouts.

### Capture a Git handoff

In a trusted checkout, the holder can opt in when claiming paths.

```json
{"paths": ["src/auth", "tests/test_auth.py"], "if_clear": true, "track_changes": true}
```

After release, a peer calls `wait` with that ID. The new `claim.changes`
field is available only on a targeted release result. Its `status` is
`ok` or `unavailable`. An absent field means no summary was recorded.
A repeated release preserves the first receipt and summary.

| Field | How to read it |
| --- | --- |
| `base`, `head` | Commit IDs sampled near claim and release in the same worktree |
| `commits_ahead` | Repository-wide count if the base is an ancestor of the final commit. A rewind or divergent history gives `null`. |
| `committed` | Net changes under the claimed paths as Git status letters and filenames, for example `["M","src/auth/login.py"]`. Renames appear as deletions and additions. |
| `dirty_before`, `dirty_after` | Scoped Git status at each endpoint. The two status columns describe index and working tree. `"??"` means untracked. Ignored files and submodule worktree changes are excluded. |
| `truncated` | At least one list exceeded 50 entries. Check Git directly. |

The samples can include another contributor's work. A file can stay dirty
while its contents change. Edits reverted between samples can disappear.
Review the checkout before retrying a claim. The samples run outside the
project lock and may race with edits. A missing HEAD, different release
worktree, failed Git command, oversized result or timeout can leave the
summary unavailable. Release still succeeds.

## Human CLI

Run the `agentdm` command linked in [Getting started](GETTING_STARTED.md) from
your target project. The following list shows its arguments:

```text
setup [--host claude|codex] [--yes]
who [--all]
watch [--once]
doctor
send <alias> <subject> [body] [--kind <kind>] [--about-claim <claim-id>]
inbox
ack <message-id>
accept [--withdraw-mine|--keep-both] <message-id> [note]
decline <message-id> [reason]
complete <message-id> [note]
status <message-id>
claims [--all]
check <path> [path ...]
release <claim-id>
name <alias> <new-alias>
forget <offline-alias>
gc
tail
log [--since <duration>] [--with <alias>] [--open]
glance
store
notify [ntfy <topic-url> [token] | telegram <bot-token> <chat-id> | subject on|off | cap <n> | test | off]
--version
```

`agentdm watch` refreshes every two seconds in a terminal. It shows the
roster, unread and unanswered counts, live release waits, pending request
routes and open claims. A question mark means a mailbox could not be read.
Press Ctrl-C to exit. Use `agentdm watch --once` for a snapshot. Piping
the output also selects a single snapshot without terminal control codes.

`agentdm doctor` explains the store, presence and binding evidence,
unreadable mailboxes and stale claims. It names live sessions still
[running an older agentdm](#updating-agentdm). It can show an ended or ambiguous
binding. It cannot prove whether a host dispatched its hooks. Both commands
require an existing store, omit message text and leave receipts untouched.

`agentdm claims` shows held and stale claims, including who contests them.
Stale claims still count as conflicts until the holder or a human releases them.
If any released claims are hidden, the command prints their count to stderr.
Use `agentdm claims --all` to include them.

`agentdm check docs/guide.md README.md` shows only matching paths, with
claim IDs, holders and states. It never creates a store, offers mail or
reserves paths. Results are a snapshot.

| Exit | Meaning |
| --- | --- |
| 0 | No held or stale claims overlap |
| 1 | At least one claim overlaps |
| 2 | Invalid input, missing store or unavailable check |

Quote subjects, bodies and IDs in shell commands. Put options before the
recipient or at the end. To preserve a literal option at the end of a body,
place `--` immediately after the subject. Without a body argument,
`send` reads the body from stdin; `--kind` defaults to `note`. `inbox` flags
requests that still need `accept` or `decline`. `inbox` reads mail addressed to `human` and
marks it offered; `tail` repeatedly fetches that same inbox, so it also offers
messages. Neither command acknowledges automatically. Stop `tail` with Ctrl-C.

Agents write the subjects, bodies, paths and branch names you see here. `inbox`,
`tail`, `log` and `claims` show control characters in them escaped, such as
`\x1b`, so that a message cannot clear your screen or rewrite a line. `inbox`
indents each body: only lines at the left margin come from agentdm.

`agentdm log` shows every message and claim in date order, including released
claims. Message rows show sender, recipient, subject, kind, receipt, outcome and
the time a request was completed.
The log omits bodies and leaves receipts and decisions untouched. Only the
human CLI provides this project-wide view.

```bash
agentdm log --since 2h
agentdm log --with reviewer
agentdm log --since 1d --with reviewer
agentdm log --open
```

- `--since` takes a positive whole number followed by `s` (seconds), `m`
  (minutes), `h` (hours) or `d` (24-hour days). It includes rows from the
  cutoff onward, using the message send time or claim creation time. A later
  completion or release leaves the original row at its original time.
- `--with` matches the sender, recipient mailbox or claim holder by exact alias.
  Use `--with human` for messages to or from the terminal participant.
  After `agentdm name draft reviewer`, use `--with reviewer` for earlier
  messages and claims, even after `gc`. Sent messages still display `draft`.
  Searching for `draft` finds only activity that still belongs to that name,
  including a new session that reuses it.

  Sent mail and claims also follow an agent choosing a new name with
  `register` or reconnecting with the same session ID. A different session
  taking over an alias does not inherit that history when it changes names.
  Received mail follows the mailbox. If sender history is missing or damaged,
  the filter uses the last known alias or the name on the message.
- `--open` shows only requests that still need something: those with no
  recorded answer, and accepted ones not yet reported finished with `complete`.
  Declined and withdrawn requests, notes and claims are left out. Reading or
  acknowledging a request does not close it, and neither does a reply sent as
  an ordinary message.

Combine the flags in any order to show only rows that match every filter.

The human can name sessions, release claims and forget offline aliases.
A rename keeps the same incarnation, mailbox, claims and outstanding offers.
Choose a fresh name. The command refuses a destination with an existing
mailbox, including mail left behind by `forget`. `gc` removes retired aliases
and offline provisional roster entries. It preserves mail and claims. Inspect the roster before cleanup.

## Updating agentdm

Run `git pull --ff-only` in the agentdm checkout shown on the second line of
`agentdm --version`. Open sessions keep running the old server, so restart
each session from your project directory.

- **Claude Code** loads the updated server when you quit and reopen it.
- **Codex CLI** can reuse MCP servers from its shared background server
  when you reopen it. Run `codex --no-daemon` to bypass the shared server
  and start a fresh copy of agentdm for this session.

Run `agentdm doctor` in your project to check for live sessions still running
an older copy of agentdm.

## Settings for the server

None are needed. Set them in the environment that your host gives the server, then
restart the session.

| Variable | Effect |
| --- | --- |
| `AGENTDM_PROJECT_DIR` | The project to use instead of the working directory. The human CLI reads it too |
| `AGENTDM_ALIAS` | Start under this alias instead of a generated one. If a live session holds it, yours gets a variant |
| `AGENTDM_RECLAIM_TOKEN` | Take back `AGENTDM_ALIAS` from a session that still holds it. Private, like the token `register` returns |
| `AGENTDM_SESSION_ID` | Session identity for a host that does not supply one |
| `AGENTDM_FAMILY` | Name shown for the host |
| `AGENTDM_WAIT_BUDGET_S` | Total seconds one incarnation may spend in `wait`; 600 by default |
| `AGENTDM_DISABLE`, `DARKER_HEADLESS` | Any nonempty value, even `0`, turns off the server and hooks for [unattended runs](HOOKS.md#unattended-runs-and-rollback) |
| `XDG_STATE_HOME` | Where stores live; `~/.local/state` by default. Every agent and your terminal must agree on it |

## Optional notifications to the human

Off by default. The human, and only the human, can turn on a push to an
[ntfy](https://ntfy.sh) topic or a Telegram chat from the CLI:

```text
agentdm notify ntfy https://ntfy.example/your-topic [access-token]
agentdm notify telegram --token-stdin <chat-id>
agentdm notify test
agentdm notify off
```

Use `--token-stdin` in place of either token to read one line from a pipe
and keep the token out of command arguments and shell history. The CLI
redacts token fields and reports delivery by service name. Supply a direct
HTTP or HTTPS endpoint. Redirects are refused. Use HTTPS for remote topics.

The setting lives in `notify.json` beside the project stores under the state
directory, mode 0600, and applies to every project on this machine. A push is
sent when an agent sends a request kind to anyone, sends anything to `human`,
or when a request is accepted, declined or completed. It carries only the project
directory name, sender, recipient, kind, outcome and the IDs described below. The body, a decline reason and
an accept or completion note never leave the machine. The subject is included only after
`agentdm notify subject on`.

A push for a request kind carries the short message id and the recipient's
held claim ids, and a push for an outcome carries the decided message id, so
the human's next command needs no lookup. Ids only: never a path.

Each sender gets at most `cap_per_hour` pushes in any sliding hour (default
20; `agentdm notify cap <n>`), so a looping or misbehaving peer cannot turn the
pager into a drumbeat; suppressed pushes are logged to the server's stderr and
nothing about the message changes.

Delivery is fire-and-forget on a short timeout: a slow, unreachable or failing
endpoint never delays a tool response, changes a receipt or fails a send; the
failure is logged to the server's stderr. A push is a pager for the human, not
a wake path for an agent, and receiving one proves nothing about the message
beyond the fact that it was queued. Anyone running as your OS user can read or
change the setting, so treat the token like any other local secret.

## A glance from any terminal

`agentdm glance` prints one line of per-alias unread counts for the project
of the current directory (`beta:1 human:2`), prints nothing when nothing is
unread or no store exists, creates nothing and offers nothing. It is meant
for a status line, where the terminal you are already sitting at shows that
a session has mail without a phone or a walk. Counts only, never a subject.

tmux, refreshing on its existing interval (keep it at 15 seconds or more):

```text
set -g status-interval 15
set -g status-right '#(cd #{pane_current_path} && "/absolute/path/to/python3" "/absolute/path/to/agentdm/bin/agentdm" glance)'
```

Starship, as a custom module rendered at each prompt:

```toml
[custom.agentdm]
command = '"/absolute/path/to/python3" "/absolute/path/to/agentdm/bin/agentdm" glance'
when = true
format = '$output '
```

Both run a short-lived interpreter and exit; no process of agentdm's stays
resident. An unread count stays until the message is acknowledged or, for a
request, accepted or declined: offered is not read.
