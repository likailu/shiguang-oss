"""Read-only diagnostics and explicit resolution of possible duplicates."""

import hashlib
from collections import defaultdict
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import delete, insert, select, text, update

from . import access
from .auth import require_user
from .db import writing
from .journal import advance, capture, content, guard
from .models import ID
from .schema import (
    attachments,
    categories,
    chunks,
    records,
    relations,
)
from .search import docs, projection
from .service import read_entries, revision

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
r, a, p, l = records.c, attachments.c, chunks.c, relations.c


@router.get("/diagnostics")
def diagnostics(request: Request):
    root = request.app.state.config.files
    issues = []

    def report(kind, name):
        issues.append({"kind": kind, "name": name})

    with request.app.state.db.begin() as conn:
        access.require_all(conn)
        rev = revision(conn)
        if conn.dialect.name == "sqlite":
            # Accept only a complete, clean SQLite report.
            checked = conn.execute(text("PRAGMA quick_check")).scalars().all()
            if checked != ["ok"]:
                report("数据库异常", "请先保留原库并核对磁盘")
            for row in conn.execute(text("PRAGMA foreign_key_check")):
                report("关联异常", row[0])
        files = conn.execute(select(attachments)).all()
        expected = {row.object_key for row in files}
        for f in files:
            try:
                with (root / f.object_key).open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha256").hexdigest()
                    if (root / f.object_key).stat().st_size != f.size or (
                        f.digest and digest != f.digest
                    ):
                        report("原件校验不符", f.name)
                    elif not f.digest:
                        report("待建立校验值", f.name)
            except FileNotFoundError:
                report("缺少原件", f.name)
            except OSError:
                report("无法读取", f.name)
        for path in root.iterdir():
            if path.is_file() and path.name not in expected:
                report("未引用文件", path.name)
        cats = dict(conn.execute(select(categories.c.id, categories.c.name)).all())
        rows = read_entries(conn, select(records).where(r.deleted_at.is_(None)))
        actual = {}
        for key, body in conn.execute(select(docs)):
            if key in actual:
                report("重复索引", key)
            actual[key] = body
        for row in rows:
            files_for_row = {f["id"] for f in row["files"]}
            cache = defaultdict(list)
            if files_for_row:
                for key, body in conn.execute(
                    select(p.attachment_id, p.text)
                    .where(p.attachment_id.in_(files_for_row))
                    .order_by(p.position)
                ):
                    cache[key].append(body)
            if actual.pop(row["id"], None) != projection(row, cats, cache):
                report("索引不一致", row["title"])
        for key in actual:
            report("无效索引", key)
    return {
        "revision": rev,
        "files": len(files),
        "records": len(rows),
        "issues": issues,
    }


def duplicate_pairs(conn, include_later=False):
    from datetime import date

    from sqlalchemy import func, or_

    from .schema import queue_keys

    k = queue_keys.c
    shared = (
        select(k.token)
        .where(or_(k.token.like("file:%"), k.token.like("order:%")))
        .group_by(k.token)
        .having(func.count() > 1)
    )
    query = (
        select(k.token, r.id, r.booked, r.cost, r.flow, r.part_of)
        .join_from(queue_keys, records)
        .where(
            access.visible(),
            k.token.in_(shared),
            r.deleted_at.is_(None),
            r.source != "示例",
        )
    )
    if not include_later:
        query = query.where(or_(r.later.is_(None), r.later <= date.today()))
    groups = defaultdict(list)
    for row in conn.execute(query.order_by(k.token, r.id)):
        groups[row.token].append(row)
    if not groups:
        return {}
    edges = defaultdict(set)
    for x, y, kind in conn.execute(select(l.source_id, l.target_id, l.kind)):
        edges[x, y].add(kind)
    pairs = defaultdict(list)
    for token, rows in groups.items():
        for idx, other in enumerate(rows):
            for j in range(idx):
                main = rows[j]
                pair = (main.id, other.id)
                choices = edges.get(pair, ())
                if "ignored" in choices:
                    continue
                if (
                    main.part_of == other.id
                    or other.part_of == main.id
                    or (main.part_of and main.part_of == other.part_of)
                ):
                    continue
                if "evidence" in choices and not (
                    main.booked
                    and other.booked
                    and main.cost is not None
                    and other.cost is not None
                    and main.flow == other.flow
                ):
                    continue
                pairs[pair].append(
                    "相同原件" if token.startswith("file:") else "单号 " + token[6:]
                )
                break
    return pairs


@router.get("/duplicates")
def compare(request: Request, page: int = 1):
    with request.app.state.db.begin() as conn:
        pairs = duplicate_pairs(conn)
        total = len(pairs)
        offset = max(0, page - 1) * 8
        pairs = dict(list(pairs.items())[offset : offset + 8])
        ids = {v for pair in pairs for v in pair}
        entries = {
            e["id"]: e for e in read_entries(conn, select(records).where(r.id.in_(ids)))
        }
        return {
            "revision": revision(conn),
            "total": total,
            "groups": [
                {"left": entries[x], "right": entries[y], "reasons": reasons}
                for (x, y), reasons in pairs.items()
            ],
        }


class Resolve(BaseModel):
    revision: int
    keep: ID
    other: ID
    mode: Literal["ignore", "merge", "unlink", "once", "both"]


@router.post("/resolve")
def resolve(request: Request, action: Resolve):
    state = request.app.state
    x, y = sorted((action.keep, action.other))
    with writing(state.db) as conn:
        guard(conn, action.revision)
        access.allow_ids(conn, [x, y])
        before = capture(conn, [x, y])
        if len(before["rows"]) != 2 or any(
            v.get("deletedAt") or v["source"] == "示例" for v in before["rows"].values()
        ):
            raise HTTPException(409, "相关记录已改变")
        if action.mode == "unlink":
            removed = conn.execute(
                delete(relations).where(
                    l.source_id == x, l.target_id == y, l.kind == "evidence"
                )
            )
            if not removed.rowcount:
                raise HTTPException(409, "关联已变更")
            return advance(conn, before, "解除关联", state.config.files)
        if (x, y) not in duplicate_pairs(conn):
            raise HTTPException(409, "重复提示已变化，请刷新")
        if action.mode in ("once", "both"):
            if any(row.get("cost") is None for row in before["rows"].values()):
                raise HTTPException(422, "请先核对两笔金额")
            if [x, y, "evidence"] not in before["edges"]:
                conn.execute(
                    insert(relations).values(source_id=x, target_id=y, kind="evidence")
                )
            if action.mode == "both":
                conn.execute(
                    insert(relations).values(source_id=x, target_id=y, kind="ignored")
                )
            for key in (x, y):
                conn.execute(
                    update(records)
                    .where(r.id == key)
                    .values(
                        booked=action.mode == "both" or key == action.keep,
                        updated_at=datetime.now(UTC),
                    )
                )
            return advance(
                conn,
                before,
                "同一笔只计一次" if action.mode == "once" else "两笔分别计入",
                state.config.files,
            )
        if action.mode == "ignore":
            conn.execute(
                insert(relations).values(source_id=x, target_id=y, kind="ignored")
            )
            return advance(conn, before, "忽略重复提示", state.config.files)
        keep = before["rows"][action.keep]
        other = before["rows"][action.other]
        if keep.get("area", "life") != other.get("area", "life") or bool(
            keep.get("sensitive")
        ) != bool(other.get("sensitive")):
            raise HTTPException(
                409, "请先核对分区与敏感设置，只有同一范围的记录可以合并"
            )
        if (
            keep.get("partOf")
            or other.get("partOf")
            or conn.scalar(select(r.id).where(r.part_of.in_([x, y])).limit(1))
        ):
            raise HTTPException(409, "记录已有收支明细，请使用同笔只计一次或分别计入")
        merged = keep | {
            "metadata": {**other["metadata"], **keep["metadata"]},
            "tags": list(dict.fromkeys(keep["tags"] + other["tags"])),
        }
        if other.get("context"):
            cards = {}
            facts = []
            for entry in (keep, other):
                ctx = entry.get("context") or {}
                for card in ctx.get("cards", []):
                    if card["id"] in cards and card != cards[card["id"]]:
                        raise HTTPException(409, "档案信息有差异，请核对档案后再合并")
                    cards[card["id"]] = card
                for fact in ctx.get("facts", []):
                    if fact not in facts:
                        facts.append(fact)
            if len(cards) > 100 or len(facts) > 500:
                raise HTTPException(422, "合并后档案或信息过多，请先整理")
            merged["context"] = {"cards": list(cards.values()), "facts": facts}
        if other["text"] and other["text"] != keep["text"]:
            merged["text"] = (
                keep["text"] + "\n\n" + other["title"] + "\n" + other["text"]
            ).strip()
        if len(merged["text"]) > 100000:
            raise HTTPException(422, "合并后正文超长，请先整理正文")
        content(conn, merged)
        # Move the secondary record's evidence links as well as its files.
        current = set(map(tuple, before["edges"]))
        for left, right, kind in before["edges"]:
            if action.other not in (left, right):
                continue
            other_id = left if right == action.other else right
            new_left, new_right = sorted((action.keep, other_id))
            conn.execute(
                delete(relations).where(
                    l.source_id == left, l.target_id == right, l.kind == kind
                )
            )
            if new_left != new_right and (new_left, new_right, kind) not in current:
                conn.execute(
                    insert(relations).values(
                        source_id=new_left, target_id=new_right, kind=kind
                    )
                )
        for index, f in enumerate(other["files"], start=len(keep["files"])):
            conn.execute(
                update(attachments)
                .where(a.id == f["id"])
                .values(record_id=action.keep, position=index)
            )
        conn.execute(
            update(records)
            .where(r.id == action.other)
            .values(
                context={},
                text=other["text"] or "原件已移入合并后的记录",
                deleted_at=datetime.now(UTC),
                updated_at=datetime.now(UTC),
            )
        )
        return advance(conn, before, "合并重复记录", state.config.files)
