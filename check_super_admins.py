import re
from pathlib import Path

path = Path(__file__).resolve().parent / "templates" / "owner" / "super_admins.html"
with open(path, 'r', encoding='utf-8', errors='replace') as f:
    content = f.read()
matches = re.findall(r"url_for\('owner\.[^']+'\)", content)
for m in matches:
    print(m)
print("Total:", len(matches))