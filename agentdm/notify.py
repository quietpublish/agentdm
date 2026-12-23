"""Optional human notifications: ntfy or Telegram, opted in by the human from the CLI.

Off unless `${XDG_STATE_HOME:-~/.local/state}/agentdm/notify.json` exists. Sends metadata only:
project, sender, recipient, kind, outcome. Never a body, never a reason, and the subject only when the
human explicitly turned that on. Delivery is fire-and-forget on a daemon thread with a short timeout;
a failed or slow push never delays, fails or changes the receipt of the message it describes. This is
the human's pager, not an agent wake path: an agent cannot enable it through the server.
"""
import fcntl, json, os, sys, threading, time, urllib.request
from urllib.parse import urlsplit
from .store import AgentdmError, HUMAN, REQUEST_KINDS, _read_json, _write_json

TIMEOUT_S = 5.0
DEFAULT_CAP_PER_HOUR = 20      # per sender: a looping or spamming peer cannot turn the pager into a drumbeat


def config_path(store):
    return os.path.join(os.path.dirname(store.path), "notify.json")


def load(store):
    return _read_json(config_path(store))


def save(store, config):
    path = config_path(store)
    if config is None:
        try:
            os.remove(path)
        except FileNotFoundError:
            pass
        return
    _write_json(path, config)


def state_path(store):
    return os.path.join(os.path.dirname(store.path), "notify-state.json")


def admit(store, config, sender, now=None):
    """Sliding one-hour window per sender. Returns True and records the push, or False when the cap
    is reached. The state file is shared by every server on the machine, so it is updated under a lock."""
    cap = config.get("cap_per_hour", DEFAULT_CAP_PER_HOUR)
    now = time.time() if now is None else now
    path = state_path(store)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        raw = os.read(fd, 1 << 20)
        try:
            state = json.loads(raw) if raw else {}
        except ValueError:
            state = {}
        recent = [t for t in state.get(sender, []) if now - t < 3600.0]
        if len(recent) >= cap:
            return False
        recent.append(now)
        state = {k: [t for t in v if now - t < 3600.0] for k, v in state.items() if k != sender}
        state[sender] = recent
        os.lseek(fd, 0, os.SEEK_SET); os.ftruncate(fd, 0)
        os.write(fd, json.dumps(state).encode())
        return True
    finally:
        os.close(fd)


def wants(config, event):
    """Which events reach the human: anything addressed to the human, any request kind, any outcome."""
    if not config:
        return False
    if event["event"] == "outcome":
        return True
    return event["to"] == HUMAN or event["kind"] in REQUEST_KINDS


def short_id(message_id):
    return (message_id or "").strip("<>").split("@")[0][:8]


def render(store, config, event):
    """Title and text: aliases, kind, outcome, the short message id, and the recipient's claim ids, so the
    human's next command needs no lookup. Ids only: never a path, and the subject only on opt-in."""
    title = "agentdm " + os.path.basename(store.root)
    if event["event"] == "outcome":
        text = f"{event['by']} {event['outcome']} {event['kind']} from {event['to']}"
    else:
        text = f"{event['from']} -> {event['to']}: {event['kind']}"
    if config.get("subject") and event.get("subject"):
        text += " | " + event["subject"]
    if event.get("message_id"):
        text += f" [msg {short_id(event['message_id'])}]"
    if event.get("claims"):
        text += " [claims " + ",".join(event["claims"]) + "]"
    return title, text


def held_claim_ids(store, alias):
    with store.locked():
        inc = store._alias_current(alias)
        if not inc:
            return []
        return [c["id"] for c in store.claims() if c["holder"] == inc and c["state"] == "held"]


def validate_url(url):
    try:
        parsed = urlsplit(url)
        if (parsed.scheme in ("http", "https") and parsed.hostname and parsed.username is None
                and parsed.port != 0 and url.isascii() and all(32 < ord(c) < 127 for c in url)):
            return
    except (ValueError, TypeError, AttributeError):
        pass
    raise AgentdmError("expected an HTTP(S) endpoint with a host and no embedded credentials")


def redacted(config):
    return {key: {k: ("<redacted>" if k in ("token", "bot_token") and v else v)
                  for k, v in value.items()} if isinstance(value, dict) else value
            for key, value in config.items()}


def requests_for(config, title, text):
    """The HTTP requests one notification expands to. Pure: no I/O."""
    out = []
    ntfy = config.get("ntfy")
    if ntfy:
        validate_url(ntfy.get("url"))
        safe_title = "".join(c if " " <= c <= "~" else "?" for c in title)
        headers = {"Title": safe_title, "Content-Type": "text/plain; charset=utf-8"}
        if ntfy.get("token"):
            headers["Authorization"] = "Bearer " + ntfy["token"]
        out.append(urllib.request.Request(ntfy["url"], data=text.encode(), headers=headers, method="POST"))
    tg = config.get("telegram")
    if tg and tg.get("bot_token") and tg.get("chat_id"):
        api = tg.get("api") or "https://api.telegram.org"
        validate_url(api)
        url = f"{api}/bot{tg['bot_token']}/sendMessage"
        validate_url(url)
        body = json.dumps({"chat_id": tg["chat_id"], "text": f"{title}\n{text}"}).encode()
        out.append(urllib.request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST"))
    return out


def deliver(requests):
    """Deliver only direct HTTP(S) POSTs. Never report credentials, URLs or exception text."""
    results = []
    opener = urllib.request.OpenerDirector()
    opener.add_handler(urllib.request.HTTPHandler())
    opener.add_handler(urllib.request.HTTPSHandler())
    for req in requests:
        label = "telegram" if req.get_header("Content-type") == "application/json" else "ntfy"
        try:
            validate_url(req.full_url)
            with opener.open(req, timeout=TIMEOUT_S) as resp:
                results.append((label, resp.status))
        except Exception as exc:
            results.append((label, type(exc).__name__))
    return results


def _log(message):
    try:
        sys.stderr.write("agentdm: " + message + "\n")
    except Exception:
        pass


def notify(store, event, config=None, sync=False):
    """Push if configured and wanted. Never raises. The long-lived server pushes on a daemon thread so
    a slow endpoint cannot delay a tool response; the short-lived CLI pushes inline (`sync`) because
    its process would otherwise exit before the thread delivers."""
    try:
        return _notify(store, event, config, sync)
    except Exception as exc:
        _log(f"notification failed: {type(exc).__name__}")
        return False


def _notify(store, event, config, sync):
    config = load(store) if config is None else config
    if not wants(config, event):
        return False
    if event["event"] == "send" and "claims" not in event:
        event = dict(event, claims=held_claim_ids(store, event["to"]))
    requests = requests_for(config, *render(store, config, event))
    if not requests:
        return False
    sender = event.get("from") or event.get("by") or "?"
    if not admit(store, config, sender):
        _log(f"notification from {sender} suppressed: cap reached for this hour")
        return False

    def run():
        try:
            for label, result in deliver(requests):
                if not isinstance(result, int) or not 200 <= result < 300:
                    _log(f"notification to {label} failed: {result}")
        except Exception as exc:
            _log(f"notification failed: {type(exc).__name__}")

    if sync:
        run()
    else:
        threading.Thread(target=run, name="agentdm-notify", daemon=True).start()
    return True
