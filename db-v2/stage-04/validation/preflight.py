"""Check public evidence files and deterministic package SHA-256 manifest."""
import argparse
import csv
import gzip
import hashlib
import json
from pathlib import Path
import re
import sys

STAGE = Path(__file__).resolve().parents[1]
SUMS = STAGE / "checksums.sha256"
LIMIT = 50_000_000
SECRETS = (
    re.compile(rb"(?i)(?:gh[pousr]_[a-z0-9]{24,}|github_pat_[a-z0-9_]{24,}|AKIA[A-Z0-9]{16})"),
    re.compile(rb"-----BEGIN (?:OPENSSH|RSA|EC|DSA)? ?PRIVATE KEY-----"),
    re.compile(rb"(?i)[a-z]:(?:/|\\\\?)(?:Users|CodexData|ProgramData)(?:/|\\\\?)"),
    re.compile(rb"(?i)[a-z]:(?:/|\\\\?)andromeda-stage04-lab"),
    re.compile(rb"(?i)(?:postgres(?:ql)?|mysql)://[^\s'\"]+:[^\s'\"]+@"),
)


def scan():
    errors = []
    code = []
    for p in sorted(STAGE.rglob("*")):
        if not p.is_file() or p == SUMS or "__pycache__" in p.parts or p.suffix in (".pyc",".log"):
            continue
        name = p.relative_to(STAGE).as_posix()
        raw = p.read_bytes()
        if p.suffix == ".gz":
            with gzip.open(p,"rb") as stream:
                expanded = stream.read(LIMIT+1)
            if len(expanded)>LIMIT:
                errors.append(f"{name}: decompressed payload too large")
                continue
        else:
            raw = raw.replace(b"\r\n",b"\n")
            expanded = raw
        if p.name != Path(__file__).name and any(pattern.search(expanded) for pattern in SECRETS):
            errors.append(f"{name}: unauthorized path or credential pattern")
        try:
            if p.suffix==".json":
                json.loads(raw)
            if p.suffix==".py":
                compile(raw,name,"exec")
            if p.suffix==".csv" or p.suffix==".gz":
                rows=iter(csv.reader(expanded.decode("utf-8-sig").splitlines(),strict=True))
                width=len(next(rows))
                if any(len(row)!=width for row in rows):
                    errors.append(f"{name}: inconsistent CSV columns")
            if p.suffix==".md":
                for link in re.findall(r"\]\(([^ ()]+)\)",raw.decode("utf-8")):
                    if link.startswith(("https://","http://","#")):
                        continue
                    target=link.split("#",1)[0]
                    if not (p.parent/target).exists():
                        errors.append(f"{name}: unresolved {link}")
        except (ValueError,SyntaxError,StopIteration) as error:
            errors.append(f"{name}: {error}")
        code.append(f"{hashlib.sha256(raw).hexdigest()}  {name}")
    return errors,"\n".join(code)+"\n"


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--write",action="store_true")
    mode.add_argument("--verify",action="store_true")
    args=parser.parse_args()
    errors,generated=scan()
    if args.verify and (not SUMS.is_file() or generated!=SUMS.read_text(encoding="utf-8")):
        errors.append("checksum inventory or contents differ")
    if errors:
        print("\n".join(errors),file=sys.stderr)
        return 1
    if args.write:
        SUMS.write_text(generated,encoding="utf-8",newline='\n')
    print(f"Stage 04: {len(generated.splitlines())} files checked; no issues")
    return 0


if __name__=="__main__":
    raise SystemExit(main())
