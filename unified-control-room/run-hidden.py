"""
run-hidden.py — Windowless launcher for Windows Scheduled Tasks.

Must be invoked via pythonw.exe (GUI subsystem) so Windows never creates or
flashes a console window. Spawns the target command with CREATE_NO_WINDOW,
optionally appending stdout/stderr to a log file, and propagates the exit code.

Usage:
    pythonw.exe run-hidden.py [--cwd DIR] [--log FILE] -- <command> [args...]
"""

import os
import subprocess
import sys
from pathlib import Path

CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0x08000000)


def main() -> int:
    args = sys.argv[1:]
    cwd = None
    log_path = None

    i = 0
    while i < len(args):
        arg = args[i]
        if arg == "--":
            i += 1
            break
        if arg == "--cwd" and i + 1 < len(args):
            cwd = args[i + 1]
            i += 2
        elif arg == "--log" and i + 1 < len(args):
            log_path = args[i + 1]
            i += 2
        else:
            break

    cmd = args[i:]
    if not cmd:
        return 2

    if log_path:
        lp = Path(log_path)
        lp.parent.mkdir(parents=True, exist_ok=True)
        with open(lp, "ab") as log_file:
            proc = subprocess.run(
                cmd,
                cwd=cwd,
                stdin=subprocess.DEVNULL,
                stdout=log_file,
                stderr=subprocess.STDOUT,
                creationflags=CREATE_NO_WINDOW,
            )
        return proc.returncode

    proc = subprocess.run(
        cmd,
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        creationflags=CREATE_NO_WINDOW,
    )
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
