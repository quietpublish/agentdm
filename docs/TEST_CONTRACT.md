# Executable acceptance contract

Scope: what the test suite checks, not release approval. Tests exercise
real stdio transports, hooks, stores and process cleanup, with synthetic isolated
projects. They never call a model or change installed host configuration.

Run `python3 -m unittest discover -s tests -p 'test*.py' -v`.
Run the first acceptance cases alone with `python3 -m unittest discover -s tests -p test_acceptance.py -v`.
Run the cross-feature cases with `python3 -m unittest discover -s tests -p test_hardening.py -v`.
Run the full test baseline and deliberate regressions with `python3 tests/run_mutation_checks.py`.

## Given / When / Then

| ID | Given | When | Then | Evidence |
| --- | --- | --- | --- | --- |
| AC-01 | A live transport | JSON is null, scalar or array | Later ping succeeds; transport survives | Real stdio |
| AC-02 | A live transport | Request ID or params has an invalid shape | No operation executes; later ping succeeds | Real stdio |
| AC-03 | Open stdin | A blank line arrives | It is not mistaken for EOF | Real stdio |
| AC-04 | A registered identity | A tool call has no request ID | No mutation or response occurs | Identity readback and response IDs |
| AC-05 | No active wait | Unknown or malformed cancellation arrives | Future requests are unaffected | Real stdio, explicit response |
| AC-06 | An empty mailbox | Caller explicitly requests zero wait | Immediate timeout, not the default 30 seconds | Bounded response and charged duration |
| AC-07 | A wait and incomplete ping | Bytes arrive across its deadline | Wait expires; completed ping still works | Response IDs and server duration |
| AC-08 | An active wait | Caller cancels | Ping works; no cancelled reply appears after deadline | Same live transport, no kill substitution |
| AC-09 | No store | Either unattended marker guards either real hook | No stdout, stderr or store; enabled positive control writes | Real hook subprocess and filesystem |
| AC-10 | Pending mail | Prompt hook counts, or is disabled | No content leak; receipt stays queued | Real hook, send and status |
| AC-11 | Foreign Git selection and a synthetic credential | Fixture environment is composed | No foreign repository/config or credential is inherited | Names-only assertions; isolated Git config |
| AC-12 | Queued mail | Wait filters by sender | Only the exact alias matches, not its prefix or family; no offer | Real stdio and receipt |
| AC-13 | An active wait | Register requests a replacement identity | Refuse; charge the original owner; allow register after wait | Same transport and bounded budget |
| AC-14 | A live transport | Timeout is negative, boolean, nonfinite or string; sender is malformed | Immediate tool error; ping survives | Real stdio |
| AC-15 | A live transport | JSON exceeds decoder nesting | Later ping survives | Real raw stdio |
| UA-01 | No store | Server starts with either nonempty disable marker, including `0` | No state, tools or startup output; all tool calls refused; ping and EOF work | Real stdio and complete state inventory |
| UA-02 | A live bound peer with queued mail | Disabled peers start with the same alias | All state contents and file mtimes unchanged, including bindings and presence; mail stays queued | Real stdio and complete state inventory |
| UA-03 | Unset or empty markers | Server starts | Tools exposed and bound registration online | Enabled real-process control |
| UA-04 | Directory outside Git | Disabled server starts | Same inert protocol; no project-resolution error or state | Real stdio |
| PL-01 | A closed presence handle | Its descriptor is reused and close repeats | Unrelated descriptor remains open | Isolated process and real descriptors |
| PL-02 | A closed presence handle | Its descriptor is reused and process forks | Unrelated descriptor remains open in child | Real fork and child exit |
| CL-01 | No store | Human CLI usage is invalid | Usage error, exit 2, no state creation | Real bin/agentdm; separate state per subcase |
| CL-02 | A directory outside Git | Human requests roster | Concise error, exit 1, no traceback/state | Real bin/agentdm |
| CL-03 | A fresh project | Help then valid send/inbox run | Help is inert; message is actually stored and fetched | Real human CLI and store |
| CL-04 | Messages with receipts and outcomes, a held claim, a queued request | Human runs `log` | One date-ordered timeline, each item once with state and outcome, no body; offers/acks/outcomes unchanged; extra args exit 2 | Real bin/agentdm and store inventory |
| CL-05 | Mail queued for an agent and the human; no store elsewhere | `glance` runs | One line of per-alias counts, nothing when nothing is unread, nothing and no store outside one, offers untouched, extra args exit 2 | Real bin/agentdm and store inventory |
| CL-06 | Held, stale and released claims | Human runs `claims` with and without `--all` | Both views show held and stale claims. Only `--all` includes released claims. | Real bin/agentdm and stdio peers |
| CL-07 | Messages and claims across renames, reconnects, cleanup and alias reuse | Human filters `log` by time, alias or both | Exact alias matches follow the mailbox, sender and holder across renames within a session. Damaged sender history falls back to the message header. Order, displayed sender and receipts are preserved. | Real bin/agentdm, stdio and store |
| CL-08 | Requests in every state, one withdrawn unfetched, notes and a claim | Human runs `log --open`, alone or with the other filters | Only unanswered requests and accepted ones not reported finished remain, in order. A withdrawn request reads withdrawn even if never fetched. Receipts are unchanged. | Real bin/agentdm and store |
| CL-09 | A request and a claim full of control and bidirectional characters | Human runs `inbox`, `tail`, `log` and `claims` | Each is shown escaped; none reaches the terminal | Real bin/agentdm and stdio peer; `tail` runs in process |
| CL-10 | A body that imitates a message from the human | Human runs `inbox` | Only agentdm's own header starts at the left margin | Real bin/agentdm and stdio peer |
| CL-11 | Two requests and a note to the human, all fetched | One request is accepted, the other declined | `glance` and `doctor` count only the note as unread; `inbox` still shows all three | Real bin/agentdm and stdio peer |
| DOC-01 | A new reader | README routes them by audience | User, contributor and license entrypoints exist | Local documentation |
| DOC-02 | A local Markdown link | Its file target is followed | Target exists | All repository Markdown docs; not an external-link or anchor checker |
| DOC-03 | Published hook JSON | Examples are parsed and commands run with either disable marker | Correct event wiring; no output/state; enabled session positive control writes | Real scripts; not real-host dispatch |
| DOC-04 | A source distribution | License is read | Selected MIT notice and disclaimer are present | LICENSE file |
| DOC-05 | Current documentation | Path examples are inspected | No personal absolute home or private session scratch paths | Names-only pattern check; not a history/secret audit |
| DOC-06 | Someone who found a vulnerability | They look for where to report it | The policy names a private channel and is linked from the README and trust guide | Local documentation; not whether GitHub's form is enabled |
| DOC-07 | A changed version | Someone looks up what is in it | Its notes come first in the changelog, linked from the README | Local documentation; not whether a tag or GitHub release exists |
| IN-01 | An offered handoff | Recipient declines | Outcome receipt is separate from ack; the sender's inbox holds the reply; a second decision is refused | Real stdio, status and inbox |
| IN-02 | A note and an unfetched handoff | Accept or decline is attempted | Refused; no outcome; no reply queued | Real stdio, status and zero-wait |
| IN-03 | A review-request and a note | Fetched | Only the request expects an outcome; the frame says ack is not acceptance | Real inbox text |
| IN-04 | A live sender | Kind is outside the vocabulary | Refused; nothing queued | Real stdio |
| IN-05 | An agent's question to the human | Human accepts from the CLI | Reply reaches the agent; status shows accepted; a note cannot be answered; `--kind` is validated | Real bin/agentdm and stdio |
| IN-06 | A held claim and a queued request | Any tool is called | Every result carries unread and pending counts, the claims sentence only when a claim is held and a request pending, never a subject or body; the outcome drops both counts to zero, and the receipt still does not say acknowledged | Real stdio |
| IN-07 | A mailbox that cannot be listed | Any tool is called | `awareness` is `unavailable`; the tool still answers; no zero is invented | Real stdio and filesystem permissions |
| IN-08 | A request to a peer and a wait on it | The wait times out | The result names the peer's presence and availability and the message's receipt, outcome and meaning; an unknown alias reads `unknown`; no diagnosis without those arguments | Real stdio |
| IN-09 | An accepted request | The requester fetches the reply | The reply's metadata and frame name the decided message and its outcome | Real inbox text |
| AC-16 | Pending mail; then a held claim and a pending request | The prompt hook runs | One count line; the claims sentence only in the second case; never a subject or body | Real hook subprocess |
| AC-17 | Unread mail, then only an acknowledged request | The prompt hook runs | Each line gives way to the user's own instructions | Real hook subprocess |
| IN-10 | A held claim | A request names it with `about_claim`; a note names it; the holder declines | `claims` lists the request with sender, receipt and outcome and reads contested only while unanswered; the note does not count; the envelope stays counts-only; an unknown claim id is refused; the human CLI names the contester | Real stdio and bin/agentdm |
| IN-11 | An accepted handoff | The recipient completes it with a note, twice | The outcome stays accepted and gains one completion; no acknowledgement is invented; the sender's inbox holds the note and names the request; the second report changes nothing | Real stdio, status and inbox |
| IN-12 | A note, an unanswered request, a declined one and another agent's | Each is completed | Refused; no completion | Real stdio and status |
| IN-13 | Two accepted requests | The accepter reconnects, then a different session takes its alias | The same session can complete and its briefing shows which are completed; the different session is refused | Real stdio, two transports per alias |
| IN-14 | A question the human accepted | The human completes it from the CLI | The agent is sent the note; status and `log` show the completion, `log` without the note; an accepted request is not shown completed | Real bin/agentdm and stdio |
| IN-15 | The sender's stored record is damaged | One request is completed and another accepted | Both calls succeed and both receipts stand without a reply ID | Real stdio, damaged store file and status |
| NT-01 | No notify setting | A request is sent | No HTTP request; no setting file | Loopback HTTP sink |
| NT-02 | ntfy enabled at a loopback sink | Requests, notes and a decline occur | One titled POST per wanted event with sender, recipient, kind and outcome; no subject unless enabled; never a body or reason; send returns at once | Loopback HTTP sink and timing |
| NT-03 | Telegram enabled at a loopback API | Human declines | One JSON POST to sendMessage with the chat id and metadata only | Loopback HTTP sink |
| NT-04 | ntfy at a stalling endpoint, then a closed port | A request is sent | Receipt queued; response under one second; transport survives | Loopback HTTP sink and timing |
| NT-05 | The human CLI | Configure, test, turn off | Invalid forms exit 2; test reaches the sink and prints its status; off removes the file | Real bin/agentdm |
| NT-06 | ntfy enabled with a cap of 3 per sender per hour | One sender queues five requests, another one | Exactly three pushes from the first sender, one from the second; every send still queued; a non-numeric cap exits 2 | Loopback HTTP sink |
| NT-07 | ntfy enabled, a claim on a secret path, a request about it, then a decline | The pushes go out | The request push carries its short message id and the claim id, the outcome push the decided id; never the path, subject, body or reason | Loopback HTTP sink |

UA IDs map to `tests/test_unattended.py`, AC to `tests/test_acceptance.py`, PL to `tests/test_presence_lifetime.py`,
CL to `tests/test_cli_contract.py`, DOC to `tests/test_documentation.py`, IN to `tests/test_intents.py`,
and NT to `tests/test_notify.py`; assertions use externally
observable outcomes, not expected values derived from production constants.
Existing tests remain in `tests/test_failures.py`. The new fixture removes its
owned processes and temporary state even on assertion failure and scrubs ambient
agent identities/markers so the launcher's session does not stand in for a test.

The existing suite retains these complementary lifecycle contracts:

| Given | When | Then | Existing owner |
| --- | --- | --- | --- |
| A held transport lock | Process ends or forks | Liveness follows the transport, not an inherited descriptor | T1, T7 |
| A message moved before its offer receipt | Fetching server dies | Next fetch replays it; no acknowledgement is invented | T2 |
| An alias with claims | Another incarnation reclaims it | Old operations fail; claims never transfer silently | T3 |
| Two worktrees | Both resolve their store | The canonical common-dir identity agrees | T4 |
| A held claim | Holder dies or TTL expires | Claim is stale, never automatically released | T5 |
| Queued peer mail | Recipient has not fetched | No unsolicited stdio output appears | T6 |
| Named/provisional identities and session breadcrumbs | GC, rename, clear or end occurs | Roster and binding retain their separate meanings | T8–T10 |
| Pending/absent mail and a wait budget | Count, cancel, timeout or EOF occurs | Counts do not offer; budgets and cancellation retain their receipts | T12–T14 |

T15 additionally pins the tool registry that darker's explicit deny list consumes.

## Cross-feature checks

[Audit regression tests](../tests/test_hardening.py) exercise the following combinations.

| Given | When | Then |
| --- | --- | --- |
| A live claimant and offered request | Both aliases move and GC runs | The lock, binding, claim, ack and reply follow the original incarnations |
| Two simultaneous registrations or decisions | Both writers compete | Owners receive distinct names and only one decision sends a reply |
| A missing sender or delivery failure | A recipient decides | The outcome stands without a confirmed reply |
| A sender reconnects and reclaims its alias | The recipient answers an earlier request | The new incarnation receives no reply |
| A mailbox directory alongside files and symlinks | The CLI reads the log or the store lists requests by claim | Each real mailbox contributes once |
| An optional decision note or reason | The client sends null, false, a number or an array | Only null behaves like an omitted field |
| A family override or runtime arguments | A host starts | Family names start with a letter or digit and preloads do not identify the host |
| A message ID longer than 200 characters | A client requests a wait | Validation fails before polling or charging the budget |
| A message moving to cur during a scan | Counts, claims or log read it | Each view includes it once |
| Invalid identifiers, claims or nonfinite input | A caller requests a mutation | Other records and state stay intact |
| Broken push settings or a rejected HTTP request | A send, decision or test runs | Receipts survive and diagnostics omit tokens |
| A reused host PID or multiple host threads | Sessions clear or end | The binding respects the host lifetime and sibling sessions |
| A pending request or failed hook log | A real hook runs | Metadata stays bounded and logging cannot block the host |

## Checked claims

[Claim check tests](../tests/test_claim_check.py) use independent stdio
servers and the human CLI in disposable repositories.

| Given | When | Then |
| --- | --- | --- |
| Two sessions with intersecting path sets | Both call `claim` with `if_clear=true` before either reads its result | One entire set lands and the other returns the winner's claim ID |
| A renamed holder on another branch | The holder accepts a request and later releases | The check reports the current alias and succeeds only after release |
| A stale or superseded owner | Another session reuses the alias | The claim still counts and no contact is suggested |
| A retried claim or a parent directory | Paths include relative components and similar names | Components define overlap, including one's own current claim |
| An accepted request and a release | The former holder claims the paths again before the peer does | The claim lands and names the live peer still waiting. It stays silent once that peer has claimed, was declined or has gone |
| An old client or a malformed guard | The client omits the option or sends a nonboolean | Omission keeps advisory behavior and invalid values fail without writing |
| A read-only terminal check | Paths overlap, are clear or cannot be compared | Exit 1, 0 or 2 respectively, without changing store files or offering mail |

## Wait for release

[Release wait tests](../tests/test_wait_release.py) exercise two stdio
servers against one project and inspect the receipts after each handoff.

| Given | When | Then |
| --- | --- | --- |
| An accepted request with its reply queued | The holder releases another claim, renames and releases the named claim | Only the named release ends the wait. The receipt shows the current alias, mail stays queued and a separate retry records the claim. |
| An offline holder or an expired TTL | A caller waits on the stale claim | Timeout reports stale. A human release via the CLI satisfies the wait. |
| Another claim on the same paths | A caller probes the earlier release | The receipt is available and the checked retry still conflicts. |
| A missing or damaged record | A caller waits by ID | The named record fails as unavailable. Damage to an unrelated record leaves the probe usable. |
| Malformed or mixed selectors | A caller requests a wait | The server refuses before spending budget. |
| An active release wait | The caller pings, tries a nested wait and registration, then cancels | Ping works, both operations are refused, and the original incarnation pays from the shared budget. |

## Handoffs and coordination views

[Git handoff tests](../tests/test_handoff.py) use real commits, changed
working trees, a linked checkout and stdio peers.
[Stale session tests](../tests/test_stale_sessions.py) update a disposable checkout
under a running server.
[Coordination tests](../tests/test_coordination.py) cover cycle detection,
the read-only CLI and explicit resume briefings.

| Given | When | Then |
| --- | --- | --- |
| A tracked claim with pre-existing edits | The holder negotiates, commits twice and releases | The targeted wait reports scoped net filenames, endpoint dirt and two commits. A second release preserves the first observation. |
| Wildcards, newline names or a rewind | A peer reads the result | Paths stay literal, records stay separate and a rewind has no forward count. |
| An unborn HEAD or a release in another worktree | The claim is released | The receipt survives. The Git summary is unavailable. |
| A configured clean program or more than 50 dirty paths | Status is sampled | The program never runs. Long lists are capped and marked truncated. |
| Three live sessions | A new wait closes a cycle | That wait returns the ordered chain and all claims stay held. Explicit releases allow the other waits to finish. |
| An active wait | The caller cancels, dies or the target is released | No remaining dependency appears for that wait. |
| A queued request, control characters in paths or damaged mail | A human runs watch or doctor | The views escape paths, omit peer text, preserve receipts and distinguish unknown counts from zero. A missing store stays absent. |
| A running server and an updated agentdm checkout | A human runs doctor from the updated copy | Live sessions that started from older code are named, including those that recorded no version. Offline and newer sessions and updates outside the code are not. An unrelated revision is called different, not older. |
| A session reconnects with a prior checkpoint | It requests a briefing | Pending work, prior acceptances and new releases are visible without tokens or ownership transfer. Reusing only the alias cannot inherit the acceptance history. |

## Codex thread binding

[Binding tests](../tests/test_codex_binding.py) exercise the MCP request
boundary with synthetic thread IDs. The [live recovery trial](ACCEPTANCE_TRIAL_2026_12_16.md)
compares the binding against Codex's own thread event.

| Given | When | Then |
| --- | --- | --- |
| An unbound Codex transport | A tool request carries matching thread IDs | The first roster response is online. Repeated evidence leaves the binding file unchanged. |
| A bound transport | A distinct thread uses the same connection | Presence becomes transport-only and remains ambiguous across alias changes. |
| Another host, malformed metadata, tool arguments or a notification | A sender supplies identity-like data | No fallback binding is established. |
| An explicit identity or an ended host session | Codex supplies call metadata | The explicit identity remains authoritative and an ended binding stays unavailable. |

## Crossed requests

[Crossed request tests](../tests/test_crossed.py) (CR-01 to CR-10) use stdio peers
and the human CLI.

| Given | When | Then |
| --- | --- | --- |
| Two proposals sent before either side read the other's | Each accepts the other's, then each withdraws its own | Nothing is recorded until they choose. Exactly one proposal ends up accepted. |
| A proposal the peer already accepted | Its sender tries to withdraw it | Refused. The accepted proposal stands and declining the other still works. |
| Crossed requests that can both happen | Both sides keep both | Both are accepted. |
| A request sent after reading theirs, mutual reviews, notes, a declined proposal or a third agent | A message is fetched | No warning. |
| The human and an agent propose at once | The human reads and accepts | Both commands say that they crossed. |
| A hostile subject or an unreadable peer mailbox | The crossing is reported | Peer text stays in the untrusted frame. A failed check says so. |

## Setup and first run

[Setup tests](../tests/test_setup.py) (SU-01 to SU-10) use stand-in host commands and
a disposable home. [First-run tests](../tests/test_first_run.py) (FR-01 to FR-06) use
the real launchers.

| Given | When | Then |
| --- | --- | --- |
| Nobody to ask, or a terminal answer other than yes | Setup runs | It lists the changes and makes none. |
| Two hosts | `setup --yes` runs twice | The first run links and registers. The second finds nothing to do. |
| A moved checkout | Setup runs from the new location | The link and plain registrations point to it. |
| A customized registration, or another file at the link | Setup runs | It is left alone, no secret is printed and setup reports that it is unfinished. |
| A host that refuses a change | Setup replaces its entry | The exact command to finish by hand is shown and the other host is still set up. |
| Links to the launchers, a folder outside Git, or an unknown Message-ID | A person runs a command | The launcher finds its package. Errors name the real problem. |
| A person starts the server by hand | They ask for help or press Ctrl-C | Help registers nobody. The server explains itself and stops without a traceback. |

## Session succession

[Succession tests](../tests/test_succession.py) and
[resume tests](../tests/test_resume_follow.py) cover breadcrumbs from the session hook.

| Given | When | Then |
| --- | --- | --- |
| A session that ends by clear or resume | Its successor starts in the same host process, in either order | The records link, and presence and the prompt count follow the live session. |
| Another end reason, another host process or several candidates | A session starts | No link is made and the old session stays ended. |

## Red / green / negative controls

New missing behavior must fail against the unchanged implementation before repair.
Record the base commit, test commit, command, failures and green implementation
commit in the journal. Already-correct behavior is regression coverage, not a
fabricated red. Run deliberate mutations in disposable copies and require the
relevant acceptance case to reject them. Do not weaken assertions to get green.
The mutation runner requires a green baseline, checks failures are assertions
rather than import errors, and deletes only its own disposable copies afterward.
A fixture whose premise depends on the interpreter derives it at run time and
fails when it cannot be met: AC-15 probes the depth at which this Python's JSON
decoder raises `RecursionError` (about 2,000 on 3.9/3.11, 32,000 on 3.13,
256,000 on 3.14) instead of naming one, so a more permissive decoder cannot
turn the scenario vacuous and let the recursion mutation survive.

The outcome receipt is owned by the store beside offers and acks: it requires a
prior offer to the same incarnation (or human), a request kind and no earlier
outcome. It records the decision before attempting a reply through the
ordinary send path. A completion is added to an accepted outcome by the same
rule: recorded first, then sent. The notifier owns nothing about mail state: it reads
the human's setting, decides whether an event is wanted, renders metadata only,
and pushes on a daemon thread from the server or inline from the short-lived
CLI. Loopback HTTP sinks stand in for ntfy and Telegram; no test reaches the
network.

Protocol validation belongs at the incoming-message boundary; it must not call
store operations until a request shape is validated. Framing owns EOF versus
empty-line distinction. Wait owns elapsed budget and active cancellation. These
owners are separate from mailbox state and host identity.

Filtered and unfiltered counts now share the awareness owner and the same
unavailable-on-read-failure behavior. Registration is refused during a wait,
rather than letting an inline request replace its owner. Presence cleanup marks
the descriptor retired before closing it, including in the fork callback. CLI
usage validation precedes project/store resolution. These are bounded changes
to existing invariant owners, not a new coordinator or messaging feature.

The older synthetic-host fixture now keeps the host alive while the hook runs
as its child and checks the exact PID. Its former `exec` replaced the host and
could accidentally pass by discovering a real ancestor agent. Both test suites
allowlist child environment keys (no credentials or foreign Git selection), and fixture state is removed after child
cleanup. Run from a plain shell as well as from an agent; host-specific behavior
must not masquerade as hermetic coverage.

The wire contract follows [MCP messages](https://modelcontextprotocol.io/specification/2025-06-18/basic)
and [cancellation](https://modelcontextprotocol.io/specification/2025-06-18/basic/utilities/cancellation).
Malformed input must not kill the local transport; invalid notifications do not
earn responses or operation authority.

## Interoperability

`tests/test_interop.py` (IO-01 to IO-22) covers both MCP eras, shipped
instructions, host naming, argument checks, claim paths and wildcards, receipts
for missing messages, recovery after a crash, inbox paging and the header index.
IO-18 to IO-22 came from a cross-family review and failed before their repair.

`tests/test_host_check.py` runs the [host check](../experiments/host_check/README.md)
against a scripted host with one fault at a time, such as a lost `wait` result or a
server left running. Each fault must be named and no other check may fail. No model is
called, and the interactive session is covered only through its verdicts. Choosing one
session with `--only` and recording the host's version are tested with the sessions replaced.

## Gates this suite cannot replace

The [release review](RELEASE_REVIEW.md) records when each was last met.

- The two real darker launch paths must dispatch the installed hooks inertly
  under the headless marker, with positive controls showing the hooks are present.
  Marker/argv pins and direct-hook tests do not establish real-host dispatch.
- A working day of truthful roster state and claims-mediated collaboration.
- Linux/macOS and declared interpreter receipts on the exact publication candidate.
- Public-content/history review, license choice and documented support limits.

No publication, hook trust, remote creation or unattended-run authorization follows
from a green local suite. This remains a single-user, local-machine prototype;
sender attribution is not authentication, and claims are advisory, not locks.
