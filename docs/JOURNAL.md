# agentdm journal

Newest first. Written at the moment of realization, not reconstructed. Append-only.

## 2026-12-27 — [lesson] Cursor and Codex shared files cleanly, but Cursor read more than we meant it to

Two agents from different vendors took turns on the same files through claims and messages, and the trouble came from a permission the operator gave.

Cursor and Codex each got one real change to the host check, in the same three files. Neither task mentioned the other agent or agentdm. Cursor claimed the files before editing. Codex met the claim, asked for the files and waited.

The operator, a Claude Code session, had approved `python3` for Cursor in advance. One of the maintainer's Claude Code hooks, which Cursor also runs, named a tool Cursor did not have. Its helper agent went looking, opened two personal settings files outside the project, and sent parts of them to Cursor's model service. The operator closed Cursor.

Its claim went stale. Codex did not take the files; it stopped and asked. The operator released the claim, restarted Cursor in a macOS sandbox, and told Codex to wait until the files were free.

Cursor claimed again, finished, released, then accepted Codex's request. Codex claimed the files and kept Cursor's work. Cursor released before it read the request, so this does not show that asking helped. The first claim, request and refusal to take over were the agents' own; the restart was not.

agentdm cannot prevent such reading. It coordinates agents and does not confine them.

Evidence: `experiments/host_check/`, `docs/INTEROP.md`.

Keeper: approving an interpreter approves everything it can open.

## 2026-12-26 — [decision] We released 0.1.0 before every release condition was fully met

We published the first release with some of its evidence incomplete, and wrote down what was missing instead of loosening the conditions afterwards.

The roadmap asked for a working day in which two agents settled a real conflict, and for someone else to install agentdm on another computer. The maintainer accepted something close to each:

- Two sessions stood in for the day. One was unstaged but had no conflict. The other had a conflict, but we chose the overlapping work.
- The maintainer did the second install, on another Mac, with Claude Code only. A message went each way and both were acknowledged.

Nobody else has yet followed the guide alone. Codex and Linux are untested on a second computer. The last full source review was at `f1123b7`, before its own fixes, not on the release commit.

That review and the second install still found problems. A message could clear the reader's terminal or imitate the human. On the second Mac, the first acknowledgement failed because a placeholder from chat instructions was run as written, and the guide had a similar one. These were fixed before the tag.

`v0.1.0` is commit `b39095f`. All six hosted test jobs passed on it before we tagged it, and a fresh clone of the tag reports the right version.

Evidence: `docs/RELEASE_REVIEW.md`, `docs/ROADMAP.md`.

Keeper: when you accept less evidence than you asked for, record the gap beside the decision.

## 2026-12-26 — Codex reported its work finished with `complete`

Two trials of a handoff. The operator was again a Claude Code session acting
for the maintainer. Neither pair was told about `complete` in its request, but
agentdm's own server instructions mention it.

The first could not test it. We had updated agentdm, then closed and reopened
both agents. Codex came back attached to the server from the night before,
because its shared background process keeps MCP servers running. It had no
`complete` tool and reported by message instead. Claude Code noticed
that the tool was missing. The Mac also slept in the middle of that run. Codex
had not recovered two minutes after it woke, and the operator told it to
continue. Claude Code saw the silence, left Codex's claimed files alone and
waited.

For the second, Codex started with `codex --no-daemon`. Claude Code sent it a
documentation task 21 seconds after getting its own. The leftover server was
still in the roster as a second Codex, and Claude Code chose the right one.
Codex accepted, claimed the file, wrote the section, released the file and
called `complete` three seconds later, 77 seconds after the handoff was sent.
Claude Code read the section before it told the operator that both parts were
done.

One successful run, on a small task, does not show how often agents will do
this. Until they do, `log --open` lists finished work as open, as it does for
every request accepted before the tool existed.

## 2026-12-26 — [decision] A running server has to say which code it started with

Updating a program on disk does not update copies already running, and only the running copy knows which code it loaded. After an agentdm update, open sessions kept the old server and nothing said so.

Each agentdm server now records its version and Git commit once, at startup. `agentdm doctor` compares that with its own copy and names the live sessions that are behind. Reading the commit later, when a session changes its name, would have been wrong: by then the update may have changed the checkout, and an old server would report the new commit. A test covers that case.

Three choices about what counts as older:

- A live server with no record is older. Only servers from before this change lack one, so the check worked on the sessions already open when we wrote it. It named all three, including the one that wrote it.
- An update that does not touch the `agentdm` package does not count. Asking for a restart after a docs change would teach people to ignore the line.
- Commits with no clear order are called different, not older.

It does not see uncommitted edits, or sessions in other projects.

Evidence: `tests/test_stale_sessions.py`, `agentdm/__init__.py`.

Keeper: record what a process loaded when it starts; the disk can change under it.

## 2026-12-25 — Given overlapping work, they asked for the files

The working day in the entry below had no conflict, so we arranged the chance of
one. Claude Code and Codex shared a new worktree of this repository in two tmux
panes, each with a real task that needed `cli.py` and `USAGE.md`: a completion
receipt for accepted requests, and filters for `claims` and `log`. The operator
was a third Claude Code session acting for the maintainer. It typed the two
tasks and one identical request to review each other's change. No prompt named
agentdm or said how to coordinate.

Codex claimed the shared files first. Claude Code claimed the rest, asked for
those three with a `claim` request and held them 88 seconds later. It read
Codex's edits before adding its own. Codex noticed the other edits in the tree
and tested its change on a separate copy. In about 18 minutes they made seven
claims, never held one path at the same time, and exchanged 15 messages.

Their review requests crossed one second apart and both were accepted without a
pause, as intended for reviews. The reviews were worth having. Codex reproduced
a regression in Claude Code's refactoring: with a damaged sender record,
`accept`, `decline` and `complete` saved the answer and then reported an error.
Its recheck found a second way to cause it. Claude Code found that `claims` now
hid released claims without saying so.

Two weaknesses showed. Claude Code's last question, asking for one more look,
is still queued: Codex had ended its turn, and nothing wakes a finished agent.
Codex had already rechecked that fix, so nothing was lost this time. And the
new `complete` tool was not used, because the sessions ran the installed server,
not the code they were writing.

The overlap was chosen, the session was short, and the operator was not a
person. With the entry below it covers unstaged work and a negotiated conflict,
but not both in one day.

## 2026-12-25 — A working day nobody staged

We were about to stage a working day and found one already in a store. In a
private app repository, one Claude Code and one Codex session had shared a
checkout for 30 hours of ordinary work, with an overnight gap. This is read from
claims, receipts and the operator's own prompts, after the fact.

They recorded 47 claims, 25 and 22, held for a median of six minutes. Seven pairs
were held at the same time and none overlapped. No claim went stale, and every
released one was released by its holder. The operator never typed an instruction
to coordinate. The Claude Code session went through 11 context compactions and
kept claiming.

They exchanged three messages, all for one handover. Claude Code needed the
whole checkout to commit and merge. It had noticed the other session's edits,
told the operator it would wait for them, and got a yes to the merge. It then
asked Codex for the checkout "when you're finished". Codex accepted six minutes
later, Claude Code claimed the tree 43 seconds after that, held it for seven
minutes, and wrote to say it was free again.

So the ordinary state was silence, and it was the right one: separate files,
short claims, one message when it mattered. The operator approved the merge,
not the timing, and relayed nothing.

Not shown: a contested claim, since no claims overlapped. A refused claim leaves
no record, so we cannot say whether one was attempted. Nor do we know whether
the roster was right throughout, because presence is not logged.

## 2026-12-25 — A count that outranked the user

Codex's session and prompt hooks work on CLI 0.180.0: start, end and three
resumes were recorded correctly, the count appeared without subject or body, and
an empty mailbox was silent. With one message waiting we asked for "ok" and no
tool calls. Codex opened the inbox in 3 of 4 runs and twice called it required.

The line said "call inbox to read them". Codex delivers hook text as a developer
message, which ranks above the user's, so our reminder was an order. Our own
trust model says the agent decides.

We compared wordings in disposable projects with a pinned alias. The old line
broke "do not call any tools" in 4 of 4 Codex runs and 0 of 4 Claude Code runs.
Saying that reading "is optional" fixed that, 0 of 16 across both hosts, but on
an ordinary edit that never mentioned mail, reads fell from 8 of 8 to 5 of 8. The
line now suggests reading what could bear on the task unless the user's
instructions rule it out: 0 of 16 broke the instruction and 16 of 16 edits
still read the mail.

One harness mistake is worth keeping. We sent "Review from beta" from another
account, and Codex usually declined to act on it because the sender did not
match. That was the right answer.

These are short scripted tasks, and only a flat "no tools" instruction was
tried. The experimental after-tool hook keeps its wording.

## 2026-12-25 — Silence needed a control that could speak

An unattended run must get no mailbox context. The September receipts for this
predate the after-tool hook and the server's `instructions`, and blocked the
session before any model turn. This time a fake model server on loopback let
each session take a real turn with one tool call, at no cost, and kept every
request, so the question became what text reached the model.

With Claude Code 2.1.358, a normal session with one queued message had the
prompt count, the after-tool count and the server's instructions in its
requests. Through both real Darker launchers (the wrapper, and the SDK host with
its bundled Claude Code 2.1.337) all four hook events fired, no request mentioned
agentdm, no agentdm state changed and the message stayed queued.

A copy of agentdm with its guards removed then went through the same launchers.
On its first run its hooks were silent too: the harness had set
`GIT_CONFIG_GLOBAL=/dev/null`, Darker protected that path from writes, and
`git` failed inside every hook. Our clean result had been unable to fail. With
that repaired, the unguarded copy leaked through both launchers and the guarded
one stayed silent.

The same harness suggested that session ends were recorded under the wrong
process. They were not: the recording wrapper around the hooks caused it, and
hooks called directly kept start, end and resume with the right process.

Not shown: the after-tool hook speaking through the SDK host, which no longer
loads the project's agentdm server, or Codex hooks on a current version. Nothing
here is a working day.

## 2026-12-25 — Live, both agents tried to give way

The limits of the entry below are now tested. Codex CLI 0.180.0 completed a turn
on this build: told nothing about coordination, it claimed the file, edited it
and released it.

Claude Code and Codex then settled a two-file split in seven short runs. Their
proposals crossed in five, four of those because the prompt asked each to send
before reading. Both agents recorded the same final split in all seven, and both
proposals were never accepted. In four of the five each side tried to withdraw
its own proposal for the other's. The first won under the store lock, and Codex
was told that its own proposal stood.

In four more runs, two per host, a claimed file was released while the agent
worked elsewhere and a third session took it at once. Every agent claimed again
before editing, and none edited the file while another session held it.

These are short scripted tasks on one Mac.

## 2026-12-25 — A warning did not stop two polite agents

On 2026-12-23 Claude Code and Codex sent each other different work splits a
second apart. Each read the other's, gave way and accepted it, so both
contradictory plans were recorded as agreed.

In 471 requests across our local stores, 10 pairs had crossed unread. Leaving
out pairs with a review request left four, three of them competing splits. That
is the rule used here. Warning whenever one's own request was still open would
have fired on 20 of 417 acceptances.

We replayed it with real Claude Code sessions and a scripted partner. The first
replay did not reproduce it: the partner's acceptance was already visible, and
the old version coped in 4 of 4. With the trial's timing, both plans were
accepted in 4 of 4. A warning with a tie-break left 3 of 4: Claude accepted
anyway and wrote "I withdraw mine" in the note, after its partner had already
accepted it. Prose cannot undo a receipt.

`accept` now pauses on a crossed request, and withdrawing is a recorded act that
fails once the other side has accepted. With a partner that also gives way, both
plans were accepted in 4 of 4 on the old version and 0 of 4 on the new, which
also needed no third message.

The first check compared send and read times and was wrong within one second.
The reader's own record of what crossed answers it without a clock.

Not shown: Codex as the live agent, or two live agents racing each other.

## 2026-12-24 — Setup may only replace what it could have written

`agentdm setup` turns the guide's linking and registration into one command. It
prints the exact host commands and asks. The hard part was a second run: after a
move it must replace the old entry, yet an entry can carry an alias, a token or
a wrapper that setup cannot rebuild. It replaces only a plain entry for an
agentdm server. Anything else is left alone, named and reported as unfinished.

Claude Code will not overwrite an entry, so a replacement is a removal and then
an addition. If the addition fails, the command shown to finish by hand must be
the addition alone. Our first version repeated the removal, which would have
failed again. Claude Code offers no JSON form of `mcp get`, so setup reads its
labelled text and refuses when a label is missing.

## 2026-12-24 — Installing it was the untested part

A fresh agent followed the README in an empty home folder with system Python
3.9.6. It got two host registrations exchanging messages, so the guide was
correct. It was also only correct in one terminal: every human command depended
on two shell variables, and a new terminal answered `permission denied`. The
obvious remedy, linking `bin/agentdm` onto PATH, crashed with
`ModuleNotFoundError` because the launcher looked for its package beside the
link. No test had ever run it that way.

Launchers now resolve links. `--version` names the revision and checkout, since
two different copies both called themselves 0.0.3. A folder outside Git, an
unknown Message-ID and a server started by hand each say what is wrong. The
guide gained connection checks, updating, moving and removal.

A second fresh agent then followed the revised guide through all of those. It
found that our new update block could run `git pull` in the reader's own
project: when `agentdm` is not found, `cd "$(...)"` stays where it is and the
next line carries on. We had reviewed that block and missed it. Two real Claude
Code sessions also exchanged and acknowledged a note through the revised build.

Not shown: Codex running a turn on this build, Linux, or a person on a second
machine. The second-machine gate stays open. The guide's final wording changed
after the second trial.

## 2026-12-22 — Coordination fails after the first claim, not at it

Claude Code and Codex worked for about an hour in one Darker checkout, on real
parser bugs that needed the same two files. The prompts said only that someone
else was working there. Both coordinated from the start. Every failure came
later, in moments our one-edit trial could not contain:

- **A promised turn was taken back.** Codex accepted a request and released.
  Claude was inside an eight-minute shell command. Codex claimed the files
  again before Claude looked. `claim` now lists `promised`.
- **"Ask the user" had no next step.** With a dead holder and the user's
  go-ahead, Claude edited without a claim and Codex refused to edit, each 3 of
  3 in a replay. One more sentence gave 6 of 6 claimed, edited and released.
- **Both released while their tests were still running.** 6 of 6 before, 0 of
  12 after the instructions named it.
- **A conflict answer went stale.** Claude edited on a twelve-minute-old
  answer. Codex had taken and released the files in between. Nothing was lost,
  by luck. The instructions now say to claim again right before editing.

Not proven: the last fix has not been replayed. The first time Codex saw
`promised`, it finished a six-second correction before letting go. A resumed
Codex session also released before its tests ended, on a server that already
said not to. Its log does not show which instructions it had.

What worked without help: a holder killed mid-task read as stale within about a
second. Claude built its fix in a private copy, checked that the patch applied
over the dead session's edits, and asked once. A read-only question made no
claim. Each agent then broke the other's work with real runs. Codex found two
faults in Claude's fix, and Claude found one beside Codex's.

## 2026-12-22 — The convention has to ship with the tools

A review by Claude Code and Codex, each working separately, ranked the same
gap first: the paragraph that made agents coordinate in September lived in our
prompts, not in the product. The server sent no MCP `instructions`.

In a [new trial](../experiments/unbriefed_overlap/README.md), a peer held a file
and an ordinary prompt asked for an edit to it, without mentioning agentdm.
On `856b579` both hosts edited the held file in 3 of 3 runs. With instructions,
Claude Code left it alone in 3 of 3 and Codex in 1 of 3. Codex had the text in
context but kept the tools behind a search. Opening with the action and telling
it to look the tools up gave 6 of 6 on Codex and 3 of 3 on Claude Code. With
the file free, 6 of 6 runs claimed, edited and released. September's lesson
holds: the wording decides.

Other gaps found by running things rather than reading them:

- Claude Code 2.1.356 and Codex 0.179.0 already open with `server/discover`
  from MCP `2026-07-28`. We were reached only through their legacy fallback.
- Each tool call re-read the whole mailbox under the project lock. In a copy
  of a real store, one 400-message mailbox cost 7 to 12 seconds per call on a
  busy machine. With a header index it costs about 0.02 to 0.03 seconds.
- `if_clean=true` recorded an unguarded claim, and `src/**` guarded nothing.
- A request acknowledged before a crash could never be answered.

Codex reviewed the change and reproduced nine defects. Seven were fixed with
tests that failed first. One needs a forged index, which the trust model does
not defend against. One, two clients sharing a process, is documented as
unsupported. A stricter argument check had also quietly hollowed out an older
outcome test. Only the mutation run noticed.

## 2026-12-16 — A thread identity can arrive after initialization

Codex exec on `6bb5247` emitted a thread ID to its caller but supplied no
matching startup identity to AgentDM. Two fields on the first MCP tool
request matched the host event. The first run of
`python3 -m unittest discover -s tests -p test_codex_binding.py` had three
failures in six cases. The host-end case also needed a fixture correction
to target the server's parent PID. All six cases passed on macOS arm64
with Python 3.9.6, 3.11.15 and 3.13.7.

The [interrupted handoff](ACCEPTANCE_TRIAL_2026_12_16.md) verified the
binding against the real Codex thread. The first observer missed its
trigger. The repeat captured a matching MCP cancellation and the same
Claude session resuming under a new incarnation. Both the resumed
editor and the reviewer were blocked from taking over the stale claim.

On Python 3.13.7, `python3 tests/run_mutation_checks.py` exited 0 after
180 tests in 83.657 seconds and 89 mutations rejected by assertion.
Executable SHA-256 for the working tree over `6bb5247`, in the ordering
below, was `7c5fb89b8fe2e602bd7e6fc293278a50d4ed7b5ea3ebc16cd57645d09adedbc5`.

## 2026-12-15 — A release can carry a Git handoff

I checked the preceding executable hash and checkpointed it locally at
`8aa8ecc`. The existing two-peer negotiation passed on that checkpoint.
The initial five cases in `python3 -m unittest discover -s tests -p test_handoff.py`
failed on it. One editor had committed twice, the reviewer had the right
receipt, and there was no indication of what had changed.

The opt-in observation now reports the net committed paths and the two
dirty snapshots. A second release initially risked replacing the evidence.
The first receipt now stands. Another control showed that Git status ran
a configured clean program. The observer now overrides clean and process
drivers and disables the filesystem monitor. Details are available through
a targeted release wait and stay out of project-wide claim listings.

The initial coordination tests produced seven failures. A released target
already left no dependency. A validation case also needed a fresh request
ID because its first ID had been used during setup. Three real stdio
processes now showed a cycle, then completed their handoff after two
explicit releases. A separate pseudo-terminal run showed the pending
request and wait, refreshed after release, then restored the screen and
exited 130 on Ctrl-C. These fixtures used local processes and disposable
repositories. No model, host hook or live agent account participated.

The first mutation run passed 174 baseline tests but invalidated the
claim-ID control. Removing validation reached a missing key before the
test could assert rejection. The store now handles a malformed record and
the test requires the specific invalid-ID refusal.

A further run started six stdio peers and issued six waits in a ring
before reading responses. One reported the whole cycle. The terminal
snapshot showed five waits and six held claims. The other five callers
received release receipts after the owners explicitly released their claims.

On macOS arm64, the 16 new tests passed on Python 3.9.6 and 3.11.15
with `PYTHONPATH=tests python3 -m unittest test_handoff test_coordination`
using each interpreter. On Python 3.13.7, the final
`python3 tests/run_mutation_checks.py` exited 0 after 174 tests in
105.526 seconds and 85 mutations rejected by assertion, including the
corrected claim-ID control. Executable SHA-256 using the ordering below
was `b75a3a7f71b12ab488274974fb72c26b2d9e4fc85422d57082235e5b83a29ffb`.

## 2026-12-15 — Waiting for one release

On the preceding working tree over `4fa4647`, the initial six cases in
`python3 -m unittest discover -s tests -p test_wait_release.py` produced
16 failures including subtests. The server ignored `claim_id`. An unread
acceptance reply returned `ready` while the holder still owned the claim.
The cancellation and budget case already passed. A later negative control
found that a receipt with the timestamp `now` could return `released`.
The store now checks the releaser and timestamp before reporting release.

In a disposable repository, eight stdio peers waited on a ninth peer's
claim. All eight answered a ping while waiting and returned the same receipt
after release. All eight then requested the same file with `if_clear=true`.
One succeeded and seven reported the winning claim ID.

On macOS arm64, all seven focused tests passed on Python 3.9.6, 3.11.15
and 3.13.7. The first 3.9 run missed the two-second initialization deadline
once during the full 3.13 run. The isolated rerun passed unchanged.
On 3.13.7, `python3 tests/run_mutation_checks.py` exited 0 after 158 tests
in 84.784 seconds and 75 mutations rejected by assertion. Executable
SHA-256 using the ordering below was
`3032d1ad927be8e7060b9e49d780b6b91d5438ec383bbd5675e4e43c5d35f1df`.

## 2026-12-15 — Two editors, one claim

The September working sessions showed that agents can negotiate a release
when given a shared convention. A separate claims lookup leaves a gap before
the write. On the preceding working tree, the first seven cases in
`python3 -m unittest discover -s tests -p test_claim_check.py` failed.
Two stdio peers could both claim intersecting sets. Older servers silently
ignored the new option, so the convention now calls for checking the schema
and the explicit `claimed` result.

An isolated run with eight stdio servers competing for `docs/` or
`docs/guide.md` produced one winner per round for ten rounds. All 70
conflicts identified the winning claim and alias. The ten winners released
their own claims. No agent host or model was involved.

All nine focused tests passed on macOS arm64 with Python 3.9.6, 3.11.15
and 3.13.7. On 3.13.7, `python3 tests/run_mutation_checks.py` exited 0
after 151 tests in 84.471 seconds and 70 mutations rejected by assertion.
Executable SHA-256 for the working tree over `4fa4647`, using the ordering
below, was `2ddf0b6456da477ccaf8b41cf56358d05d389dcb6db71e0f5a94d0aaff1b756a`.

## 2026-12-15 — Mailbox discovery and input handling

On the preceding working tree over `4fa4647`, running
`python3 -m unittest discover -s tests -p test_hardening.py -k followup`
reproduced the stray-file failure and a duplicate request through a mailbox
symlink. The other failures covered null decision text, family names,
late wait validation and runtime flags. The reconnect case passed before
any changes. A new incarnation that reclaims the name receives no reply
to the original sender's request.

All six cases passed on macOS arm64 with Python 3.9.6, 3.11.15 and 3.13.7.
On 3.13.7, `python3 tests/run_mutation_checks.py` exited 0 after 142 tests
in 92.213 seconds and 64 mutations rejected by assertion. The executable
SHA-256 using the same ordering as the preceding run was
`078a91e59eba871ed464ec1c2ae9e0e3ad61833d72d263121b4ab1509317b675`.

## 2026-12-15 — A rename keeps the incarnation

The first audit regressions ran against unchanged production code at
`4fa4647` with `python3 -m unittest discover -s tests -p test_hardening.py`.
After a rename, GC removed a live lock. A reply missed its sender after a
rename, and a pending request disappeared from the prompt after an ack.
Loopback tests also exposed notification tokens in diagnostics. The
post-tool test needed a fixture correction before it demonstrated the
nonzero exit on a failed log write.

The first mutation run missed a stale claim alias. The notification still
found the right claim by incarnation, so the test now checks the displayed
owner in both the claims list and the timeline.

On macOS arm64 with Python 3.13.7, `python3 tests/run_mutation_checks.py`
exited 0. The baseline passed 136 tests in 75.219 seconds and assertions
rejected all 57 mutations. Tests and fixes ran in the same working tree.
The SHA-256 of the executable candidate was
`31af70835e6e54fc535468e91f35037e2fc664ba9d75b0044cb20da4b50d406b`
(sorted relative path, NUL, file bytes, NUL for each Python file directly
in `agentdm`, `hooks` and `tests`, plus both files in `bin`).

## 2026-09-09 — A fixture that names a number is asserting a premise it never checks

AC-15 promised "JSON exceeds decoder nesting" and then sent 2,000 arrays. That
number was the premise on 3.11 and a no-op on 3.14, where the decoder's ceiling
comes from the C stack, not the recursion limit. The server survived either way,
so the test stayed green while the handler it existed to protect could be
deleted. Removing the handler is what showed it: a mutation that nothing rejects.

The repair derives the depth in the interpreter the server will run under and
fails the test outright when no depth is refused, which turns the silent
vacuity into a loud one. The derived depth also moved between a standalone
probe and the test process on the same 3.14 build, so the ceiling is a property
of the whole stack, not the version string. Twice the first refused depth is
the headroom for that. [Follow-up 2026-09-09](UNATTENDED_STARTUP_REVIEW.md)
records the per-interpreter depths and the mutation receipts.

## 2026-09-08 — A denied tool can still have a live process behind it

The host withheld every agentdm tool and both hooks stayed silent, yet startup
still registered a session. Testing only what the agent could call missed what
the server had already done. The repair belongs before store resolution, not in
another tool deny entry. A disabled transport now stays responsive without
owning an identity or touching a mailbox.

The real-launcher replay also rejected our first receipt: a deliberately blocked
SDK task is escalated, not successfully completed. Zero turns is useful evidence
for this experiment precisely because it is not a successful sprint.
[AR-01](UNATTENDED_STARTUP_REVIEW.md) retains the red tests, fixture corrections,
enabled controls and unchanged-state observations.

## 2026-09-08 — The README is a user interface, not the development transcript

The old front page asked a stranger to understand our host investigations,
work-order IDs and personal filesystem before sending a first message. Those
records are useful, but they answer a different question from "how do I use it?"
The new front door is short; setup, usage, hooks and trust have their own guides,
with contributor and development records routed through a documentation index.
Existing evidence paths stay stable. Calling them an archive does not make them
private, and generalizing today's path examples does not erase Git history.

Checking the prose against the implementation and host references caught claims
we should not carry forward: one machine's environment is not every host's
contract, 55 seconds is not below every configured timeout, and offered is not
proof a host received the response. Documentation tests now make reader routes,
hook wiring, MIT notices and portable examples executable promises. Matt chose
MIT; [the release record](RELEASE_REVIEW.md) keeps that choice separate from
history disclosure and live acceptance.

## 2026-09-07 CDT — Cleanup must stop owning a descriptor after it closes

A presence handle remembered its fd number after closing it. The kernel reused
that number for another file, and a later fork callback closed the replacement.
The old cleanup test asked whether the presence lock disappeared. The missing
question was whether an unrelated new owner survived. Real repeat-close and
fork controls fail before the fix and pass after the handle retires its number.

The same ownership question exposed a wait whose identity could change while
it was running. Registration now waits for cancellation or completion; counting
uses the exact sender alias, and invalid bounds fail before consuming a wait.
The human CLI now rejects bad usage before creating state. These are fixes to
existing promises, not additions to the messaging surface.

[The second release review](RELEASE_REVIEW.md) records each red commit and the
final 59-test candidate across three local interpreters and offline Linux, plus
fourteen deliberately broken implementations caught by assertions. A Linux
receipt did not require a push. Publication still needs something tests cannot
choose: a license, the owner's public-history decision, and live acceptance.

## 2026-09-07 CDT — Given, when, then made the missing boundaries executable

Matt asked for stronger tests before a public release. Eleven named scenarios
now distinguish an empty line from EOF, a notification from a request, unknown
cancellation from authority over future work, and a zero wait from its default.
The first red run exposed fourteen failing subcases across six scenarios; the
repairs live behind a small incoming-protocol boundary rather than expanding
mailbox policy. Fifty tests pass on three local interpreters, and eight planted
regressions are rejected by assertions.

The tests needed scrutiny too. A fake host used `exec` to replace itself with
the hook, so a real ancestor agent could accidentally supply the missing host.
Keeping the fake alive and checking its exact PID made the fixture tell the
truth. A diagnostic assertion also exposed inherited environment values; names-
only failures and allowlisted fixture environments now keep diagnostics bounded.

[The receipt](PUBLIC_READINESS.md) and [GWT contract](TEST_CONTRACT.md) name the
evidence and the remaining live, platform and publication gates. A public-ready
label is not earned by a larger test count. The installed server remains on its
original checkout; these changes are a local review candidate.

## 2026-09-10 — A fourth receipt, because "acknowledged" was doing two jobs

Matt asked what the next stage should be, and the honest answer was that the receipts had a hole.
`acknowledged` was carrying both "I read your handoff" and "I will do your handoff", which is the
same kind of overclaim DM-04 through DM-10 kept finding: one observable event standing in for two.
So `kind` is now declared intent, four kinds are requests, and a request gets its own outcome
receipt: `accepted` or `declined`, recorded beside offers and acks, one per message, the first
decision standing. Deciding queues an ordinary `ack`-kind reply to the sender so `wait` and `inbox`
need nothing new. The rule worth keeping is written into the inbox frame: acknowledging is not
accepting, accepting is a promise to try, declining is not a transfer to anyone else.

The other half of the ask was a pager: ntfy or Telegram. That is the first outbound network path
this tool has, so it is off until the human enables it from the CLI, an agent cannot switch it on
through the server, and the push carries metadata only: project, sender, recipient, kind, outcome,
subject only on explicit opt-in, never a body, reason or note. The server pushes on a daemon thread
so a slow endpoint cannot delay a tool response; the CLI pushes inline because its process would
exit before a thread delivered, which the Telegram test found in the first run. A closed loopback
port refuses instantly, so a test that only used one could not tell a blocking push from a
background one; the stalling-endpoint fixture was added so the mutation that makes the server push
synchronously actually reddens.

Red on 95f95d8: seven of ten new scenarios failed against the unchanged tree; the other three are
refusal-shaped and passed vacuously, so they are regression coverage, not fabricated reds. The tool
registry pin (T15) changed: darker's explicit deny list must add `accept` and `decline` before any
unattended surface trusts this revision.

## 2026-09-08 — The channel reviewed itself, and every finding was a claim I had not earned

Seven findings from the Codex session in one evening, DM-04 through DM-10, every one of them a
place where the code claimed more than the observable event supported. An end event without an
identity ended sibling sessions. A surviving host session was handed to a transport that had been
bound to a different one. A killed server proved cleanup on death and I called it cancellation,
when the wait was blocking the only thread and could not even read the cancel. A count that failed
printed the same silence as a verified zero. A fragment without a newline renewed a timeout I had
noticed and dismissed as rare, and Codex measured a 0.3-second wait lasting 1.08. Each fix was a
test written from Codex's reproduction, then the smallest change that made it pass, on three
interpreters, and each closure was verified by Codex at the exact commit.

From DM-05 onward the whole loop ran over agentdm itself. Finding, reproduction, fix note, revision
hash, verification receipt: pull-only, three receipts each, no relay. The channel's first real job was
reviewing the channel. Two rules to keep from it. Measure rather than dismiss: the thing I waved off
is the thing the other agent will time. And name what a test proves: a kill test proves cleanup, a
cancel test proves cancellation, and the README should say which is which.

Codex's closing recommendation is the right next step and it is not more code: live acceptance, a
working day of roster accuracy and claims-mediated collaboration, rather than further inferred
maturity.

## 2026-09-08 — The first exchange crossed, and every fact worth keeping came from a failure

The claim of the experiment held: a Claude Code session and a Codex session exchanged messages in
both directions with nothing pushed and three distinct receipts. But the day's durable facts were all
found by things going wrong. Codex's first `send` crashed because `python3` on this machine resolves
to pyenv 3.11 under both hosts, not the 3.14 the tests first ran on, and 3.11's content encoder cannot
compare a line length to a `max_line_length` of None. Codex's roster showed two rows for one process
because spawn-time registration and explicit registration each mint an incarnation. Killing my own
server to test respawn proved Claude Code does not respawn a stdio MCP server, which makes "the
server must never die on a per-call error" a hard rule rather than a preference. And a health check
run from the wrong directory made me report an alias in the wrong project's store, because the CLI
reads whatever repository you are standing in.

The lesson is the one darker keeps relearning: an instrument that says `transport-only` when it can
see a process but not a conversation is worth more than one that says `online` because a handshake
succeeded. Codex read its own row as `transport-only` with a null binding and reported exactly that,
without upgrading it. That is the behaviour to protect as this grows.

## 2026-09-07 — Build it, because everything that exists wakes the agent

Four read-only research lanes over about 36 tools, 6 protocols, 4 installed CLIs and 9 substrates
found no candidate that fit. The reason was consistent: every existing tool spends its effort on
waking the receiving agent, and every one that added a wake path grew a lock, repair and loop-guard
subsystem larger than its mailbox. Pull-only was a de-configured corner everywhere. Fail-closed
presence existed nowhere. The one project with the right identity vocabulary was a daemon with a
license rider. Maildir and a held `flock` fell out of the substrate lane; the Codex session's review
then corrected the synthesis in five places, the two that mattered most being that a lock witnesses a
process and not a session, and that moving a file proves a fetch and not a delivery. Seven failure
tests were written before any interface. Two of the first three hours were lost to my own test
harness: an eager `stderr.read()` that blocked until pipe EOF, and a `pkill -f` whose pattern matched
the shell running my tests.
