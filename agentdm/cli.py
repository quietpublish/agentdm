"""Human CLI. The human is a participant with fixed alias `human`."""
import json, os, re, sys, time
from . import version_text
from .store import resolve_store, find_store, git_common_dir, validate_alias, HUMAN, AgentdmError, KINDS, REQUEST_KINDS, Crossed
from . import notify
from .awareness import crossing_note

USAGE = """agentdm - local DMs between agent sessions in this project

  agentdm setup [--host claude|codex] [--yes]
                                       link this command and register the server; lists changes and asks first
  agentdm watch [--once]               live sessions, mail counts, waits and claims (one snapshot when piped)
  agentdm doctor                       explain presence, unreadable mailboxes and stale claims
  agentdm who [--all]                  roster with presence / availability / claims (--all shows offline provisional rows)
  agentdm name <alias> <new-alias>     name a session (human authority; moves its mailbox)
  agentdm gc                           remove roster litter: retired aliases, offline provisional rows
  agentdm forget <alias>               drop one offline alias from the roster (refused while alive)
  agentdm send <to> <subject> [body]   body from argv or stdin; --kind note|question|handoff|review-request|claim|ack;
                                       --about-claim <claim-id> marks that claim contested until answered
  agentdm inbox                        fetch messages addressed to `human` (marks them offered)
  agentdm ack <message-id>             acknowledge reading; for a request this is not acceptance
  agentdm accept <message-id> [note]   answer a request kind: records the outcome, replies to the sender
                                       (--withdraw-mine or --keep-both first, if it crossed with yours)
  agentdm decline <message-id> [reason]
  agentdm complete <message-id> [note] report a request you accepted as finished; replies to the sender
  agentdm status <message-id>          queued | offered | acknowledged, plus outcome and completion once recorded
  agentdm claims [--all]               held and stale claims and who contests them (--all adds released claims)
  agentdm check <path> [path ...]      check project-relative paths for held or stale claims (read only)
  agentdm release <claim-id>           human release (the only path besides the holder)
  agentdm tail                         poll human's inbox every second
  agentdm log [--since <duration>] [--with <alias>] [--open]
                                       read-only message and claim timeline (e.g. 30m, 2h, 1d)
                                       --with matches the current alias of the sender, recipient or claim holder
                                       --open shows only requests unanswered, or accepted and not reported finished
  agentdm glance                       per-alias unread counts, one line, nothing when nothing; for status lines
  agentdm store                        resolved store path for this project
  agentdm notify                       show the human notification setting (off by default)
  agentdm notify ntfy <topic-url> [token]        push metadata to an ntfy topic
  agentdm notify telegram <bot-token> <chat-id>  push metadata to a Telegram chat
  Use --token-stdin in place of either token to read it from standard input.
  agentdm notify subject on|off        include the message subject (default off; never the body)
  agentdm notify cap <n>               at most n pushes per sender per hour (default 20)
  agentdm notify test                  send one synthetic push now and print the result
  agentdm notify off                   remove the setting
  agentdm --version                    version, Git revision and location of this copy
Project is $AGENTDM_PROJECT_DIR or the current directory (any subdir or worktree of the repo).
"""

CROSSED_FLAGS = ("--keep-both", "--withdraw-mine")


# Control characters can drive a terminal, bidirectional ones can reorder what it shows, and a lone
# surrogate cannot be printed at all, which would hide everything else in the view.
_UNPRINTABLE = re.compile("[\x00-\x1f\x7f-\x9f\u061c\u200e\u200f\u2028-\u202e\u2066-\u2069\ud800-\udfff]")


def _plain(text):
    """One line of text for a person's terminal. Agents wrote parts of it, so escape what a terminal would act on."""
    return _UNPRINTABLE.sub(lambda m: "\\x%02x" % ord(m[0]) if ord(m[0]) < 256 else "\\u%04x" % ord(m[0]), text)


def _body(text):
    """A message body, indented so that no line of it can pass for agentdm's own output."""
    lines = text.replace("\r\n", "\n").rstrip("\n").split("\n")
    return "\n".join("    " + "\t".join(map(_plain, line.split("\t"))) if line else "" for line in lines)


def _log_filters(args):
    """Return an inclusive cutoff in epoch seconds, an exact alias and whether to show only open requests,
    or None for bad usage."""
    since, peer, only_open = None, None, False
    args = list(args)
    while args:
        flag = args.pop(0)
        if flag == "--open" and not only_open:
            only_open = True
            continue
        value = args.pop(0) if args else ""
        if flag == "--since" and since is None:
            if not re.fullmatch(r"[1-9][0-9]*[smhd]", value):
                return None
            seconds = {"s": 1, "m": 60, "h": 3600, "d": 86400}
            try:
                since = int(time.time()) - int(value[:-1]) * seconds[value[-1]]
            except ValueError:
                return None
        elif flag == "--with" and peer is None:
            try:
                validate_alias(value)
            except AgentdmError:
                return None
            peer = value
        else:
            return None
    return since, peer, only_open


def _is_open(row):
    """A request with no outcome, or an accepted one its accepter has not reported finished."""
    return (row["type"] == "message" and row["kind"] in REQUEST_KINDS
            and (row["outcome"] is None or (row["outcome"] == "accepted" and not row["completed_at"])))


def _notify_form_ok(args):
    head, rest = tuple(args[:1]), args[1:]
    if not args or args in (["off"], ["test"], ["subject", "on"], ["subject", "off"]):
        return True
    if head == ("ntfy",):
        return len(rest) in (1, 2)
    if head == ("cap",):
        return len(rest) == 1 and rest[0].isdigit() and int(rest[0]) > 0
    return head == ("telegram",) and len(rest) == 2


def _token(argument):
    value = sys.stdin.readline().strip() if argument == "--token-stdin" else argument
    if not value or any(c.isspace() for c in value):
        raise AgentdmError("expected a nonempty token without whitespace")
    return value


def _glance():
    from .awareness import unread_count
    store = find_store(os.environ.get("AGENTDM_PROJECT_DIR") or os.getcwd())
    if store is None:
        return 0
    parts = []
    with store.locked():
        for alias in sorted([HUMAN] + [alias for alias, _ in store.visible_aliases()]):
            try:
                n = unread_count(store, alias)
            except AgentdmError:
                n = "?"
            if n:
                parts.append(f"{alias}:{n}")
    if parts:
        print(" ".join(parts))
    return 0


def _existing_store():
    """The project's store for commands that must not create one; says which of two things is missing."""
    project = os.environ.get("AGENTDM_PROJECT_DIR") or os.getcwd()
    store = find_store(project)
    if store is None:
        git_common_dir(project)  # outside Git, this names the real problem
        raise AgentdmError("no agentdm store for this project yet: no agent has connected here. "
                           "If one has, compare its whoami store and XDG_STATE_HOME.")
    return store


def _check(paths):
    """Exit 0 for no overlap, 1 for overlaps and 2 when no answer is available."""
    try:
        conflicts = _existing_store().claim_conflicts(paths)
    except (AgentdmError, OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        reason = str(exc) if isinstance(exc, AgentdmError) else type(exc).__name__
        print(f"agentdm: check unavailable ({reason})", file=sys.stderr)
        return 2
    if not conflicts:
        print("No overlapping held or stale claims.")
        return 0
    for hit in conflicts:
        matches = ", ".join(json.dumps(p, ensure_ascii=False) for p in hit["paths"])
        print(f"{hit['state']:<5}  {hit['claim_id']}  {hit['alias']}  {matches}")
    return 1


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(USAGE); return 0
    if argv == ["--version"]:
        print(version_text()); return 0
    cmd, args = argv[0], argv[1:]
    # Validate usage before resolving a project or creating any local state.
    kind, about_claim, crossed_choice = "note", None, None
    if cmd == "accept" and args[:1] in (["--withdraw-mine"], ["--keep-both"]):
        crossed_choice = args.pop(0)[2:].replace("-", "_")
    if cmd == "send":
        # Options go before the recipient or in complete pairs at the end. -- protects literal body text.
        options = {}
        flags = ("--kind", "--about-claim")
        while args and args[0] in flags:
            options[args[0]] = args[1] if len(args) > 1 else ""
            args = args[2:]
        if args[2:3] == ["--"]:
            args = args[:2] + args[3:]
        else:
            if len(args) > 2 and args[-1] in flags:
                options[args.pop()] = ""
            while len(args) >= 4 and args[-2] in flags:
                options[args[-2]] = args[-1]
                args = args[:-2]
        kind, about_claim = options.get("--kind", "note"), options.get("--about-claim")
    if cmd == "setup":
        from .setup import parse, setup
        options = parse(args)
        if options is None:
            print(USAGE, file=sys.stderr)
            return 2
        try:
            return setup(os.environ.get("AGENTDM_PROJECT_DIR") or os.getcwd(), *options)
        except KeyboardInterrupt:
            return 130
        except AgentdmError as exc:
            print(f"agentdm: {exc}", file=sys.stderr)
            return 1
    arity = {"watch": (0, 1), "doctor": (0, 0), "who": (0, 1), "check": (1, None), "send": (2, None), "inbox": (0, 0), "ack": (1, 1),
             "accept": (1, None), "decline": (1, None), "complete": (1, None),
             "status": (1, 1), "claims": (0, 1), "release": (1, 1), "tail": (0, 0),
             "name": (2, 2), "forget": (1, 1), "gc": (0, 0), "store": (0, 0), "notify": (0, 3), "log": (0, 5), "glance": (0, 0)}
    minimum, maximum = arity.get(cmd, (0, 0))
    if cmd == "log":
        filters = _log_filters(args)
    invalid = (cmd not in arity or len(args) < minimum
               or (maximum is not None and len(args) > maximum)
               or (cmd == "watch" and args not in ([], ["--once"]))
               or (cmd in ("who", "claims") and args not in ([], ["--all"]))
               or (cmd == "log" and filters is None)
               or (cmd == "send" and (kind not in KINDS or about_claim == ""))
               or (cmd == "notify" and not _notify_form_ok(args)))
    if invalid:
        print(USAGE, file=sys.stderr)
        return 2
    try:
        if cmd in ("watch", "doctor"):
            from .monitor import monitor
            return monitor(_existing_store(), once=bool(args), diagnose=cmd == "doctor")
        if cmd == "check":
            return _check(args)
        if cmd == "glance":
            return _glance()
        store = resolve_store(os.environ.get("AGENTDM_PROJECT_DIR") or os.getcwd())
        if cmd == "who":
            for r in store.roster(include_all="--all" in args):
                claims = ",".join(r.get("claims") or []) or "-"
                print(f"{r['alias']:<24} {r['family']:<12} {r['presence']:<15} {r['availability']:<10} claims={claims}")
        elif cmd == "send":
            to, subject = args[0], args[1]
            body = " ".join(args[2:]) if len(args) > 2 else sys.stdin.read()
            print(store.send(HUMAN, None, to, subject, body, kind, about_claim=about_claim))
        elif cmd == "inbox":
            for m in store.inbox(HUMAN, None):
                asks = "  (request: accept or decline)" if m["expects_outcome"] and not m.get("outcome") else ""
                print(_plain(f"--- {m['message_id']}  from {m['from']}  [{m['kind']}]{asks} {m['subject']}"))
                print(_body(m["body"]) + "\n")
                if "crossed" in m:
                    print("agentdm: " + crossing_note(m["crossed"], *CROSSED_FLAGS))
        elif cmd == "ack":
            store.ack(HUMAN, None, args[0]); print("acknowledged")
        elif cmd in ("accept", "decline", "complete"):
            outcome = {"accept": "accepted", "decline": "declined", "complete": "completed"}[cmd]
            note = " ".join(args[1:])
            result = (store.complete(HUMAN, None, args[0], note) if cmd == "complete" else
                      store.decide(HUMAN, None, args[0], outcome, note, crossed_choice=crossed_choice))
            notify.notify(store, {"event": "outcome", "by": HUMAN, "to": result["reply_to"],
                                  "kind": result["kind"], "outcome": outcome, "message_id": args[0]}, sync=True)
            if result["reply_message_id"]:
                print(f"{outcome}; reply {result['reply_message_id']} queued for {result['reply_to']}")
            else:
                print(f"{outcome}; no reply queued")
        elif cmd == "status":
            print(json.dumps(store.status(args[0]), indent=1))
        elif cmd == "claims":
            omitted = 0
            for c in store.claims(detail=True):
                if c["state"] == "released" and "--all" not in args:
                    omitted += 1
                    continue
                open_by = sorted({r["from"] for r in c["requests"] if r["outcome"] is None})
                flag = f"  contested by {', '.join(open_by)}" if c["contested"] else ""
                print(_plain(f"{c['id']}  {c['state']:<9} {c['alias']:<20} {c['branch'] or '-':<12} {' '.join(c['paths'])}{flag}"))
            if omitted:
                noun = "claim" if omitted == 1 else "claims"
                print(f"{omitted} released {noun} hidden (use --all to show)", file=sys.stderr)
        elif cmd == "release":
            store.release(args[0], by_human=True); print("released")
        elif cmd == "tail":
            seen = set()
            while True:
                for m in store.inbox(HUMAN, None):
                    if m["message_id"] not in seen:
                        seen.add(m["message_id"])
                        head = _plain(f"{time.strftime('%H:%M:%S')}  {m['from']}  [{m['kind']}] {m['subject']}: ")
                        print(head + _body(m["body"].strip()).lstrip(" "), flush=True)
                time.sleep(1)
        elif cmd == "log":
            since, peer, only_open = filters
            for r in store.timeline():
                if since is not None and r["at"].timestamp() < since:
                    continue
                if only_open and not _is_open(r):
                    continue
                at = r["at"].astimezone().strftime("%Y-%m-%d %H:%M:%S")
                if r["type"] == "message":
                    sender = r["from"].rpartition("/")[2].rpartition("@")[0] or r["from"]
                    if peer is not None and peer not in (r["sender_alias"] or sender, r["to"]):
                        continue
                    outcome = f" outcome={r['outcome']}" if r["outcome"] else ""
                    outcome += f" completed {r['completed_at'][11:19]}Z" if r["completed_at"] else ""
                    reply = " (reply)" if r["in_reply_to"] else ""
                    print(_plain(f"{at}  msg   {r['id']}  {sender} -> {r['to']}  [{r['kind']}] {r['state']}{outcome}{reply}  {r['subject']}"))
                else:
                    if peer is not None and peer != r["holder_alias"]:
                        continue
                    rel = f" released {r['released_at'][11:19]}Z by {'human' if r['released_by'] == HUMAN else r['alias']}" if r["released_at"] else ""
                    print(_plain(f"{at}  claim {r['id']}  {r['alias']}  {r['state']}{rel}  {' '.join(r['paths'])}"))
        elif cmd == "name":
            print(store.rename_alias(args[0], args[1]))
        elif cmd == "forget":
            print(store.forget(args[0]))
        elif cmd == "gc":
            print(json.dumps(store.gc()))
        elif cmd == "store":
            print(store.path)
        elif cmd == "notify":
            config = {} if args == ["off"] else notify.load(store) or {}
            if not args:
                print(json.dumps(notify.redacted(config), indent=1) if config else "off")
            elif args[0] == "off":
                notify.save(store, None); print("off")
            elif args[0] == "ntfy":
                notify.validate_url(args[1])
                config["ntfy"] = {"url": args[1], "token": _token(args[2]) if len(args) > 2 else None}
                notify.save(store, config); print("ntfy: " + args[1])
            elif args[0] == "telegram":
                config["telegram"] = {"bot_token": _token(args[1]), "chat_id": args[2]}
                notify.save(store, config); print("telegram: chat " + args[2])
            elif args[0] == "subject":
                config["subject"] = args[1] == "on"
                notify.save(store, config); print("subject: " + args[1])
            elif args[0] == "cap":
                config["cap_per_hour"] = int(args[1])
                notify.save(store, config); print("cap: %s per sender per hour" % args[1])
            elif args[0] == "test":
                if not config:
                    raise AgentdmError("notifications are off; configure ntfy or telegram first")
                title, text = notify.render(store, config, {"event": "send", "from": HUMAN, "to": HUMAN,
                                                           "kind": "note", "subject": "synthetic test"})
                results = notify.deliver(notify.requests_for(config, title, text))
                for label, result in results:
                    print(f"{label}: {result}")
                if not results or any(not isinstance(r, int) or not 200 <= r < 300 for _, r in results):
                    return 1
        else:
            print(USAGE); return 2
    except KeyboardInterrupt:
        return 130
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        print(f"agentdm: {cmd} unavailable ({type(exc).__name__})", file=sys.stderr)
        return 1
    except Crossed as exc:
        print(f"agentdm: nothing recorded. {crossing_note(exc.crossed, *CROSSED_FLAGS)}", file=sys.stderr); return 1
    except AgentdmError as exc:
        print(f"agentdm: {exc}", file=sys.stderr); return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
