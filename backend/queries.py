import re
import shutil
from datetime import date
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import case, desc, func, or_, select

from . import access
from .auth import require_user
from .schema import (
    attachments,
    chunks,
    conversations,
    messages,
    queue_keys,
    record_tags,
    scans,
)
from .schema import records as rec
from .search import indexed, match, snippets, variations
from .service import counts, iso, read_chats, read_entries, revision

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)], tags=["记录"])
Scope = Literal["personal", "sample", "all"]
Metric = Literal[
    "net", "count", "km", "cost", "income", "refund", "transfer", "pending"
]
c = rec.c


def measure(metric):
    if metric == "km":
        return c.km
    if metric == "net":
        return case((c.flow == "refund", -c.cost), else_=c.cost)
    return c.cost


def restrict(query, start, end, scope, metric, trash=False):
    query = query.where(
        access.visible(), c.deleted_at.is_not(None) if trash else c.deleted_at.is_(None)
    )
    if scope == "personal":
        query = query.where(c.source != "示例")
    if scope == "sample":
        query = query.where(c.source == "示例")
    if start:
        query = query.where(c.date >= start)
    if end:
        query = query.where(c.date <= end)
    if metric == "km":
        query = query.where(c.km.is_not(None))
    elif metric == "net":
        query = query.where(
            c.booked.is_(True), c.cost.is_not(None), c.flow.in_(["refund", "expense"])
        )
    elif metric != "count":
        query = query.where(
            c.booked.is_(True),
            c.cost.is_not(None),
            c.flow == ("expense" if metric == "cost" else metric),
        )
    return query


@router.post("/export")
@router.get("/records")
def search(
    request: Request,
    q: Annotated[str, Query(max_length=500)] = "",
    export: Literal["xlsx", "csv", "md"] = "csv",
    selection: list[str] | None = None,
    category: str = "",
    tag: Annotated[list[str] | None, Query()] = None,
    favorite: bool = False,
    start: date | None = None,
    end: date | None = None,
    reverse: bool = False,
    scope: Scope = "all",
    trash: bool = False,
    metric: Metric = "count",
    hasFile: bool = False,
    summary: bool = False,
    series: bool = False,
    onlyKeys: bool = False,
    largest: bool = False,
    minimum: Annotated[float | None, Query(ge=0)] = None,
    maximum: Annotated[float | None, Query(ge=0)] = None,
    page: Annotated[int, Query(ge=1, le=10000000)] = 1,
    size: Annotated[int, Query(ge=1, le=200)] = 8,
):
    query = restrict(select(rec), start, end, scope, metric, trash)
    if selection is not None:
        query = query.where(c.id.in_(selection))
    if category:
        query = query.where(c.category_id == category)
    if favorite:
        query = query.where(c.favorite)
    if minimum is not None:
        query = query.where(c.cost >= minimum)
    if maximum is not None:
        query = query.where(c.cost <= maximum)
    if hasFile:
        query = query.where(
            select(attachments.c.id).where(attachments.c.record_id == c.id).exists()
        )
    for name in set(tag or []):
        query = query.where(
            select(record_tags.c.record_id)
            .where(record_tags.c.record_id == c.id, record_tags.c.tag == name)
            .exists()
        )
    fields = [c.date, c.time, c.created_at, c.id]
    if trash:
        fields.insert(0, c.deleted_at)
    order = [col.asc() if reverse else col.desc() for col in fields]
    # An order lookup must constrain the rows before totals, export and pagination.
    from .review import order_pattern

    raw = re.sub(r"^(?:请|帮我)?(?:查一下|查询|查找|搜索|查)\s*", "", q.strip()).rstrip(
        "?？"
    )
    # ORDER12345 can itself be the complete ID.
    explicit = (
        None if re.fullmatch(r"[a-zA-Z0-9_-]+", raw) else order_pattern.fullmatch(raw)
    )
    if explicit:
        q = explicit[1]
    code = q.strip().lower()
    identifier = explicit or (
        re.fullmatch(r"[a-z0-9][a-z0-9_-]{3,99}", code) and re.search(r"\d", code)
    )
    terms = list(dict.fromkeys(q.lower().split()))
    if len(terms) > 24:
        raise HTTPException(422, "请减少搜索关键词")
    fuzzy = False
    with request.app.state.db.begin() as conn:
        rev = revision(conn)
        incomplete = running = 0
        if terms:
            incomplete, running = conn.execute(
                select(
                    func.count(),
                    func.count(case((scans.c.status.in_(["running", "queued"]), 1))),
                )
                .select_from(scans)
                .join(attachments, scans.c.file_id == attachments.c.id)
                .where(
                    scans.c.status != "done",
                    attachments.c.record_id.in_(query.with_only_columns(c.id)),
                )
            ).one()
            base, body, fts = indexed(conn, query)
            query = match(base, body, terms, fts)
            if identifier:
                boundary = r"(?<![a-z0-9_-])" + re.escape(code) + r"(?![a-z0-9_-])"
                exact = body.regexp_match(boundary)
                # Keep prefix lookup for ordinary text (e.g. device models). Only
                # visible order candidates can switch a bare number to exact matching.
                k = queue_keys.c
                orders = select(k.record_id).where(
                    k.token.startswith("order:" + code.upper(), autoescape=True)
                )
                if explicit or conn.scalar(
                    select(query.where(c.id.in_(orders)).exists())
                ):
                    number = func.lower(func.trim(c.metadata["订单号"].as_string()))
                    query = query.where(
                        exact, or_(number.is_(None), number == "", number == code)
                    )
                else:
                    order.insert(0, desc(case((exact, 1), else_=0)))
            elif not conn.scalar(select(query.exists())):
                chunks, similar = variations(q)
                if chunks or similar:
                    fuzzy = True
                    query = match(base, body, chunks, fts)
                    if similar:
                        query = query.where(
                            or_(*(body.contains(t, autoescape=True) for t in similar))
                        )
                    terms = chunks + similar
            score = sum(
                case((func.lower(c.title).contains(t, autoescape=True), 1), else_=0)
                for t in terms
            )
            order.insert(0, desc(score))
            if not fuzzy:
                order.insert(
                    0,
                    desc(case((func.lower(c.title) == q.lower().strip(), 1), else_=0)),
                )
        if largest and metric != "count":
            order.insert(0, desc(measure(metric)))
        if onlyKeys and request.method == "GET":
            keys = conn.scalars(query.with_only_columns(c.id).limit(10001)).all()
            if len(keys) > 10000:
                raise HTTPException(422, "单次最多选择一万条，请缩小筛选范围")
            return {"revision": rev, "ids": keys}
        if request.method == "POST":
            from .exports import download

            return download(conn, read_entries(conn, query.order_by(*order)), export)
        total = conn.scalar(select(func.count()).select_from(query.subquery()))
        series_data = {}
        if series:
            value = func.count() if metric == "count" else func.sum(measure(metric))
            daily = query.with_only_columns(c.date, value).group_by(c.date)
            series_data = {str(d): float(v) for d, v in conn.execute(daily)}
        sums = {}
        if summary and metric != "count":
            aggregate = query.with_only_columns(
                c.category_id, func.sum(measure(metric))
            ).group_by(c.category_id)
            sums = {k: float(v) for k, v in conn.execute(aggregate)}
        rows = read_entries(
            conn, query.order_by(*order).offset((page - 1) * size).limit(size)
        )
        excerpts, hits = snippets(conn, rows, terms)
        return {
            "revision": rev,
            "incomplete": incomplete,
            "running": running,
            "hits": hits,
            "sums": sums,
            "days": series_data,
            "total": total,
            "page": page,
            "size": size,
            "entries": rows,
            "snippets": excerpts,
            "terms": terms,
            "fuzzy": fuzzy and total > 0,
        }


@router.get("/records/{key}")
def detail(key: str, request: Request):
    with request.app.state.db.begin() as conn:
        rev = revision(conn)
        rows = read_entries(
            conn,
            select(rec).where(access.visible(), c.id == key, c.deleted_at.is_(None)),
        )
        if not rows:
            raise HTTPException(404, "找不到记录")
        row = rows[0]
        overlap = (
            select(func.count())
            .select_from(record_tags)
            .where(record_tags.c.record_id == c.id, record_tags.c.tag.in_(row["tags"]))
            .correlate(rec)
            .scalar_subquery()
        )
        # Use shared title bigrams to break ties between records with the same tags.
        title = row["title"].strip().lower()[:24]
        words = {
            title[i : i + 2]
            for i in range(len(title) - 1)
            if title[i : i + 2].isalnum()
        }
        common_title = sum(
            (
                case((func.lower(c.title).contains(word, autoescape=True), 1), else_=0)
                for word in words
            ),
            start=case((c.title == row["title"], 1), else_=0),
        )
        related = read_entries(
            conn,
            select(rec)
            .where(
                access.visible(),
                c.id != key,
                c.deleted_at.is_(None),
                (c.source == "示例")
                if row["source"] == "示例"
                else (c.source != "示例"),
                or_(c.category_id == row["categoryId"], overlap > 0),
            )
            .order_by(overlap.desc(), common_title.desc(), c.date.desc(), c.time.desc())
            .limit(3),
        )
        return {"revision": rev, "entry": row, "related": related}


@router.get("/statistics")
def statistics(
    request: Request,
    start: date | None = None,
    end: date | None = None,
    metric: Metric = "count",
    scope: Scope = "personal",
    withCount: bool = False,
):
    value = func.count() if metric == "count" else func.sum(measure(metric))

    def aggregate(conn, group):
        query = restrict(
            select(group, value).group_by(group), start, end, scope, metric
        )
        return {str(k): float(v) for k, v in conn.execute(query)}

    with request.app.state.db.begin() as conn:
        rev = revision(conn)
        days = aggregate(conn, c.date)
        result = {
            "revision": rev,
            "total": round(sum(days.values()), 2),
            "days": days,
            "categories": aggregate(conn, c.category_id),
        }
        if withCount:
            result["count"] = conn.scalar(
                restrict(
                    select(func.count()).select_from(rec), start, end, scope, metric
                )
            )
        return result


@router.get("/history")
def history(request: Request, page: Annotated[int, Query(ge=1)] = 1):
    with request.app.state.db.begin() as conn:
        return {
            "revision": revision(conn),
            "chats": read_chats(conn, 20, (page - 1) * 20),
        }


@router.get("/history/{key}")
def thread(key: str, request: Request):
    with request.app.state.db.begin() as conn:
        chat = conn.execute(
            select(conversations).where(
                access.visible(conversations), conversations.c.id == key
            )
        ).first()
        if chat is None:
            raise HTTPException(404, "找不到该对话")
        parts = conn.execute(
            select(messages)
            .where(messages.c.conversation_id == key)
            .order_by(messages.c.position)
        )
        return {
            "id": key,
            "sample": chat.sample,
            "questions": [{"text": row.content, "at": iso(row.at)} for row in parts],
        }


@router.get("/storage")
def storage(request: Request):
    state = request.app.state
    root = state.config.files
    disk = shutil.disk_usage(root)
    local = state.db.dialect.name == "sqlite"
    path = Path(state.db.url.database).resolve() if local else None
    with state.db.begin() as conn:
        rev = revision(conn)
        size = attachments.c.size
        num, used, removed = conn.execute(
            select(
                func.count(),
                func.sum(size),
                func.sum(case((c.deleted_at.is_not(None), size), else_=0)),
            )
            .select_from(attachments)
            .join(rec, attachments.c.record_id == c.id)
            .where(access.visible())
        ).one()
        return dict(
            revision=rev,
            **counts(conn),
            database=str(path) if local else "PostgreSQL",
            dbBytes=path.stat().st_size if local and path.is_file() else 0,
            folder=str(root),
            attachments=num,
            bytes=used or 0,
            trashBytes=removed or 0,
            diskFree=disk.free,
            diskTotal=disk.total,
        )


@router.get("/files")
def list_files(
    request: Request, q: str = "", kind: str = "", page: Annotated[int, Query(ge=1)] = 1
):
    f = attachments.c
    query = (
        select(
            f.id,
            f.record_id,
            f.name,
            f.type,
            f.size,
            c.title,
            c.category_id,
            scans.c.status,
            scans.c.done,
            scans.c.total,
        )
        .select_from(attachments)
        .outerjoin(scans, scans.c.file_id == f.id)
        .join(rec, f.record_id == c.id)
        .where(access.visible(), c.deleted_at.is_(None))
    )
    if q.strip():
        query = query.where(
            or_(
                func.lower(f.name).contains(q.lower().strip(), autoescape=True),
                select(chunks.c.id)
                .where(
                    chunks.c.attachment_id == f.id,
                    func.lower(chunks.c.text).contains(
                        q.lower().strip(), autoescape=True
                    ),
                )
                .exists(),
                func.lower(c.title).contains(q.lower().strip(), autoescape=True),
            )
        )
    kinds = [f.type.like("image/%"), f.type == "application/pdf", f.type.like("text/%")]
    modes = dict(zip(["图片", "PDF", "文本"], kinds))
    if kind:
        query = query.where(modes.get(kind, ~or_(*kinds)))
    with request.app.state.db.begin() as conn:
        rev = revision(conn)
        sub = query.subquery()
        total, n = conn.execute(
            select(func.count(), func.sum(sub.c.size)).select_from(sub)
        ).one()
        rows = conn.execute(
            query.order_by(
                c.date.desc(), c.time.desc(), c.created_at.desc(), f.position
            )
            .offset((page - 1) * 30)
            .limit(30)
        )
        return {
            "revision": rev,
            "total": total,
            "bytes": n or 0,
            "items": [dict(r._mapping) for r in rows],
        }
