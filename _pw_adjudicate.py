"""
DEVELOPMENT-ONLY - DO NOT SHIP IN PRODUCTION

Adjudicate the two DSN password candidates found in committed .env blobs:
  1. Is the 8-char candidate simply the common word 'postgres' (false positive)?
  2. Where does the 11-char candidate (the one matching a real pgpass entry) appear:
     history only, or the live HEAD tree too?

Booleans, counts and fingerprints only. Never prints a value.
"""

import hashlib
import re
import subprocess

ROOT = r"c:\Users\OBED\Desktop\afcon360_app"
G = lambda a: subprocess.run(["git", "-C", ROOT] + a, capture_output=True,
                             text=True, encoding="utf-8", errors="replace").stdout
fp = lambda v: hashlib.sha256(v.encode("utf-8", "replace")).hexdigest()[:10]

paths = [".env", ".env.docker", ".env.prod", ".env.test", ".env.testing", ".env.local"]
commits = [l.split()[1] for l in
           G(["log", "--all", "--format=format:C %H", "--"] + paths).splitlines()
           if l.startswith("C ") and len(l.split()) > 1]

cands = {}
for c in commits:
    for p in paths:
        text = G(["show", "%s:%s" % (c, p)])
        for m in re.finditer(r"://[A-Za-z0-9_.-]+:([^@\s'\"]+)@", text or ""):
            v = m.group(1)
            if v:
                cands.setdefault(fp(v), v)

print("distinct DSN password candidates: %d" % len(cands))
print("")
for f, v in sorted(cands.items(), key=lambda x: len(x[1])):
    print("  candidate %s  length=%d" % (f, len(v)))
    print("     equals the literal word 'postgres' (any case): %s"
          % (v.lower() == "postgres"))
    print("     equals a common default (postgres/password/admin/root/123456...): %s"
          % (v.lower() in {"postgres", "password", "pass", "admin", "root", "test",
                           "user", "123456", "changeme", "secret", "dbpass", "pwd"}))
    print("     contains an obvious placeholder token: %s"
          % bool(re.search(r"(your|placeholder|example|changeme|xxx|todo)", v, re.I)))
    print("     character classes used: %s"
          % ",".join(k for k, rx in (("lower", r"[a-z]"), ("upper", r"[A-Z]"),
                                     ("digit", r"\d"), ("symbol", r"[^A-Za-z0-9]"))
             if re.search(rx, v)))
    print("     entropy proxy (distinct chars / length): %.2f"
          % (len(set(v)) / max(1, len(v))))

# The live one = the candidate that also exists in pgpass.
import os
from pathlib import Path
PGPASS = Path(os.environ.get("APPDATA", "")) / "postgresql" / "pgpass.conf"
pg_vals = set()
if PGPASS.exists():
    for line in PGPASS.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split(":")
        if len(parts) == 5 and parts[4]:
            pg_vals.add(parts[4])

print("")
print("pgpass distinct password fingerprints: %s" % ",".join(sorted(fp(v) for v in pg_vals)))

listing = G(["ls-tree", "-r", "HEAD"])
shas, names = [], []
for line in listing.splitlines():
    parts = line.split("\t", 1)
    if len(parts) == 2 and len(parts[0].split()) == 3 and parts[0].split()[1] == "blob":
        shas.append(parts[0].split()[2])
        names.append(parts[1])
blob = subprocess.run(["git", "-C", ROOT, "cat-file", "--batch"],
                      input=("\n".join(shas) + "\n").encode(),
                      capture_output=True, timeout=900).stdout
recs = []
i = n = 0
while i < len(blob) and n < len(names):
    nl = blob.find(b"\n", i)
    if nl < 0:
        break
    m = re.match(rb"^([0-9a-f]{40}) (\S+) (\d+)$", blob[i:nl])
    if not m:
        if b"missing" in blob[i:nl]:
            n += 1
        i = nl + 1
        continue
    recs.append((names[n], blob[nl + 1:nl + 1 + int(m.group(3))]))
    i = nl + 1 + int(m.group(3)) + 1
    n += 1

print("")
print("%-13s %-7s %-12s %-12s %s" % ("PASSWORD_FP", "LEN", "IN_PGPASS", "HEAD_FILES", "HEAD_LINE_SAMPLE"))
for f, v in sorted(cands.items(), key=lambda x: len(x[1])):
    needle = v.encode()
    files = [(name, content) for name, content in recs if needle in content]
    # a line counts as credential-bearing only if it also carries a :// DSN or
    # an assignment to a *PASS*/*DATABASE_URL* variable
    cred_lines = []
    for name, content in files:
        for ln_no, raw in enumerate(content.split(b"\n"), 1):
            if needle not in raw:
                continue
            t = raw.decode("utf-8", "replace")
            if re.search(r"://[^/\s'\"]*:[^/\s'\"]+@", t) or re.search(
                    r"^[ \t]*(?:export[ \t]+)?[A-Z0-9_]*(?:PASS|DATABASE_URL|DB_URL)[A-Z0-9_]*[ \t]*=", t, re.I):
                cred_lines.append("%s:%d" % (name, ln_no))
    print("%-13s %-7d %-12s %-12s %s"
          % (f, len(v), str(v in pg_vals), len(files),
             ", ".join(cred_lines[:3]) or "NONE - no credential-bearing line"))
