#!/usr/bin/env python3
"""Transfer an explicit file between two filesystems without logging its contents."""

import argparse
import base64
import hashlib
import os
import promo
import subprocess
import sys
import tempfile
from pathlib import Path

CHUNK = 48 * 1024
HANDSHAKE = b"webbridge-receive-base64-v1\n"
HINT = ("Base64 omitted to protect model context. Use artifact.py receive OUTPUT -- "
        "python3 artifact.py send-base64 FILE (insert ssh -T HOST before python3 "
        "when the file lives on another host).")


def send(path):
    if sys.stdout.isatty() or sys.stdin.isatty() or sys.stdin.buffer.readline(len(HANDSHAKE)) != HANDSHAKE:
        raise ValueError(HINT)
    digest = hashlib.sha256()
    with path.open("rb") as source:
        while block := source.read(CHUNK):
            sys.stdout.buffer.write(base64.b64encode(block) + b"\n")
            digest.update(block)
    sys.stdout.buffer.write(b"sha256:" + digest.hexdigest().encode("ascii") + b"\n")


def receive(output, command):
    if not command:
        raise ValueError("Supply the sender command after --.")
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile(dir=output.parent, delete=False) as target:
            tmp = Path(target.name)
            with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as sender:
                try:
                    sender.stdin.write(HANDSHAKE)
                    sender.stdin.close()
                    digest = hashlib.sha256()
                    while True:
                        line = sender.stdout.readline(CHUNK * 4 // 3 + 2)
                        if line.startswith(b"sha256:"):
                            expected = b"sha256:" + digest.hexdigest().encode("ascii") + b"\n"
                            if line != expected or sender.stdout.read(1):
                                raise ValueError("Transfer checksum or end marker is invalid.")
                            break
                        if not line.endswith(b"\n"):
                            raise ValueError("Transfer was truncated or a block was oversized.")
                        block = base64.b64decode(line[:-1], validate=True)
                        target.write(block)
                        digest.update(block)
                    if sender.wait():
                        raise ValueError("Sender failed.")
                except BaseException:
                    sender.kill()
                    raise
        os.replace(tmp, output)
    finally:
        if tmp is not None:
            tmp.unlink(missing_ok=True)
    print(output.resolve())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for mode in ("send", "send-base64"):
        modes.add_parser(mode).add_argument("file", type=Path)
    receiver = modes.add_parser("receive")
    receiver.add_argument("output", type=Path)
    receiver.add_argument("command", nargs=argparse.REMAINDER)
    args = parser.parse_args()
    try:
        if args.mode == "send":
            print(HINT)
        elif args.mode == "send-base64":
            send(args.file)
        else:
            command = args.command
            receive(args.output, command[1:] if command[:1] == ["--"] else command)
    except (OSError, ValueError) as error:
        parser.exit(1, f"{error}\n")


if __name__ == "__main__":
    promo.run(main)
