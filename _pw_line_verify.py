"""
DEVELOPMENT-ONLY - DO NOT SHIP IN PRODUCTION

Verify, at line level, that the DB password embedded in committed .env DSNs is
actually written into files the repository serves at HEAD today.

Prints file path, line number, character length and a MASKED rendering of the
line (the password is replaced with ***). It never emits the password itself.
"""

import hashlib
import re
import subprocess
import sys
from collections import Counter

ROOT = r"c:\Users\OBED\Desktop\afcon360_app"
G = lambda a: subprocess.run(["git", "-C", ROOT] + a, capture_output=True,
                             text=True, encoding="utf-8", errors="replace").stdout

paths = [".env", ".env.docker", ".env.prod", ".env.test", ".env.testing", ".env.local"]
commits = [l.split()[1] for l in
           G(["log", "--all", "--format=format:C %H", "--"] + paths).splitlines()
           if l.startswith("C ") and len(l.split()) > 1]

# Recover the candidate password literals straight out of history (in memory).
cands = set()
for c in commits:
    for p in paths:
        text = G(["show", "%s:%s" % (c, p)])
        for m in re.finditer(r"://[A-Za-z0-9_.-]+:([^@\s'\"]+)@", text or ""):
            if m.group(1):
                cands.add(m.group(1))

# Report EVERY candidate separately (length + fingerprint only) so the counts are
# attributable; do not collapse them into one heuristic pick.
real = [c for c in cands if len(c) >= 6]
target = max(real, key=len) if real else ""
print("candidate literals examined: %d" % len(cands))
for c in sorted(cands, key=len):
    tag = "placeholder-ish" if re.search(
        r"(your|placeholder|example|changeme|pass\b|secret)", c, re.I) else "LITERAL"
    print("   len=%-3d fp=%s %s" % (len(c), hashlib.sha256(c.encode()).hexdigest()[:10], tag))
print("")
if not real:
    print("no credential-looking DSN password found in history")
    sys.exit(0)

hit_files = 0
hit_lines = 0
per_dir = Counter()
samples = []

# One batch read of every blob is ~1000x faster than 2,529 `git show` calls.
shas, tracked = [], []
for line in G(["ls-tree", "-r", "HEAD"]).splitlines():
    parts = line.split("\t", 1)
    if len(parts) == 2 and len(parts[0].split()) == 3 and parts[0].split()[1] == "blob":
        shas.append(parts[0].split()[2])
        tracked.append(parts[1])

blob = subprocess.run(["git", "-C", ROOT, "cat-file", "--batch"],
                      input=("\n".join(shas) + "\n").encode(),
                      capture_output=True, timeout=900).stdout
records = []
i = n = 0
while i < len(blob) and n < len(tracked):
    nl = blob.find(b"\n", i)
    if nl < 0:
        break
    m = re.match(rb"^([0-9a-f]{40}) (\S+) (\d+)$", blob[i:nl])
    if not m:
        # keep the name index in step if git reported a missing object
        if b"missing" in blob[i:nl]:
            n += 1
        i = nl + 1
        continue
    size = int(m.group(3))
    records.append((tracked[n], blob[nl + 1:nl + 1 + size]))
    i = nl + 1 + size + 1
    n += 1

def mask(s):
    """Redact the password AND any scheme://user@host material (§9.2)."""
    s = re.sub(r"[A-Za-z][A-Za-z0-9+.-]*://[^\s'\"]*@", "<DSN-CREDENTIALS-REDACTED>@", s)
    for c in real:
        s = s.replace(c, "******")
    return s


print("HEAD blob count read: %d" % len(records))
print("")
for cand in sorted(real, key=lambda c: (-len(c), c)):
    needle = cand.encode()
    files = [f for f, content in records if needle in content]
    lines = sum(sum(1 for raw in content.split(b"\n") if needle in raw)
                for f, content in records if needle in content)
    print("password fp=%s len=%d -> %d files, %d lines at HEAD"
          % (hashlib.sha256(cand.encode()).hexdigest()[:10], len(cand), len(files), lines))
    for f in files[:10]:
        print("      %s" % f[:100])
    if len(files) > 10:
        print("      ... %d more" % (len(files) - 10))
    if files:
        first = files[0]
        content = dict(records)[first]
        for ln_no, raw in enumerate(content.split(b"\n"), 1):
            if needle in raw:
                print("      sample %s:%d (%d chars) -> %s"
                      % (first, ln_no, len(raw), mask(raw.decode("utf-8", "replace")).strip()[:140]))
                break
    print("")

print("done.")
