#!/usr/bin/python3 -I
"""Runs one panel-managed cron job and records its outcome.

Installed as /usr/local/libexec/vpscp-cronrun and invoked from the crontab:
    vpscp-cronrun <job-id> <base64 command>
"""
import base64
import json
import os
import re
import subprocess
import sys
import time

KEEP = 50

def main(argv):
    job, command = argv[0], base64.urlsafe_b64decode(argv[1]).decode()
    if not re.fullmatch(r"[a-f0-9]{12}", job):
        return 2
    started = time.time()
    done = subprocess.run(["/bin/sh", "-c", command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT, check=False)
    entry = {"started_at": int(started), "seconds": round(time.time() - started, 2), "exit_code": done.returncode,
             "output": done.stdout[-4096:].decode("utf-8", "replace")}
    folder = os.path.join(os.path.expanduser("~"), ".vpscp-cron")
    os.makedirs(folder, mode=0o700, exist_ok=True)
    path = os.path.join(folder, f"{job}.jsonl")
    try:
        with open(path) as handle:
            lines = handle.read().splitlines()
    except FileNotFoundError:
        lines = []
    with os.fdopen(os.open(path + ".tmp", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as handle:
        handle.write("\n".join(lines[-(KEEP - 1):] + [json.dumps(entry)]) + "\n")
    os.replace(path + ".tmp", path)
    return done.returncode

if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
