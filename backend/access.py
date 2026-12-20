"""Visibility is applied before sorting, pagination, aggregation and source lookup."""

from contextvars import ContextVar
from dataclasses import dataclass
from secrets import token_urlsafe

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select, true, update

from . import auth
from .models import Snapshot
from .schema import conversations, record_tags, records, settings, tags, users


@dataclass(frozen=True)
class View:
    area: str = "all"
    unlocked: bool = False
    include: bool = False


DEFAULT_VIEW = View()
view = ContextVar("workspace_view", default=DEFAULT_VIEW)
router = APIRouter(prefix="/api/access", dependencies=[Depends(auth.require_user)])


def session(request):
    return auth.digest(request.cookies.get(auth.COOKIE, ""))


def begin(request):
    key = session(request)
    token = request.headers.get("x-shiguang-private")
    active = bool(token and request.app.state.grants.get(key) == token)
    area = request.headers.get("x-shiguang-area", "all")
    view.set(
        View(
            area if area in ("life", "work") else "all",
            active,
            request.headers.get("x-shiguang-full") == "1",
        )
    )


@router.post("/unlock")
def unlock(request: Request, body: auth.Password):
    request.app.state.attempts.limit()
    with request.app.state.db.connect() as conn:
        if not auth.valid(
            conn.scalar(select(users.c.password_hash)), body.password.get_secret_value()
        ):
            raise HTTPException(403, "个人空间密码不正确")
    token = token_urlsafe(32)
    request.app.state.grants[session(request)] = token
    return {"token": token}


@router.post("/lock")
def lock(request: Request):
    request.app.state.grants.pop(session(request), None)
    return {"ok": True}


def visible(table=records):
    access = view.get()
    condition = true() if access.unlocked else table.c.sensitive.is_(False)
    if access.area != "all":
        condition = condition & (table.c.area == access.area)
    return condition


def private_exists(conn):
    return any(
        conn.scalar(
            select(select(table.c.id).where(table.c.sensitive.is_(True)).exists())
        )
        for table in (records, conversations)
    )


def limited(conn):
    return view.get().area != "all" or (
        not view.get().unlocked and private_exists(conn)
    )


def require_all(conn, backup=False):
    if limited(conn):
        raise HTTPException(403, "请切换到全部分区，并先解锁敏感内容")
    if backup and private_exists(conn) and not view.get().include:
        raise HTTPException(403, "完整备份包含敏感内容，请先明确确认")


def allow_ids(conn, keys, table=records):
    if keys and conn.scalar(
        select(table.c.id).where(table.c.id.in_(keys), ~visible(table)).limit(1)
    ):
        raise HTTPException(404, "记录不存在或不在可见范围")


def allowed_tags(conn):
    query = select(tags.c.name).order_by(tags.c.position)
    if limited(conn):
        query = query.where(
            tags.c.name.in_(
                select(record_tags.c.tag)
                .join_from(record_tags, records)
                .where(visible())
            )
        )
    return conn.scalars(query).all()


def inherit_protection(conn, moved=()):
    """Only generated ledger lines inherit protection, never ordinary evidence links."""
    r = records.c
    parent = records.alias("parent")
    p = parent.c
    seen = set()
    while True:
        # Include trashed lines too. A restore must not make a private title public.
        query = (
            select(r.id, p.area, p.sensitive)
            .join_from(records, parent, r.part_of == p.id)
            .where(
                (p.sensitive & ~r.sensitive)
                | ((p.sensitive | p.id.in_(moved)) & (r.area != p.area))
            )
        )
        lines = [row for row in conn.execute(query) if row.id not in seen]
        if not lines:
            return
        moved = set()
        for key, area, secret in lines:
            values = {"area": area}
            if secret:
                values["sensitive"] = True
            conn.execute(update(records).where(r.id == key).values(**values))
            seen.add(key)
            moved.add(key)


def protect_write(conn, change):
    access = view.get()
    if isinstance(change, Snapshot):
        require_all(conn)
        return set()
    changed = set()
    keys = (
        [e.id for e in change.entries]
        + change.delete
        + change.restore
        + change.purge
        + [k for pair in change.links for k in pair]
    )
    if change.favorite:
        keys.append(change.favorite)
    if change.reviewed:
        keys.append(change.reviewed.record)
    allow_ids(conn, keys)
    allow_ids(
        conn,
        [k for k in (change.ask.id if change.ask else None, change.removeChat) if k],
        conversations,
    )
    if change.entries:
        existing = {
            k: (secret, area)
            for k, secret, area in conn.execute(
                select(records.c.id, records.c.sensitive, records.c.area).where(
                    records.c.id.in_([row.id for row in change.entries])
                )
            )
        }
        for row in change.entries:
            if row.sensitive and not access.unlocked:
                raise HTTPException(403, "请先解锁敏感内容")
            if row.partOf:
                allow_ids(conn, [row.partOf])
            if access.area != "all" and row.id not in existing:
                row.area = access.area
            if row.id in existing and existing[row.id] != (row.sensitive, row.area):
                changed.add(row.id)
        if any(
            row.sensitive and not existing.get(row.id, (False, None))[0]
            for row in change.entries
        ):
            # Old questions may include a copied name or phone. Protect them conservatively.
            conn.execute(
                update(conversations)
                .where(conversations.c.sample.is_(False))
                .values(sensitive=True)
            )
    if limited(conn):
        if change.categories is not None or change.chats is not None:
            require_all(conn)
        if change.tags is not None:
            known = conn.scalars(select(tags.c.name).order_by(tags.c.position)).all()
            if not set(allowed_tags(conn)).issubset(change.tags):
                require_all(conn)
            change.tags = list(dict.fromkeys(known + change.tags))
        if change.prefs:
            old = conn.scalar(select(settings.c.prefs))
            for field in ("templates", "queries"):
                if getattr(change.prefs, field):
                    raise HTTPException(403, "管理模板和常用筛选前请切换到全部并解锁")
            change.prefs = type(change.prefs).model_validate(
                {
                    **change.prefs.model_dump(),
                    **{f: old[f] for f in ("templates", "queries") if f in old},
                }
            )
    return changed
