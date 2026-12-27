import sqlite3
c = sqlite3.connect(r"C:\miniapp\data\app.db")
c.execute("update queue set sent=0, failed=0, claimed=NULL")
c.execute("update runs set state='ready'")
c.commit()
print("reset ok, rows:", c.execute("select count(*) from queue").fetchone()[0])
