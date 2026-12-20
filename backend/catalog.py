"""Shared dossiers and events. Sources live on the entries and travel with their ZIP."""

from collections import defaultdict
from datetime import UTC, date, datetime

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select

from . import access
from .auth import require_user
from .journal import guard
from .models import ID, Card, Changes, Model
from .schema import queue_keys, records
from .service import read_entries, revision, save

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
r, k = records.c, queue_keys.c


def directory(conn):
    index = {}
    links = defaultdict(set)
    events = defaultdict(set)
    query = select(r.id, r.context).where(
        access.visible(),
        r.deleted_at.is_(None),
        r.source != "示例",
        r.id.in_(select(k.record_id).where(k.token.like("card:%"))),
    )
    for key, context in conn.execute(query):
        for card in context.get("cards", []):
            index[card["id"]] = card
            links[card["id"]].add(key)
            if card["kind"] == "事件":
                events[key].add(card["id"])
    return index, links, events


def connected(card, links, events):
    keys = links[card["id"]].copy()
    if card["kind"] != "事件":
        for key in list(keys):
            for event in events[key]:
                keys.update(links[event])
    return keys


def facts(rows, key, at):
    out = []
    for row in rows:
        for f in row.get("context", {}).get("facts", []):
            if key and key != f["card"]:
                continue
            result = {
                **f,
                "record": row["id"],
                "title": row["title"],
                "sourceDate": row["date"],
            }
            result["status"] = (
                "待确认"
                if not f.get("confirmed")
                else "缺少生效日"
                if not f.get("start")
                else "未生效"
                if f["start"] > at
                else "已失效"
                if f.get("end") and f["end"] < at
                else "有效"
            )
            out.append(result)
    for item in out:
        if item["status"] == "有效" and any(
            f["card"] == item["card"]
            and f["field"] == item["field"]
            and f["value"] != item["value"]
            and f["status"] in ("有效", "冲突")
            for f in out
        ):
            item["status"] = "冲突"
    return sorted(out, key=lambda x: x.get("start", ""), reverse=True)


def timeline(conn, card, links, events):
    keys = connected(card, links, events)
    rows = read_entries(
        conn,
        select(records)
        .where(access.visible(), r.id.in_(keys))
        .order_by(r.date.desc(), r.time.desc(), r.id),
    )

    def moment(row):
        return max(
            (
                x.get("date") or row["date"]
                for x in row.get("context", {}).get("cards", [])
                if x["kind"] == "事件"
            ),
            default=row["date"],
        )

    return sorted(rows, key=moment, reverse=True)


@router.get("/catalog")
def catalog(
    request: Request,
    q: str = "",
    key: ID | None = None,
    at: date | None = None,
    page: int = Query(1, ge=1),
):
    with request.app.state.db.begin() as conn:
        cards, links, events = directory(conn)
        result = {"revision": revision(conn)}
        if key:
            if key not in cards:
                raise HTTPException(404, "没有找到可见的档案")
            rows = timeline(conn, cards[key], links, events)
            return result | {
                "card": cards[key],
                "facts": facts(rows, key, (at or date.today()).isoformat()),
                "entries": rows[(page - 1) * 12 : page * 12],
                "total": len(rows),
            }
        items = [
            card | {"count": len(connected(card, links, events))}
            for card in cards.values()
            if any(
                q.strip().casefold() in text.casefold()
                for text in [card["name"], *card["aliases"]]
            )
        ]
        items.sort(key=lambda c: (c["name"], c["id"]))
        return result | {
            "items": items[(page - 1) * 50 : page * 50],
            "total": len(items),
        }


class Rename(Model):
    revision: int
    card: Card


@router.post("/catalog")
def rename(request: Request, change: Rename):
    state = request.app.state
    with state.db.begin() as conn:
        guard(conn, change.revision)
        card = change.card
        keys = set(
            conn.scalars(select(k.record_id).where(k.token == "card:" + card.id))
        )
        # Deleted records have no queue index. Keep their embedded definitions
        # in the same rename transaction so restoring one cannot undo a rename.
        for key, context in conn.execute(
            select(r.id, r.context).where(r.deleted_at.is_not(None))
        ):
            if any(item["id"] == card.id for item in context.get("cards", [])):
                keys.add(key)
        access.allow_ids(conn, keys)
        rows = read_entries(conn, select(records).where(r.id.in_(keys)))
        if not rows:
            raise HTTPException(404, "档案已变更")
        for row in rows:
            context = row["context"]
            for item in context["cards"]:
                if item["id"] == card.id:
                    if item["kind"] != card.kind:
                        raise HTTPException(422, "档案类型不可替换")
                    item.clear()
                    item.update(card.model_dump(mode="json", exclude_none=True))
            row["updatedAt"] = datetime.now(UTC)
    return save(
        state.db,
        state.config.files,
        Changes.model_validate({"entries": rows, "revision": change.revision}),
        {},
    )
