"""
DEVELOPMENT-ONLY - DO NOT SHIP IN PRODUCTION

One-shot secret-exposure comparison. Never prints a credential value.

For every key that was ever committed into git history as an .env* blob, this
prints only:
  - the key name
  - SHA-256 fingerprint prefix (10 hex chars) of each distinct value seen
  - value length and a placeholder/empty/live classification
  - MATCH / DIFFERENT verdict against the value currently on local disk

Run:  .venv\\Scripts\\python.exe _secret_exposure_probe.py
"""

import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# Keys whose exposure matters (DB password is pgpass-only by policy).
KEYS = [
    "SECRET_KEY",
    "SECURITY_SALT",
    "SECURITY_PASSWORD_SALT",
    "ENCRYPTION_KEY",
    "DB_ENCRYPTION_KEY",
    "QR_SECRET_KEY",
    "MFA_ENCRYPTION_KEY",
    "REFUND_POLICY_SIGNING_KEY",
    "MAIL_PASSWORD",
    "DEEPSEEK_API_KEY",
    "XAI_API_KEY",
    "GROQ_API_KEY",
    "NVIDIA_API_KEY",
    "OPENAI_API_KEY",
    "GEOAPIFY_API_KEY",
    "DB_USER",
    "DB_NAME",
    "DATABASE_URL",
    "TEST_DATABASE_URL",
]

LINE_RE = re.compile(r"^[ \t]*(?:export[ \t]+)?([A-Z0-9_]+)[ \t]*=(.*)$")
PLACEHOLDER_RE = re.compile(
    r"(your[_.\-]|_here|REPLACE|replace_|example|placeholder|dummy|changeme|"
    r"change[_-]in[_-]production|^dev$|^test$|^xyz|^abc|todo|fixme)",
    re.IGNORECASE,
)


def git(args):
    """Return stdout of a git command as text, or None on failure."""
    try:
        out = subprocess.run(
            ["git", "-C", str(ROOT)] + args,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        return out.stdout if out.returncode == 0 else None
    except Exception:
        return None


def parse_env(text):
    """Extract KEY -> value from dotenv text (quotes stripped, blanks skipped)."""
    found = {}
    for line in (text or "").splitlines():
        m = LINE_RE.match(line.strip())
        if not m:
            continue
        key, raw = m.group(1), m.group(2).strip()
        if raw[:1] in ("'", '"') and raw[-1:] == raw[:1] and len(raw) > 1:
            raw = raw[1:-1]
        else:
            raw = raw.split(" #")[0].rstrip()
        found[key] = raw
    return found


def fp(value):
    return hashlib.sha256(value.encode("utf-8", "replace")).hexdigest()[:10] if value else "-" * 10


def classify(value):
    if value == "":
        return "EMPTY"
    if PLACEHOLDER_RE.search(value):
        return "PLACEHOLDER"
    if len(value) >= 16:
        return "LIVE?"
    return "SHORT"


def label(path):
    """File label with no secret in it: relative path only."""
    return path.replace("\\", "/")


def main():
    # ---------------------------------------------------------------- history
    paths = ["%s" % p for p in [
        ".env", ".env.local", ".env.docker", ".env.prod", ".env.test",
        ".env.testing", ".env.verify", ".env.production", ".env.pre_cutover",
        "env.example", ".env.docker.example",
    ]]
    raw = git(["log", "--all", "--format=format:C %H", "--name-only", "--"] + paths)
    if raw is None:
        print("git log failed")
        return

    commits = []
    cur = None
    for line in raw.splitlines():
        line = line.strip()
        if line.startswith("C "):
            cur = line[2:]
        elif line and cur:
            commits.append((cur, line))

    # Deduplicate by blob identity (commit:path), then read content.
    seen_blobs = {}
    for sha, path in commits:
        key = (sha, path)
        if key in seen_blobs:
            continue
        seen_blobs[key] = True
        text = git(["show", "%s:%s" % (sha, path)])
        if text is None:
            continue
        d = parse_env(text)
        for k in KEYS:
            if k in d:
                hist = hist_vals.setdefault(k, {})
                tag = "%s@%s" % (path, sha[:8])
                hist.setdefault(d[k], []).append(tag)

    # ------------------------------------------------------------ local disk
    for p in sorted(ROOT.glob(".env*")):
        if not p.is_file():
            continue
        try:
            d = parse_env(p.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        for k in KEYS:
            if k in d:
                local_vals.setdefault(k, {})[p.name] = d[k]

    print("history blobs inspected: %d unique (commit,path) pairs" % len(seen_blobs))
    print("local files read: %s" % ", ".join(sorted(p.name for p in ROOT.glob(".env*") if p.is_file())))
    print("")

    # ----------------------------------------------------------------- report
    still_exposed, rotated, never_committed = [], [], []
    hdr = "%-27s %-9s %-10s %-9s %s" % ("KEY", "ONLINE", "LOCAL", "VERDICT", "DETAIL")
    print(hdr)
    print("-" * len(hdr))

    for k in KEYS:
        online = hist_vals.get(k, {})
        loc = local_vals.get(k, {})

        # Ignore values that were never actually written in history.
        online = {v: t for v, t in online.items() if classify(v) != "EMPTY" or v != ""}
        loc_live = {v for v in loc.values() if v != ""}

        if not online:
            never_committed.append(k)
            print("%-27s %-9s %-10s %-9s %s" % (
                k, "none",
                fp(sorted(loc_live)[0]) if loc_live else "-",
                "clean" if not loc_live else "local-only",
                "not found in any committed .env blob" if not loc_live
                else "present locally only (%d file(s))" % len(loc)))
            continue

        matched = [fp(v) for v in online if v in loc_live]
        verdict = "MATCH" if matched else "DIFFERENT"
        if matched:
            still_exposed.append(k)
        else:
            rotated.append(k)

        n_blob_vals = len(online)
        detail = "%d online value(s)" % n_blob_vals
        if matched:
            detail += " - identical to live local value"
        else:
            detail += " - local has since changed"

        print("%-27s %-9s %-10s %-9s %s" % (
            k,
            ",".join(sorted({fp(v) for v in online}))[:9] or "(empty)",
            ",".join(sorted({fp(v) for v in loc_live}))[:9] or "(empty/absent)",
            verdict,
            detail,
        ))

        # Provenance: every distinct online value and every local file, side by
        # side, so a MATCH names the exact string rather than one of several.
        if online and (loc_live or loc):
            for v in sorted(online, key=fp):
                src = sorted({t.split("@")[0] for t in online[v]})
                where = sorted({t.split("@")[1] for t in online[v]})[:4]
                tie = "  <== equals local value" if v in loc_live else ""
                if re.search(r"://[^:/@\s]+:[^@\s]+@", v):
                    INLINE_PW.append("%s in %s" % (k, ",".join(src)))
                print("       online %-11s len=%-4d %-11s %s [%s]%s"
                      % (fp(v), len(v), classify(v), ",".join(src),
                         ",".join(where), tie))
            for f in sorted(loc):
                v = loc[f]
                if v == "":
                    continue
                tie = "  <== equals an online value" if v in online else ""
                print("       local  %-11s len=%-4d %-11s %s%s"
                      % (fp(v), len(v), classify(v), f, tie))

    print("")
    print("STILL EXPOSED (online value == local value -> rotate now): %s"
          % (", ".join(still_exposed) or "none"))
    print("ALREADY CHANGED (online value != any local value):        %s"
          % (", ".join(rotated) or "none"))
    print("NEVER COMMITTED:                                          %s"
          % (", ".join(never_committed) or "none"))

    print("")
    print("COMMITTED VALUES CONTAINING AN INLINE DB PASSWORD (://user:pass@)")
    print("  %s" % ("; ".join(sorted(set(INLINE_PW))) or
                    "none - every committed connection string is passwordless (pgpass policy holds)"))

    # ------------------------------------------------- working-tree safety
    print("")
    print("TRACKED AT HEAD? (a tracked file is served to every clone)")
    out = git(["ls-tree", "-r", "--name-only", "HEAD"]) or ""
    tracked = {l.strip() for l in out.splitlines()}
    for p in sorted(x.name for x in ROOT.glob(".env*") if x.is_file()):
        ignored = git(["check-ignore", "-q", p]) is not None
        print("  %-22s tracked=%-5s gitignored=%s" % (
            p, str(p in tracked).lower(), str(bool(ignored)).lower()))

    # ------------------------------------- stray copies across the served tree
    print("")
    print("LEAKED VALUES FOUND IN OTHER TRACKED FILES (logs/docs/json a clone receives)")
    leaks = {}
    for k, vals in hist_vals.items():
        for v, tags in vals.items():
            if classify(v) == "LIVE?" and any("example" not in t for t in tags):
                leaks[v] = k
    listing = git(["ls-tree", "-r", "HEAD"]) or ""
    shas, paths = [], []
    for line in listing.splitlines():
        parts = line.split("\t", 1)
        if len(parts) != 2:
            continue
        meta = parts[0].split()
        if len(meta) == 3 and meta[1] == "blob":
            shas.append(meta[2])
            paths.append(parts[1])
    hits = {}
    if leaks and shas:
        blob = subprocess.run(
            ["git", "-C", str(ROOT), "cat-file", "--batch"],
            input=("\n".join(shas) + "\n").encode(),
            capture_output=True, timeout=900,
        ).stdout
        i = 0
        n = 0
        while i < len(blob) and n < len(paths):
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
                for v, k in leaks.items():
                    if v.encode() in content:
                        hits.setdefault(paths[n], []).append(k)
            i = nl + 1 + size + 1
            n += 1
    if hits:
        for f in sorted(hits):
            print("  %-58s %s" % (f[:58], ", ".join(sorted(set(hits[f])))))
        print("  TOTAL FILES AFFECTED: %d" % len(hits))
    else:
        print("  none - %d served files scanned, no leaked value found outside .env history blobs"
              % len(paths))


hist_vals = {}
local_vals = {}
INLINE_PW = []

if __name__ == "__main__":
    main()
