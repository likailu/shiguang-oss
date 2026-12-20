"""Indexes derived entirely from local records and recognized text."""

from sqlalchemy import delete, select

from .schema import attachments, chunks, queue_keys, records, scans


def refresh(conn, ids):
    from .review import order_pattern, transactions

    q = queue_keys.c
    r, a, p, s = records.c, attachments.c, chunks.c, scans.c
    remove = delete(queue_keys)
    rows = select(r.id, r.text, r.metadata, r.context).where(
        r.deleted_at.is_(None), r.source != "示例"
    )
    if ids is not None:
        remove = remove.where(q.record_id.in_(ids))
        rows = rows.where(r.id.in_(ids))
    conn.execute(remove)
    flags = set()

    def orders(key, text):
        for hit in order_pattern.finditer(text):
            flags.add(("order:" + hit[1].upper(), key))

    for key, text, metadata, context in conn.execute(rows):
        for card in context.get("cards", []):
            flags.add(("card:" + card["id"], key))
        flags.add(("indexed", key))
        orders(key, text)
        number = metadata.get("订单号", "").strip()
        if len(number) >= 4:
            flags.add(("order:" + number.upper(), key))
    files = select(a.id, a.record_id, a.digest).where(
        a.record_id.in_(rows.with_only_columns(r.id))
    )
    for _, key, digest in conn.execute(files):
        if digest:
            flags.add(("file:" + digest, key))
    pages = (
        select(a.record_id, p.text, p.reviewed, p.decisions, s.ignored)
        .select_from(chunks)
        .join(attachments, p.attachment_id == a.id)
        .join(scans, s.file_id == a.id)
        .where(a.record_id.in_(rows.with_only_columns(r.id)))
    )
    for key, text, reviewed, decisions, ignored in conn.execute(pages):
        orders(key, text)
        if (
            not ignored
            and not reviewed
            and ("review", key) not in flags
            and any(i not in decisions for i, _ in enumerate(transactions(text)))
        ):
            flags.add(("review", key))
    if flags:
        conn.execute(
            queue_keys.insert(),
            [{"record_id": key, "token": token} for token, key in flags],
        )


def initialize(conn):
    q, r = queue_keys.c, records.c
    missing = select(r.id).where(
        r.deleted_at.is_(None),
        r.source != "示例",
        ~r.id.in_(select(q.record_id).where(q.token == "indexed")),
    )
    if conn.scalar(select(missing.exists())):
        refresh(conn, None)
