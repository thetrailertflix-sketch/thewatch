import sqlite3
from pathlib import Path

BASE = Path(r"C:\miniapp")
con = sqlite3.connect(BASE / "data" / "app.db")
d = BASE / "data" / "sessions"
d.mkdir(exist_ok=True)

rows = con.execute("select phone,name,session from runs where session is not null").fetchall()
lines = []
for phone, name, sess in rows:
    (d / (((phone or "unknown").lstrip("+")) + ".txt")).write_text(
        "phone: %s\nname: %s\nsession:\n%s\n" % (phone, name or "", sess), encoding="utf-8")
    lines.append("%s | %s | %s" % (phone, name or "", sess))

(BASE / "data" / "sessions.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
print("exported", len(rows), "to", d)
