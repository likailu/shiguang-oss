"""Durable, single worker scan queue. Never hold the database open during OCR."""

import base64
import hashlib
import logging
import threading
from uuid import uuid4

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import Text, delete, func, insert, select, update

from . import access, vision
from .auth import require_user
from .db import writing
from .schema import attachments, chunks, records, scans, settings
from .search import sync_index
from .vision import RecognitionError

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
s, a, r, p = scans.c, attachments.c, records.c, chunks.c
logger = logging.getLogger(__name__)
BATCH = 6


def file_kind(f):
    name = f["name"].lower()
    if name.endswith((".txt", ".md", ".csv", ".log", ".json")):
        return "text"
    if f["type"] == "application/pdf" or name.endswith(".pdf"):
        return "pdf"
    if f["type"].startswith("image/") or name.endswith(
        (".jpg", ".jpeg", ".png", ".heic", ".gif", ".webp", ".tiff", ".bmp")
    ):
        return "image"
    return ""


def register(conn, folder, fresh, change, full):
    # Import and restore never enable a cloud request for existing material.
    cloud = vision.config(folder)[1] if fresh and not full else False
    if full and not set(change.scans) <= {f["id"] for f in fresh}:
        raise HTTPException(422, "识别数据缺少原件")
    jobs = []
    protected = {row.id for row in change.entries if row.sensitive}
    for f in fresh:
        kind = file_kind(f)
        if not kind:
            continue
        key = f["id"]
        saved = change.scans.get(key) if full else None
        status = "idle" if full and kind == "image" else "queued"
        item = {
            "file_id": key,
            "status": status,
            "cloud": cloud and f["record_id"] not in protected,
            "token": uuid4().hex,
            "done": 0,
            "total": 0,
            "note": "",
            "ignored": False,
        }
        if kind == "text":
            item.update(status="done", done=1, total=1, cloud=False)
        if saved:
            item.update(saved.model_dump(exclude={"pages"}))
            if item["status"] in ("queued", "running"):
                item.update(status="idle", note="已恢复，可继续识别")
            if saved.pages:
                conn.execute(
                    insert(chunks),
                    [
                        {"attachment_id": key, **page.model_dump()}
                        for page in saved.pages
                    ],
                )
        jobs.append(item)
    if jobs:
        conn.execute(insert(scans), jobs)
    if change.delete:
        conn.execute(
            update(scans)
            .where(
                s.file_id.in_(select(a.id).where(a.record_id.in_(change.delete))),
                s.status.in_(["queued", "running"]),
            )
            .values(status="idle", token="", note="已暂停，可重新识别")
        )


def archive_scans(conn):
    result = {
        row.file_id: {
            "status": row.status,
            "total": row.total,
            "done": row.done,
            "note": row.note,
            "ignored": row.ignored,
            "pages": [],
        }
        for row in conn.execute(select(scans))
    }
    for page in conn.execute(select(chunks).join(scans, p.attachment_id == s.file_id)):
        result[page.attachment_id]["pages"].append(
            {
                k: (
                    ""
                    if k == "text" and page.engine == "文本全文" and not page.corrected
                    else (
                        "原文"
                        if k == "engine"
                        and page.engine == "文本全文"
                        and not page.corrected
                        else getattr(page, k)
                    )
                )
                for k in (
                    "position",
                    "engine",
                    "text",
                    "corrected",
                    "warning",
                    "reviewed",
                    "decisions",
                )
            }
        )
    return result


def active():
    return (
        select(scans, a.object_key, a.record_id, a.type, a.name, r.sensitive)
        .join_from(scans, attachments, s.file_id == a.id)
        .join(records, a.record_id == r.id)
        .where(r.deleted_at.is_(None))
    )


def lookup(conn, key):
    row = conn.execute(active().where(access.visible(), s.file_id == key)).first()
    if not row:
        raise HTTPException(404, "没有此识别任务")
    return row


def status(row):
    return {
        k: getattr(row, k)
        for k in ("status", "total", "done", "note", "ignored", "token")
    }


def load_pdf(path):
    from pypdf import PdfReader

    try:
        reader = PdfReader(path)
        if reader.is_encrypted:
            raise RecognitionError("PDF 已加密，请使用已解密的副本")
        if not 0 < len(reader.pages) <= 100000:
            raise RecognitionError("PDF 页数超出范围")
        return reader
    except RecognitionError:
        raise
    except Exception as exc:
        raise RecognitionError("PDF 无法解析，请检查文件是否损坏") from exc


class Worker:
    def __init__(self, state):
        self.db = state.db
        self.folder = state.config.files
        self.stop = threading.Event()
        self.thread = threading.Thread(
            target=self.run, name="shiguang-ocr", daemon=True
        )

    def start(self):
        with writing(self.db) as conn:
            conn.execute(
                update(scans).where(s.status == "running").values(status="queued")
            )
            from .search import upgrade_text

            upgrade_text(conn, self.folder)
            existing = conn.execute(
                select(attachments).where(~a.id.in_(select(s.file_id)))
            ).mappings()
            for f in existing:
                if file_kind(f) == "text":
                    conn.execute(
                        insert(scans).values(
                            file_id=f["id"], status="done", done=1, total=1
                        )
                    )
                elif file_kind(f):
                    conn.execute(
                        insert(scans).values(
                            file_id=f["id"], status="idle", note="历史附件，可手动识别"
                        )
                    )
            from .queue_index import initialize

            initialize(conn)
            access.inherit_protection(conn)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.thread.join(3)

    def run(self):
        while not self.stop.is_set():
            try:
                if not self.step():
                    self.stop.wait(0.5)
            except Exception:
                logger.exception("识别队列暂时不可用")
                self.stop.wait(2)

    def step(self):
        with self.db.begin() as conn:
            row = conn.execute(
                active()
                .where(s.status == "queued")
                .order_by(s.done, s.file_id)
                .limit(1)
            ).first()
            if not row:
                old = conn.execute(
                    select(a.id, a.object_key).where(a.digest.is_(None)).limit(1)
                ).first()
                if not old:
                    return False
        if not row:
            try:
                with (self.folder / old.object_key).open("rb") as f:
                    digest = hashlib.file_digest(f, "sha256").hexdigest()
            except OSError:
                digest = ""
            with writing(self.db) as conn:
                conn.execute(
                    update(attachments)
                    .where(a.object_key == old.object_key)
                    .values(digest=digest)
                )
            return True
        guard = (s.file_id == row.file_id) & (s.token == row.token)
        with writing(self.db) as conn:
            if not conn.execute(
                update(scans)
                .where(guard, s.status == "queued")
                .values(status="running")
            ).rowcount:
                return True
        try:
            self.process(row)
        except Exception as exc:  # noqa: BLE001 - isolate failed files from the worker loop
            message = (
                str(exc)
                if isinstance(exc, RecognitionError)
                else "处理失败，请核对原件后重试"
            )
            if self.stop.is_set():
                return False
            with writing(self.db) as conn:
                conn.execute(
                    update(scans)
                    .where(guard, s.status == "running")
                    .values(status="failed", note=message)
                )
        return True

    def process(self, row):
        path = self.folder / row.object_key
        pdf = load_pdf(path) if file_kind(row._mapping) == "pdf" else None
        total = len(pdf.pages) if pdf else 1
        try:
            for pos in range(row.done, min(total, row.done + BATCH)):
                if self.stop.is_set():
                    return
                with self.db.begin() as conn:
                    current = conn.execute(
                        active().where(
                            s.file_id == row.file_id,
                            s.token == row.token,
                            s.status == "running",
                        )
                    ).first()
                    if not current:
                        return
                    manual = conn.scalar(
                        select(
                            p.corrected | p.reviewed | (p.decisions.cast(Text) != "[]")
                        ).where(p.attachment_id == row.file_id, p.position == pos)
                    )
                body, engine, warning = "", "PDF 原文", ""
                if not manual:
                    if pdf:
                        try:
                            body = (pdf.pages[pos].extract_text() or "").strip()
                        except Exception:  # noqa: BLE001 - unreadable PDF text layer, try OCR
                            body = ""
                    if not body:
                        # Recheck immediately before OCR. A queued original may have
                        # been protected while reading a PDF or working on a previous page.
                        key, enabled = vision.config(self.folder)
                        if current.cloud and enabled:
                            with self.db.begin() as conn:
                                eligible = conn.scalar(
                                    active().where(
                                        s.file_id == row.file_id,
                                        s.token == row.token,
                                        s.status == "running",
                                        s.cloud.is_(True),
                                        r.sensitive.is_(False),
                                    )
                                )
                            enabled = bool(eligible)
                        try:
                            body, engine, warning = vision.recognize(
                                path,
                                pos + 1 if pdf else 0,
                                key
                                if enabled and current.cloud and not current.sensitive
                                else "",
                            )
                        except RecognitionError as exc:
                            warning, engine = str(exc), "未识别"
                    if len(body) > 100000:
                        warning = "该页超过 10 万字，文字已截断"
                    body = body[:100000].replace("\x00", " ")
                if self.stop.is_set():
                    return
                with writing(self.db) as conn:
                    if not conn.scalar(
                        active().where(
                            s.file_id == row.file_id,
                            s.token == row.token,
                            s.status == "running",
                        )
                    ):
                        return
                    where = (p.attachment_id == row.file_id) & (p.position == pos)
                    if not manual and not conn.scalar(
                        select(
                            p.corrected | p.reviewed | (p.decisions.cast(Text) != "[]")
                        ).where(where)
                    ):
                        # Retain the last good result when retrying fails.
                        old = conn.scalar(select(p.text).where(where))
                        if not body and old:
                            conn.execute(
                                update(chunks)
                                .where(where)
                                .values(warning=warning + "，已保留上次结果")
                            )
                        else:
                            conn.execute(delete(chunks).where(where))
                            conn.execute(
                                insert(chunks).values(
                                    attachment_id=row.file_id,
                                    position=pos,
                                    text=body,
                                    engine=engine,
                                    warning=warning,
                                )
                            )
                    progress = {"total": total, "done": pos + 1}
                    if pos + 1 == total:
                        warned = conn.scalar(
                            select(p.warning)
                            .where(p.attachment_id == row.file_id, p.warning != "")
                            .limit(1)
                        )
                        valid = conn.scalar(
                            select(func.count())
                            .select_from(chunks)
                            .where(p.attachment_id == row.file_id, p.text != "")
                        )
                        progress.update(
                            status=("failed" if not valid else "partial")
                            if warned
                            else "done",
                            note=warned or "",
                        )
                    elif pos + 1 == row.done + BATCH:
                        progress["status"] = "queued"
                    if "status" in progress:
                        sync_index(conn, [row.record_id], self.folder)
                    conn.execute(
                        update(scans).where(s.file_id == row.file_id).values(**progress)
                    )
        finally:
            if pdf:
                pdf.close()


class Options(BaseModel):
    key: str = Field(default="", max_length=512)
    enabled: bool = True
    forget: bool = False
    test: bool = False
    sample: str = Field(default="", max_length=250000)


@router.get("/vision")
def info(request: Request):
    key, enabled = vision.config(request.app.state.config.files)
    return {"configured": bool(key), "enabled": enabled}


@router.put("/vision")
def configure(request: Request, options: Options):
    folder = request.app.state.config.files
    key = options.key.strip() or vision.config(folder)[0]
    if options.forget:
        vision.save_config(folder, "", False)
        return info(request)
    if options.enabled or options.test:
        if not key or not key.isascii() or not key.isprintable():
            raise HTTPException(422, "请填写有效的 API Key")
        try:
            if options.test and options.sample:
                try:
                    image = base64.b64decode(options.sample, validate=True)
                except ValueError:
                    raise HTTPException(422, "验收图片格式无效") from None
                if not image.startswith(b"\x89PNG"):
                    raise HTTPException(422, "图片格式无效")
                result = "".join(vision.call(key, image, "image/png").upper().split())
                if "SG827315" not in result or "36.50" not in result:
                    raise RecognitionError("已连接，但未完整识别样例单号和金额")
            else:
                vision.call(key)
        except RecognitionError as exc:
            raise HTTPException(422, str(exc)) from None
    if not options.test:
        vision.save_config(folder, key, options.enabled)
    return info(request)


@router.get("/scans/{key}")
def scan(request: Request, key: str, page: int = 1):
    with request.app.state.db.begin() as conn:
        row = lookup(conn, key)
        page = max(1, min(page, row.total or 1))
        part = conn.execute(
            select(chunks).where(p.attachment_id == key, p.position == page - 1)
        ).first()
        return {
            **status(row),
            "localOnly": row.sensitive,
            "page": page,
            "text": part.text if part else "",
            "engine": part.engine if part else "",
            "corrected": bool(part and part.corrected),
            "warning": part.warning if part else "",
        }


@router.post("/scans/{key}")
def retry(request: Request, key: str):
    state = request.app.state
    with writing(state.db) as conn:
        row = lookup(conn, key)
        if file_kind(row._mapping) == "text":
            raise HTTPException(422, "文本附件可通过重建索引更新")
        if row.status in ("queued", "running"):
            raise HTTPException(409, "正在识别")
        conn.execute(
            update(scans)
            .where(s.file_id == key)
            .values(
                status="queued",
                note="",
                done=0,
                ignored=False,
                token=uuid4().hex,
                cloud=not row.sensitive and vision.config(state.config.files)[1],
            )
        )
        return status(lookup(conn, key))


class Correction(BaseModel):
    page: int = Field(ge=1)
    text: str = Field(min_length=1, max_length=100000)
    token: str
    revision: int


@router.put("/scans/{key}")
def correct(request: Request, key: str, change: Correction):
    state = request.app.state
    with writing(state.db) as conn:
        row = lookup(conn, key)
        if (
            row.status in ("queued", "running")
            or row.token != change.token
            or conn.scalar(select(settings.c.revision)) != change.revision
        ):
            raise HTTPException(409, "识别结果有更新，请重新打开")
        if change.page > max(row.total, 1) or not change.text.strip():
            raise HTTPException(422, "请核对页码和文字")
        from . import journal

        before = journal.capture(conn, [row.record_id], [key, change.page - 1])
        conn.execute(
            delete(chunks).where(p.attachment_id == key, p.position == change.page - 1)
        )
        conn.execute(
            insert(chunks).values(
                attachment_id=key,
                position=change.page - 1,
                corrected=True,
                engine="人工修正",
                text=change.text.strip(),
            )
        )
        problem = conn.scalar(
            select(p.warning).where(p.attachment_id == key, p.warning != "").limit(1)
        )
        total = max(row.total, 1)
        complete = (
            conn.scalar(
                select(func.count()).select_from(chunks).where(p.attachment_id == key)
            )
            == total
        )
        conn.execute(
            update(scans)
            .where(s.file_id == key)
            .values(
                token=uuid4().hex,
                status="done" if complete and not problem else "partial",
                note=problem or "",
                total=total,
                done=total if complete else row.done,
                ignored=False,
            )
        )
        journal.record(conn, before, change.revision + 1, "修正识别文字")
        sync_index(conn, [row.record_id], state.config.files)
        conn.execute(update(settings).values(revision=change.revision + 1))
    return {"revision": change.revision + 1}
