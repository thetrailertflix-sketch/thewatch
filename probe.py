import os, sqlite3, asyncio, traceback
from dotenv import load_dotenv
load_dotenv()
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.contacts import GetContactsRequest
from telethon.tl.functions.channels import JoinChannelRequest

API_ID = int(os.environ["API_ID"]); API_HASH = os.environ["API_HASH"]
CODE = os.environ.get("POST_CODE", ""); CH = "Desi_viral_videos_backup"

con = sqlite3.connect("app.db")
tab = col = None
for (t,) in con.execute("select name from sqlite_master where type='table'"):
    cols = [r[1] for r in con.execute("pragma table_info('%s')" % t)]
    for c in ("session", "session_string", "sess"):
        if c in cols:
            tab, col = t, c; break
    if tab: break
print("sessions:", tab, col, "| POST_CODE len:", len(CODE))
row = con.execute("select token,%s from %s order by rowid desc limit 1" % (col, tab)).fetchone()

async def main():
    c = TelegramClient(StringSession(row[1]), API_ID, API_HASH)
    await c.connect()
    print("authorized:", await c.is_user_authorized())
    res = await c(GetContactsRequest(hash=0))
    print("contacts:", len(res.users))
    try:
        q = await c.inline_query("PostBot", CODE)
        print("inline results:", len(q))
        if q:
            u = res.users[0]
            await q[0].click(u)
            print("clicked ->", u.first_name)
    except Exception:
        traceback.print_exc()
    try:
        await c(JoinChannelRequest(CH)); print("joined")
    except Exception as e:
        print("join:", type(e).__name__, e)
    await c.disconnect()

asyncio.run(main())
