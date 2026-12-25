"""agentdm: local messages and advisory claims between agent sessions."""
import os
import subprocess

__version__ = "0.0.3"


def version_text():
    """Version, Git revision when this is a checkout, and location, so two copies can be told apart."""
    root = os.path.dirname(os.path.dirname(os.path.realpath(__file__)))
    revision = ""
    if os.path.exists(os.path.join(root, ".git")):
        try:
            found = subprocess.run(["git", "-C", root, "rev-parse", "--short", "HEAD"], capture_output=True, text=True)
            revision = f" ({found.stdout.strip()})" if found.returncode == 0 else ""
        except OSError:
            pass  # the version is still worth printing without Git
    return f"agentdm {__version__}{revision}\n{root}"
