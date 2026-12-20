"""Content history. Originals belong to the live attachment store, never copied into the journal."""

from datetime import UTC, datetime
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel
from sqlalchemy import (
    JSON,
    Column,
    Integer,
    Table,
    Text,
    delete,
    insert,
    or_,
    select,
    update,
)

from . import access
from .auth import require_user
from .db import writing
from .models import ID, Entry, Snapshot
from .schema import (
    attachments,
    categories,
    chunks,
    metadata,
    record_tags,
    records,
    relations,
    scans,
    settings,
    tags,
)
from .search import sync_index
from .service import iso, read_entries, revision

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
log = Table(
    "changes_log",
    metadata,
    Column("revision", Integer, primary_key=True),
    Column("at", Text),
    Column("label", Text),
    Column("prior", JSON),
    Column("result", JSON),
)
refs = Table(
    "changes_index",
    metadata,
    Column("revision", Integer, primary_key=True),
    Column("record_id", Text, primary_key=True),
)
l = relations.c
r = records.c
a = attachments.c
p = chunks.c


def related(keys):
    return or_(l.source_id.in_(keys), l.target_id.in_(keys))


def capture(conn, keys, part=None):
    keys = sorted(set(keys))
    rows = read_entries(conn, select(records).where(r.id.in_(keys)))
    edges = [
        list(row)
        for row in conn.execute(
            select(l.source_id, l.target_id, l.kind)
            .where(related(keys))
            .order_by(l.source_id, l.target_id, l.kind)
        )
    ]
    state = {
        "keys": keys,
        "rows": {row["id"]: row for row in rows},
        "edges": edges,
        "part": part,
    }
    if part:
        key, pos = part
        page = conn.execute(
            select(chunks).where(p.attachment_id == key, p.position == pos)
        ).first()
        state["page"] = (
            {
                k: getattr(page, k)
                for k in (
                    "text",
                    "engine",
                    "corrected",
                    "reviewed",
                    "decisions",
                    "warning",
                )
            }
            if page
            else None
        )
        scan = conn.execute(select(scans).where(scans.c.file_id == key)).first()
        state["scan"] = (
            {
                k: getattr(scan, k)
                for k in ("status", "note", "total", "done", "ignored")
            }
            if scan
            else None
        )
    return state


def begin(conn, change, changed_scope=()):
    if isinstance(change, Snapshot):
        conn.execute(delete(log))
        return None
    if change.purge:
        conn.execute(
            delete(log).where(
                log.c.revision.in_(
                    select(refs.c.revision).where(refs.c.record_id.in_(change.purge))
                )
            )
        )
        return None
    keys = (
        [e.id for e in change.entries]
        + change.delete
        + change.restore
        + [k for pair in change.links for k in pair]
    )
    # Keep a parent edit and its automatically derived rows in one undo step.
    parents = set(changed_scope)
    while parents:
        parents = set(conn.scalars(select(r.id).where(r.part_of.in_(parents)))) - set(
            keys
        )
        keys.extend(parents)
    part = None
    if change.reviewed:
        keys.append(change.reviewed.record)
        part = [change.reviewed.file, change.reviewed.page - 1]
    return capture(conn, keys, part) if keys else None


def label(change):
    if change.reviewed:
        return "处理识别建议"
    if change.links:
        return "关联凭证"
    if change.delete:
        return "移入回收站"
    if change.restore:
        return "恢复记录"
    return "批量修改" if len(change.entries) > 1 else "编辑记录"


def record(conn, prior, number, title):
    if not prior:
        return
    result = capture(conn, prior["keys"], prior["part"])
    if result == prior:
        return
    if not prior["rows"] and not prior["part"] and not result["edges"]:
        return
    conn.execute(
        insert(log).values(
            revision=number,
            at=iso(datetime.now(UTC)),
            label=title,
            prior=prior,
            result=result,
        )
    )
    keys = set(prior["keys"])
    if prior["edges"] != result["edges"]:
        for x, y, _ in set(map(tuple, prior["edges"])) ^ set(
            map(tuple, result["edges"])
        ):
            keys.update([x, y])
    conn.execute(insert(refs), [{"record_id": key, "revision": number} for key in keys])


def advance(conn, prior, title, folder):
    number = revision(conn) + 1
    record(conn, prior, number, title)
    sync_index(conn, prior["keys"], folder)
    conn.execute(update(settings).values(revision=number))
    return {"revision": number}


def guard(conn, version):
    if version != revision(conn):
        raise HTTPException(409, "数据有变动，请刷新后重试")


def attachment_change(prior, result):
    # An edited record can have lost its last physical file. Never claim to undo
    # file removal when only the prior metadata, not the bytes, is available.
    return any(
        old["files"] != result["rows"][key]["files"]
        for key, old in prior["rows"].items()
        if key in result["rows"]
    )


def fields(row):
    if not row:
        return {}
    return {
        "分区": "工作" if row.get("area") == "work" else "生活",
        "保护": "敏感" if row.get("sensitive") else "普通",
        "档案及事件": row.get("context"),
        "计入统计": "是" if row.get("booked", True) else "否",
        "已归类": "是" if row.get("organized") else "否",
        "推迟至": row.get("later"),
        "标题": row["title"],
        "正文": row["text"],
        "日期": row["date"] + " " + row["time"],
        "分类": row["categoryId"],
        "标签": "、".join(row["tags"]),
        "金额": row["cost"],
        "方向": row.get("flow", "expense"),
        "里程": row["km"],
        "自定义字段": row["metadata"],
        "状态": "回收站" if row.get("deletedAt") else "正常",
        "附件": [f["name"] for f in row["files"]],
    }


@router.get("/activity")
def history(
    request: Request, key: ID | None = None, before: int = Query(default=2**62)
):
    invisible = (
        select(refs.c.revision)
        .join(records, records.c.id == refs.c.record_id)
        .where(~access.visible())
    )
    query = select(log).where(log.c.revision < before, log.c.revision.not_in(invisible))
    if key:
        query = query.where(
            log.c.revision.in_(select(refs.c.revision).where(refs.c.record_id == key))
        )
    with request.app.state.db.begin() as conn:
        items = []
        for row in conn.execute(query.order_by(log.c.revision.desc()).limit(20)):
            prior, result = row.prior, row.result
            if not access.view.get().unlocked and any(
                e.get("sensitive") for e in prior["rows"].values()
            ):
                continue
            target = key or prior["keys"][0]
            old = prior["rows"].get(target)
            new = result["rows"].get(target)
            first, second = fields(old), fields(new)
            if prior["part"]:
                for values, state in [(first, prior), (second, result)]:
                    page = state.get("page") or {}
                    values["识别文字"] = page.get("text", "")
                    values["已处理项"] = [i + 1 for i in page.get("decisions", [])]
            if prior["edges"] != result["edges"]:
                for values, state in [(first, prior), (second, result)]:
                    values["关联数量"] = sum(
                        kind == "evidence" for _, _, kind in state["edges"]
                    )
                    values["忽略重复"] = sum(
                        kind == "ignored" for _, _, kind in state["edges"]
                    )
            diffs = [
                {"field": field, "old": first.get(field), "new": second.get(field)}
                for field in dict.fromkeys([*first, *second])
                if first.get(field) != second.get(field)
            ]
            items.append(
                {
                    "revision": row.revision,
                    "label": row.label,
                    "at": row.at,
                    "count": len(prior["keys"]),
                    "contentOnly": "合并重复记录" not in row.label
                    and attachment_change(prior, result),
                    "title": (old or new or {}).get("title", "凭证关联"),
                    "diffs": diffs,
                    "restore": bool(
                        old
                        and new
                        and not old.get("deletedAt")
                        and not new.get("deletedAt")
                        and any(
                            d["field"]
                            in (
                                "档案及事件",
                                "分区",
                                "保护",
                                "计入统计",
                                "已归类",
                                "推迟至",
                                "标题",
                                "正文",
                                "日期",
                                "分类",
                                "标签",
                                "金额",
                                "方向",
                                "里程",
                                "自定义字段",
                            )
                            for d in diffs
                        )
                    ),
                }
            )
        return {"items": items, "revision": revision(conn)}


def content(conn, row):
    data = Entry.model_validate(row)
    if not conn.scalar(
        select(categories.c.id).where(categories.c.id == data.categoryId)
    ):
        raise HTTPException(409, "旧分类已删除，请先核对分类")
    conn.execute(
        update(records)
        .where(r.id == data.id)
        .values(
            title=data.title,
            text=data.text,
            category_id=data.categoryId,
            date=data.date,
            time=data.time,
            flow=data.flow,
            sensitive=data.sensitive,
            area=data.area,
            context=data.context.model_dump(mode="json", exclude_none=True)
            if data.context
            else {},
            booked=data.booked,
            organized=data.organized,
            later=data.later,
            part_of=data.partOf,
            cost=data.cost,
            km=data.km,
            metadata=data.metadata,
            icon=data.icon,
            source=data.source,
            deleted_at=data.deletedAt,
            updated_at=datetime.now(UTC),
        )
    )
    conn.execute(delete(record_tags).where(record_tags.c.record_id == data.id))
    existing = set(conn.scalars(select(tags.c.name)))
    for index, name in enumerate(data.tags):
        if name not in existing:
            conn.execute(insert(tags).values(name=name, position=len(existing)))
            existing.add(name)
        conn.execute(
            insert(record_tags).values(record_id=data.id, tag=name, position=index)
        )


class Replay(BaseModel):
    revision: int
    key: ID | None = None


@router.post("/activity/{number}")
def replay(number: int, action: Replay, request: Request):
    state = request.app.state
    with writing(state.db) as conn:
        guard(conn, action.revision)
        event = conn.execute(select(log).where(log.c.revision == number)).first()
        if not event:
            raise HTTPException(404, "找不到该历史版本")
        access.allow_ids(
            conn,
            list(
                conn.scalars(select(refs.c.record_id).where(refs.c.revision == number))
            ),
        )
        prior, result = event.prior, event.result
        if not access.view.get().unlocked and any(
            e.get("sensitive") for e in prior["rows"].values()
        ):
            raise HTTPException(403, "请解锁后还原")

        if action.key:
            before = capture(conn, [action.key])
            old = prior["rows"].get(action.key)
            now = before["rows"].get(action.key)
            if not old or not now or old.get("deletedAt") or now.get("deletedAt"):
                raise HTTPException(409, "请先恢复记录")
            if not old["text"].strip() and not now["files"]:
                raise HTTPException(409, "旧版本仅含附件，原件已移除，无法还原空记录")
            content(conn, old)
            access.inherit_protection(conn, [action.key])
            return advance(conn, before, "还原历史版本", state.config.files)
        if "合并重复记录" not in event.label and attachment_change(prior, result):
            raise HTTPException(409, "本次编辑更换过原件，请在版本历史中只还原文字内容")
        before = capture(conn, result["keys"], result["part"])

        # Equivalent timestamps may change during a previous undo.
        def comparable(value):
            return value | {
                "rows": {
                    k: {
                        f: v
                        for f, v in row.items()
                        if f not in ("updatedAt", "favorite")
                    }
                    for k, row in value["rows"].items()
                }
            }

        if comparable(before) != comparable(result):
            raise HTTPException(
                409, "相关内容已有变更，无法直接撤销。可在详情中还原指定版本"
            )
        for key in prior["keys"]:
            old = prior["rows"].get(key)
            if not old:
                conn.execute(
                    update(records)
                    .where(r.id == key)
                    .values(deleted_at=datetime.now(UTC))
                )
                continue
            content(conn, old)
            if "合并重复记录" in event.label:
                for pos, f in enumerate(old["files"]):
                    conn.execute(
                        update(attachments)
                        .where(a.id == f["id"])
                        .values(record_id=key, position=pos)
                    )
        if prior["edges"] != result["edges"]:
            conn.execute(delete(relations).where(related(prior["keys"])))
            for x, y, kind in prior["edges"]:
                conn.execute(
                    insert(relations).values(source_id=x, target_id=y, kind=kind)
                )
        if prior["part"]:
            fid, pos = prior["part"]
            conn.execute(
                delete(chunks).where(p.attachment_id == fid, p.position == pos)
            )
            if prior["page"]:
                conn.execute(
                    insert(chunks).values(
                        attachment_id=fid, position=pos, **prior["page"]
                    )
                )
            if prior["scan"]:
                conn.execute(
                    update(scans)
                    .where(scans.c.file_id == fid)
                    .values(token=uuid4().hex, **prior["scan"])
                )
        access.inherit_protection(conn)
        return advance(conn, before, "撤销 · " + event.label, state.config.files)
