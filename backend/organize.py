"""Personal work queue and revision-checked multi-record actions."""

from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import Field
from sqlalchemy import or_, select

from . import access
from .auth import require_user
from .journal import guard
from .maintenance import duplicate_pairs
from .models import ID, Changes, Model, Name
from .schema import (
    attachments,
    categories,
    chunks,
    queue_keys,
    record_tags,
    records,
    scans,
    tags,
)
from .service import read_entries, revision, save

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
r, a, c, s, p = records.c, attachments.c, categories.c, scans.c, chunks.c


@router.get("/inbox")
def inbox(
    request: Request,
    kind: Literal["review", "money", "failed", "sort", "idle", "later"] = "review",
    page: int = Query(1, ge=1),
):
    with request.app.state.db.begin() as conn:
        active = (access.visible(), r.deleted_at.is_(None), r.source != "示例")
        later = set(conn.scalars(select(r.id).where(*active, r.later > date.today())))
        active = (*active, or_(r.later.is_(None), r.later <= date.today()))
        grouped = {
            "money": set(
                conn.scalars(
                    select(r.id).where(
                        *active,
                        r.flow == "pending",
                        r.booked.is_(True),
                        r.cost.is_not(None),
                    )
                )
            ),
            "sort": set(
                conn.scalars(
                    select(r.id)
                    .join_from(records, categories)
                    .where(
                        *active,
                        r.organized.is_(False),
                        or_(
                            c.name == "未分类",
                            (r.source == "文件导入")
                            & ~select(record_tags.c.record_id)
                            .where(record_tags.c.record_id == r.id)
                            .exists(),
                        ),
                    )
                )
            ),
            "failed": set(),
            "review": set(),
        }
        jobs = (
            select(a.record_id, s.file_id, s.status)
            .select_from(scans)
            .join(attachments, s.file_id == a.id)
            .join(records, a.record_id == r.id)
            .where(*active, s.ignored.is_(False))
        )
        pending = set()
        failures = {}
        idle = set()
        for key, fid, status in conn.execute(jobs):
            if status in ("queued", "running"):
                pending.add(key)
            if status in ("failed", "partial", "idle"):
                failures.setdefault(key, []).append({"id": fid, "status": status})
                (idle if status == "idle" else grouped["failed"]).add(key)
        grouped["review"] = (
            set(
                conn.scalars(
                    select(r.id)
                    .join_from(records, queue_keys)
                    .where(*active, queue_keys.c.token == "review")
                )
            )
            - pending
        )
        if idle or kind == "idle":
            grouped["idle"] = idle
        if later or kind == "later":
            grouped["later"] = later
        counts = {k: len(v) for k, v in grouped.items()}
        counts["duplicates"] = len(duplicate_pairs(conn))
        items = read_entries(
            conn,
            select(records)
            .where(r.id.in_(grouped[kind]))
            .order_by(r.date.desc(), r.time.desc(), r.id)
            .limit(10)
            .offset((page - 1) * 10),
        )
        return {
            "revision": revision(conn),
            "entries": items,
            "counts": counts,
            "running": bool(pending),
            "files": {
                row["id"]: failures[row["id"]] for row in items if row["id"] in failures
            },
        }


class Batch(Model):
    revision: int
    ids: list[ID] = Field(min_length=1, max_length=10000)
    mode: Literal["category", "add", "remove", "trash"]
    category: ID | None = None
    labels: list[Name] = Field(default_factory=list, max_length=100)


@router.post("/batch")
def apply_batch(request: Request, action: Batch):
    state = request.app.state
    patch = {"revision": action.revision}
    with state.db.begin() as conn:
        guard(conn, action.revision)
        if action.mode == "trash":
            patch["delete"] = list(dict.fromkeys(action.ids))
        else:
            rows = read_entries(
                conn,
                select(records).where(
                    r.id.in_(action.ids), access.visible(), r.deleted_at.is_(None)
                ),
            )
            if len(rows) != len(action.ids):
                raise HTTPException(409, "部分记录已改变，请重新选择")
            if action.mode == "category":
                if not conn.scalar(select(c.id).where(c.id == action.category)):
                    raise HTTPException(422, "请指定有效分类")
            elif not action.labels:
                raise HTTPException(422, "请先填写标签")
            if action.mode == "add":
                known = conn.scalars(
                    select(tags.c.name).order_by(tags.c.position)
                ).all()
                patch["tags"] = list(dict.fromkeys(known + action.labels))
            changed = []
            for row in rows:
                if action.mode == "category":
                    if row["categoryId"] == action.category and row.get("organized"):
                        continue
                    row["organized"] = True
                    row["categoryId"] = action.category
                    row.pop("icon", None)
                else:
                    after = (
                        list(dict.fromkeys(row["tags"] + action.labels))
                        if action.mode == "add"
                        else [name for name in row["tags"] if name not in action.labels]
                    )
                    if after == row["tags"]:
                        continue
                    row["tags"] = after
                row["updatedAt"] = datetime.now(UTC)
                changed.append(row)
            if not changed:
                raise HTTPException(422, "选中记录没有需要改动的内容")
            patch["entries"] = changed
    return save(state.db, state.config.files, Changes.model_validate(patch), {})


class Triage(Model):
    revision: int
    id: ID
    mode: Literal["later", "reopen", "done"]


@router.post("/triage")
def triage(request: Request, change: Triage):
    state = request.app.state
    with state.db.begin() as conn:
        guard(conn, change.revision)
        rows = read_entries(
            conn,
            select(records).where(
                r.id == change.id,
                access.visible(),
                r.deleted_at.is_(None),
                r.source != "示例",
            ),
        )
        if not rows:
            raise HTTPException(404, "没有找到记录")
        row = rows[0]
        row["later"] = (
            date.today() + timedelta(days=1) if change.mode == "later" else None
        )
        if change.mode != "later" and not rows[0].get("later"):
            if change.mode == "done":
                row["organized"] = True
            elif not conn.scalar(select(r.later).where(r.id == change.id)):
                row["organized"] = False
        row["updatedAt"] = datetime.now(UTC)
    return save(
        state.db,
        state.config.files,
        Changes.model_validate({"revision": change.revision, "entries": [row]}),
        {},
    )
