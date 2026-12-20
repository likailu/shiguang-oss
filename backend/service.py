"""Persist the existing v1 client format without storing opaque snapshots."""

import logging
from datetime import UTC, datetime
from hashlib import sha256
from uuid import uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert

from . import access
from .db import writing
from .models import Changes, Snapshot
from .schema import (
    attachments,
    categories,
    chunks,
    conversations,
    messages,
    record_tags,
    records,
    relations,
    scans,
    settings,
    tags,
)

log = logging.getLogger(__name__)


def iso(dt):
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.isoformat(timespec="milliseconds").replace("+00:00", "Z")


def revision(conn):
    return conn.scalar(select(settings.c.revision).with_for_update(read=True))


def read_entries(conn, query):
    result = {}
    for r in conn.execute(query):
        e = {
            "id": r.id,
            "title": r.title,
            "text": r.text,
            "categoryId": r.category_id,
            "date": r.date.isoformat(),
            "time": r.time.strftime("%H:%M"),
            "createdAt": iso(r.created_at),
            "updatedAt": iso(r.updated_at),
            "metadata": r.metadata,
            "favorite": r.favorite,
            "cost": float(r.cost) if r.cost is not None else None,
            "km": float(r.km) if r.km is not None else None,
            "source": r.source,
            "files": [],
            "tags": [],
        }
        if r.sensitive:
            e["sensitive"] = True
        if r.area != "life":
            e["area"] = r.area
        if r.context:
            e["context"] = r.context
        if not r.booked:
            e["booked"] = False
        if r.organized:
            e["organized"] = True
        if r.later:
            e["later"] = r.later.isoformat()
        if r.part_of:
            e["partOf"] = r.part_of
        if r.flow != "expense":
            e["flow"] = r.flow
        if r.deleted_at:
            e["deletedAt"] = iso(r.deleted_at)
        if r.icon:
            e["icon"] = r.icon
        result[r.id] = e
    if not result:
        return []
    for table, field in [(record_tags, "tags"), (attachments, "files")]:
        query = select(table).order_by(table.c.position)
        if len(result) <= 500:
            query = query.where(table.c.record_id.in_(result.keys()))
        for r in conn.execute(query):
            if r.record_id in result:
                result[r.record_id][field].append(
                    r.tag
                    if field == "tags"
                    else {"id": r.id, "name": r.name, "type": r.type, "size": r.size}
                )
    return list(result.values())


def read_chats(conn, limit=None, offset=0):
    query = (
        select(conversations)
        .where(access.visible(conversations))
        .order_by(conversations.c.position)
        .offset(offset)
    )
    if limit:
        query = query.limit(limit)
    chats = {
        r.id: {
            "id": r.id,
            "sample": r.sample,
            "questions": [],
            **({"area": r.area} if r.area != "all" else {}),
            **({"sensitive": True} if r.sensitive else {}),
        }
        for r in conn.execute(query)
    }
    if chats:
        msg = select(messages).order_by(messages.c.position)
        if chats:
            msg = msg.where(messages.c.conversation_id.in_(chats.keys()))
        for r in conn.execute(msg):
            chats[r.conversation_id]["questions"].append(
                {"text": r.content, "at": iso(r.at)}
            )
    return list(chats.values())


def counts(conn):
    c = records.c
    active = c.deleted_at.is_(None) & access.visible()
    grouped = dict(
        conn.execute(
            select(c.category_id, func.count()).where(active).group_by(c.category_id)
        ).all()
    )
    return {
        "total": sum(grouped.values()),
        "categories": grouped,
        "samples": conn.scalar(
            select(func.count()).select_from(records).where(active, c.source == "示例")
        ),
        "trash": conn.scalar(
            select(func.count())
            .select_from(records)
            .where(access.visible(), c.deleted_at.is_not(None))
        ),
        "chats": conn.scalar(
            select(func.count())
            .select_from(conversations)
            .where(access.visible(conversations))
        ),
    }


def snapshot(conn, brief=False, include_trash=False):
    state = conn.execute(select(settings).with_for_update(read=True)).one()
    if state.revision == 0:
        return None
    cats = [
        {
            "id": r.id,
            "name": r.name,
            "icon": r.icon,
            "color": r.color,
            "dark": r.dark,
            "fields": r.fields,
        }
        for r in conn.execute(select(categories).order_by(categories.c.position))
    ]
    c = records.c
    query = (
        select(records)
        .where(access.visible())
        .order_by(c.date.desc(), c.time.desc(), c.created_at.desc(), c.id)
    )
    if not include_trash:
        query = query.where(c.deleted_at.is_(None))
    if brief:
        query = query.limit(5)
    result = {
        "version": 1,
        "revision": state.revision,
        "prefs": state.prefs,
        "categories": cats,
        "tags": access.allowed_tags(conn),
        "chats": read_chats(conn, 5 if brief else None),
        "entries": read_entries(conn, query),
    }
    limited = access.limited(conn)
    if limited:
        result["prefs"] = {
            k: v for k, v in state.prefs.items() if k not in ("templates", "queries")
        }
    if brief:
        result["access"] = {
            "unlocked": access.view.get().unlocked,
            "area": access.view.get().area,
            "limited": limited,
            "protected": access.private_exists(conn),
        }
        result["counts"] = counts(conn)
    return result


def upsert(conn, table, rows, key="id"):
    if not rows:
        return
    stmt = sqlite_insert(table) if conn.dialect.name == "sqlite" else pg_insert(table)
    conn.execute(
        stmt.on_conflict_do_update(
            index_elements=[table.c[key]],
            set_={
                col.name: stmt.excluded[col.name] for col in table.c if col.name != key
            },
        ),
        rows,
    )


def replace_lists(conn, change):
    if change.categories is not None:
        # SQLite checks UNIQUE immediately. Reinsert the list to allow name swaps.
        # Record/category references are deferred until commit in both databases.
        remove = delete(categories)
        if conn.dialect.name != "sqlite":
            remove = remove.where(
                categories.c.id.not_in([c.id for c in change.categories])
            )
        conn.execute(remove)
        upsert(
            conn,
            categories,
            [
                dict(position=i, **c.model_dump())
                for i, c in enumerate(change.categories)
            ],
        )
    if change.tags is not None:
        conn.execute(delete(tags).where(tags.c.name.not_in(change.tags)))
        upsert(
            conn,
            tags,
            [{"position": i, "name": name} for i, name in enumerate(change.tags)],
            "name",
        )
    if change.removeChat:
        conn.execute(
            delete(conversations).where(conversations.c.id == change.removeChat)
        )
    if change.ask:
        q = change.ask
        pos = (conn.scalar(select(func.min(conversations.c.position))) or 0) - 1
        upsert(
            conn,
            conversations,
            [
                {
                    "id": q.id,
                    "sample": False,
                    "position": pos,
                    "area": access.view.get().area,
                    "sensitive": access.view.get().unlocked,
                }
            ],
        )
        index = conn.scalar(
            select(func.count())
            .select_from(messages)
            .where(messages.c.conversation_id == q.id)
        )
        conn.execute(
            messages.insert().values(
                conversation_id=q.id,
                position=index,
                role="user",
                content=q.text,
                at=q.at,
            )
        )
    if change.chats is not None:
        conn.execute(
            delete(conversations).where(
                conversations.c.id.not_in([c.id for c in change.chats])
            )
        )
        upsert(
            conn,
            conversations,
            [
                {
                    "position": i,
                    "id": c.id,
                    "sample": c.sample,
                    "area": c.area,
                    "sensitive": c.sensitive,
                }
                for i, c in enumerate(change.chats)
            ],
        )
        conn.execute(delete(messages))
        rows = [
            {
                "conversation_id": c.id,
                "position": i,
                "role": "user",
                "content": q.text,
                "at": q.at,
            }
            for c in change.chats
            for i, q in enumerate(c.questions)
        ]
        if rows:
            conn.execute(messages.insert(), rows)


def write_file(folder, upload, size, created):
    if upload.size != size:
        raise HTTPException(422, "附件大小与声明不一致")
    path = folder / uuid4().hex
    with path.open("xb") as out, upload.file as source:
        created.append(path)
        digest = sha256()
        remaining = size
        while chunk := source.read(1024 * 1024):
            remaining -= len(chunk)
            if remaining < 0:
                raise HTTPException(422, "附件大小不正确")
            digest.update(chunk)
            out.write(chunk)
        if remaining:
            raise HTTPException(422, "附件不完整")
        out.flush()
        import os

        os.fsync(out.fileno())
    return path.name, digest.hexdigest()


def save_entries(conn, folder, change, uploads, created, removed):
    full = isinstance(change, Snapshot)
    ids = [e.id for e in change.entries]
    c = records.c
    if not full:
        now = datetime.now(UTC)
        for keys, deleted in [(change.delete, False), (change.restore, True)]:
            if not keys:
                continue
            active = c.deleted_at.is_(None)
            result = conn.execute(
                update(records)
                .where(c.id.in_(keys), ~active if deleted else active)
                .values(deleted_at=None if deleted else now, updated_at=now)
            )
            if result.rowcount != len(keys):
                raise HTTPException(409, "记录状态已改变，请刷新")
        if change.favorite:
            result = conn.execute(
                update(records)
                .where(c.id == change.favorite, c.deleted_at.is_(None))
                .values(favorite=~c.favorite, updated_at=now)
            )
            if not result.rowcount:
                raise HTTPException(404, "记录不存在")
        if change.purge:
            total = conn.scalar(
                select(func.count())
                .select_from(records)
                .where(c.id.in_(change.purge), c.deleted_at.is_not(None))
            )
            if total != len(change.purge):
                raise HTTPException(422, "只能彻底删除回收站中的记录")
        if ids:
            deleted = set(
                conn.scalars(
                    select(c.id).where(c.id.in_(ids), c.deleted_at.is_not(None))
                )
            )
            if deleted != {e.id for e in change.entries if e.deletedAt}:
                raise HTTPException(409, "请先从回收站恢复记录")
    affected = ids + change.purge
    if not affected and not full:
        if uploads:
            raise HTTPException(422, "存在未引用的附件")
        return
    touched = True if full else attachments.c.record_id.in_(affected)
    previous = {r.id: r for r in conn.execute(select(attachments).where(touched))}
    if full:
        conn.execute(delete(records).where(records.c.id.not_in(ids)))
    elif change.purge:
        conn.execute(delete(records).where(records.c.id.in_(change.purge)))
    upsert(
        conn,
        records,
        [
            {
                "id": e.id,
                "category_id": e.categoryId,
                "title": e.title,
                "text": e.text,
                "date": e.date,
                "time": e.time,
                "created_at": e.createdAt,
                "updated_at": e.updatedAt,
                "cost": e.cost,
                "sensitive": e.sensitive,
                "area": e.area,
                "context": e.context.model_dump(mode="json", exclude_none=True)
                if e.context
                else {},
                "booked": e.booked,
                "organized": e.organized,
                "later": e.later,
                "part_of": e.partOf,
                "flow": e.flow,
                "deleted_at": e.deletedAt,
                "km": e.km,
                "metadata": e.metadata,
                "favorite": e.favorite,
                "source": e.source,
                "icon": e.icon,
            }
            for e in change.entries
        ],
    )
    conn.execute(
        delete(record_tags).where(True if full else record_tags.c.record_id.in_(ids))
    )
    linked = [
        {"record_id": e.id, "tag": t, "position": i}
        for e in change.entries
        for i, t in enumerate(e.tags)
    ]
    if linked:
        conn.execute(record_tags.insert(), linked)
    fresh = []
    kept = []
    for e in change.entries:
        for i, f in enumerate(e.files):
            prior = previous.get(f.id)
            upload = uploads.pop(f.id, None)
            if upload is not None:
                if not full and prior:
                    raise HTTPException(422, "已有附件不能被覆盖")
                key, digest = write_file(folder, upload, f.size, created)
                fresh.append(
                    dict(
                        record_id=e.id,
                        position=i,
                        object_key=key,
                        digest=digest,
                        **f.model_dump(),
                    )
                )
            elif (
                not full
                and prior
                and prior.record_id == e.id
                and (f.name, f.type, f.size) == (prior.name, prior.type, prior.size)
            ):
                kept.append(f.id)
                if prior.position != i:
                    conn.execute(
                        update(attachments)
                        .where(attachments.c.id == f.id)
                        .values(position=i)
                    )
            else:
                raise HTTPException(422, "缺少附件或附件信息不匹配")
    if uploads:
        raise HTTPException(422, "存在未引用的附件")
    keep = set(kept)
    removed.extend(folder / r.object_key for r in previous.values() if r.id not in keep)
    conn.execute(delete(attachments).where(touched, attachments.c.id.not_in(kept)))
    if fresh:
        conn.execute(attachments.insert(), fresh)
    if conn.dialect.name == "sqlite":
        from .scans import register

        register(conn, folder, fresh, change, full)


def cleanup(paths):
    for path in paths:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            log.warning("无法清理未引用的附件 %s", path.name)


def save(db, folder, change: Changes, uploads):
    # Serialize mutations and check the revision before replacing any user data.
    created, removed = [], []
    try:
        with writing(db) as conn:
            rev = conn.scalar(select(settings.c.revision).with_for_update())
            if change.revision != rev:
                raise HTTPException(409, "数据已更新，请重新加载")
            if rev == 0 and not isinstance(change, Snapshot):
                raise HTTPException(409, "请先初始化数据空间")
            from . import journal

            changed_scope = access.protect_write(conn, change)
            prior = journal.begin(conn, change, changed_scope)
            if isinstance(change, Snapshot):
                conn.execute(delete(relations))
            if decision := change.reviewed:
                ok = conn.scalar(
                    select(scans.c.file_id)
                    .select_from(scans)
                    .join(attachments, scans.c.file_id == attachments.c.id)
                    .join(records, attachments.c.record_id == records.c.id)
                    .where(
                        scans.c.file_id == decision.file,
                        scans.c.token == decision.token,
                        scans.c.status.in_(["partial", "done"]),
                        attachments.c.record_id == decision.record,
                        records.c.deleted_at.is_(None),
                    )
                )
                if not ok:
                    raise HTTPException(409, "原件状态已变化，请刷新")
                from .review import transactions

                page = conn.execute(
                    select(chunks).where(
                        chunks.c.attachment_id == decision.file,
                        chunks.c.position == decision.page - 1,
                    )
                ).first()
                if not page or page.reviewed or decision.part in page.decisions:
                    raise HTTPException(409, "该笔已经处理")
                count = len(transactions(page.text))
                if decision.part >= count:
                    raise HTTPException(422, "该笔交易不存在")
                chosen = [*page.decisions, decision.part]
                conn.execute(
                    update(chunks)
                    .where(chunks.c.id == page.id)
                    .values(decisions=chosen, reviewed=len(chosen) == count)
                )
            replace_lists(conn, change)
            save_entries(conn, folder, change, uploads, created, removed)
            if (
                changed_scope
                or isinstance(change, Snapshot)
                or any(e.partOf for e in change.entries)
            ):
                access.inherit_protection(conn, changed_scope)
            if isinstance(change, Snapshot) and change.ignoredPairs:
                conn.execute(
                    relations.insert(),
                    [
                        {"source_id": x, "target_id": y, "kind": "ignored"}
                        for x, y in change.ignoredPairs
                    ],
                )
            if change.links:
                stmt = (
                    sqlite_insert(relations)
                    if conn.dialect.name == "sqlite"
                    else pg_insert(relations)
                )
                for left, right in change.links:
                    if left == right:
                        raise HTTPException(422, "不能关联自身")
                    if not isinstance(change, Snapshot):
                        n = conn.scalar(
                            select(func.count())
                            .select_from(records)
                            .where(
                                records.c.id.in_([left, right]),
                                records.c.deleted_at.is_(None),
                                records.c.source != "示例",
                            )
                        )
                        if n != 2:
                            raise HTTPException(409, "关联目标已变化")
                    x, y = sorted((left, right))
                    conn.execute(
                        stmt.values(
                            source_id=x, target_id=y, kind="evidence"
                        ).on_conflict_do_nothing()
                    )
            if conn.dialect.name == "sqlite":
                from .search import sync_index

                ids = (
                    None
                    if isinstance(change, Snapshot) or change.categories is not None
                    else [e.id for e in change.entries]
                    + change.purge
                    + change.delete
                    + change.restore
                    + ([change.reviewed.record] if change.reviewed else [])
                )
                sync_index(conn, ids, folder)
            journal.record(conn, prior, rev + 1, journal.label(change))
            values = {"revision": rev + 1}
            if change.prefs:
                values["prefs"] = change.prefs.model_dump(exclude_none=True)
            conn.execute(update(settings).values(**values))
    except Exception:
        cleanup(created)
        raise
    cleanup(removed)
    return {"revision": rev + 1}
