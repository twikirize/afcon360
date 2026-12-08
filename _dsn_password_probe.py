"""
DEVELOPMENT-ONLY - DO NOT SHIP IN PRODUCTION

Does any committed .env blob contain a database password, and is that password
still the one libpq uses today?

Prints booleans, counts and SHA-256 fingerprint prefixes only. It never prints
a password, a username, a host or a full connection string.
"""

import hashlib
import os
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DSN_RE = re.compile(r"^[a-z][a-z0-9+.-]*://([^:/?#]+)(?::([^@]*))?@([^/?#]+)(?::(\d+))?/([^?#]*)", re.I)
PGPASS = Path(os.environ.get("APPDATA", "")) / "postgresql" / "pgpass.conf"


def git(args):
    r = subprocess.run(["git", "-C", str(ROOT)] + args, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=120)
    return r.stdout if r.returncode == 0 else ""


def fp(v):
    return hashlib.sha256(v.encode("utf-8", "replace")).hexdigest()[:10] if v else "-" * 10


def parse_dsn(url):
    m = DSN_RE.match(url.strip().strip("'\""))
    if not m:
        return None
    return {"user": m.group(1), "password": m.group(2), "host": m.group(3),
            "port": m.group(4) or "5432", "db": m.group(5)}


def main():
    print("pgpass file present: %s" % PGPASS.exists())
    entries = {}
    if PGPASS.exists():
        for line in PGPASS.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            parts = line.split(":")
            if len(parts) == 5:
                entries[tuple(parts[:4])] = parts[4]
        print("pgpass entry count (contents not shown): %d" % len(entries))
    all_pws = set(entries.values())
    hosts = {k[0] for k in entries}
    print("distinct pgpass password values: %d   distinct host keys: %d"
          % (len(all_pws), len(hosts)))

    def lookup(user, host, port, db):
        """libpq first-match order: most specific to wildcard."""
        for key in [(host, port, db, user), (host, port, db, "*"),
                    (host, port, "*", "*"), (host, "*", "*", "*"), ("*", "*", "*", "*")]:
            if key in entries:
                return entries[key]
        return None

    commits = [l.split()[1] for l in git(["log", "--all", "--format=format:C %H", "--",
                                         ".env", ".env.docker", ".env.prod", ".env.test",
                                         ".env.testing", ".env.local"]).splitlines()
               if l.startswith("C ") and len(l.split()) > 1]

    checked = set()
    print("")
    print("%-34s %-26s %-9s %-11s %s" % ("SOURCE", "VARIABLE", "INLINE_PW", "STILL_USE", "FP"))
    print("-" * 96)
    print("  STILL_USE: MATCH-literal = same password at that exact pgpass key")
    print("             DIFFERS   = pgpass has a row for that key, password changed")
    print("             elsewhere = password IS a pgpass password, under another key")
    print("             ABSENT    = password is not in pgpass at all")

    for sha in commits:
        for path in (".env", ".env.docker", ".env.prod", ".env.test", ".env.testing", ".env.local"):
            text = git(["show", "%s:%s" % (sha, path)])
            if not text:
                continue
            for line in text.splitlines():
                m = re.match(r"^[ \t]*(?:export[ \t]+)?([A-Z0-9_]*(?:DATABASE_URL|DB_URL|DB_URI)[A-Z0-9_]*)[ \t]*=(.*)$", line)
                if not m:
                    continue
                key, raw = m.group(1), m.group(2).strip().strip("'\"")
                d = parse_dsn(raw)
                if not d:
                    continue
                tag = "%s@%s" % (path, sha[:8])
                if (tag, key, fp(raw)) in checked:
                    continue
                checked.add((tag, key, fp(raw)))
                has_pw = d["password"] is not None and d["password"] != ""
                if has_pw:
                    live = lookup(d["user"], d["host"], d["port"], d["db"])
                    anywhere = d["password"] in all_pws
                    host_known = d["host"] in hosts
                    if live == d["password"]:
                        verdict = "MATCH-literal"
                    elif live is not None:
                        verdict = "DIFFERS"
                    elif anywhere:
                        verdict = "elsewhere"
                    else:
                        verdict = "ABSENT"
                    shown = "%s host_in_pgpass=%s" % (fp(d["password"]), host_known)
                else:
                    verdict, shown = "n/a (passwordless DSN)", "-" * 10
                print("%-34s %-26s %-9s %-11s %s" % (tag, key, str(has_pw), verdict, shown))

    print("")
    print("CURRENT LOCAL FILES - does any on-disk DSN still carry an inline password?")
    for p in sorted(ROOT.glob(".env*")):
        if not p.is_file():
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        bad = []
        for m in re.finditer(r"^[ \t]*(?:export[ \t]+)?([A-Z0-9_]+)[ \t]*=[ \t]*['\"]?([a-z][a-z0-9+.-]*://[^'\"\s]+)",
                             text, re.I | re.M):
            d = parse_dsn(m.group(2))
            if d and d["password"]:
                bad.append(m.group(1))
        print("  %-26s inline-password DSNs: %s" % (p.name, ", ".join(sorted(set(bad))) or "none"))


if __name__ == "__main__":
    main()
