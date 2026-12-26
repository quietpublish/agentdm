"""agentdm: local messages and advisory claims between agent sessions."""
import os
import re
import subprocess

__version__ = "0.0.3"
_ROOT = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))


def _git(*arguments):
    """Ask this checkout. None means that Git could not run; otherwise the exit status and output."""
    try:
        found = subprocess.run(["git", "-C", _ROOT, *arguments], stdin=subprocess.DEVNULL, capture_output=True,
                               text=True, timeout=3)
        return found.returncode, found.stdout.strip()
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


def _revision(*form):
    if not os.path.exists(os.path.join(_ROOT, ".git")):
        return None
    found = _git("rev-parse", *form, "HEAD")
    return found[1] if found and found[0] == 0 else None


def version_text():
    """Version, Git revision when this is a checkout, and location, so two copies can be told apart."""
    revision = _revision("--short")
    return f"agentdm {__version__}{f' ({revision})' if revision else ''}\n{_ROOT}"


def running_source():
    """What this process was started from. A server must ask at startup: a later update changes the checkout
    under it, but not the code it already loaded. Uncommitted edits are not seen."""
    return {"version": __version__, "revision": _revision()}


def _release(version):
    return tuple(map(int, version.split("."))) if re.fullmatch(r"\d{1,6}(\.\d{1,6}){1,3}", str(version)) else None


def source_text(source):
    """Records are files, so show only what has the shape of a version and a revision."""
    source = source if isinstance(source, dict) else {}
    version = source.get("version") if _release(source.get("version")) else "unknown version"
    revision = _commit(source.get("revision"))
    return f"{version} ({revision[:7]})" if revision else version


def _commit(revision):
    return revision if isinstance(revision, str) and re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", revision) else None


def compare_source(theirs, mine):
    """Is a server started from `theirs` "older" than this copy? "different" means that the order is unknown.
    None covers the same code and newer code: neither is helped by a restart."""
    if theirs is None:
        return "older"                                  # servers have recorded this since the check exists
    if not isinstance(theirs, dict):
        return "different"
    old, new = _release(theirs.get("version")), _release(mine["version"])
    if old and new and old != new:
        return "older" if old < new else None
    if theirs.get("revision") == mine["revision"]:
        return None
    revision = _commit(theirs.get("revision"))
    if not (old and revision and mine["revision"]):
        return "different"
    changed = _git("diff", "--quiet", "--no-ext-diff", revision, mine["revision"], "--", "agentdm")
    if changed and changed[0] == 0:
        return None                                     # the update did not touch what a server loads
    if _git("merge-base", "--is-ancestor", revision, mine["revision"]) == (0, ""):
        return "older"
    if _git("merge-base", "--is-ancestor", mine["revision"], revision) == (0, ""):
        return None
    return "different"
