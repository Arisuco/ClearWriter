import hashlib
import os
import secrets
import time
from collections import defaultdict, deque
from ipaddress import IPv4Interface, ip_address
from threading import Lock

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import FastAPI, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import Column, Integer, String, Table, MetaData, select, delete, insert, update
from sqlalchemy.exc import IntegrityError

from .network import RADMIN, NetworkOptions, read_options, save_options

interfaces = [IPv4Interface(item) for item in os.getenv("CW_INTERFACE", "").split(";") if item.strip()]
addresses = [{"kind": "radmin" if item.ip in RADMIN else "lan", "url": f"http://{item.ip}:8765"}
             for item in interfaces]
hasher = PasswordHasher()
meta = MetaData()
users = Table("accounts", meta, Column("id", Integer, primary_key=True),
              Column("name", String, unique=True), Column("password", String))
sessions = Table("sessions", meta, Column("digest", String, primary_key=True),
                 Column("uid", Integer), Column("expires", Integer))
attempts = defaultdict(deque)
lock = Lock()
lifetime = 14 * 86400

class Credentials(BaseModel):
    name: str = Field(max_length=40)
    password: str = Field(max_length=256)

class Password(BaseModel):
    current: str = Field(max_length=256)
    password: str = Field(max_length=256)

def digest(token):
    return hashlib.sha256(token.encode()).hexdigest()

def throttle(request):
    with lock:
        queue = attempts[request.client.host]
        now = time.monotonic()
        while queue and queue[0] < now - 60:
            queue.popleft()
        if len(queue) >= 12:
            raise HTTPException(429, "操作过于频繁，请稍后重试")
        queue.append(now)

def check(stored, password):
    try:
        hasher.verify(stored, password)
    except VerificationError:
        raise HTTPException(400, "账号或密码错误")

def encode(password):
    if len(password) < 8 or not password.strip():
        raise HTTPException(400, "密码至少需要 8 个字符")
    return hasher.hash(password)

def profile(uid, name):
    return {"id": uid, "name": name, "admin": uid == 1}

def issue(conn, response, uid, name):
    token = secrets.token_urlsafe(32)
    now = int(time.time())
    conn.execute(delete(sessions).where(sessions.c.expires <= now))
    conn.execute(insert(sessions).values(digest=digest(token), uid=uid, expires=now+lifetime))
    response.set_cookie("cw_account", token, max_age=lifetime, httponly=True, samesite="strict")
    return profile(uid, name)

def install(app: FastAPI, db):
    meta.create_all(db)
    public_paths = {"/api/account", "/api/login", "/api/setup", "/api/register"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        peer = ip_address(request.client.host)
        host = request.headers.get("host", "")
        local = peer.is_loopback and host in {"localhost:8765", "127.0.0.1:8765"}
        remote = any(peer in item.network and host == f"{item.ip}:8765" for item in interfaces)
        if not local and not remote:
            return Response(status_code=403)
        if request.headers.get("origin", f"http://{host}") != f"http://{host}":
            return Response(status_code=403)
        path = request.url.path
        request.state.local = local
        if path.startswith("/api/"):
            key = digest(request.cookies.get("cw_account", ""))
            with db.connect() as conn:
                row = conn.execute(select(users.c.id, users.c.name)
                    .join(sessions, users.c.id == sessions.c.uid)
                    .where(sessions.c.digest == key, sessions.c.expires > time.time())).first()
            request.state.user = profile(*row) if row else None
            expected = request.headers.get("x-writer") or request.query_params.get("writer")
            if path not in public_paths and (not row or str(row.id) != expected):
                return Response(status_code=401)
        response = await call_next(request)
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.get("/api/account")
    def status(request: Request):
        with db.connect() as conn:
            return {"user": request.state.user, "local": request.state.local,
                    "setup": not conn.scalar(select(users.c.id).limit(1))}

    @app.get("/api/network")
    def network(request: Request):
        if not request.state.user["admin"]:
            raise HTTPException(403)
        return {"addresses": addresses, "options": read_options(), "local": request.state.local}

    @app.post("/api/network")
    def configure(options: NetworkOptions, request: Request):
        if not request.state.local or not request.state.user["admin"]:
            raise HTTPException(403, "仅限本机管理员设置")
        try:
            save_options(options)
        except OSError:
            raise HTTPException(500, "无法保存网络设置，请检查 data 目录权限")
        return options

    def register(data, first=False, response=None):
        name = data.name.strip()
        if not name:
            raise HTTPException(400, "请输入账号名")
        values = {"name": name, "password": encode(data.password)}
        if first:
            values["id"] = 1
        try:
            with db.begin() as conn:
                uid = conn.execute(insert(users).values(**values)).inserted_primary_key[0]
                if not first and uid == 1:
                    raise HTTPException(403, "请先在本机创建管理员账号")
                if response is not None:
                    return issue(conn, response, uid, name)
                return profile(uid, name)
        except IntegrityError:
            raise HTTPException(409, "管理员已创建，请刷新" if first else "账号名已存在")

    @app.post("/api/setup")
    def setup(data: Credentials, request: Request, response: Response):
        if not request.state.local:
            raise HTTPException(403, "请在本机初始化")
        with db.connect() as conn:
            if conn.scalar(select(users.c.id).limit(1)):
                raise HTTPException(409, "管理员已创建，请刷新")
        throttle(request)
        return register(data, first=True, response=response)

    @app.post("/api/register")
    def signup(data: Credentials, request: Request, response: Response):
        throttle(request)
        with db.connect() as conn:
            if not conn.scalar(select(users.c.id).where(users.c.id == 1)):
                raise HTTPException(403, "请先在本机创建管理员账号")
        return register(data, response=response)

    @app.post("/api/users")
    def create(data: Credentials, request: Request):
        if not request.state.user["admin"]:
            raise HTTPException(403)
        return register(data)

    @app.post("/api/login")
    def login(data: Credentials, request: Request, response: Response):
        throttle(request)
        with db.begin() as conn:
            user = conn.execute(select(users).where(users.c.name == data.name.strip())).first()
            if not user:
                raise HTTPException(400, "账号或密码错误")
            check(user.password, data.password)
            result = conn.execute(update(users).where(users.c.id == user.id, users.c.password == user.password)
                                  .values(password=user.password))
            if not result.rowcount:
                raise HTTPException(400, "请重新登录")
            return issue(conn, response, user.id, user.name)

    @app.post("/api/password")
    def change(data: Password, request: Request, response: Response):
        throttle(request)
        uid = request.state.user["id"]
        with db.begin() as conn:
            user = conn.execute(select(users).where(users.c.id == uid)).one()
            check(user.password, data.current)
            result = conn.execute(update(users).where(users.c.id == uid, users.c.password == user.password)
                                  .values(password=encode(data.password)))
            if not result.rowcount:
                raise HTTPException(400, "请重新登录")
            conn.execute(delete(sessions).where(sessions.c.uid == uid))
            return issue(conn, response, uid, user.name)

    @app.post("/api/logout")
    def logout(request: Request, response: Response):
        with db.begin() as conn:
            conn.execute(delete(sessions).where(sessions.c.digest == digest(request.cookies["cw_account"])))
        response.delete_cookie("cw_account")
        return {"ok": True}
