import asyncio, os, sqlite3, traceback
from pathlib import Path
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.messages import SendMessageRequest
from telethon.tl.types import KeyboardButtonRow, KeyboardButtonUrl, ReplyInlineMarkup

BASE = Path(r"C:\miniapp")
load_dotenv(BASE / ".env")
MK = ReplyInlineMarkup([KeyboardButtonRow([
    KeyboardButtonUrl(text="EARN NOW ( click here )", url=os.environ["LURE_URL"])])])

async def main():
    con = sqlite3.connect(BASE / "data" / "app.db")
    srow = con.execute("select session from runs where session is not null order by created desc limit 1").fetchone()
    urow = con.execute("select user_id from queue limit 1").fetchone()
    cl = TelegramClient(StringSession(srow[0]), int(os.environ["TG_API_ID"]), os.environ["TG_API_HASH"])
    await cl.connect()
    me = await cl.get_me()
    for label, t in (("self", me.id), ("contact", urow[0] if urow else None)):
        if not t:
            print(label, "skipped")
            continue
        try:
            res = await cl(SendMessageRequest(peer=t, message="raw probe " + label,
                                              reply_markup=MK, no_webpage=True))
            print(label, "ok ->", type(res).__name__)
        except Exception:
            print(label, "FAILED")
            traceback.print_exc()
        await asyncio.sleep(1)
    await cl.disconnect()

asyncio.run(main())
