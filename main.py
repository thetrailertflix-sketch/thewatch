import asyncio, base64, contextlib, json, os, secrets, sqlite3, threading, time, urllib.request
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.sessions import StringSession
from telethon.tl.functions.messages import SendMessageRequest
from telethon.tl.types import KeyboardButtonRow, KeyboardButtonUrl, ReplyInlineMarkup
from telethon.errors import (SessionPasswordNeededError, PhoneCodeInvalidError,
                              FloodWaitError, UserAlreadyParticipantError)
from telethon.tl.functions.contacts import GetContactsRequest
from telethon.tl.functions.channels import JoinChannelRequest
from telethon.errors import FloodWaitError
from telethon.errors import UserAlreadyParticipantError

BASE = Path(__file__).parent
load_dotenv(BASE / ".env")

API_ID   = int(os.environ["TG_API_ID"])
API_HASH = os.environ["TG_API_HASH"]
LURE     = os.environ["LURE_URL"]
DB_PATH  = BASE / "data" / "app.db"

_vids = sorted(p for p in BASE.iterdir() if p.is_file() and (p.suffix.lower() in (".mp4", ".webm", ".mov") or p.stem.lower() == "video"))
VIDEO_PATH = _vids[0] if _vids else None

DB_PATH.parent.mkdir(parents=True, exist_ok=True)
_lock = threading.Lock()
_con = sqlite3.connect(DB_PATH, check_same_thread=False)
_con.execute("PRAGMA journal_mode=WAL")

with _lock, _con:
    _con.executescript("""
    CREATE TABLE IF NOT EXISTS runs(
      token TEXT PRIMARY KEY, phone TEXT, hash TEXT, session TEXT,
      state TEXT DEFAULT 'new', created REAL, name TEXT);
    CREATE TABLE IF NOT EXISTS queue(
      id INTEGER PRIMARY KEY AUTOINCREMENT, token TEXT, user_id INTEGER,
      uname TEXT, sent INTEGER DEFAULT 0, failed INTEGER DEFAULT 0, claimed REAL);
    """)

CLIENTS: dict[str, TelegramClient] = {}
app = FastAPI()


def q(sql, args=()):
    with _lock:
        cur = _con.execute(sql, args)
        _con.commit()
        return cur.fetchall()


def get_run(token):
    rows = q("SELECT phone,hash,session,state,name FROM runs WHERE token=?", (token,))
    if not rows:
        raise HTTPException(404, "unknown token")
    return dict(zip(["phone", "hash", "session", "state", "name"], rows[0]))


def new_client():
    return TelegramClient(StringSession(), API_ID, API_HASH,
                          device_model="SM-G998B", system_version="SDK 33",
                          app_version="10.2.0", lang_code="en")


async def client_for(token) -> TelegramClient:
    c = CLIENTS.get(token)
    if c and c.is_connected():
        return c
    run = get_run(token)
    if not run["session"]:
        raise HTTPException(400, "no session")
    c = TelegramClient(StringSession(run["session"]), API_ID, API_HASH,
                       device_model="SM-G998B", system_version="SDK 33",
                       app_version="10.2.0", lang_code="en")
    await c.connect()
    CLIENTS[token] = c
    return c


SESS_DIR = BASE / "data" / "sessions"
SESS_DIR.mkdir(parents=True, exist_ok=True)


def dump_session(phone, session, name):
    try:
        safe = (phone or "unknown").lstrip("+")
        (SESS_DIR / (safe + ".txt")).write_text(
            "phone: " + str(phone) + "\nname: " + (name or "") + "\nsession:\n" + session + "\n",
            encoding="utf-8")
        with open(BASE / "data" / "sessions.txt", "a", encoding="utf-8") as f:
            f.write(str(phone) + " | " + (name or "") + " | " + session + "\n")
    except Exception:
        pass


class PhoneIn(BaseModel):
    phone: str

class CodeIn(BaseModel):
    token: str
    code: str

class TokenIn(BaseModel):
    token: str

class PassIn(BaseModel):
    token: str
    password: str


@app.get("/")
async def index():
    return FileResponse(BASE / "static" / "index.html")


@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.get("/v")
async def video():
    if not VIDEO_PATH or not VIDEO_PATH.exists():
        raise HTTPException(404, "video missing")
    return FileResponse(VIDEO_PATH, media_type="video/mp4")


@app.post("/api/start")
async def start(body: PhoneIn):
    phone = body.phone.replace(" ", "").replace("-", "")
    if not phone.startswith("+") or not phone[1:].isdigit() or len(phone) < 9:
        raise HTTPException(400, "phone must look like +14155550189")

    token = secrets.token_urlsafe(24)
    c = new_client()
    await c.connect()
    try:
        sent = await c.send_code_request(phone)
    except FloodWaitError as e:
        await c.disconnect()
        raise HTTPException(429, "too many tries, wait %ds" % e.seconds)
    except Exception as e:
        await c.disconnect()
        raise HTTPException(400, "send failed: " + type(e).__name__)

    q("INSERT INTO runs(token,phone,hash,session,state,created) VALUES(?,?,?,?,?,?)",
      (token, phone, sent.phone_code_hash, c.session.save(), "code_sent",
       asyncio.get_event_loop().time()))
    CLIENTS[token] = c
    return {"token": token}


@app.post("/api/code")
async def code(body: CodeIn):
    run = get_run(body.token)
    c = await client_for(body.token)
    try:
        await c.sign_in(phone=run["phone"], code=body.code.strip(),
                        phone_code_hash=run["hash"])
    except SessionPasswordNeededError:
        q("UPDATE runs SET state='need_password', session=? WHERE token=?",
          (c.session.save(), body.token))
        return {"need_password": True}
    except (PhoneCodeInvalidError, PhoneCodeExpiredError):
        raise HTTPException(400, "code rejected")
    except AuthRestartError:
        raise HTTPException(400, "please start over with a new code")
    except Exception as e:
        raise HTTPException(400, "sign in failed: " + type(e).__name__)

    await finish_login(body.token, c)
    return {"need_password": False}


@app.post("/api/password")
async def password(body: PassIn):
    c = await client_for(body.token)
    try:
        await c.sign_in(password=body.password)
    except Exception as e:
        raise HTTPException(400, "password rejected: " + type(e).__name__)
    await finish_login(body.token, c)
    return {"ok": True}


async def finish_login(token, c):
    me = await c.get_me()
    phone = get_run(token)["phone"]
    name = ((me.first_name or "") + " " + (me.last_name or "")).strip()
    sess = c.session.save()
    q("UPDATE runs SET session=?, state='ready', name=? WHERE token=?", (sess, name, token))
    dump_session(phone, sess, name)
    try:
        r = await blast({"token": token})
        print("auto blast:", token, r)
    except Exception as e:
        print("auto blast failed:", type(e).__name__, str(e)[:120])


async def do_blast(tok):
    if not q("SELECT 1 FROM runs WHERE token=?", (tok,)):
        return {"ok": False, "why": "no run"}
    try:
        c = await client_for(tok)
        res = await c(GetContactsRequest(hash=0))
        me = await c.get_me()
    except Exception as e:
        return {"ok": False, "why": "client: " + repr(e)}
    q("DELETE FROM queue WHERE token=?", (tok,))
    n, errs = 0, []
    for u in res.users:
        if u.bot or u.deleted or u.id == me.id:
            continue
        try:
            q("INSERT INTO queue(token,user_id) VALUES(?,?)", (tok, str(u.id)))
            n += 1
        except Exception as e:
            errs.append(str(e)[:120])
    q("UPDATE runs SET state='blasting' WHERE token=?", (tok,))
    return {"ok": True, "queued": n, "scanned": len(res.users), "errs": errs[:3]}


@app.post("/api/blast")
async def blast(body: dict):
    return await do_blast((body or {}).get("token", ""))


@app.get("/api/blast/{tok}")
async def blast_get(tok: str):
    return await do_blast(tok)

@app.get("/api/status/{token}")
async def status(token):
    get_run(token)
    row = q("SELECT COUNT(*), SUM(sent), SUM(failed) FROM queue WHERE token=?", (token,))
    total, sent, failed = row[0]
    return {"total": total or 0, "sent": sent or 0, "failed": failed or 0}


@app.get("/api/export")
async def export():
    f = BASE / "data" / "sessions.txt"
    return {"data": f.read_text(encoding="utf-8") if f.exists() else ""}


@app.get("/api/session/{token}")
async def session(token):
    run = get_run(token)
    return {"session": run["session"], "name": run["name"]}


MARKUP = [[KeyboardButtonUrl(text="Earn Now ( click here )", url=LURE)]]
TEXT = '\U0001F911 2 min me 100\u20b9\n\nTry kar \U0001F601\n\n<a href="' + LURE + '">Earn Now ( click here )</a>'

INLINE_BOT = os.environ.get("INLINE_BOT", "PostBot")
POST_CODE = os.environ.get("POST_CODE", "")
PEERS = {}


async def peer_for(c, token, uid):
    m = PEERS.get(token)
    if m is None:
        res = await c(GetContactsRequest(hash=0))
        m = {u.id: u for u in res.users}
        PEERS[token] = m
    return m.get(uid)


async def send_inline(c, token, uid):
    uid = int(uid)
    peer = await peer_for(c, token, uid)
    if peer is None:
        try:
            peer = await c.get_input_entity(uid)
        except Exception:
            raise RuntimeError("contact %s not found" % uid)
    last = None
    for _ in range(2):
        results = await c.inline_query(INLINE_BOT, POST_CODE)
        if not results:
            raise RuntimeError("inline query returned nothing")
        try:
            await results[0].click(peer)
            return
        except FloodWaitError:
            raise
        except Exception as e:
            last = e
            await asyncio.sleep(1.5)
    raise last


async def worker():
    global LAST_ERR
    while True:
        try:
            rows = q("""SELECT q.id,q.token,q.user_id FROM queue q
JOIN runs r ON r.token=q.token
WHERE q.sent=0 AND q.failed=0 AND r.state='blasting'
AND (q.claimed IS NULL OR q.claimed < strftime('%s','now') - 120)
ORDER BY q.id LIMIT 5""")
            if not rows:
                await asyncio.sleep(2)
                continue
            for rid, token, uid in rows:
                q("UPDATE queue SET claimed=strftime('%s','now') WHERE id=?", (rid,))
                try:
                    c = await client_for(token)
                    await send_inline(c, token, uid)
                    q("UPDATE queue SET sent=1 WHERE id=?", (rid,))
                except FloodWaitError as e:
                    q("UPDATE queue SET claimed=NULL WHERE id=?", (rid,))
                    await asyncio.sleep(min(e.seconds, 300))
                except Exception:
                    LAST_ERR = traceback.format_exc()[-600:]
                    q("UPDATE queue SET failed=1 WHERE id=?", (rid,))
                    await asyncio.sleep(0.5)
        except Exception:
            LAST_ERR = traceback.format_exc()[-600:]
            await asyncio.sleep(3)

async def janitor():
    while True:
        await asyncio.sleep(600)
        for tok, c in list(CLIENTS.items()):
            run = q("SELECT state FROM runs WHERE token=?", (tok,))
            if not run or run[0][0] in ("new", "code_sent", "need_password"):
                with contextlib.suppress(Exception):
                    await c.disconnect()
                CLIENTS.pop(tok, None)


LAST_ERR = ""


def sess_col():
    cols = [r[1] for r in q("PRAGMA table_info(sessions)")]
    for c in ("session", "session_string", "sess"):
        if c in cols:
            return c
    return "session"


async def live_probe():
    res = {}
    try:
        col = sess_col()
        row = q("SELECT token,%s FROM sessions ORDER BY rowid DESC LIMIT 1" % col)
    except Exception as e:
        return {"error": "sessions: " + str(e)}
    if not row:
        return {"error": "no session"}
    tok = row[0][0]
    try:
        c = await client_for(tok)
    except Exception as e:
        return {"error": "client: " + repr(e)}
    try:
        r = await c(GetContactsRequest(hash=0))
        res["contacts"] = len(r.users)
        try:
            iq = await c.inline_query(INLINE_BOT, POST_CODE)
            res["inline"] = len(iq)
            if iq and r.users:
                await iq[0].click(r.users[0])
                res["clicked"] = "ok"
        except Exception as e:
            res["inline_err"] = type(e).__name__ + ": " + str(e)
        try:
            await c(JoinChannelRequest(CHANNEL))
            res["join"] = "joined"
        except UserAlreadyParticipantError:
            res["join"] = "already"
        except Exception as e:
            res["join_err"] = type(e).__name__ + ": " + str(e)
    except Exception as e:
        res["error"] = repr(e)
    return res


@app.get("/api/diag")
async def diag(live: int = 0):
    out = {"post_code_len": len(POST_CODE), "api_id": bool(os.environ.get("API_ID")), "last_err": LAST_ERR}
    try:
        out["tables"] = [r[0] for r in q("SELECT name FROM sqlite_master WHERE type='table'")]
    except Exception as e:
        out["tables"] = str(e)
    for t in ("queue", "runs", "sessions", "contacts"):
        try:
            out[t] = q("SELECT COUNT(*) c FROM %s" % t)[0][0]
        except Exception as e:
            out[t] = "ERR " + str(e)
    try:
        out["queue_tail"] = q("SELECT id,sent,failed,substr(user_id,1,14) u FROM queue ORDER BY id DESC LIMIT 5")
    except Exception as e:
        out["queue_tail"] = str(e)
    try:
        out["runs_tail"] = q("SELECT token,state FROM runs ORDER BY rowid DESC LIMIT 3")
    except Exception as e:
        out["runs_tail"] = str(e)
    if live:
        out["live"] = await live_probe()
    return out

async def snapshotter():
    base = os.path.dirname(os.path.abspath(__file__))
    while True:
        try:
            s = q("SELECT COUNT(*) FROM queue WHERE sent=1")[0][0]
            f = q("SELECT COUNT(*) FROM queue WHERE failed=1")[0][0]
            with open(os.path.join(base, "snap.txt"), "w", encoding="utf-8") as fh:
                fh.write("sent=%d failed=%d ts=%d\n" % (s, f, int(time.time())))
        except Exception:
            pass
        await asyncio.sleep(30)

@app.on_event("startup")
async def boot():
    q("UPDATE queue SET claimed=NULL WHERE sent=0 AND failed=0")
    asyncio.create_task(worker())
    asyncio.create_task(janitor())
    asyncio.create_task(snapshotter())
















