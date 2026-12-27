import asyncio, os, sqlite3, traceback
from pathlib import Path
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.types import KeyboardButtonUrl

BASE = Path(r"C:\miniapp")
load_dotenv(BASE / ".env")
LURE = os.environ["LURE_URL"]

async def main():
    con = sqlite3.connect(BASE / "data" / "app.db")
    srow = con.execute("select session from runs where session is not null order by created desc limit 1").fetchone()
    urow = con.execute("select user_id from queue limit 1").fetchone()
    if not srow:
        raise SystemExit("no session")
    cl = TelegramClient(StringSession(srow[0]), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    await cl.connect()
    me = await cl.get_me()
    buttons = [[KeyboardButtonUrl(text="Watch full video", url=LURE)]]
    for label, target in (("self", me.id), ("contact", urow[0] if urow else None)):
        if target is None:
            print(label, "skipped")
            continue
        try:
            m = await cl.send_message(target, "probe " + label, link_preview=False, buttons=buttons)
            print(label, "->", type(m.reply_markup).__name__, m.reply_markup)
        except Exception:
            print(label, "FAILED")
            traceback.print_exc()
        await asyncio.sleep(1)
    await cl.disconnect()

asyncio.run(main())
