import sqlite3
c = sqlite3.connect(r"C:\miniapp\data\app.db")
print("queue:", c.execute("select count(*),sum(sent),sum(failed) from queue").fetchone())
print("runs :", c.execute("select token,state from runs").fetchall())
