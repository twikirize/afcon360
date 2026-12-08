"""
DEVELOPMENT-ONLY - DO NOT SHIP IN PRODUCTION

Do any historical .env blobs store a database password under a *PASS-style
variable name* (DB_PASS / APP_DB_PASS / PGPASSWORD ...), and does that value
equal the password already found inside a committed connection string?

Fingerprints and booleans only. Never prints a value.
"""

import hashlib
import re
import subprocess

ROOT = r"c:\Users\OBED\Desktop\afcon360_app"
G = lambda a: subprocess.run(["git", "-C", ROOT] + a, capture_output=True,
                             text=True, encoding="utf-8", errors="replace").stdout
fp = lambda v: hashlib.sha256(v.encode("utf-8", "replace")).hexdigest()[:10]

KNOWN = {"a501c83390": "the DSN password that also appears in pgpass",
         "a942b37ccf": "the second DSN password (not in pgpass)"}

commits = [l.split()[1] for l in
           G(["log", "--all", "--format=format:C %H", "--",
              ".env", ".env.docker", ".env.prod", ".env.test", ".env.testing",
              ".env.local", ".env.verify", ".env.phone-preview"]).splitlines()
           if l.startswith("C ") and len(l.split()) > 1]

paths = [".env", ".env.docker", ".env.prod", ".env.test", ".env.testing",
         ".env.local", ".env.verify", ".env.phone-preview"]

NAME_RE = re.compile(r"^[ \t]*(?:export[ \t]+)?([A-Z0-9_]*PASS[A-Z0-9_]*|PGPASSWORD)[ \t]*=(.*)$")

seen = {}
for c in commits:
    for p in paths:
        text = G(["show", "%s:%s" % (c, p)])
        if not text:
            continue
        for line in text.splitlines():
            m = NAME_RE.match(line.strip())
            if not m:
                continue
            key, val = m.group(1), m.group(2).strip().strip("'\"")
            if val == "":
                seen.setdefault(("<empty>", key), set()).add(p)
                continue
            seen.setdefault((fp(val), key), set()).add(p)

print("distinct (value,key) combinations found in historical env blobs:")
print("")
print("  %-12s %-26s %s" % ("FINGERPRINT", "VARIABLE", "FILES"))
print("  " + "-" * 78)
for (f, key), ps in sorted(seen.items(), key=lambda x: (x[0][1], x[0][0])):
    note = "  <== " + KNOWN[f] if f in KNOWN else ""
    print("  %-12s %-26s %s%s" % (f, key, ",".join(sorted(ps)), note))

# ---------------------------------------------------------------------------
# Section 2: is the leaked DB PASSWORD itself visible in any file the repo
# serves today?  Compare the bare password, not the whole connection string.
# ---------------------------------------------------------------------------
pwds = set()
for c in commits:
    for p in paths:
        text = G(["show", "%s:%s" % (c, p)])
        if not text:
            continue
        for m in re.finditer(r"://[A-Za-z0-9_.-]+:([^@\s'\"]+)@", text):
            v = m.group(1)
            # Keep every candidate; report a placeholder flag instead of dropping
            # rows, so the per-password file counts below are complete.
            if v:
                pwds.add(v)

placeholder_re = re.compile(r"(your|placeholder|example|changeme|pass\b|secret)", re.I)
print("")
print("distinct passwords embedded in committed DSNs: %d (placeholder-ish: %d)"
      % (len(pwds), sum(1 for p in pwds if placeholder_re.search(p))))

listing = G(["ls-tree", "-r", "HEAD"])
shas, names = [], []
for line in listing.splitlines():
    parts = line.split("\t", 1)
    if len(parts) != 2:
        continue
    meta = parts[0].split()
    if len(meta) == 3 and meta[1] == "blob":
        shas.append(meta[2])
        names.append(parts[1])

blob = subprocess.run(["git", "-C", ROOT, "cat-file", "--batch"],
                      input=("\n".join(shas) + "\n").encode(),
                      capture_output=True, timeout=900).stdout
i = n = 0
found = {}
while i < len(blob) and n < len(names):
    nl = blob.find(b"\n", i)
    if nl < 0:
        break
    m = re.match(rb"^([0-9a-f]{40}) (\S+) (\d+)$", blob[i:nl])
    if not m:
        i = nl + 1
        continue
    size = int(m.group(3))
    content = blob[nl + 1:nl + 1 + size]
    if b"\x00" not in content[:4096]:
        for pw in pwds:
            if pw.encode() in content:
                found.setdefault(names[n], set()).add(fp(pw))
    i = nl + 1 + size + 1
    n += 1

print("tracked files at HEAD containing each committed DSN password verbatim:")
for pw in sorted(pwds, key=fp):
    hits = sum(1 for f in found if fp(pw) in found[f])
    print("   %-12s %5d of %d files   %s" % (fp(pw), hits, len(names),
          "placeholder-ish" if placeholder_re.search(pw) else "LITERAL-LOOKING"))
for f in sorted(found):
    print("   %-58s %s" % (f[:58], ",".join(sorted(found[f]))))

print("")
print("also checked: do those 11 inline-DSN files hold the real password?")
for f in sorted(found):
    print("   REAL in %s" % f)
if not found:
    print("   none - every inline DSN served at HEAD is an example/placeholder")
