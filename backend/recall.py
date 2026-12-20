"""Local, source-linked answers over explicitly associated records."""

import re
from datetime import date, timedelta

from fastapi import APIRouter, Depends, Request
from pydantic import Field
from sqlalchemy import select

from .auth import require_user
from .catalog import directory, facts, timeline
from .models import Model
from .schema import attachments, chunks
from .service import revision

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])


class Prompt(Model):
    text: str = Field(max_length=5000)
    history: list[str] = Field(default_factory=list, max_length=12)
    at: date
    start: date | None = None
    end: date | None = None


FOLLOW = re.compile(
    r"^(?:寄|今年|总共|一共|累计|合计|净支出|退款|那|这|有|还|上次|联系|电话|他|她|它|谁|质保|保修|地址|报价|实付|看|上个月|去年|现在)"
)
FIELD = re.compile("收货地址|地址|电话|联系(?:方式)?|型号|保修|质保|有效期|邮箱|序列号")
MOBILE = re.compile(r"(?<!\d)1[3-9]\d[ -]?\d{4}[ -]?\d{4}(?!\d)")
PERSON = re.compile(r"[\u4e00-\u9fff](?:师傅|老师|经理|医生|先生|女士)")
QUOTE = re.compile(r"(?:报价|预估|估价)\s*[:：]?\s*[¥￥]?\s*(\d+(?:\.\d{1,2})?)")


def choose(cards, text):
    hits = []
    for card in cards.values():
        for name in [card["name"], *card.get("aliases", [])]:
            if name.lower() in text.lower():
                hits.append((len(name), card))
    longest = max((length for length, _ in hits), default=0)
    return list({c["id"]: c for length, c in hits if length == longest}.values())


def locate(text, cards, history):
    matches = choose(cards, text)
    if matches or not FOLLOW.search(text):
        return matches
    for prior in reversed(history):
        matches = choose(cards, prior)
        if matches:
            return matches
        if not FOLLOW.search(prior):
            break
    return []


def sources(conn, rows):
    a, p = attachments.c, chunks.c
    for row in rows:
        yield (
            row["id"],
            "\n".join([row["title"], row["text"], *row["metadata"].values()]),
            None,
            None,
        )
    query = (
        select(a.record_id, a.id, p.position, p.text)
        .join_from(attachments, chunks)
        .where(a.record_id.in_([x["id"] for x in rows]))
        .order_by(a.position, p.position)
    )
    for key, fid, page, text in conn.execute(query):
        yield key, text, fid, page + 1


def amount(value):
    return "¥" + format(value / 100, ",.2f").removesuffix(".00")


def bounds(ask, text):
    # Browser requests include the range already used by the records view.
    if ask.start and ask.end:
        return ask.start.isoformat(), ask.end.isoformat()
    today = ask.at
    if "去年" in text:
        return f"{today.year - 1}-01-01", f"{today.year - 1}-12-31"
    if "今年" in text:
        return f"{today.year}-01-01", today.isoformat()
    if re.search("上个?月", text):
        last = today.replace(day=1) - timedelta(days=1)
        return last.replace(day=1).isoformat(), last.isoformat()
    if re.search("本月|这个月", text):
        return today.replace(day=1).isoformat(), today.isoformat()
    return "", ""


def order_address(rows, start, end):
    orders = []
    for row in rows:
        if start and not start <= row["date"] <= end:
            continue
        fields = row["metadata"]
        if not (
            "订单号" in fields
            or re.search(
                "订单|购买|下单|收货地址|发货到|寄到", row["title"] + row["text"]
            )
        ):
            continue
        value = (
            fields.get("收货地址") or fields.get("配送地址") or fields.get("寄送地址")
        )
        if not value:
            match = re.search(
                r"(?:收货地址|配送地址|寄送地址|发货到|寄到|寄往|送到)\s*[：:]?\s*([^\n。；;！？?]{1,120})",
                row["text"],
            )
            if match and not re.match("哪|什么|何处", match[1]):
                value = match[1].strip()
        orders.append((row, value))
    return orders


def event_scope(rows, card, cards, events, trigger, text, start, end, at):
    latest = None
    count = None
    repair = re.search(
        r"维修|报修|修理|修过|修了|修.{0,10}(机器|空调|电脑|电器)", trigger
    )
    counting = bool(re.search("几次|多少次|次数", text))
    # A total for "上次一共" is still one event. A follow-up such as
    # "那今年一共呢" should drop an inherited last-event restriction.
    latest_words = "上次|最近一次|最近那次|这次|这一次"
    recent = not counting and (
        re.search(latest_words, text)
        or (
            re.search(latest_words, trigger)
            and not re.search("所有|全部|历次|历史|一共|总共|总计|累计|合计", text)
        )
    )
    if repair or counting or recent or card["kind"] == "事件":
        pool = {e: cards[e] for row in rows for e in events[row["id"]]}
        if card["kind"] == "事件":
            pool = {card["id"]: card}
        elif repair and pool:
            pool = {
                e: obj
                for e, obj in pool.items()
                if "修" in obj["name"]
                or any(
                    e in events[row["id"]]
                    and re.search(
                        "修理|维修|报修|修了|修好|更换电容|换了电容",
                        row["title"] + row["text"],
                    )
                    for row in rows
                )
            }
            if not pool:
                return (
                    [],
                    None,
                    None,
                    {"answer": "这个档案中没有找到有依据的维修事件。"},
                )
        if pool:
            dates = {
                e: obj.get("date")
                or max(r["date"] for r in rows if e in events[r["id"]])
                for e, obj in pool.items()
            }
            selected = {
                e
                for e, d in dates.items()
                if d <= (end or at) and (not start or d >= start)
            }
            if counting:
                count = len(selected)
            if recent and selected:
                moment = max(dates[e] for e in selected)
                selected = {e for e in selected if dates[e] == moment}
                if len(selected) > 1:
                    return (
                        [],
                        None,
                        None,
                        {
                            "answer": "同一天有多个事件，请先选定材料。",
                            "choices": [pool[e] for e in sorted(selected)],
                        },
                    )
                latest = pool[next(iter(selected))]
            # Totals use transaction dates. A later refund may refer to an older event.
            ids = selected if recent or counting else set(pool)
            rows = [r for r in rows if ids & events[r["id"]]]
        elif counting or (recent and len(rows) > 1):
            return (
                [],
                None,
                None,
                {
                    "answer": "这些材料缺少明确的事件归组，无法确认次数或最近一次的情况。请先核对原件。",
                    "entries": rows[:12],
                    "total": len(rows),
                    "card": card["id"],
                },
            )
    if start and not counting:
        rows = [row for row in rows if start <= row["date"] <= end]
    return rows, latest, count, None


@router.post("/recall")
def recall(request: Request, ask: Prompt):
    with request.app.state.db.begin() as conn:
        text = ask.text.strip()
        if MOBILE.search(text) or re.search(
            r"订单(?:号|编号)|单号|每周|按周|按月|每月|同比|环比|(?i:[A-Z]{2,}[-_]?\d{4,})",
            text,
        ):
            return None
        cards, links, events = directory(conn)
        choices = locate(text, cards, ask.history)
        if not choices:
            return None
        result = {
            "revision": revision(conn),
            "refs": [],
            "entries": [],
            "hits": {},
            "terms": [],
            "fuzzy": False,
            "total": 0,
        }
        if len(choices) > 1:
            return result | {
                "answer": "有多个匹配档案，请先核对对象。",
                "choices": choices,
            }
        card = choices[0]
        rows = timeline(conn, card, links, events)
        at = ask.at.isoformat()
        start, end = bounds(ask, text)
        when = re.search(r"(20\d{2})[-年./](\d{1,2})[-月./](\d{1,2})", text)
        if when:
            try:
                at = date(*map(int, when.groups())).isoformat()
            except ValueError:
                return result | {"answer": "请核对查询日期。"}
            start = end = at
        elif end:
            at = end
        history = [*ask.history, text]
        trigger = text
        if not choose(cards, text):
            trigger = " ".join(
                history[
                    max(
                        (i for i, x in enumerate(history) if choose(cards, x)),
                        default=len(history) - 1,
                    ) :
                ]
            )
        field = FIELD.search(text)
        address = re.search("寄到|寄往|送到|收货地|地址", text)
        order_ref = None
        count = latest = None
        if address and re.search("订单|购买|买的|寄到|寄往|送到", text):
            orders = order_address(rows, start, end)
            if len(orders) > 1:
                return result | {
                    "answer": "找到多条相关订单，请先核对订单日期和原件。",
                    "entries": [row for row, _ in orders[:12]],
                    "total": len(orders),
                    "card": card["id"],
                }
            if orders:
                order_ref, value = orders[0]
                at = order_ref["date"]
                if value:
                    return result | {
                        "answer": card["name"]
                        + " · "
                        + at
                        + "\n订单收货地址 · "
                        + value,
                        "entries": [order_ref],
                        "total": 1,
                        "card": card["id"],
                        "refs": [
                            {
                                "label": "收货地址 · " + value,
                                "record": order_ref["id"],
                                "page": 1,
                            }
                        ],
                    }
            elif start and start != end:
                possible = {
                    f["value"]
                    for f in facts(rows, card["id"], at)
                    if "地址" in f["field"]
                    and f.get("confirmed")
                    and f.get("start")
                    and f["start"] <= end
                    and (not f.get("end") or f["end"] >= start)
                }
                if len(possible) != 1:
                    return result | {
                        "answer": "缺少对应订单的日期或收货地址，无法确定当时寄到哪里。",
                        "entries": rows[:12],
                        "total": len(rows),
                        "card": card["id"],
                    }
        elif not address and (not field or re.search("上次|最近一次|这次", trigger)):
            rows, latest, count, notice = event_scope(
                rows, card, cards, events, trigger, text, start, end, at
            )
            if notice:
                return result | notice
            if not rows:
                return result | {
                    "answer": "指定时间范围内没有符合条件的记录。",
                    "card": card["id"],
                }
        byid = {row["id"]: row for row in rows}
        lines = []

        def cite(label, key, file=None, page=None):
            ref = {"label": label, "record": key, "file": file, "page": page or 1}
            if ref not in result["refs"]:
                result["refs"].append(ref)

        prop = (
            field[0]
            if field
            else ("地址" if re.search("寄到|寄往|送到|收货地", text) else "")
        )
        if prop in ("收货地址", "地址"):
            prop = "地址"
        elif prop in ("联系", "联系方式", "电话"):
            prop = "电话"
        elif prop == "质保":
            prop = "保修"

        def matches(name):
            return (
                prop in name
                or (prop == "电话" and name in ("联系方式", "手机", "手机号"))
                or (prop == "保修" and "质保" in name)
            )

        if count is not None:
            lines.append("共 " + str(count) + " 次")
            for row in rows:
                cite(row["title"], row["id"])
        if order_ref:
            cite("订单日期 · " + at, order_ref["id"])
        if prop:
            values = [
                f
                for f in facts(rows, None, at)
                if matches(f["field"])
                and (
                    f["card"] == card["id"]
                    or card["kind"] == "事件"
                    or (
                        prop == "电话"
                        and cards.get(f["card"], {}).get("kind") == "人物"
                    )
                )
            ]
            usable = [f for f in values if f["status"] in ("有效", "冲突")]
            if usable:
                lines.append(
                    (
                        "按订单日期查档案，"
                        if order_ref
                        else "未找到对应订单，仅供核对档案。"
                        if address and "订单" in text
                        else ""
                    )
                    + "截至 "
                    + at
                    + "，"
                    + (
                        "资料存在冲突，请核对。"
                        if len({f["value"] for f in usable}) > 1
                        else ""
                    )
                )
                for f in usable:
                    lines.append(f["field"] + " · " + f["value"])
                    cite(
                        f["field"] + " · " + f["value"],
                        f["record"],
                        f.get("file"),
                        f.get("page"),
                    )
            elif values:
                lines.append("截至 " + at + " 没有已确认且在有效期内的" + prop + "。")
                for f in values[:5]:
                    cite(
                        f["field"] + " · " + f["status"],
                        f["record"],
                        f.get("file"),
                        f.get("page"),
                    )
        if not prop or not lines:
            names = set()
            for row in rows:
                if not prop:
                    for person in row.get("context", {}).get("cards", []):
                        if person["kind"] == "人物":
                            names.add(person["name"])
                            cite("关联人物 · " + person["name"], row["id"])
            prices = set()
            found = set()
            for key, body, file, page in sources(conn, rows):
                if prop:
                    if prop == "电话":
                        values = MOBILE.findall(body)[:5]
                    else:
                        values = [
                            line[:160] for line in body.splitlines() if matches(line)
                        ][:3]
                        values.extend(
                            k + " · " + v
                            for k, v in byid[key]["metadata"].items()
                            if matches(k)
                        )
                    for v in values:
                        found.add(v)
                        cite(prop + " · " + v[:52], key, file, page)
                else:
                    for who in PERSON.findall(body)[:3]:
                        names.add(who)
                        cite("原文人物 · " + who, key, file, page)
                    for price in QUOTE.findall(body)[:3]:
                        prices.add(price)
                        cite("报价 · ¥" + price, key, file, page)
                    if quote := byid[key]["metadata"].get("报价"):
                        prices.add(quote.strip("¥￥"))
                        cite("报价 · " + quote, key)
            if prop:
                if found:
                    lines.append(
                        "原文中提到"
                        + prop
                        + "，请核对来源。"
                        + "、".join(sorted(found)[:6])
                    )
                else:
                    lines.append(
                        "没有找到明确的"
                        + prop
                        + "依据。"
                        + ("无法判断是否还在保修期内。" if prop == "保修" else "")
                    )
            else:
                if names:
                    lines.append("相关人员 · " + "、".join(sorted(names)))
                if prices:
                    lines.append(
                        "参考报价 · " + "、".join("¥" + n for n in sorted(prices))
                    )
                totals = {}
                for flow, label in (
                    ("expense", "实付"),
                    ("refund", "退款"),
                    ("income", "收入"),
                    ("transfer", "转账"),
                ):
                    valid = [
                        x
                        for x in rows
                        if x.get("flow", "expense") == flow
                        and x["cost"] is not None
                        and x.get("booked", True)
                    ]
                    if valid:
                        totals[flow] = sum(round(x["cost"] * 100) for x in valid)
                        lines.append(label + " " + amount(totals[flow]))
                        for x in valid:
                            cite(
                                label + " · " + amount(round(x["cost"] * 100)), x["id"]
                            )
                    elif flow == "expense" and re.search("花了|实付|多少钱", text):
                        lines.append("暂未找到已确认的付款记录。")
                if "净支出" in text and ("expense" in totals or "refund" in totals):
                    lines.append(
                        "净支出 "
                        + amount(totals.get("expense", 0) - totals.get("refund", 0))
                    )
                if "谁" in text and not names:
                    lines.append("未找到明确的联系人。")
                if not lines:
                    lines.append(
                        "找到 " + str(len(rows)) + " 条相关材料，可展开原文核对。"
                    )
        keys = list(dict.fromkeys([r["record"] for r in result["refs"]] + list(byid)))
        result.update(
            entries=[byid[k] for k in keys[:12]],
            total=len(rows),
            answer=" · ".join(
                [card["name"]]
                + ([start + " 至 " + end] if start and not prop else [])
                + (
                    [latest.get("date", ""), latest["name"]]
                    if latest and latest != card
                    else []
                )
            )
            + "\n"
            + "\n".join(lines),
            card=card["id"],
        )
        return result
