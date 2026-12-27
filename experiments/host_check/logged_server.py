#!/usr/bin/env python3
"""The real agentdm server, logging every message it reads and writes. Started by the host under test.

usage: logged_server.py RUN_DIR

It logs from inside the server, not through a proxy: a proxy would become the server's parent and hide
the host from process detection. RUN_DIR/code holds a word that is added to the server's instructions,
so check.py can tell whether the host showed them to the model. Each wait result gains a random "proof"
value, so check.py can tell whether the host still delivered a result that took 55 seconds.
"""
import json
import os
from pathlib import Path
import sys
import time
import uuid

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from agentdm import server  # noqa: E402


def main():
    run = Path(sys.argv[1])
    log = os.open(run / "wire.jsonl", os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)

    def record(way, message=None):
        os.write(log, (json.dumps({"t": time.time(), "pid": os.getpid(), "way": way, "message": message}) + "\n").encode())

    class Reader(server.LineReader):
        def readline(self, timeout=None):
            line = super().readline(timeout)
            if line is server._EOF:
                record("eof")
            elif line:
                try:
                    record("in", json.loads(line))
                except ValueError:
                    record("in", {"unreadable": True})
            return line

    def send(message):
        record("out", message)
        server._stdout_send(message)

    class Server(server.Server):
        def wait(self, *args, **kwargs):
            return dict(super().wait(*args, **kwargs), proof=uuid.uuid4().hex[:8])

    server.INSTRUCTIONS += "\nagentdm check code: " + (run / "code").read_text().strip() + "\n"
    record("start")
    Server(reader=Reader(), send=send).serve_forever()


if __name__ == "__main__":
    main()
