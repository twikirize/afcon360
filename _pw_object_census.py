"""
DEVELOPMENT-ONLY - DO NOT SHIP IN PRODUCTION

Locate every git OBJECT in the entire history (all refs) whose content contains
the live database password (the one that matches this machine's pgpass entry).

This is the object-level answer to "how many copies are online?".
Prints blob SHAs, containing paths, referencing refs and counts only. Never prints
the password.
"""

import hashlib
import os
import re
import subprocess
from collections import defaultdict
from pathlib import Path

ROOT = r"c:\Users\OBED\Desktop\afcon360_app"
PGPASS = Path(os.environ.get("APPDATA", "")) / "postgresql" / "pgpass.conf"


def git(args, stdin=None, timeout=1200):
    r = subprocess.run(["git", "-C", ROOT] + args, input=stdin, capture_output=True,
                       encoding=None if stdin is not None else "utf-8",
                       errors="replace", timeout=timeout)
    return (r.stdout or b"") if isinstance(r.stdout, bytes) else (r.stdout or "")


# The needle = the single distinct password stored in pgpass.
pg = set()
if PGPASS.exists():
    for line in PGPASS.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split(":")
        if len(parts) == 5 and parts[4]:
            pg.add(parts[4])
print("pgpass present: %s   distinct passwords: %d" % (PGPASS.exists(), len(pg)))
if len(pg) != 1:
    print("expected exactly one distinct pgpass password; aborting to stay unambiguous")
    raise SystemExit(1)
needle = next(iter(pg)).encode()
print("needle fingerprint: %s  length: %d  (value not shown)"
      % (hashlib.sha256(needle).hexdigest()[:10], len(needle)))

# Every object reachable from every ref, with paths.
objs = git(["rev-list", "--objects", "--all"]).splitlines()
sha_to_paths = defaultdict(list)
for line in objs:
    parts = line.split(" ", 1)
    if len(parts) == 2 and re.match(r"^[0-9a-f]{40}$", parts[0]):
        sha_to_paths[parts[0]].append(parts[1])
    elif re.match(r"^[0-9a-f]{40}$", line):
        sha_to_paths[line].append("")
print("objects reachable from all refs: %d" % len(sha_to_paths))

batch = git(["cat-file", "--batch"],
            stdin=("\n".join(sha_to_paths) + "\n").encode(), timeout=1800)

i = 0
hit_shas = []
while i < len(batch):
    nl = batch.find(b"\n", i)
    if nl < 0:
        break
    m = re.match(rb"^([0-9a-f]{40}) (\S+) (\d+)$", batch[i:nl])
    if not m:
        i = nl + 1
        continue
    sha, typ, size = m.group(1).decode(), m.group(2).decode(), int(m.group(3))
    content = batch[nl + 1:nl + 1 + size]
    if typ == "blob" and needle in content:
        hit_shas.append(sha)
    i = nl + 1 + size + 1

print("")
print("BLOBS IN ENTIRE HISTORY CONTAINING THE LIVE PASSWORD: %d" % len(hit_shas))
paths_hit = set()
for s in hit_shas:
    for p in sha_to_paths.get(s) or ["<no path in rev-list output>"]:
        paths_hit.add(p)
print("PATHS THOSE BLOBS ARE REACHABLE THROUGH:")
for p in sorted(paths_hit):
    print("   %s" % p)

if hit_shas:
    # Which refs contain the commits that carry these blobs?
    commits = git(["rev-list", "--all", "--objects", "--", ".env.docker", ".env.prod"])
    print("")
    print("commits touching .env.docker / .env.prod (all refs): %d"
          % len([l for l in commits.splitlines() if re.match(r"^[0-9a-f]{40}$", l)]))
    for s in hit_shas[:20]:
        carrying = git(["log", "--all", "--format=%H", "--find-object=%s" % s]).split()
        print("   blob %s -> introduced/modified by %d commit(s): %s"
              % (s[:12], len(carrying), ",".join(c[:10] for c in carrying[:12])))
        for c in carrying[:12]:
            refs = subprocess.run(["git", "-C", ROOT, "branch", "-r", "--contains", c],
                                  capture_output=True, text=True).stdout.splitlines()
            print("        commit %s -> %d remote branches contain it" % (c[:10], len(refs)))
