"""Read-only terminal views. Refresh only while the human keeps watch open."""
import json
import sys
import time
from . import compare_source, running_source, source_text
from .store import AgentdmError, ALIAS_RE, REQUEST_KINDS, _mid_key


def _diagnosis(store, row):
    inc = row["incarnation_id"]
    if not inc:
        return None
    if row["presence"] == "offline":
        return "offline (no live transport lock)"
    binding = store.binding(inc) or {}
    if binding.get("ambiguous"):
        return "ambiguous session history (check the host binding)"
    if binding.get("ended") or binding.get("ended_at"):
        return "session ended (check the replacement transport)"
    if not binding.get("session_id"):
        return "transport-only (check session identity and session hook)"
    return "online (live lock and session binding)"


def _update_advice(store, row, mine):
    """A running server keeps the code it started with, so an update leaves open sessions behind."""
    if not row["incarnation_id"] or row["presence"] == "offline":
        return None
    source = store.incarnation(row["incarnation_id"]).get("source")
    verdict = compare_source(source, mine)
    if verdict == "older":
        which = source_text(source) if source else "it started before versions were recorded"
        return f'Runs an older agentdm: {which}. Restart it. See "Updating agentdm" in docs/USAGE.md.'
    if verdict:
        return f"Runs a different agentdm: {source_text(source)}. Cannot tell which is older."
    return None


def _mail(store, alias):
    """Collect only receipt metadata in one mailbox pass. Never print peer text."""
    unread, requests = 0, []
    for message in store.headers(alias):
        mid = message["message_id"]
        status = store.receipt(mid)
        if status["state"] != "acknowledged":
            unread += 1
        if message["kind"] in REQUEST_KINDS and not status.get("outcome"):
            sender = str(message["from"]).rpartition("/")[2].rpartition("@")[0]
            sender = sender if ALIAS_RE.fullmatch(sender) else "?"
            requests.append(f"  {_mid_key(mid)[:8]:8}  {sender} -> {alias}  {message['kind']}  {status['state']}")
    return unread, requests


def snapshot(store, *, diagnose=False):
    mine = running_source() if diagnose else None
    with store.locked():
        rows = store.roster()
        claims = [c for c in store.claims() if c["state"] != "released"]
        lines, requests = [], []
        if diagnose:
            lines.append(f"AgentDM  project {store.project_key}  |  store readable")
            lines.append(f"This copy is agentdm {source_text(mine)}.")
            lines.append("Compare agentdm store with the peer's whoami store. Verify both hosts use the same state root.")
        else:
            sessions = len(rows) - 1
            lines.append(f"AgentDM  {time.strftime('%H:%M:%S')}  |  {sessions} session{'s' if sessions != 1 else ''}"
                         f"  |  {len(claims)} open claim{'s' if len(claims) != 1 else ''}")
            lines.append("")
            lines.append(f"{'SESSION':<22}  {'PRESENCE':<14}  {'AVAILABILITY':<12}  unread  pending")
        for row in rows:
            alias, inc = row["alias"], row["incarnation_id"]
            try:
                unread, open_requests = _mail(store, alias)
                pending = len(open_requests)
                requests.extend(open_requests)
            except (AgentdmError, OSError, ValueError, TypeError, KeyError):
                unread = pending = "?"
            if diagnose:
                reason = _diagnosis(store, row) or "human mailbox"
                lines.append(f"  {alias}  {reason}  unread={unread} pending={pending}")
                if unread == "?":
                    lines.append("    Mailbox unavailable. Check local files and permissions.")
                advice = _update_advice(store, row, mine)
                if advice:
                    lines.append(f"    {advice}")
            else:
                lines.append(f"{alias:<22}  {row['presence']:<14}  {row['availability']:<12}  "
                             f"{unread:>6}  {pending:>7}")
            cid = store.waiting_for(inc) if inc else None
            if cid:
                lines.append(f"  {alias} waiting for {cid} ({store.claim_status(cid)['alias']})")
        if requests:
            lines.extend(["", "PENDING REQUESTS", *requests])
        if claims:
            lines.extend(["", "CLAIM         STATE    HOLDER                  PATHS"])
            for c in sorted(claims, key=lambda c: (c["alias"], c["id"])):
                paths = ", ".join(json.dumps(path) for path in c["paths"])
                if store._alias_current(c["alias"]) != c["holder"]:
                    paths += "  (former session)"
                lines.append(f"{c['id']}  {c['state']:<7}  {c['alias']:<22}  {paths}")
                if diagnose and c["state"] == "stale":
                    why = "expired" if store.presence_alive(c["holder"]) else "holder offline"
                    lines.append(f"  {why}. Review the work before a human release.")
        return "\n".join(lines)


def monitor(store, *, once=False, diagnose=False):
    live = not once and not diagnose and sys.stdout.isatty()
    try:
        if live:
            print("\033[?1049h", end="")
        while True:
            view = snapshot(store, diagnose=diagnose)
            print(("\033[H\033[2J" if live else "") + view, flush=True)
            if not live:
                return 0
            time.sleep(2)
    finally:
        if live:
            print("\033[?1049l", end="", flush=True)
