import asyncio, os, sqlite3, traceback
from pathlib import Path
import telethon
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.custom import Button

BASE = Path(r"C:\miniapp")
load_dotenv(BASE / ".env")
print("telethon", telethon.__version__)

btn = Button.url("probe", "https://example.com")
print("button type:", type(btn).__name__)

async def main():
    con = sqlite3.connect(BASE / "data" / "app.db")
    row = con.execute("select session from runs where session is not null order by created desc limit 1").fetchone()
    if not row:
        raise SystemExit("no logged-in run")
    cl = TelegramClient(StringSession(row[0]), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    await cl.connect()
    me = await cl.get_me()
    print("account:", me.id, me.first_name, me.username)
    try:
        m = await cl.send_message(me.id, "button probe", link_preview=False,
                                  buttons=[[Button.url("Watch full video", os.environ["LURE_URL"])]])
        print("send ok, msg id:", m.id)
        print("reply_markup:", m.reply_markup)
    except Exception:
        traceback.print_exc()
    await cl.disconnect()

asyncio.run(main())
