"""Per-author Drive snapshots. Only manuscript tables are exported."""
import asyncio
import json
import re
import time
from contextlib import asynccontextmanager
from pathlib import Path
from tempfile import SpooledTemporaryFile
from threading import Lock
from zipfile import ZipFile, ZIP_DEFLATED

import requests
import win32crypt
from fastapi import Request, HTTPException
from google_auth_oauthlib.flow import Flow
from google.oauth2.credentials import Credentials
from google.auth.transport.requests import AuthorizedSession
from .restore import install_restore, leases
from .shelf import visible
from sqlalchemy import Column, Integer, LargeBinary, MetaData, String, Table, select, update, delete, insert

DATA = Path(__file__).resolve().parents[1] / "data"
CLIENT = DATA / "google-client.bin"
SCOPE = "https://www.googleapis.com/auth/drive.file"
TOKEN = "https://oauth2.googleapis.com/token"
AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
DRIVE = "https://www.googleapis.com/drive/v3"
UPLOAD = "https://www.googleapis.com/upload/drive/v3/files"
meta = MetaData()
links = Table("drive_links", meta, Column("uid", Integer, primary_key=True),
    Column("secret", LargeBinary), Column("email", String), Column("minutes", Integer),
    Column("file", String), Column("stamp", String), Column("synced", Integer),
    Column("due", Integer), Column("error", String))
pending = {}
locks = {}

def seal(text):
    return win32crypt.CryptProtectData(text.encode(), "ClearWriter", None, None, None, 1)

def unseal(data):
    return win32crypt.CryptUnprotectData(data, None, None, None, 1)[1].decode()

def client():
    return json.loads(unseal(CLIENT.read_bytes()))

def session_for(row):
    config = client()["installed"]
    creds = Credentials(None, refresh_token=unseal(row.secret), token_uri=TOKEN,
        client_id=config["client_id"], client_secret=config["client_secret"], scopes=[SCOPE])
    return AuthorizedSession(creds)

def now():
    return int(time.time())

def mutex(uid):
    return locks.setdefault(uid, Lock())

def archive(conn, stream, items, history, paragraphs):
    def name(row):
        title = re.sub(r'[\\/:*?"<>|\x00-\x1f]', '_', row.title)[:60].strip(' .')
        return f"{row.id:05d} {title}"

    with ZipFile(stream, "w", ZIP_DEFLATED) as z:
        paths = {}
        active = select(items.c.id).where(visible(items))
        for table in (items, history):
            key = table.c.id if table is items else table.c.item
            with z.open(table.name + ".jsonl", "w", force_zip64=True) as output:
                for row in conn.execute(select(table).where(key.in_(active)).order_by(table.c.id)):
                    output.write((json.dumps(dict(row._mapping), ensure_ascii=False) + "\n").encode())
        for row in conn.execute(select(items).where(visible(items)).order_by(items.c.id)):
            parent = paths.get(row.parent, "")
            if row.kind in ("book", "volume"):
                paths[row.id] = parent + name(row) + "/"
            else:
                if row.kind == "note":
                    parent += "设定/"
                z.writestr(parent + name(row) + ".txt", "\n".join(paragraphs(row.body)).encode("utf-8-sig"))

def upload(session, stream, uid, file_id):
    stream.seek(0, 2)
    length = stream.tell()
    for _ in range(2):
        res = session.request("PATCH" if file_id else "POST",
            UPLOAD + ("/" + file_id if file_id else ""),
            params={"uploadType":"resumable","fields":"id"},
            headers={"X-Upload-Content-Type":"application/zip","X-Upload-Content-Length":str(length)},
            json={} if file_id else {"name":f"ClearWriter-{uid}.zip"}, timeout=30)
        if file_id and res.status_code == 404:
            file_id = None
            continue
        res.raise_for_status()
        stream.seek(0)
        result = session.put(res.headers["Location"], data=stream,
                             headers={"Content-Type":"application/zip"}, timeout=120)
        result.raise_for_status()
        return result.json()["id"]
    raise RuntimeError("Upload failed")

def install_drive(app, db, library_for, items, history, paragraphs):
    meta.create_all(db)

    def get(uid):
        with db.connect() as conn:
            return conn.execute(select(links).where(links.c.uid == uid)).first()

    def patch(uid, **values):
        with db.begin() as conn:
            conn.execute(update(links).where(links.c.uid == uid).values(**values))

    install_restore(app, DRIVE, DATA, get, session_for, mutex, now, library_for, items, history, paragraphs, archive)

    def sync(uid, force=False):
        lock = mutex(uid)
        if not lock.acquire(False):
            if force:
                raise HTTPException(409, "已有同步任务正在运行")
            return
        try:
            if leases.get(uid, {}).get("expires", 0) > now():
                if force:
                    raise HTTPException(409, "请先完成或取消云端恢复预览")
                return
            leases.pop(uid, None)
            row = get(uid)
            if not row or (not force and (not row.minutes or row.due > now())):
                return
            with SpooledTemporaryFile(max_size=8*1024*1024) as stream:
                with library_for(uid).connect() as conn:
                    conn.exec_driver_sql("BEGIN")
                    stamp = json.dumps([list(r) for r in conn.execute(
                        select(items.c.id, items.c.version).where(visible(items)).order_by(items.c.id))])
                    if stamp == "[]":
                        patch(uid, due=now()+row.minutes*60, error="书架为空，已保留上次云端备份")
                        return
                    if not force and row.stamp == stamp:
                        patch(uid, due=now()+row.minutes*60, error="")
                        return
                    archive(conn, stream, items, history, paragraphs)
                with session_for(row) as session:
                    file = upload(session, stream, uid, row.file)
                patch(uid, file=file, stamp=stamp, synced=now(), due=now()+row.minutes*60, error="")
        except HTTPException:
            raise
        except Exception as exc:
            from google.auth.exceptions import RefreshError
            message = "授权已失效，请重新绑定" if isinstance(exc, RefreshError) else "同步失败，请检查网络、Drive API 和云盘空间"
            patch(uid, error=message, due=now()+300)
        finally:
            lock.release()

    async def worker():
        while True:
            try:
                with db.connect() as conn:
                    due = conn.scalars(select(links.c.uid).where(links.c.minutes > 0, links.c.due <= now())).all()
                for uid in due:
                    await asyncio.to_thread(sync, uid)
            except Exception:
                import logging
                logging.getLogger("uvicorn.error").error("Drive scheduler unavailable")
            await asyncio.sleep(30)

    @asynccontextmanager
    async def lifespan(_):
        task = asyncio.create_task(worker())
        try:
            yield
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
    app.router.lifespan_context = lifespan

    @app.get("/api/drive")
    def status(request: Request):
        uid = request.state.user["id"]
        row = get(uid)
        return {"configured":CLIENT.exists(), "local":request.state.local,
                "running":mutex(uid).locked(), "linked":bool(row),
                **({key:row._mapping[key] for key in ("email","minutes","file","synced","error","due")} if row else {})}

    @app.post("/api/drive/config")
    def configure(request: Request, data: dict):
        if not request.state.local or not request.state.user["admin"]:
            raise HTTPException(403, "请在电脑本机使用管理员账号配置")
        raw = data.get("installed")
        if not isinstance(raw, dict) or not re.fullmatch(r"[\w.-]+\.apps\.googleusercontent\.com", str(raw.get("client_id"))) or not raw.get("client_secret"):
            raise HTTPException(400, "请选择桌面应用类型的 OAuth 客户端 JSON")
        config = {"installed":{"client_id":raw["client_id"],"client_secret":raw["client_secret"],
                  "auth_uri":AUTH,"token_uri":TOKEN}}
        with mutex(0):
            if CLIENT.exists():
                raise HTTPException(409, "已配置客户端")
            CLIENT.write_bytes(seal(json.dumps(config)))
        return status(request)

    @app.post("/api/drive/start")
    def start(request: Request, data: dict):
        if not request.state.local or not CLIENT.exists():
            raise HTTPException(400, "请在电脑本机完成配置后绑定")
        config = client()
        config["installed"]["auth_uri"] = AUTH
        flow = Flow.from_client_config(config, scopes=[SCOPE], redirect_uri="http://"+request.headers["host"]+"/")
        options = {"access_type":"offline", "prompt":"consent"}
        hint = str(data.get("email", "")).strip()
        if hint:
            if len(hint) > 254 or not re.fullmatch(r"[^@\s]+@[^@\s]+", hint):
                raise HTTPException(400, "请输入有效的 Google 账号邮箱")
            options["login_hint"] = hint
        url, state = flow.authorization_url(**options)
        pending[request.state.user["id"]] = (state, now()+600, flow, request.cookies["cw_account"])
        return {"url":url}

    @app.post("/api/drive/finish")
    def finish(request: Request, data: dict):
        uid = request.state.user["id"]
        info = pending.get(uid)
        if not request.state.local or not info or info[1] < now() or info[3] != request.cookies["cw_account"] or info[0] != data.get("state"):
            raise HTTPException(400, "绑定请求已过期，请重新发起")
        flow = pending.pop(uid)[2]
        try:
            flow.fetch_token(code=data["code"], timeout=30)
            creds = flow.credentials
            if not creds.refresh_token:
                raise ValueError()
            with AuthorizedSession(creds) as session:
                res = session.get(DRIVE+"/about", params={"fields":"user(emailAddress)"}, timeout=20)
                res.raise_for_status()
                email = res.json()["user"]["emailAddress"]
        except Exception:
            raise HTTPException(400, "授权未完成，请检查网络、测试用户和 Drive API 配置")
        with mutex(uid), db.begin() as conn:
            leases.pop(uid, None)
            old = conn.execute(select(links).where(links.c.uid == uid)).first()
            conn.execute(delete(links).where(links.c.uid == uid))
            conn.execute(insert(links).values(uid=uid, email=email, secret=seal(creds.refresh_token),
                minutes=old.minutes if old else 60, due=now(), error="",
                file=old.file if old and old.email == email else None))
        return status(request)

    @app.post("/api/drive/interval")
    def interval(request: Request, data: dict):
        uid = request.state.user["id"]
        minutes = data.get("minutes")
        if minutes not in (0, 15, 30, 60, 360, 1440):
            raise HTTPException(400, "同步间隔无效")
        with mutex(uid):
            patch(uid, minutes=minutes, due=now()+minutes*60)
        return status(request)

    @app.post("/api/drive/sync")
    def manual(request: Request):
        sync(request.state.user["id"], True)
        return status(request)

    @app.post("/api/drive/unlink")
    def unlink(request: Request):
        uid = request.state.user["id"]
        with mutex(uid), db.begin() as conn:
            leases.pop(uid, None)
            pending.pop(uid, None)
            conn.execute(delete(links).where(links.c.uid == uid))
        return status(request)
