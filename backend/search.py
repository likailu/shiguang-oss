"""Local search projection. It can be rebuilt solely from records and attachments."""

import re

from sqlalchemy import Text, cast, column, delete, func, inspect, select, table, text

from .db import writing
from .schema import attachments, categories, chunks, record_tags, records, scans

docs = table("sg_search", column("record_id"), column("body"))
TEXT_SUFFIXES = (".md", ".txt", ".csv", ".log", ".json")


def prepare_index(db, folder):
    if db.dialect.name != "sqlite":
        return
    with writing(db) as conn:
        if inspect(conn).has_table("sg_search"):
            if any(
                i["name"] == "ix_local_chunks"
                for i in inspect(conn).get_indexes("document_chunks")
            ):
                return
            conn.exec_driver_sql(
                "CREATE INDEX ix_local_chunks ON document_chunks (attachment_id,position)"
            )
            sync_index(conn, None, folder)
            return
        conn.exec_driver_sql(
            "CREATE INDEX IF NOT EXISTS ix_local_chunks ON document_chunks (attachment_id,position)"
        )
        enabled = conn.exec_driver_sql(
            "select sqlite_compileoption_used('ENABLE_FTS5')"
        ).scalar()
        if enabled and tuple(
            map(
                int, conn.exec_driver_sql("select sqlite_version()").scalar().split(".")
            )
        ) >= (3, 34, 0):
            conn.exec_driver_sql(
                "create virtual table sg_search using fts5(record_id UNINDEXED,body,tokenize='trigram')"
            )
        else:
            conn.exec_driver_sql(
                "create table sg_search (record_id text primary key,body text)"
            )
        sync_index(conn, None, folder)


def extract_text(path):
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        return raw.decode("utf-16")
    return raw.decode("utf-8-sig").replace("\x00", " ")


def upgrade_text(conn, folder):
    # Re-read pre-4.1 text projections that only contained the first 128 KiB.
    query = (
        select(attachments.c.record_id, attachments.c.name)
        .join(chunks)
        .where(
            attachments.c.size > 131072,
            chunks.c.engine == "原文",
            chunks.c.corrected.is_(False),
        )
    )
    ids = {
        r.record_id
        for r in conn.execute(query)
        if r.name.lower().endswith(TEXT_SUFFIXES)
    }
    if ids:
        sync_index(conn, list(ids), folder)


def snippets(conn, rows, terms):
    found, hits = {}, {}
    if not terms or not rows:
        return found, hits
    a = attachments.c

    def excerpt(body):
        lower = body.lower()
        at = next((lower.index(t) for t in terms if t in lower), None)
        if at is None:
            return ""
        return ("…" if at > 16 else "") + " ".join(
            body[max(at - 16, 0) : at + 80].split()
        )

    query = (
        select(a.record_id, a.id, a.name, chunks.c.position, chunks.c.text)
        .join_from(attachments, chunks)
        .where(a.record_id.in_([r["id"] for r in rows]))
        .order_by(a.position, chunks.c.position)
    )
    best = {}
    for rid, key, name, pos, body in conn.execute(query):
        lower = body.lower()
        score = (
            sum(t in lower for t in terms),
            sum(len(t) for t in terms if t in lower),
        )
        if score <= best.get(rid, (0, 0)):
            continue
        best[rid] = score
        part = excerpt(body)
        if part:
            found[rid] = name + " · " + part
            hits[rid] = {"field": "附件原文", "file": key, "page": pos + 1}
    for row in rows:
        rid = row["id"]
        if rid in hits:
            continue
        files = [f for f in row["files"] if excerpt(f["name"])]
        if files:
            found[rid] = "附件名 · " + files[0]["name"]
            hits[rid] = {"field": "附件名", "file": files[0]["id"], "page": 1}
            continue
        fields = [
            ("标题", row["title"]),
            ("正文", row["text"]),
            ("标签", " ".join(row["tags"])),
            *((k, k + " " + v) for k, v in row["metadata"].items()),
            ("日期", row["date"]),
            ("金额", str(row["cost"]) if row["cost"] is not None else ""),
            ("里程", str(row["km"]) if row["km"] is not None else ""),
        ]
        for field, body in fields:
            piece = excerpt(body)
            if piece:
                hits[rid] = {"field": field}
                found[rid] = field + " · " + piece
                break
        if rid not in hits:
            hits[rid] = {"field": "分类"}
    return found, hits


def projection(e, cats, cached):
    parts = [
        e["title"],
        e["text"],
        e["date"],
        cats.get(e["categoryId"], ""),
        *e["tags"],
        *e["metadata"].keys(),
        *e["metadata"].values(),
    ]
    context = e.get("context", {})
    for card in context.get("cards", []):
        parts.extend([card["name"], *card.get("aliases", [])])
    for fact in context.get("facts", []):
        parts.extend([fact["field"], fact["value"]])
    for k in ("cost", "km"):
        if e[k] is not None:
            parts.append(str(e[k]).removesuffix(".0"))
    for f in e["files"]:
        parts.append(f["name"])
        parts.extend(cached.get(f["id"], []))
    return " ".join(parts).lower()


def sync_index(conn, ids, folder):
    if ids == []:
        return
    from .service import read_entries

    query = select(records).where(records.c.deleted_at.is_(None))
    remove = delete(docs)
    if ids is not None:
        query = query.where(records.c.id.in_(ids))
        remove = remove.where(docs.c.record_id.in_(ids))
    conn.execute(remove)
    cats = dict(conn.execute(select(categories.c.id, categories.c.name)).all())
    keys = select(attachments.c.id, attachments.c.object_key)
    if ids is not None:
        keys = keys.where(attachments.c.record_id.in_(ids))
    files = dict(conn.execute(keys).all())
    cache = (
        select(
            chunks.c.attachment_id, chunks.c.text, chunks.c.engine, chunks.c.corrected
        )
        .join_from(chunks, attachments)
        .order_by(chunks.c.position)
    )
    if ids is not None:
        cache = cache.where(attachments.c.record_id.in_(ids))
    cached = {}
    outdated = set()
    for ident, body, engine, corrected in conn.execute(cache):
        if engine == "原文" and not corrected:
            outdated.add(ident)
        cached.setdefault(ident, []).append(body)
    rows = []
    new_chunks = []
    for e in read_entries(conn, query):
        for f in e["files"]:
            fid = f["id"]
            if f["name"].lower().endswith(TEXT_SUFFIXES) and (
                fid not in cached or fid in outdated
            ):
                try:
                    body = extract_text(folder / files[fid])
                except (OSError, UnicodeError):
                    conn.execute(
                        scans.update()
                        .where(scans.c.file_id == fid)
                        .values(status="failed", note="无法读取文本，请检查原件及编码")
                    )
                    continue
                if fid in outdated:
                    conn.execute(
                        chunks.update()
                        .where(chunks.c.attachment_id == fid, chunks.c.position == 0)
                        .values(text=body, engine="文本全文")
                    )
                elif body:
                    new_chunks.append(
                        {
                            "attachment_id": fid,
                            "position": 0,
                            "text": body,
                            "engine": "文本全文",
                        }
                    )
                cached[fid] = [body]
        if len(new_chunks) >= 100:
            conn.execute(chunks.insert(), new_chunks)
            new_chunks = []
        rows.append({"record_id": e["id"], "body": projection(e, cats, cached)})
        if len(rows) >= 300:
            conn.execute(docs.insert(), rows)
            rows = []
    if rows:
        conn.execute(docs.insert(), rows)
    if new_chunks:
        conn.execute(chunks.insert(), new_chunks)
    from .queue_index import refresh

    refresh(conn, ids)


def joined(table, field):
    return (
        select(func.aggregate_strings(field, " "))
        .where(table.c.record_id == records.c.id)
        .correlate(records)
        .scalar_subquery()
    )


def indexed(conn, query):
    if conn.dialect.name == "sqlite":
        fts = conn.scalar(text("select sql from sqlite_master where name='sg_search'"))
        return (
            query.join(docs, docs.c.record_id == records.c.id),
            docs.c.body,
            "fts5" in (fts or ""),
        )
    c = records.c
    fields = func.concat_ws(
        " ",
        c.title,
        c.text,
        c.date,
        categories.c.name,
        joined(record_tags, record_tags.c.tag),
        func.trim_scale(c.cost),
        func.trim_scale(c.km),
        cast(c.metadata, Text),
        joined(attachments, attachments.c.name),
    )
    return (
        query.join(categories, categories.c.id == c.category_id),
        func.lower(fields),
        False,
    )


def match(query, body, terms, fts):
    # Literal phrases only. Short Chinese tokens use substring matching.
    for token in terms:
        if fts and len(token) >= 3:
            query = query.where(body.op("MATCH")('"' + token.replace('"', '""') + '"'))
        else:
            query = query.where(body.contains(token, autoescape=True))
    return query


def variations(q):
    clean = re.sub(
        r"帮我|找一下|查一下|上次|最近|多少[钱元]?|花了|的|[？?，。！\s]", "", q.lower()
    )
    groups = [
        ("维修", "修理", "修好", "修了", "修"),
        ("购买", "买了", "买"),
        ("保修", "质保"),
        ("清洗", "清洁", "洗"),
        ("跑步", "晨跑", "夜跑"),
        ("票据", "发票"),
        ("酒店", "民宿"),
        ("打车", "出租车", "网约车"),
    ]
    for group in groups:
        verb = next((v for v in group if v in clean), None)
        if verb:
            obj = clean.replace(verb, "", 1)
            return ([obj] if obj else []), list(group)
    if len(clean) >= 3 and re.fullmatch(r"[\u4e00-\u9fff]+", clean):
        # Retain substantial chunks, avoiding spurious single-character matches.
        return [clean[i : i + 2] for i in range(0, min(len(clean) - 1, 12), 2)] + (
            [clean[-2:]] if len(clean) % 2 else []
        ), []
    return ([clean] if clean and clean != q else []), []
