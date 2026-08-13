#!/usr/bin/env python3
"""Start run_v2_all.sh in its own session so it outlives the launching shell.

A plain `nohup ... &` from an interactive shell stays in that shell's process
group, so a Ctrl-C aimed at an unrelated foreground command takes the run down
with it. That already cost one Sonar run at task 2 of 161. start_new_session
calls setsid in the child, which macOS does not ship as a binary, and detaches
it from the controlling terminal so terminal signals never reach it.
"""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOG = Path("/tmp/v2_run.log")


def main() -> int:
    # caffeinate -i blocks idle sleep only; closing the lid still suspends the
    # machine and every in-flight request with it.
    cmd = ["caffeinate", "-i", "-s", "bash", str(HERE / "run_v2_all.sh")]

    with open(LOG, "wb") as log:
        proc = subprocess.Popen(
            cmd,
            cwd=str(HERE),
            stdout=log,
            stderr=subprocess.STDOUT,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
        )

    time.sleep(3)
    if proc.poll() is not None:
        print(f"launcher: process exited immediately with {proc.returncode}")
        print(LOG.read_text(errors="replace")[-2000:])
        return 1

    print(f"launched pid {proc.pid} in its own session, logging to {LOG}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
