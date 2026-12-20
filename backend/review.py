"""Candidate facts are shown separately from the accounting fields."""

import itertools
import re
from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import or_, select, update

from . import access
from .auth import require_user
from .db import writing
from .schema import attachments, chunks, records, relations, scans, settings
from .search import indexed, match, sync_index
from .service import revision

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
a, c, r, s, l = attachments.c, chunks.c, records.c, scans.c, relations.c
order_pattern = re.compile(
    r"(?:商户订单号|订单(?:编号|号码|号)?|交易(?:流水号|编号|单号|号)|流水号|单号|order(?:\s*id)?)\s*[：:#]?\s*([a-zA-Z0-9][a-zA-Z0-9_-]{3,79})",
    re.IGNORECASE,
)
amount_pattern = re.compile(
    r"(原报价|报价|预估|预计|估价|实付(?:金额)?|实际支付|实际付款|付款金额|支付金额|支付成功|已支付|已付款|退款(?:金额|成功)?|已退回|退回|收入|收款金额|到账金额|转账(?:金额)?|合计|总计|金额|[¥￥])\s*[：:]?\s*[-−+]?\s*[¥￥]?\s*[-−+]?\s*([0-9]{1,12}(?:[,，][0-9]{3})*(?:\.[0-9]{1,2})?)(?![\d.])"
)


def extract(text):
    result = {}
    order = order_pattern.search(text)
    if order:
        result["order"] = order[1]
    merchant = re.search(
        r"(?:商户名称|商家名称|商家|商户|店铺|收款方|对方户名|收款人|门店|店名)[ \t]*[：:]?\s*([^\n，,；;]{1,60})",
        text,
    )
    if merchant:
        result["merchant"] = re.split(
            r"\s+(?=订单|日期|原报价|报价|实付|交易|支付|金额|退款)", merchant[1]
        )[0].strip()
    when = re.search(r"(20\d\d)[年./-](\d{1,2})[月./-](\d{1,2})", text)
    if when:
        try:
            result["date"] = date(*map(int, when.groups())).isoformat()
        except ValueError:
            pass
    amounts = []
    for key, value in amount_pattern.findall(text):
        amount = float(value.replace(",", "").replace("，", ""))
        if amount > 999999999999:
            continue
        if re.search("报价|估|预计", key):
            result["quote"] = amount
            continue
        flow = (
            "refund"
            if re.search("退款|退回", key)
            else "income"
            if re.search("收入|收款|到账", key)
            else "transfer"
            if "转账" in key
            else "expense"
            if re.search("付|支付", key)
            else "pending"
        )
        if re.search(r"支付失败|交易失败|未支付|已取消|未付款", text):
            flow = "pending"
        item = {"amount": amount, "flow": flow, "label": key}
        if flow == "refund" or not any(
            x["amount"] == amount and x["flow"] == flow for x in amounts
        ):
            amounts.append(item)
    if amounts:
        result["amounts"] = sorted(amounts, key=lambda x: x["flow"] == "pending")[:12]
    return result


def transactions(text):
    orders = list(order_pattern.finditer(text))
    if len(orders) < 2:
        item = extract(text)
        return [item] if item else []
    # Keep nearby merchant, date and amount with their own order, even for a single-line receipt.
    starts = [0]
    for i, order in enumerate(orders[1:]):
        line = text.rfind("\n", orders[i].end(), order.start())
        starts.append(line + 1 if line >= 0 else order.start())
    starts.append(len(text))
    return [extract(text[start:end]) for start, end in itertools.pairwise(starts)]


def summary(row):
    return {
        "id": row.id,
        "title": row.title,
        "date": row.date.isoformat(),
        "cost": float(row.cost) if row.cost is not None else None,
        "flow": row.flow,
        "booked": row.booked,
    }


class Check(BaseModel):
    hashes: list[str] = Field(default_factory=list, max_length=2000)
    exclude: str = ""
    text: str = Field(default="", max_length=105000)
    order: str = Field(default="", max_length=255)


def similar(conn, exclude, order, hashes):
    eligible = select(records).where(
        r.id != exclude, r.source != "示例", access.visible(), r.deleted_at.is_(None)
    )
    matches = {}
    if hashes:
        query = (
            eligible.join(attachments, r.id == a.record_id)
            .add_columns(a.digest)
            .where(a.digest.in_(hashes), a.digest != "")
        )
        for row in conn.execute(query):
            matches[row.digest] = summary(row) | {
                "reason": "原件完全相同",
                "digest": row.digest,
            }
    if order and len(order) >= 4:
        base, body, fts = indexed(conn, eligible)
        query = match(base, body, [order.lower()], fts)
        # The same amount or a substring of a longer order number is insufficient.
        if conn.dialect.name == "sqlite":
            query = query.where(
                body.regexp_match(
                    r"(?<![a-z0-9_-])" + re.escape(order.lower()) + r"(?![a-z0-9_-])"
                )
            )
        for row in conn.execute(query.limit(8)):
            if not any(x["id"] == row.id for x in matches.values()):
                matches[row.id] = summary(row) | {"reason": "相同单号 " + order}
    return list(matches.values())


@router.post("/duplicates")
def duplicates(request: Request, body: Check):
    order = body.order.strip() or extract(body.text).get("order", "")
    with request.app.state.db.begin() as conn:
        return similar(conn, body.exclude, order, body.hashes)


@router.get("/review/{key}")
def review(key: str, request: Request):
    with request.app.state.db.begin() as conn:
        row = conn.execute(
            select(records).where(r.id == key, access.visible(), r.deleted_at.is_(None))
        ).first()
        if not row:
            raise HTTPException(404, "记录已移除")
        out = []
        jobs = conn.execute(
            select(scans, a.digest, a.name)
            .join(attachments, a.id == s.file_id)
            .where(a.record_id == key)
            .order_by(a.position)
        ).all()
        pending = any(j.status in ("queued", "running") for j in jobs)
        for job in jobs:
            if job.ignored or job.status in ("queued", "running", "idle"):
                continue
            pages = conn.execute(
                select(chunks)
                .where(c.attachment_id == job.file_id, c.reviewed.is_(False))
                .order_by(c.position)
            )
            for page in pages:
                items = transactions(page.text)
                for part, item in enumerate(items):
                    if part in page.decisions:
                        continue
                    candidates = similar(
                        conn,
                        key,
                        item.get("order"),
                        [job.digest] if job.digest and len(items) == 1 else [],
                    )
                    out.append(
                        {
                            **item,
                            "file": job.file_id,
                            "name": job.name,
                            "page": page.position + 1,
                            "part": part,
                            "parts": len(items),
                            "token": job.token,
                            "matches": candidates,
                        }
                    )
                    if len(out) >= 20:
                        break
                if len(out) >= 20:
                    break
            if len(out) >= 20:
                break
        other = (
            select(records)
            .join(
                relations,
                or_(
                    (l.source_id == key) & (l.target_id == r.id),
                    (l.target_id == key) & (l.source_id == r.id),
                ),
            )
            .where(access.visible(), r.deleted_at.is_(None), l.kind == "evidence")
        )
        return {
            "pending": pending,
            "items": out,
            "links": [summary(x) for x in conn.execute(other)],
            "revision": revision(conn),
        }


@router.post("/rebuild")
def rebuild(request: Request):
    state = request.app.state
    with writing(state.db) as conn:
        sync_index(conn, None, state.config.files)
        conn.execute(update(settings).values(revision=settings.c.revision + 1))
        return {"revision": revision(conn)}
