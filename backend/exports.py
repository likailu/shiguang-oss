"""All rows matching the active filters, independent of UI pagination."""

import csv
import io
import json
import re

from fastapi import Response
from sqlalchemy import select

from .schema import categories

LABELS = [
    "标题",
    "正文",
    "分类",
    "日期",
    "时间",
    "标签",
    "方向",
    "金额",
    "公里",
    "收藏",
    "自定义字段",
    "附件名称",
    "来源",
    "原始金额",
    "计入统计",
    "记录 ID",
]
FLOWS = {
    "expense": "支出",
    "refund": "退款",
    "income": "收入",
    "transfer": "转账",
    "pending": "待确认",
}
MIMES = {
    "csv": "text/csv",
    "md": "text/markdown",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
}


def safe(value):
    if isinstance(value, str) and value.lstrip().startswith(("=", "+", "-", "@")):
        return "'" + value
    return value


def download(conn, rows, export):
    names = dict(conn.execute(select(categories.c.id, categories.c.name)).all())

    def values():
        yield LABELS
        for row in rows:
            yield [
                row["title"],
                row["text"],
                names[row["categoryId"]],
                row["date"],
                row["time"],
                "、".join(row["tags"]),
                FLOWS[row.get("flow", "expense")] if row["cost"] is not None else "",
                row["cost"] if row.get("booked", True) else None,
                row["km"],
                "是" if row["favorite"] else "否",
                json.dumps(row["metadata"], ensure_ascii=False),
                "、".join(f["name"] for f in row["files"]),
                row["source"],
                row["cost"],
                "是" if row.get("booked", True) else "否",
                row["id"],
            ]

    if export == "xlsx":
        from openpyxl import Workbook
        from openpyxl.cell import WriteOnlyCell
        from openpyxl.cell.cell import ILLEGAL_CHARACTERS_RE

        book = Workbook(write_only=True)
        sheet = book.create_sheet("拾光记录")
        sheet.freeze_panes = "B2"
        extra = None

        def cell(ws, value):
            if not isinstance(value, str):
                return value
            item = WriteOnlyCell(ws, ILLEGAL_CHARACTERS_RE.sub("", value))
            item.data_type = "s"
            return item

        for row in values():
            for i, value in enumerate(row):
                if isinstance(value, str) and len(value) > 16000:
                    if extra is None:
                        extra = book.create_sheet("长文本")
                        extra.append(["记录 ID", "字段", "序号", "原文"])
                    for n in range(0, len(value), 16000):
                        extra.append(
                            [
                                cell(extra, x)
                                for x in (
                                    row[-1],
                                    LABELS[i],
                                    n // 16000 + 1,
                                    value[n : n + 16000],
                                )
                            ]
                        )
                    row[i] = value[:150] + "…（全文见长文本工作表）"
            sheet.append([cell(sheet, x) for x in row])
        out = io.BytesIO()
        book.save(out)
        body = out.getvalue()
    elif export == "md":
        out = io.StringIO()
        for row in rows:

            def escape(value):
                return re.sub(r"([\\`*_[\]<>#!|])", r"\\\1", str(value)).replace(
                    "\n", "  \n"
                )

            out.write("## " + escape(row["title"]) + "\n\n")
            out.write(escape(row["text"]) + "\n\n")
            props = [
                ("日期", row["date"] + " " + row["time"]),
                ("分类", names[row["categoryId"]]),
                ("标签", "、".join(row["tags"])),
            ]
            if row["cost"] is not None:
                props.append(
                    (
                        FLOWS[row.get("flow", "expense")]
                        + ("" if row.get("booked", True) else "（仅凭证，不计入统计）"),
                        row["cost"],
                    )
                )
            if row["km"] is not None:
                props.append(("公里", row["km"]))
            props.extend(row["metadata"].items())
            props.extend(
                [
                    ("附件", "、".join(f["name"] for f in row["files"])),
                    ("来源", row["source"]),
                    ("收藏", "是" if row["favorite"] else "否"),
                    ("记录 ID", row["id"]),
                ]
            )
            for key, value in props:
                if value != "":
                    out.write("- **" + escape(key) + "**　" + escape(value) + "\n")
            out.write("\n---\n\n")
        body = out.getvalue().encode()
    else:
        out = io.StringIO(newline="")
        csv.writer(out).writerows(map(safe, row) for row in values())
        body = out.getvalue().encode("utf-8-sig")
    return Response(
        content=body,
        media_type=MIMES[export],
        headers={"Content-Disposition": "attachment; filename=shiguang." + export},
    )
