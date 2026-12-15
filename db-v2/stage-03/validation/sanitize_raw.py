# -*- coding: utf-8 -*-
"""Sanitize local paths/machine names from raw logs before public commit (no result changes)."""
from __future__ import annotations
import getpass
import os
import re
from pathlib import Path

HERE = Path(__file__).resolve().parent
STAGE = HERE.parent
RAW = STAGE / "raw-results"

def main():
    user = getpass.getuser()
    host = os.environ.get("COMPUTERNAME", "")
    patterns = [
        (re.compile(r"C:\\Users\\[^\s\"']+|C:/Users/[^\s\"']+", re.I), "<local-path-removed>"),
        (re.compile(r"D:\\andromeda-stage03-tmp[^\s\"']*|D:/andromeda-stage03-tmp[^\s\"']*", re.I), "<temp-cluster>"),
        (re.compile(r"C:\\Program Files\\PostgreSQL\\[0-9.]+\\bin|C:/Program Files/PostgreSQL/[0-9.]+/bin", re.I), "<pg-bin>"),
        (re.compile(r"D:\\andromeda-db-research-stage03[^\s\"']*|D:/andromeda-db-research-stage03[^\s\"']*", re.I), "<repo-root>"),
    ]
    changed = []
    for p in sorted(RAW.rglob("*")):
        if not p.is_file() or p.suffix.lower() not in (".txt", ".log", ".xml", ".json", ".md"):
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")
        orig = txt
        for rx, repl in patterns:
            txt = rx.sub(repl, txt)
        if p.suffix.lower() == ".xml":
            txt = re.sub(r'hostname="[^"]*"', 'hostname="localhost"', txt)
        if user and len(user) > 2:
            # avoid replacing role words; only replace user path handled above
            pass
        if host and len(host) > 3:
            txt = txt.replace(host, "<hostname>")
        if txt != orig:
            p.write_text(txt, encoding="utf-8", newline="\n")
            changed.append(p.relative_to(STAGE).as_posix())
    print(f"sanitized {len(changed)} raw files")
    for c in changed:
        print(" ", c)

if __name__ == "__main__":
    main()
