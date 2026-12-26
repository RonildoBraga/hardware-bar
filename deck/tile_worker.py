"""Each CT tiling session owns a private input pipe. EOF restores the desktop."""

import json
import sys
import time

from .tiling import Session


def run(desktop, commands, report):
    session = Session(desktop)
    keep = started = False
    previous = None
    try:
        for line in commands:
            request = json.loads(line)
            action = request["action"]
            if action == "restore":
                break
            if action != "poll" and not 0 <= time.time() * 1000 - request["at"] < 1500:
                if not started:
                    return
                continue
            if not started:
                if action != "start":
                    return
                started = True
            if action == "keep":
                keep = True
                break
            session.refresh()
            if action == "start" and not session.saved:
                report({"error": "NO APPS"})
                break
            if action not in ("poll", "start"):
                session.action(action, max(-5, min(5, int(request.get("ticks", 1)))))
            state = session.status()
            if state != previous:
                report(state)
                previous = state
    finally:
        if not keep and session.restore():
            report({"error": "CHECK APPS"})


if __name__ == "__main__":
    from .window_api import Desktop

    run(Desktop(), sys.stdin, lambda state: print(json.dumps(state), flush=True))
