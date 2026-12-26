"""Docker health check that also ends a frozen API.

Docker marks a container as unhealthy but does not restart it. When the API has
not answered for MAX_SILENCE seconds, this check stops the API process. The
container then exits and its restart policy starts it again.
"""

import os
import signal
import sys
import time
from pathlib import Path
from urllib.request import urlopen

LAST_ANSWER = Path("/tmp/last-answer")
MAX_SILENCE = 20


def api_pid():
    """The API is the child of process 1, the small init process."""
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            if "\nPPid:\t1\n" in status.read_text():
                return int(status.parent.name)
        except OSError:
            continue  # The process ended while the list was read.
    return None


def main():
    if not LAST_ANSWER.exists():
        LAST_ANSWER.touch()
    try:
        with urlopen("http://127.0.0.1:8000/api/health/live", timeout=2):
            LAST_ANSWER.touch()
            return 0
    except OSError as error:
        silence = time.time() - LAST_ANSWER.stat().st_mtime
        print(f"no answer for {silence:.0f}s: {error}")
        if silence > MAX_SILENCE and (pid := api_pid()):
            os.kill(pid, signal.SIGKILL)
        return 1


if __name__ == "__main__":
    sys.exit(main())
