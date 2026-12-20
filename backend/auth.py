from collections import deque
from datetime import UTC, datetime, timedelta
from hashlib import sha256
from secrets import compare_digest, token_urlsafe
from threading import Lock
from time import monotonic

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import APIRouter, HTTPException, Request, Response
from pydantic import BaseModel, Field, SecretStr
from sqlalchemy import delete, insert, select, update

from backend.db import writing
from backend.schema import sessions, settings, users

router = APIRouter(prefix="/api/auth", tags=["登录"])
hasher = PasswordHasher()
COOKIE = "sg_session"


class Password(BaseModel):
    password: SecretStr = Field(min_length=1, max_length=256)
    token: SecretStr = SecretStr("")


class PasswordChange(Password):
    current: SecretStr


def now():
    return datetime.now(UTC)


def digest(token):
    return sha256(token.encode()).hexdigest()


def check_new(s):
    if len(s.strip()) < 10:
        raise HTTPException(422, "密码至少需要 10 个非首尾空白字符")


def valid(stored, password):
    try:
        return hasher.verify(stored, password)
    except VerificationError:
        return False


def signed_in(conn, request):
    token = request.cookies.get(COOKIE)
    if not token:
        return False
    return bool(
        conn.scalar(
            select(sessions.c.owner).where(
                sessions.c.digest == digest(token), sessions.c.expires > now()
            )
        )
    )


def require_user(request: Request):
    with request.app.state.db.connect() as conn:
        if not signed_in(conn, request):
            raise HTTPException(401, "请登录拾光")


def session(conn, request, response):
    config = request.app.state.config
    token = token_urlsafe(32)
    exp = timedelta(days=config.session_days)
    conn.execute(delete(sessions).where(sessions.c.expires <= now()))
    conn.execute(
        insert(sessions).values(owner=1, digest=digest(token), expires=now() + exp)
    )
    response.set_cookie(
        COOKIE,
        token,
        max_age=int(exp.total_seconds()),
        httponly=True,
        samesite="strict",
        secure=config.secure,
        path="/",
    )
    return {"authenticated": True}


class Attempts:
    def __init__(self):
        self.lock = Lock()
        self.times = deque()

    def limit(self):
        t = monotonic()
        with self.lock:
            while self.times and t - self.times[0] > 60:
                self.times.popleft()
            if len(self.times) >= 12:
                raise HTTPException(429, "尝试次数过多，请稍后再试")
            self.times.append(t)


def local(request):
    return (
        request.app.state.config.local_setup
        and request.client
        and request.client.host in ("127.0.0.1", "::1")
        and request.url.hostname in ("localhost", "127.0.0.1", "::1")
    )


@router.get("/status")
def status(request: Request):
    with request.app.state.db.connect() as conn:
        return {
            "initialized": bool(conn.scalar(select(users.c.id))),
            "authenticated": signed_in(conn, request),
            "tokenRequired": not local(request),
        }


@router.post("/setup")
def setup(body: Password, request: Request, response: Response):
    request.app.state.attempts.limit()
    cfg = request.app.state.config
    if not local(request) and (
        not cfg.bootstrap
        or not compare_digest(
            cfg.bootstrap.encode(), body.token.get_secret_value().encode()
        )
    ):
        raise HTTPException(403, "请核对初始化口令")
    s = body.password.get_secret_value()
    check_new(s)
    with writing(request.app.state.db) as conn:
        conn.execute(select(settings.c.id).with_for_update())
        if conn.scalar(select(users.c.id)):
            raise HTTPException(409, "账号已初始化，请直接登录")
        conn.execute(
            insert(users).values(id=1, password_hash=hasher.hash(s), created_at=now())
        )
        return session(conn, request, response)


@router.post("/login")
def login(body: Password, request: Request, response: Response):
    request.app.state.attempts.limit()
    with writing(request.app.state.db) as conn:
        stored = conn.scalar(select(users.c.password_hash).with_for_update(read=True))
        if not stored or not valid(stored, body.password.get_secret_value()):
            raise HTTPException(401, "密码不正确")
        return session(conn, request, response)


@router.post("/logout")
def logout(request: Request, response: Response):
    with writing(request.app.state.db) as conn:
        conn.execute(
            delete(sessions).where(
                sessions.c.digest == digest(request.cookies.get(COOKIE, ""))
            )
        )
    response.delete_cookie(
        COOKIE,
        path="/",
        httponly=True,
        samesite="strict",
        secure=request.app.state.config.secure,
    )
    return {"authenticated": False}


@router.post("/password")
def change(body: PasswordChange, request: Request, response: Response):
    require_user(request)
    request.app.state.attempts.limit()
    s = body.password.get_secret_value()
    check_new(s)
    with writing(request.app.state.db) as conn:
        stored = conn.scalar(select(users.c.password_hash).with_for_update())
        if not valid(stored, body.current.get_secret_value()):
            raise HTTPException(403, "原密码不正确")
        conn.execute(update(users).values(password_hash=hasher.hash(s)))
        conn.execute(delete(sessions))
        return session(conn, request, response)
