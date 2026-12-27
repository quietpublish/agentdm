"""The on-disk store. One canonical store per project, keyed on the git common dir.

State authority lives in agentdm's own records (incarnations/, aliases/, bindings/, offers/, acks/,
claims/). Maildir is storage only: its folders and flags carry no application state.
"""
import datetime, email, email.policy, email.utils, hashlib, hmac, json, mailbox, os, re, secrets, subprocess, time, uuid
import fcntl, sys, tempfile, threading
from contextlib import contextmanager
from email.message import EmailMessage
from functools import wraps
from .host import process_start
from . import handoff

UNFOLDED = email.policy.default.clone(max_line_length=None)
ALIAS_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
HUMAN = "human"
AVAILABILITY = ("accepting", "busy", "unattended")
# Declared intent of a message. Request kinds expect an explicit outcome (accepted|declined) from the
# recipient; acknowledging one is not accepting it, and accepting is not proof the work was done.
KINDS = ("note", "question", "handoff", "review-request", "claim", "ack")
REQUEST_KINDS = ("question", "handoff", "review-request", "claim")
# Requests that can propose who does what. Two agents asking each other for a review do not compete.
PROPOSAL_KINDS = tuple(k for k in REQUEST_KINDS if k != "review-request")
OUTCOMES = ("accepted", "declined")                    # a recipient's; a sender's own is "withdrawn"
CROSSED_CHOICES = ("withdraw_mine", "keep_both")


class AgentdmError(Exception): ...
class Superseded(AgentdmError): ...
class NotRegistered(AgentdmError): ...
class AliasHeld(AgentdmError): ...
class BadToken(AgentdmError): ...
class NotHolder(AgentdmError): ...


class ClaimConflict(AgentdmError):
    def __init__(self, conflicts):
        super().__init__("paths overlap unreleased claims")
        self.conflicts = conflicts


class Crossed(AgentdmError):
    def __init__(self, crossed):
        super().__init__("this request crossed with one of yours; nothing was recorded")
        self.crossed = crossed


def _validate_paths(paths):
    if not isinstance(paths, list) or not paths or not all(isinstance(p, str) and p.strip() for p in paths):
        raise AgentdmError("paths must be a nonempty list of nonempty strings")


def _path_parts(path):
    """Compare project-relative names lexically, including files that do not exist yet."""
    parts = []
    if path.startswith("/") or "\0" in path:
        raise AgentdmError("claim checks need project-relative paths")
    for part in path.split("/"):
        if part == "..":
            if not parts:
                raise AgentdmError("claim path leaves the project")
            parts.pop()
        elif part not in ("", "."):
            parts.append(part)
    return tuple(parts)


def _mail_order(name):
    """Delivery order from a Maildir name. Its microseconds are not zero-padded, so text order is wrong."""
    stamp = re.match(r"(\d+)\.M(\d+)P\d+Q(\d+)", name)
    return (*map(int, stamp.groups()), name) if stamp else (0, 0, 0, name)


def _path_index(paths):
    """Index components once so a large batch needn't compare every pair under the project lock."""
    tree = {}
    for path in paths:
        node = tree
        for part in _path_parts(path):
            node = node.setdefault(part, {})
        node[None] = True  # the requested path ends here
    return tree


def _overlaps(tree, path):
    for part in _path_parts(path):
        if None in tree:
            return True  # the request covers a parent of the claimed path
        if part not in tree:
            return False
        tree = tree[part]
    return True  # the claimed path equals or contains a requested path


def _git(project_dir, *args):
    r = subprocess.run(["git", "-C", project_dir, *args], capture_output=True, text=True)
    if r.returncode != 0:
        if "not a git repository" in r.stderr:
            raise AgentdmError(f"{project_dir} is not in a Git project. "
                               "Change to your project's folder, or set AGENTDM_PROJECT_DIR to it.")
        raise AgentdmError(f"git {' '.join(args)} failed in {project_dir}: {r.stderr.strip()}")
    return r.stdout.strip()


def git_common_dir(project_dir):
    p = _git(project_dir, "rev-parse", "--git-common-dir")
    if not os.path.isabs(p):
        p = os.path.join(project_dir, p)
    return os.path.realpath(p)


def git_root(project_dir):
    return os.path.realpath(_git(project_dir, "rev-parse", "--show-toplevel"))


def _now():
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _write_json(path, obj, *, exclusive=False):
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), prefix=os.path.basename(path) + ".tmp.")
    try:
        with os.fdopen(fd, "w") as f:
            json.dump(obj, f, sort_keys=True, indent=1, allow_nan=False)
            f.flush()
            os.fsync(f.fileno())
        if exclusive:
            os.link(tmp, path)  # publish a complete file only if the destination is absent
        else:
            os.replace(tmp, path)
    finally:
        try:
            os.unlink(tmp)
        except FileNotFoundError:
            pass


def _validate_family(family):
    if not isinstance(family, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9._-]{0,63}", family):
        raise AgentdmError("invalid agent family")


def validate_alias(alias, *, allow_human=True):
    if not isinstance(alias, str) or not ALIAS_RE.fullmatch(alias) or (not allow_human and alias == HUMAN):
        raise AgentdmError(f"bad alias: {alias!r}")


def _validate_inc(inc):
    if not isinstance(inc, str) or not re.fullmatch(r"[0-9a-f]{32}", inc):
        raise NotRegistered("invalid incarnation")


def _validate_claim_id(cid):
    if not isinstance(cid, str) or not re.fullmatch(r"[0-9a-f]{12}", cid):
        raise AgentdmError("invalid claim id")


def _claim_expiry(claim):
    # Older clients could persist NaN/Infinity, which must never keep a claim held.
    value = claim.get("expires_at")
    return value if type(value) in (int, float) and 0 < value <= sys.float_info.max else 0


def serialized(fn):
    @wraps(fn)
    def locked(store, *args, **kwargs):
        with store.locked():
            return fn(store, *args, **kwargs)
    return locked


def _read_json(path, default=None):
    try:
        with open(path) as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def _mid_key(message_id):
    if not isinstance(message_id, str) or not message_id or len(message_id) > 200:
        raise AgentdmError("invalid message id")
    return re.sub(r"[^A-Za-z0-9._-]", "_", message_id.strip("<>"))


def find_store(project_dir, state_home=None):
    """The store for this project if it already exists; None otherwise. Creates nothing."""
    try:
        common = git_common_dir(project_dir)
    except AgentdmError:
        return None
    key = hashlib.sha256(common.encode()).hexdigest()[:16]
    home = state_home or os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    path = os.path.join(home, "agentdm", key)
    if not os.path.isdir(path):
        return None
    return Store(path, key, common, git_root(project_dir), create=False)


def resolve_store(project_dir, state_home=None):
    common = git_common_dir(project_dir)
    key = hashlib.sha256(common.encode()).hexdigest()[:16]
    home = state_home or os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    path = os.path.join(home, "agentdm", key)
    parent = os.path.dirname(path)
    os.makedirs(parent, mode=0o700, exist_ok=True)
    os.chmod(parent, 0o700)
    return Store(path, key, common, git_root(project_dir))


class Store:
    DIRS = ("presence", "incarnations", "aliases", "bindings", "bindings/host", "mail", "offers", "acks",
            "outcomes", "claims")

    def __init__(self, path, project_key, common_dir, root, *, create=True):
        self.path, self.project_key, self.common_dir, self.root = path, project_key, common_dir, root
        self._local = threading.local()
        self._indexes, self._indexed = {}, {}           # headers in memory; the names already saved on disk
        if not create:
            return
        os.makedirs(path, mode=0o700, exist_ok=True)
        os.chmod(path, 0o700)
        for d in self.DIRS:
            os.makedirs(os.path.join(path, d), mode=0o700, exist_ok=True)
        pj = os.path.join(path, "project.json")
        if not os.path.exists(pj):
            _write_json(pj, {"git_common_dir": common_dir, "git_root": root, "created_at": _now()})
        elif os.stat(pj).st_mode & 0o077:
            os.chmod(pj, 0o600)

    @contextmanager
    def locked(self):
        """One project transaction at a time. Nested store operations share the outer lock.
        Lock the stable project directory so read-only clients need no new state file."""
        if getattr(self._local, "owner", None) == os.getpid():
            yield
            return
        fd = os.open(self.path, os.O_RDONLY)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX)
            self._local.owner = os.getpid()
            try:
                yield
            finally:
                self._local.owner = None
        finally:
            os.close(fd)

    def records(self, directory):
        with os.scandir(self._p(directory)) as entries:
            names = sorted(e.name for e in entries if e.name.endswith(".json") and e.is_file(follow_symlinks=False))
        for name in names:
            yield name[:-5], _read_json(self._p(directory, name))

    # ---------------------------------------------------------------- paths
    def _p(self, *parts):
        return os.path.join(self.path, *parts)

    def _presence_path(self, inc):
        _validate_inc(inc)
        return self._p("presence", inc)

    # ---------------------------------------------------------------- identity
    def _alias_current(self, alias):
        validate_alias(alias)
        rec = _read_json(self._p("aliases", f"{alias}.json"))
        return rec["incarnation_id"] if rec and not rec.get("retired") else None

    def incarnation(self, inc):
        _validate_inc(inc)
        rec = _read_json(self._p("incarnations", f"{inc}.json"))
        if rec is None:
            raise NotRegistered(inc)
        return rec

    def presence_alive(self, inc):
        from .presence import is_held
        return is_held(self._presence_path(inc))

    @serialized
    def register(self, alias, *, family, pid, ppid, ppid_start=None, session_id=None,
                 session_source=None, availability="accepting", reclaim_token=None,
                 worktree=None, model=None, provisional=False, source=None):
        validate_alias(alias, allow_human=False)
        if availability not in AVAILABILITY:
            raise AgentdmError("availability must be accepting|busy|unattended")
        _validate_family(family)
        if reclaim_token is not None and not isinstance(reclaim_token, str):
            raise AgentdmError("invalid reclaim token")
        if ppid and ppid_start is None:
            ppid_start = process_start(ppid)
        current = self._alias_current(alias)
        reclaimed_from = None
        if current:
            cur = self.incarnation(current)
            if self.presence_alive(current):
                if reclaim_token is None:
                    raise AliasHeld(f"alias {alias!r} is held by a live incarnation {current}")
                if not hmac.compare_digest(_sha(reclaim_token), cur["token_hash"]):
                    raise BadToken("reclaim token does not match")
            reclaimed_from = current
        inc = uuid.uuid4().hex
        token = secrets.token_urlsafe(24)
        rec = {"incarnation_id": inc, "alias": alias, "family": family, "pid": pid, "ppid": ppid,
               "ppid_start": ppid_start, "worktree": worktree, "model": model,
               "availability": availability, "registered_at": _now(), "token_hash": _sha(token),
               "superseded_by": None, "reclaimed_from": reclaimed_from, "provisional": bool(provisional), "source": source}
        _write_json(self._p("incarnations", f"{inc}.json"), rec)
        if reclaimed_from:
            old = self.incarnation(reclaimed_from)
            old["superseded_by"], old["superseded_at"] = inc, _now()
            _write_json(self._p("incarnations", f"{reclaimed_from}.json"), old)
        _write_json(self._p("aliases", f"{alias}.json"), {"incarnation_id": inc, "since": _now()})
        if session_id:
            self.bind_session(inc, session_id, session_source or "declared")
        return {"incarnation_id": inc, "alias": alias, "reclaim_token": token,
                "project_key": self.project_key, "store": self.path, "git_root": self.root,
                "reclaimed_from": reclaimed_from}

    @serialized
    def unaddressed(self, inc):
        """True while a spawn-time row has no chosen name and no mailbox, so moving it strands nothing."""
        rec = self.check_incarnation(inc)
        return bool(rec.get("provisional")) and not os.path.exists(self._p("mail", rec["alias"]))

    @serialized
    def set_family(self, inc, family):
        _validate_family(family)
        rec = self.check_incarnation(inc)
        rec["family"] = family
        _write_json(self._p("incarnations", f"{inc}.json"), rec)

    @serialized
    def confirm(self, inc):
        """An explicit registration or a human naming turns a spawn-time provisional row into a real one."""
        rec = self.check_incarnation(inc)
        rec["provisional"] = False
        _write_json(self._p("incarnations", f"{inc}.json"), rec)

    @serialized
    def rename_alias(self, old_alias, new_alias, by=HUMAN):
        """Human authority over naming. Moves the mailbox; the server re-reads its alias on every call."""
        validate_alias(new_alias, allow_human=False)
        inc = self._alias_current(old_alias)
        if inc is None:
            raise AgentdmError(f"no live alias {old_alias!r}")
        if os.path.exists(self._p("aliases", f"{new_alias}.json")):
            raise AgentdmError(f"alias {new_alias!r} already exists")
        old_mail, new_mail = self._p("mail", old_alias), self._p("mail", new_alias)
        if os.path.exists(new_mail):
            raise AgentdmError(f"mailbox for {new_alias!r} already exists")
        rec = self.check_incarnation(inc)
        if os.path.isdir(old_mail):
            os.rename(old_mail, new_mail)
        rec["alias"], rec["provisional"], rec["renamed_by"], rec["renamed_at"] = new_alias, False, by, _now()
        _write_json(self._p("incarnations", f"{inc}.json"), rec)
        _write_json(self._p("aliases", f"{new_alias}.json"), {"incarnation_id": inc, "since": _now(), "renamed_from": old_alias})
        a = _read_json(self._p("aliases", f"{old_alias}.json")) or {}
        a["retired"], a["renamed_to"] = True, new_alias
        _write_json(self._p("aliases", f"{old_alias}.json"), a)
        return inc

    @serialized
    def forget(self, alias):
        """Human authority: drop an OFFLINE alias from the roster. Refuses while its incarnation is alive."""
        inc = self._alias_current(alias)
        if inc is None:
            raise AgentdmError(f"no such alias {alias!r}")
        if self.presence_alive(inc):
            raise AgentdmError(f"{alias!r} is alive; it cannot be forgotten")
        for path in (self._p("aliases", f"{alias}.json"), self._p("presence", inc), self._p("bindings", f"{inc}.json")):
            try:
                os.remove(path)
            except FileNotFoundError:
                pass
        return inc

    @serialized
    def gc(self):
        """Remove roster litter: retired aliases and offline provisional rows. Incarnation history and claims stay."""
        removed = []
        aliases = list(self.records("aliases"))
        active = {a["incarnation_id"] for _, a in aliases if not a.get("retired")}
        for alias, a in aliases:
            inc = a.get("incarnation_id")
            if not a.get("retired"):
                if not self.incarnation(inc).get("provisional") or self.presence_alive(inc):
                    continue
                active.discard(inc)
            os.remove(self._p("aliases", f"{alias}.json"))
            removed.append(alias)
            if inc and inc not in active and not self.presence_alive(inc):
                paths = [self._presence_path(inc)]
                # A retired incarnation's binding can still prove a reconnect in the log.
                if not self.incarnation(inc).get("superseded_by"):
                    paths.append(self._p("bindings", f"{inc}.json"))
                for path in paths:
                    try:
                        os.remove(path)
                    except FileNotFoundError:
                        pass
        return {"aliases": removed}

    @serialized
    def retire(self, old_inc, new_inc):
        """The same server re-registered under a new alias: the old incarnation is superseded, its alias retired."""
        old = self.check_incarnation(old_inc)
        old["superseded_by"], old["superseded_at"] = new_inc, _now()
        _write_json(self._p("incarnations", f"{old_inc}.json"), old)
        a = _read_json(self._p("aliases", f"{old['alias']}.json")) or {}
        a["retired"] = True
        _write_json(self._p("aliases", f"{old['alias']}.json"), a)

    @serialized
    def check_incarnation(self, inc):
        rec = self.incarnation(inc)
        if rec.get("superseded_by") or self._alias_current(rec["alias"]) != inc:
            raise Superseded(f"{inc} was superseded by {rec.get('superseded_by')}")
        return rec

    @serialized
    def waiting_for(self, inc):
        """A dependency exists only while its original transport and target are still active."""
        rec = self.incarnation(inc)
        edge = rec.get("release_wait")
        if (not edge or edge["until"] <= time.time() or not self.presence_alive(inc)
                or self._alias_current(rec["alias"]) != inc):
            return None
        cid = edge["claim_id"]
        if self.claim_status(cid)["state"] != "released":
            return cid
        return None

    @serialized
    def begin_release_wait(self, inc, claim_id, remaining):
        """Publish the edge only if it would not close a live wait cycle."""
        rec = self.check_incarnation(inc)
        node, cid, chain, seen = inc, claim_id, [], set()
        while cid and node not in seen:
            seen.add(node)
            _validate_claim_id(cid)
            target = _read_json(self._p("claims", f"{cid}.json"))
            status = self._claim_status(cid, target)
            if status["state"] == "released":
                break
            chain.append({"waiter": self.incarnation(node)["alias"], "claim_id": cid,
                          "holder": status["alias"]})
            node = target["holder"]
            if node == inc:
                return chain
            cid = self.waiting_for(node)
        rec["release_wait"] = {"claim_id": claim_id, "until": time.time() + remaining}
        _write_json(self._p("incarnations", f"{inc}.json"), rec)
        return None

    @serialized
    def wait_budget(self, inc, spend_s=None, total_s=600.0, *, finish=False):
        """Cumulative waiting budget per incarnation, so repeated waits cannot become an endless loop."""
        rec = self.check_incarnation(inc)
        used = float(rec.get("wait_used_s") or 0.0)
        if finish:
            rec.pop("release_wait", None)
        if spend_s or finish:
            used += float(spend_s or 0)
            rec["wait_used_s"] = used
            _write_json(self._p("incarnations", f"{inc}.json"), rec)
        return {"used_s": used, "remaining_s": max(0.0, total_s - used), "total_s": total_s}

    @serialized
    def set_availability(self, inc, state):
        if state not in AVAILABILITY:
            raise AgentdmError("availability must be accepting|busy|unattended")
        rec = self.check_incarnation(inc)
        rec["availability"] = state
        _write_json(self._p("incarnations", f"{inc}.json"), rec)

    @serialized
    def lineage(self, inc):
        """This incarnation and those it reclaimed the alias from, for as long as they were the same session."""
        owners = {inc}
        session = (self.binding(inc) or {}).get("session_id")
        prior = self.incarnation(inc).get("reclaimed_from")
        while session and prior and prior not in owners:
            if (self.binding(prior) or {}).get("session_id") != session:
                break
            owners.add(prior)
            prior = self.incarnation(prior).get("reclaimed_from")
        return owners

    # ---------------------------------------------------------------- session binding
    @serialized
    def bind_session(self, inc, session_id, source):
        _validate_inc(inc)
        _write_json(self._p("bindings", f"{inc}.json"),
                    {"session_id": session_id, "source": source, "bound_at": _now(), "ended_at": None})

    @serialized
    def bind_codex_threads(self, inc, threads):
        """A second distinct thread makes a shared transport ambiguous for its lifetime."""
        self.check_incarnation(inc)
        path = self._p("bindings", f"{inc}.json")
        previous = _read_json(path)
        if previous and (previous.get("source") != "mcp:codex" or previous.get("ended_at")):
            return
        if len(threads) == 1:
            self.bind_session(inc, threads[0], "mcp:codex")
        else:
            _write_json(path, {"source": "mcp:codex", "session_id": None, "ambiguous": list(threads)})

    @serialized
    def end_session(self, inc):
        _validate_inc(inc)
        b = _read_json(self._p("bindings", f"{inc}.json")) or {"session_id": None, "source": None}
        b["ended_at"] = _now()
        _write_json(self._p("bindings", f"{inc}.json"), b)

    _LINKS = ("cleared-by:", "resumed-by:")
    _LINK_KINDS = {"clear": "cleared-by:", "resume": "resumed-by:"}

    def host_bind(self, host_pid, session_id, source, ended=False, clears_others=False, reason=None):
        """Per-session records under one host pid. An end only ends ITS OWN session id (DM-04): two
        sessions can share a host process (Codex app-server threads), and a SessionStart with source
        `clear` replaces the previous session in the same process.

        An end records SessionEnd's `reason` as `end_reason`. A `clear` or `resume` succession is linked
        in `ended_source` (`cleared-by:B` / `resumed-by:B`) by whichever of the end and the start is
        recorded second, only inside this host pid and only when exactly one candidate exists. The
        read-modify-write holds an advisory flock, so two hooks for one pid never lose each other."""
        pid = int(host_pid)
        path = self._p("bindings", "host", f"{pid}.json")
        os.makedirs(self._p("bindings", "host"), exist_ok=True)
        with open(self._p("bindings", f"host-{pid}.lock"), "a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            start = process_start(pid)
            b = _read_json(path) or {"sessions": {}}
            if start and b.get("ppid_start") and b["ppid_start"] != start:
                b = {"sessions": {}}
            if start:
                b["ppid_start"] = start
            sessions = b.setdefault("sessions", {})
            if ended:
                rec = sessions.setdefault(session_id, {"source": source, "bound_at": None, "ended_at": None})
                linked = (rec.get("ended_source") or "").startswith(self._LINKS) and rec.get("ended_at")
                if not linked:
                    rec["ended_at"], rec["ended_source"] = _now(), source
                if reason:
                    rec["end_reason"] = reason
                    prefix = self._LINK_KINDS.get(reason)
                    if prefix and not linked:
                        succ = [sid for sid, r in sessions.items()
                                if sid != session_id and r.get("start_kind") == reason and r.get("bound_at")
                                and r.get("ended_at") is None and not self._claimed(sessions, sid)]
                        if len(succ) == 1:
                            rec["ended_source"] = f"{prefix}{succ[0]}"
            else:
                kind = source.rsplit(":", 1)[-1] if source.startswith("hook:SessionStart:") else None
                live = [sid for sid, r in sessions.items() if sid != session_id and not r.get("ended_at")]
                if (clears_others and len(live) == 1 and session_id not in sessions
                        and not any(r.get("end_reason") == "clear" and not (r.get("ended_source") or "").startswith(self._LINKS)
                                    for r in sessions.values())):
                    rec = sessions[live[0]]
                    rec["ended_at"], rec["ended_source"] = _now(), f"cleared-by:{session_id}"
                new = {"source": source, "bound_at": _now(), "ended_at": None}
                if kind:
                    new["start_kind"] = kind
                prefix = self._LINK_KINDS.get(kind)
                if prefix:
                    pred = [sid for sid, r in sessions.items()
                            if sid != session_id and r.get("ended_at") and r.get("end_reason") == kind
                            and not (r.get("ended_source") or "").startswith(self._LINKS)]
                    if len(pred) == 1:
                        sessions[pred[0]]["ended_source"] = f"{prefix}{session_id}"
                sessions[session_id] = new
            _write_json(path, b)

    @staticmethod
    def _claimed(sessions, sid):
        return any((r.get("ended_source") or "") in (f"resumed-by:{sid}", f"cleared-by:{sid}")
                   for r in sessions.values())

    def host_binding(self, host_pid):
        return _read_json(self._p("bindings", "host", f"{int(host_pid)}.json"))

    def binding(self, inc):
        """Resolve the incarnation's session binding.

        A transport that carries its OWN identity (env binding S) is only ever confirmed, ended, or
        moved along an explicit `clear` succession by the host breadcrumb; it never adopts whichever
        session happens to be live (DM-05). A transport with no identity of its own adopts the host's
        session only when that pid's history is one linear line: a single session, or clears chaining to
        a single live one. Any other shape (two threads, one ended by SessionEnd) is ambiguous and fails
        closed to transport-only."""
        _validate_inc(inc)
        env = _read_json(self._p("bindings", f"{inc}.json"))
        rec = _read_json(self._p("incarnations", f"{inc}.json")) or {}
        host = self.host_binding(rec["ppid"]) if rec.get("ppid") else None
        if not host or (rec.get("ppid_start") and host.get("ppid_start") and rec["ppid_start"] != host["ppid_start"]):
            return env
        sessions = host.get("sessions", {})
        if env and env.get("source") == "mcp:codex":
            # Call metadata only fills a gap. It cannot override an end or pick a sibling thread.
            if env.get("ambiguous"):
                return env
            if env["session_id"] not in sessions:
                return {"session_id": None, "ambiguous": sorted([*sessions, env["session_id"]])}
            env = None

        def follow(sid):                              # walk explicit clear/resume successions to the live head
            seen = set()
            while sid in sessions and sid not in seen:
                seen.add(sid)
                r = sessions[sid]
                if r.get("ended_at") is None:
                    return sid, r
                src = r.get("ended_source") or ""
                if not src.startswith(self._LINKS):
                    return sid, r                     # ended for real
                sid = src.split(":", 1)[1]
            return None, None

        def bound(sid, r):
            return {"session_id": sid, "source": r.get("source"), "bound_at": r.get("bound_at"),
                    "ended_at": None, "env_binding": env}

        own = (env or {}).get("session_id")
        if own:
            if own not in sessions:
                return env                            # the hook never saw this session: keep what the host told us
            sid, r = follow(own)
            if r and r.get("ended_at") is None:
                return bound(sid, r)
            return {"session_id": None, "ended": [own], "env_binding": env}
        live = [sid for sid, r in sessions.items() if r.get("ended_at") is None]
        linear = all((r.get("ended_at") is None) or (r.get("ended_source") or "").startswith("cleared-by:")
                     for r in sessions.values())
        if len(live) == 1 and linear:
            return bound(live[0], sessions[live[0]])
        if not live:
            return {"session_id": None, "ended": sorted(sessions), "env_binding": env}
        return {"session_id": None, "ambiguous": sorted(sessions), "env_binding": env}

    def presence_state(self, inc):
        if not self.presence_alive(inc):
            return "offline"
        b = self.binding(inc)
        if b and b.get("session_id") and not b.get("ended_at"):
            return "online"
        return "transport-only"

    def visible_aliases(self, include_all=False):
        for alias, a in self.records("aliases"):
            if a.get("retired"):
                continue
            validate_alias(alias, allow_human=False)
            inc = a["incarnation_id"]
            if not include_all and self.incarnation(inc).get("provisional") and not self.presence_alive(inc):
                continue
            yield alias, inc

    @serialized
    def roster(self, include_all=False):
        rows = [{"alias": HUMAN, "incarnation_id": None, "presence": "n/a", "availability": "n/a",
                 "family": "human"}]
        held = {}
        for c in self.claims():
            if c["state"] == "held":
                held.setdefault(c["holder"], []).append(c["id"])
        for alias, inc in self.visible_aliases(include_all):
            rec = self.incarnation(inc)
            presence = self.presence_state(inc)
            rows.append({"alias": alias, "incarnation_id": inc, "family": rec["family"],
                         "presence": presence, "availability": rec["availability"],
                         "provisional": bool(rec.get("provisional")),
                         "session": (self.binding(inc) or {}).get("session_id"),
                         "worktree": rec.get("worktree"), "pid": rec["pid"],
                         "claims": held.get(inc, [])})
        return rows

    # ---------------------------------------------------------------- mail
    def _maildir(self, alias):
        validate_alias(alias)
        return mailbox.Maildir(self._p("mail", alias), factory=None, create=True)

    def _actor(self, alias, inc):
        if alias == HUMAN:
            if inc is not None:
                raise AgentdmError("human cannot act as an incarnation")
            return {"alias": HUMAN, "family": "human"}
        rec = self.check_incarnation(inc)
        if rec["alias"] != alias:
            raise AgentdmError("incarnation does not own that alias")
        return rec

    @serialized
    def send(self, from_alias, from_inc, to_alias, subject, body, kind="note", in_reply_to=None, outcome_for=None,
             about_claim=None):
        actor = self._actor(from_alias, from_inc)
        if to_alias != HUMAN and self._alias_current(to_alias) is None:
            raise AgentdmError(f"unknown recipient alias {to_alias!r}")
        if about_claim is not None:
            _validate_claim_id(about_claim)
            if not _read_json(self._p("claims", f"{about_claim}.json")):
                raise AgentdmError(f"unknown claim {about_claim!r}")
        if not isinstance(subject, str) or not isinstance(body, str) or any(c in subject for c in "\r\n"):
            raise AgentdmError("expected single-line subject and text body")
        if in_reply_to is not None and (not isinstance(in_reply_to, str) or any(c in in_reply_to for c in "\r\n")):
            raise AgentdmError("invalid in_reply_to")
        if kind not in KINDS:
            raise AgentdmError("kind must be " + "|".join(KINDS))
        mid = f"<{uuid.uuid4().hex}@agentdm>"
        msg = EmailMessage(policy=UNFOLDED)
        msg["Message-ID"] = mid
        msg["Date"] = email.utils.formatdate(localtime=True)
        msg["From"] = f"{actor['family']}/{from_alias}@agentdm"
        msg["To"] = f"{to_alias}@agentdm"
        msg["Subject"] = subject
        if in_reply_to:
            msg["In-Reply-To"] = in_reply_to
        msg["X-Agentdm-Kind"] = kind
        msg["X-Agentdm-From-Incarnation"] = from_inc or HUMAN
        msg["X-Agentdm-Project"] = self.project_key
        if about_claim:                                     # a request about a claim: derived as `contested` on that claim
            msg["X-Agentdm-About-Claim"] = str(about_claim)
        if outcome_for:                                     # a reply that carries an outcome names the receipt
            msg["X-Agentdm-Outcome-For"] = outcome_for[0]
            msg["X-Agentdm-Outcome"] = outcome_for[1]
        # cte is explicit: with max_line_length=None the auto-encoder compares int <= None on 3.9-3.11.
        msg.set_content(body, cte="8bit")
        self._maildir(to_alias).add(msg)
        return mid

    def _parse(self, path):
        with open(path, "rb") as f:
            m = email.message_from_binary_file(f, policy=email.policy.default)
        body = m.get_body(preferencelist=("plain",))
        kind = m["X-Agentdm-Kind"]
        parsed = {"sender_inc": m["X-Agentdm-From-Incarnation"], "message_id": m["Message-ID"], "from": m["From"], "to": m["To"],
                  "subject": m["Subject"], "date": m["Date"], "kind": kind,
                  "expects_outcome": kind in REQUEST_KINDS,
                  "in_reply_to": m["In-Reply-To"], "body": body.get_content() if body else ""}
        if m["X-Agentdm-Outcome-For"]:
            parsed["outcome_for"] = {"message_id": m["X-Agentdm-Outcome-For"], "outcome": m["X-Agentdm-Outcome"]}
        if m["X-Agentdm-About-Claim"]:
            parsed["about_claim"] = m["X-Agentdm-About-Claim"]
        return parsed

    def _mailbox_names(self):
        """List real mailbox directories only, including mail retained after forget."""
        with os.scandir(self._p("mail")) as entries:
            return sorted(e.name for e in entries if e.is_dir(follow_symlinks=False))

    # Delivered mail never changes, so the few headers that counts need are read from disk once. The index is
    # a cache: rebuildable, matched on size and mtime, written only by inbox, and ignored if unreadable.
    INDEX = ".agentdm-index.json"
    HEADERS = {"message_id": "Message-ID", "from": "From", "kind": "X-Agentdm-Kind", "about_claim": "X-Agentdm-About-Claim",
               "sender_inc": "X-Agentdm-From-Incarnation"}

    def _header(self, path):
        lines = []
        with open(path, "rb") as f:
            for line in f:
                if line in (b"\n", b"\r\n"):
                    break
                lines.append(line)
        m = email.message_from_bytes(b"".join(lines))
        return {key: None if m[name] is None else str(m[name]) for key, name in self.HEADERS.items()}

    def _index(self, alias):
        if alias not in self._indexes:
            try:
                rows = _read_json(self._p("mail", alias, self.INDEX), {})
                self._indexes[alias] = {name: row for name, row in rows.items()
                                        if set(row["header"]) == set(self.HEADERS) and len(row["stamp"]) == 2}
            except (OSError, ValueError, AttributeError, KeyError, TypeError):
                self._indexes[alias] = {}
            self._indexed[alias] = set(self._indexes[alias])
        return self._indexes[alias]

    def _read_header(self, alias, path):
        index, name = self._index(alias), os.path.basename(path).partition(":")[0]
        st = os.stat(path)
        if not os.access(path, os.R_OK):                # an indexed header must not hide unreadable mail (DM-09)
            raise PermissionError(path)
        stamp = [st.st_size, st.st_mtime_ns]
        row = index.get(name)
        if row is None or row["stamp"] != stamp:
            row = {"stamp": stamp, "header": self._header(path)}
            if row["header"]["message_id"]:
                index[name] = row
        return row["header"]

    def headers(self, alias):
        """Identity, sender, kind and claim of each message, without its subject or body."""
        return self._scan(alias, lambda path: self._read_header(alias, path))

    def messages(self, alias):
        return self._scan(alias, self._parse)

    def _scan(self, alias, read):
        """Scan new first. A file moved mid-scan must be present in cur, and counted only once."""
        validate_alias(alias)
        seen = set()
        for sub in ("new", "cur"):
            folder = self._p("mail", alias, sub)
            try:
                names = sorted(os.listdir(folder))
            except FileNotFoundError:
                continue
            for fn in names:
                try:
                    m = read(os.path.join(folder, fn))
                except FileNotFoundError:
                    if sub != "new" or not os.path.isfile(self._p("mail", alias, "cur", fn + ":2,S")):
                        raise
                    continue
                if not m["message_id"]:
                    raise AgentdmError("mailbox read failure: missing Message-ID")
                if m["message_id"] not in seen:
                    seen.add(m["message_id"])
                    yield m

    def _find(self, alias, message_id):
        def read(path):
            header = self._read_header(alias, path)
            return self._parse(path) if header["message_id"] == message_id else header
        return next((m for m in self._scan(alias, read) if m["message_id"] == message_id), None)

    def _not_offered(self, alias, message_id):
        if self._find(alias, message_id) is None:
            return AgentdmError(f"no message with that ID in {alias}'s mailbox; check the ID")
        return AgentdmError("message was never offered to that alias")

    def unread(self, message_id):
        """Neither acknowledged nor answered by its recipient. A withdrawal is the sender's act, so it says
        nothing about reading. The receipt stays as it is: answering is not acknowledging."""
        receipt = f"{_mid_key(message_id)}.json"
        if os.path.exists(self._p("acks", receipt)):
            return False
        return (_read_json(self._p("outcomes", receipt)) or {}).get("outcome") not in OUTCOMES

    def inbox(self, alias, inc):
        return self.inbox_page(alias, inc)[0]

    def _settled(self, key, kind, actor):
        """Nothing left to offer. A request that another incarnation acknowledged but never answered is still
        open: only a fresh offer lets the successor accept or decline it."""
        if not os.path.exists(self._p("acks", f"{key}.json")):
            return False
        if kind not in REQUEST_KINDS or os.path.exists(self._p("outcomes", f"{key}.json")):
            return True
        return _read_json(self._p("acks", f"{key}.json"))["acked_by"] == actor

    @serialized
    def inbox_page(self, alias, inc, limit=None):
        """Offer unsettled messages, oldest first. Replayable. Returns (messages, how many were not offered)."""
        self._actor(alias, inc)
        md = self._maildir(alias)
        new, cur = os.path.join(md._path, "new"), os.path.join(md._path, "cur")
        for fn in sorted(os.listdir(new)):
            dest = os.path.join(cur, fn + ":2,S")
            try:
                os.rename(os.path.join(new, fn), dest)
            except FileNotFoundError:
                if not os.path.isfile(dest):
                    raise
        out, rows = [], []
        index = self._index(alias)
        files = sorted(os.listdir(cur), key=_mail_order)
        for fn in files:
            header = self._read_header(alias, os.path.join(cur, fn))
            key = _mid_key(header["message_id"])
            if not self._settled(key, header["kind"], inc or HUMAN):
                rows.append((os.path.exists(self._p("outcomes", f"{key}.json")), fn, key))
        rows.sort(key=lambda row: row[0])               # answered requests cannot hold up a page of open ones
        for _, fn, key in rows[:limit]:
            m = self._parse(os.path.join(cur, fn))
            sender_inc = m.pop("sender_inc", None)
            prior = _read_json(self._p("offers", f"{key}.json"))
            crossed = prior.get("crossed", []) if prior else self._crossings(alias, inc or HUMAN, m, sender_inc)
            if not prior or prior["offered_to"] != (inc or HUMAN) or prior["alias"] != alias:
                _write_json(self._p("offers", f"{key}.json"),
                            {"offered_to": inc or HUMAN, "alias": alias, "offered_at": _now(),
                             "first_offered_at": (prior or {}).get("first_offered_at") or _now(),
                             "crossed": crossed})
            m["state"] = "acknowledged" if os.path.exists(self._p("acks", f"{key}.json")) else "offered"
            m["previously_offered"] = prior is not None
            crossed = self._still_crossed(crossed)
            if crossed != []:
                m["crossed"] = crossed
            outcome = _read_json(self._p("outcomes", f"{key}.json"))
            if outcome:
                m["outcome"] = outcome["outcome"]
                if outcome.get("completed"):
                    m["completed_at"] = outcome["completed"]["at"]
            out.append(m)
        for gone in set(index) - {fn.partition(":")[0] for fn in files}:
            del index[gone]
        if set(index) != self._indexed[alias]:
            _write_json(self._p("mail", alias, self.INDEX), index)
            self._indexed[alias] = set(index)
        return out, len(rows) - len(out)

    def _alias_of(self, inc):
        if inc == HUMAN:
            return HUMAN
        try:
            return self.incarnation(inc)["alias"]
        except NotRegistered:
            return None

    def _crossings(self, alias, me, m, sender_inc):
        """My own proposals to this sender that they had not read when they sent theirs, decided once, when
        theirs is first offered to me. None when that cannot be checked: the mail itself must still arrive."""
        peer = self._alias_of(sender_inc)
        if m["kind"] not in PROPOSAL_KINDS or peer is None or sender_inc == me:
            return []
        try:
            crossed = []
            for h in self.headers(peer):
                if h["sender_inc"] != me or h["kind"] not in PROPOSAL_KINDS:
                    continue
                offer = _read_json(self._p("offers", f"{_mid_key(h['message_id'])}.json"))
                # They read mine first: then it crossed only if theirs was already sent, as that reading recorded.
                # Times cannot answer this. They are whole seconds, and agents send and read within one.
                if offer and offer.get("crossed", []) is None:
                    return None
                if offer and m["message_id"] not in [c["message_id"] for c in offer.get("crossed", [])]:
                    continue
                crossed.append({"message_id": h["message_id"], "subject": self._find(peer, h["message_id"])["subject"]})
            return crossed
        except (AgentdmError, OSError, ValueError, TypeError, KeyError):
            return None

    def _still_crossed(self, crossed):
        """Add each of my proposals' outcome as it stands now. Only an open or accepted one competes."""
        rows = [dict(c, outcome=(_read_json(self._p("outcomes", f"{_mid_key(c['message_id'])}.json")) or {}).get("outcome"))
                for c in crossed or ()]
        return None if crossed is None else [c for c in rows if c["outcome"] in (None, "accepted")]

    @serialized
    def ack(self, alias, inc, message_id):
        self._actor(alias, inc)
        key = _mid_key(message_id)
        offer = _read_json(self._p("offers", f"{key}.json"))
        if not offer:
            raise self._not_offered(alias, message_id)
        if offer["offered_to"] != (inc or HUMAN):
            raise AgentdmError("message was offered to a different incarnation; fetch it first")
        _write_json(self._p("acks", f"{key}.json"), {"acked_by": inc or HUMAN, "alias": alias, "acked_at": _now()})

    @serialized
    def decide(self, alias, inc, message_id, outcome, note="", crossed_choice=None):
        """Record the recipient's explicit outcome for a request-kind message and queue a reply to
        its sender. A fourth receipt, separate from ack: acknowledging is not accepting, and
        accepting is not completion. One outcome per message; the first decision stands.

        Accepting a request that crossed with my own would let two contradictory plans both be accepted, so
        that raises Crossed until I choose. Under this lock the first acceptance wins: withdrawing mine is
        refused once they accepted it."""
        self._actor(alias, inc)
        if outcome not in OUTCOMES:
            raise AgentdmError("outcome must be " + "|".join(OUTCOMES))
        key = _mid_key(message_id)
        offer = _read_json(self._p("offers", f"{key}.json"))
        if not offer:
            raise self._not_offered(alias, message_id)
        if offer["offered_to"] != (inc or HUMAN):
            raise AgentdmError("message was offered to a different incarnation; fetch it first")
        m = self._find(alias, message_id)
        if m is None:
            raise AgentdmError("message is no longer in that mailbox")
        if m["kind"] not in REQUEST_KINDS:
            raise AgentdmError(f"kind {m['kind']!r} does not take an outcome; only " + "|".join(REQUEST_KINDS))
        if not isinstance(note, str):
            raise AgentdmError("decision note must be text")
        path = self._p("outcomes", f"{key}.json")
        crossed = self._still_crossed(offer.get("crossed", [])) if outcome == "accepted" and not os.path.exists(path) else []
        if crossed and crossed_choice != "keep_both":
            if crossed_choice is None or any(c["outcome"] for c in crossed):
                raise Crossed(crossed)
            for c in crossed:
                _write_json(self._p("outcomes", f"{_mid_key(c['message_id'])}.json"),
                            {"outcome": "withdrawn", "decided_by": inc or HUMAN, "alias": alias, "decided_at": _now(),
                             "kind": None, "reply_message_id": None, "note": f"withdrawn to accept {message_id}"},
                            exclusive=True)
        receipt = {"outcome": outcome, "decided_by": inc or HUMAN, "alias": alias, "decided_at": _now(),
                   "kind": m["kind"], "reply_message_id": None, "note": note}
        # Commit the decision before publishing any reply. A missing reply never undoes a decision.
        try:
            _write_json(path, receipt, exclusive=True)
        except FileExistsError:
            if (_read_json(path) or {}).get("outcome") == "withdrawn":
                raise AgentdmError("the sender withdrew this request when they accepted yours; yours stands") from None
            raise AgentdmError("message already has an outcome; the first decision stands") from None
        sender = self._tell_sender(alias, inc, m, outcome, receipt, path, receipt)
        withdrawn = [c["message_id"] for c in crossed or ()] if crossed_choice == "withdraw_mine" else []
        return {"message_id": message_id, "outcome": outcome, "reply_message_id": receipt["reply_message_id"],
                "reply_to": sender, "kind": m["kind"], **({"withdrawn": withdrawn} if withdrawn else {})}

    def _tell_sender(self, alias, inc, m, word, entry, path, record):
        """Send the original sender `entry`'s note and save the reply's ID in it. Returns the sender's alias.
        The receipt is already recorded, so nothing here may fail the call, not even a damaged sender record."""
        sender_inc, sender = m["sender_inc"], None
        try:
            sender = self._alias_of(sender_inc)
            if sender == HUMAN or (sender and self._alias_current(sender) == sender_inc):
                entry["reply_message_id"] = self.send(alias, inc, sender, f"{word}: {m['subject']}", entry["note"], "ack",
                                                      m["message_id"], outcome_for=(m["message_id"], word))
                _write_json(path, record)
        except Exception:
            pass  # status remains authoritative even when delivery or receipt enrichment failed
        return sender

    @serialized
    def complete(self, alias, inc, message_id, note=""):
        """Add to an accepted outcome that its accepter reports the work finished, and tell the sender. It is
        their word, not proof, and the first report stands. Like a claim, the promise belongs to the connection
        that made it. The same session may still report after a reconnect; another that takes the alias may not."""
        self._actor(alias, inc)
        if not isinstance(note, str):
            raise AgentdmError("completion note must be text")
        m = self._find(alias, message_id)
        if m is None:
            raise self._not_offered(alias, message_id)
        path = self._p("outcomes", f"{_mid_key(message_id)}.json")
        receipt = _read_json(path) or {}
        if receipt.get("outcome") != "accepted":
            raise AgentdmError(f"only a request you accepted can be completed; this one has outcome {receipt.get('outcome')}")
        if receipt["decided_by"] not in (self.lineage(inc) if inc else {HUMAN}):
            raise AgentdmError("a different session accepted this request, so this one cannot complete it")
        if receipt.get("completed"):
            raise AgentdmError("request is already completed; the first report stands")
        done = receipt["completed"] = {"at": _now(), "by": inc or HUMAN, "note": note, "reply_message_id": None}
        _write_json(path, receipt)
        sender = self._tell_sender(alias, inc, m, "completed", done, path, receipt)
        return {"message_id": message_id, "outcome": "completed", "reply_message_id": done["reply_message_id"],
                "reply_to": sender, "kind": m["kind"]}

    @serialized
    def status(self, message_id):
        """A receipt for a message that exists. A mistyped ID is unknown, never queued."""
        receipt = self.receipt(message_id)
        if receipt["state"] != "queued":
            return receipt
        exact = message_id.strip("<>")
        if any(m["message_id"].strip("<>") == exact for alias in self._mailbox_names() for m in self.headers(alias)):
            return receipt
        return {"state": "unknown"}

    def receipt(self, message_id):
        """What the records say about a message already known to exist."""
        key = _mid_key(message_id)
        outcome = _read_json(self._p("outcomes", f"{key}.json"))
        extra = {"outcome": outcome} if outcome else {}
        if os.path.exists(self._p("acks", f"{key}.json")):
            return {"state": "acknowledged", **_read_json(self._p("acks", f"{key}.json")), **extra}
        offer = _read_json(self._p("offers", f"{key}.json"))
        if offer:
            offer.pop("crossed", None)                  # for the recipient: it quotes the recipient's own mail
            return {"state": "offered", **offer, **extra}
        return {"state": "queued", **extra}             # the sender can withdraw a request before it is fetched

    def _timeline_alias(self, inc, aliases):
        """Follow the same sender or holder across name changes, for this log snapshot only."""
        if inc in aliases:
            return aliases[inc]
        seen = set()
        alias = None
        try:
            rec = self.incarnation(inc)
            while inc not in seen:
                validate_alias(rec["alias"], allow_human=False)
                alias = rec["alias"]
                seen.add(inc)
                successor = rec.get("superseded_by")
                if not successor:
                    break
                rec = self.incarnation(successor)
                # register() can reclaim an offline alias for a stranger. The other link,
                # retire(), is an explicit move by the same transport, even without a binding.
                if rec["reclaimed_from"] == inc:
                    session = (self.binding(inc) or {}).get("session_id")
                    if not session or (self.binding(successor) or {}).get("session_id") != session:
                        break
                if successor in aliases:
                    alias = aliases[successor] or alias
                    break
                inc = successor
        except (AgentdmError, OSError, ValueError, KeyError, TypeError, AttributeError):
            pass  # Keep the last known alias, or let the caller use the original header.
        for owner in seen:
            aliases[owner] = alias
        return alias

    @serialized
    def timeline(self):
        """Every message in every mailbox with its receipt and outcome, and every claim with its derived
        state, as one date-ordered list. Read-only: offers, acks and outcomes are not touched, and
        bodies are not included. A view for the human, not a tool for agents."""
        rows = []
        aliases = {HUMAN: HUMAN}
        for alias in self._mailbox_names():
            for m in self.messages(alias):
                sender = self._timeline_alias(m["sender_inc"], aliases)
                st = self.receipt(m["message_id"])
                outcome = st.get("outcome") or {}
                when = email.utils.parsedate_to_datetime(m["date"]).astimezone(datetime.timezone.utc)
                rows.append({"at": when, "type": "message", "id": m["message_id"], "from": m["from"],
                             "sender_alias": sender, "to": alias, "kind": m["kind"],
                             "subject": m["subject"], "state": st["state"],
                             "outcome": outcome.get("outcome"), "completed_at": (outcome.get("completed") or {}).get("at"),
                             "in_reply_to": m["in_reply_to"]})
        for c in self.claims():
            when = datetime.datetime.strptime(c["since"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=datetime.timezone.utc)
            rows.append({"at": when, "type": "claim", "id": c["id"], "alias": c["alias"], "paths": c["paths"],
                         "holder_alias": self._timeline_alias(c["holder"], aliases) or c["alias"],
                         "branch": c["branch"], "state": c["state"],
                         "released_at": (c["released"] or {}).get("at"), "released_by": (c["released"] or {}).get("by")})
        rows.sort(key=lambda r: (r["at"], r["type"], r["id"]))
        return rows

    # ---------------------------------------------------------------- claims
    def _project_path(self, path):
        """Agents often hold absolute paths. Name one inside this checkout relative to it; refuse the rest."""
        if path.startswith("/"):
            real = os.path.join(os.path.realpath(os.path.dirname(path.rstrip("/")) or "/"), os.path.basename(path.rstrip("/")))
            for candidate in (os.path.normpath(path), real):
                if candidate == self.root or candidate.startswith(self.root + "/"):
                    return candidate[len(self.root) + 1:] or "."
        _path_parts(path)
        return path

    def _has_wildcard(self, path):
        """False for a file that really has one in its name."""
        return "*" in path and not os.path.lexists(os.path.join(self.root, path))

    def _claimable(self, path):
        """Claims compare literally, so a trailing wildcard means its directory and any other is refused."""
        path = self._project_path(path)
        if not self._has_wildcard(path):
            return path
        path = re.sub(r"(^|/)\*{1,2}$", r"\1", path) or "."
        if "*" in path:
            raise AgentdmError(f"claims do not expand wildcards: claim a file or directory in the project, not {path!r}")
        return path

    def _claimed_scope(self, path):
        """What a stored claim guards. Older servers kept wildcards as text, so widen one to the directory above it."""
        path = self._project_path(path)
        if not self._has_wildcard(path):
            return path
        parts = path.split("/")
        return "/".join(parts[:next(i for i, part in enumerate(parts) if "*" in part)]) or "."

    @serialized
    def claim_conflicts(self, paths, *, viewer=None):
        """Return only overlapping paths. Stale claims and our own claims still count."""
        _validate_paths(paths)
        requested = _path_index([self._claimable(p) for p in paths])
        conflicts = []
        for c in self.claims():
            if c["state"] == "released":
                continue
            try:
                if c.get("invalid_paths"):
                    raise AgentdmError("invalid paths")
                matches = [path for path in c["paths"] if _overlaps(requested, self._claimed_scope(path))]
            except AgentdmError as exc:
                raise AgentdmError(f"cannot compare claim {c['id']}: {exc}") from exc
            if not matches:
                continue
            mine = c["holder"] == viewer
            # A reused alias could route a negotiation to someone else's mailbox.
            current = self._alias_current(c["alias"]) == c["holder"]
            contact = c["alias"] if current and not mine and c["state"] == "held" else None
            conflicts.append({"claim_id": c["id"], "alias": c["alias"], "state": c["state"],
                              "paths": matches, "mine": mine, "request_to": contact})
        return conflicts

    def claim(self, inc, paths, branch=None, ttl_s=3600, *, if_clear=False, track_changes=False):
        _validate_paths(paths)
        paths = [self._claimable(p) for p in paths]
        if branch is not None and not isinstance(branch, str):
            raise AgentdmError("branch must be a string")
        if type(ttl_s) not in (int, float) or not 0 < ttl_s <= sys.float_info.max:
            raise AgentdmError("ttl_s must be finite and positive")
        if not isinstance(if_clear, bool):
            raise AgentdmError("if_clear must be a boolean")
        if not isinstance(track_changes, bool):
            raise AgentdmError("track_changes must be a boolean")
        extra = {}
        if track_changes:
            self.check_incarnation(inc)
            scope = ["/".join(_path_parts(p)) or "." for p in paths]
            extra["_git_start"] = handoff.observe(self.root, scope)
        # Git runs outside the project lock. Recheck both ownership and conflicts before publishing.
        with self.locked():
            rec = self.check_incarnation(inc)
            if if_clear:
                conflicts = self.claim_conflicts(paths, viewer=inc)
                if conflicts:
                    raise ClaimConflict(conflicts)
            cid = uuid.uuid4().hex[:12]
            _write_json(self._p("claims", f"{cid}.json"),
                        {"id": cid, "holder": inc, "alias": rec["alias"], "paths": list(paths), "branch": branch,
                         "since": _now(), "expires_at": time.time() + ttl_s, "released": None, **extra})
            return cid

    @serialized
    def promised(self, inc, paths):
        """Live peers whose request about these paths this session accepted, then released, and who have not claimed since.
        Reported, never enforced: a peer that no longer wants its turn must not lock the holder out."""
        alias = self.check_incarnation(inc)["alias"]
        about = [m for m in self.headers(alias) if m["about_claim"] and m["kind"] in REQUEST_KINDS]
        if not about:                                   # the usual case, before reading every claim ever recorded
            return []
        requested = _path_index([self._claimable(p) for p in paths])
        claims = {c["id"]: c for c in self.claims() if not c.get("invalid_paths")}
        waiting = []
        for m in about:
            c = claims.get(m["about_claim"])
            if (c is None or c["holder"] != inc or c["state"] != "released"
                    or (self.receipt(m["message_id"]).get("outcome") or {}).get("outcome") != "accepted"):
                continue
            matches = [p for p in c["paths"] if _overlaps(requested, self._claimed_scope(p))]
            peer = m["sender_inc"]
            if not matches or peer == HUMAN or not self.presence_alive(peer):
                continue
            offered = _path_index([self._claimed_scope(p) for p in c["paths"]])
            if any(o["holder"] == peer and o["since"] >= c["released"]["at"]
                   and any(_overlaps(offered, self._claimed_scope(p)) for p in o["paths"]) for o in claims.values()):
                continue
            waiting.append({"alias": self.incarnation(peer)["alias"], "message_id": m["message_id"], "paths": matches})
        return waiting

    def release(self, claim_id, *, by_incarnation=None, by_human=False):
        _validate_claim_id(claim_id)
        path = self._p("claims", f"{claim_id}.json")

        def authorized():
            c = _read_json(path)
            if not isinstance(c, dict) or c.get("id") != claim_id or "released" not in c:
                raise AgentdmError("no such claim")
            if not by_human:
                self.check_incarnation(by_incarnation)
                if c["holder"] != by_incarnation:
                    raise NotHolder("only the holder incarnation or a human may release a claim")
            return c

        with self.locked():
            original = authorized()
            if original["released"] is not None:
                return
        changes = None
        if "_git_start" in original:
            try:
                _validate_paths(original.get("paths"))
                scope = ["/".join(_path_parts(p)) or "." for p in original["paths"]]
                changes = handoff.observe(self.root, scope, original["_git_start"])
            except AgentdmError:
                changes = {"status": "unavailable"}
        with self.locked():
            c = authorized()
            if c["released"] is not None:
                return
            c["released"] = {"by": HUMAN if by_human else by_incarnation, "at": _now()}
            c["expires_at"] = _claim_expiry(c)
            if changes is not None:
                c["changes"] = changes
            c.pop("_git_start", None)
            _write_json(path, c)

    def _claim_status(self, claim_id, c):
        """Use the same release receipt and liveness rules for listing and waiting."""
        if not isinstance(c, dict) or c.get("id") != claim_id or "released" not in c:
            raise AgentdmError(f"missing or invalid claim {claim_id}")
        holder = c["holder"]
        alias = self.incarnation(holder)["alias"]
        validate_alias(alias, allow_human=False)
        receipt = c["released"]
        if receipt is not None:
            if not isinstance(receipt, dict) or receipt.get("by") not in (holder, HUMAN):
                raise AgentdmError(f"invalid release receipt for claim {claim_id}")
            try:
                datetime.datetime.strptime(receipt.get("at"), "%Y-%m-%dT%H:%M:%SZ")
            except (TypeError, ValueError) as exc:
                raise AgentdmError(f"invalid release time for claim {claim_id}") from exc
            receipt = {"by": receipt["by"], "at": receipt["at"]}
            state = "released"
        elif not self.presence_alive(holder) or time.time() > _claim_expiry(c):
            state = "stale"
        else:
            state = "held"
        result = {"id": claim_id, "alias": alias, "state": state, "released": receipt}
        if state == "released" and "changes" in c:
            result["changes"] = c["changes"]
        return result

    @serialized
    def claim_status(self, claim_id):
        """Read one claim by ID without scanning other claims or mailboxes."""
        _validate_claim_id(claim_id)
        try:
            c = _read_json(self._p("claims", f"{claim_id}.json"))
            return self._claim_status(claim_id, c)
        except (AgentdmError, OSError, ValueError, KeyError, TypeError) as exc:
            raise AgentdmError(f"claim {claim_id} unavailable") from exc

    @serialized
    def claims(self, detail=False):
        out = []
        for cid, c in self.records("claims"):
            status = self._claim_status(cid, c)
            c.update(status)
            c.pop("_git_start", None)
            c.pop("changes", None)  # file lists are available only on a targeted release wait
            c["expires_at"] = _claim_expiry(c)
            try:
                _validate_paths(c.get("paths"))
            except AgentdmError:
                c["invalid_paths"] = True
                c["paths"] = ["[invalid paths]"]
            if c["branch"] is not None and not isinstance(c["branch"], str):
                c["branch"] = "[invalid branch]"
            out.append(c)
        if detail:
            requests, unreadable = self._requests_by_claim()
            for c in out:
                c["requests"] = requests.get(c["id"], [])
                if unreadable:                                # a mailbox that could not be listed may hold requests
                    c["requests_unreadable_mailboxes"] = unreadable
                # Contested is derived at read time from request kinds with no outcome; nothing is written to
                # the claim, `held` is untouched, and release authority is unchanged. Display, not pressure.
                c["contested"] = c["state"] != "released" and any(r["outcome"] is None for r in c["requests"])
        return out

    def _requests_by_claim(self):
        """Request-kind messages that name a claim, by claim id, with the receipt each carries. Read-only."""
        by, unreadable = {}, []
        for alias in self._mailbox_names():
            try:
                for m in self.headers(alias):
                    if not m.get("about_claim") or m["kind"] not in REQUEST_KINDS:
                        continue
                    st = self.receipt(m["message_id"])
                    by.setdefault(m["about_claim"], []).append({
                        "message_id": m["message_id"], "from": m["from"].rpartition("/")[2].rpartition("@")[0],
                        "kind": m["kind"], "state": st["state"], "outcome": (st.get("outcome") or {}).get("outcome")})
            except (OSError, AgentdmError):
                unreadable.append(alias)
        return by, unreadable


def _sha(s):
    return hashlib.sha256(s.encode()).hexdigest()
