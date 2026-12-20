from contextlib import asynccontextmanager, nullcontext
from urllib.parse import quote

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.exc import DataError, IntegrityError, OperationalError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from . import (
    access,
    archives,
    auth,
    catalog,
    journal,
    maintenance,
    organize,
    queries,
    recall,
    review,
    scans,
    search,
    service,
)
from .config import ROOT, Config
from .db import database, migrate
from .models import Changes, Snapshot
from .schema import attachments


def error(status, message):
    return JSONResponse({"detail": message}, status_code=status)


def stream(handle):
    with handle:
        while chunk := handle.read(256 * 1024):
            yield chunk


def create_app(config=None):
    @asynccontextmanager
    async def lifespan(app):
        cfg = config or Config.env()
        app.state.config = cfg
        cfg.files.mkdir(exist_ok=True, parents=True, mode=0o700)
        app.state.db = database(cfg.url)
        app.state.attempts = auth.Attempts()
        app.state.grants = {}
        try:
            await run_in_threadpool(migrate, app.state.db)
            await run_in_threadpool(search.prepare_index, app.state.db, cfg.files)
            if app.state.db.dialect.name == "sqlite":
                app.state.worker = scans.Worker(app.state)
                await run_in_threadpool(app.state.worker.start)
            yield
        finally:
            if hasattr(app.state, "worker"):
                await run_in_threadpool(app.state.worker.close)
            app.state.db.dispose()

    app = FastAPI(
        title="拾光", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None
    )
    app.include_router(auth.router)
    app.include_router(access.router)
    app.include_router(catalog.router)
    app.include_router(recall.router)
    app.include_router(archives.router)
    app.include_router(queries.router)
    app.include_router(scans.router)
    app.include_router(review.router)
    app.include_router(journal.router)
    app.include_router(maintenance.router)
    app.include_router(organize.router)

    @app.middleware("http")
    async def protect(request, call_next):
        api = request.url.path.startswith("/api/")
        if api:
            access.begin(request)
        if api and request.method not in ("GET", "HEAD"):
            if (
                request.headers.get("x-shiguang") != "1"
                or request.headers.get("sec-fetch-site", "same-origin") == "cross-site"
            ):
                return error(403, "请从拾光页面提交")
            try:
                length = int(request.headers["content-length"])
            except (KeyError, ValueError):
                return error(411, "请提供请求大小")
            limit = 512 * 1024 * 1024 if request.url.path == "/api/workspace" else 16384
            if request.url.path == "/api/duplicates" or request.url.path.startswith(
                "/api/scans/"
            ):
                limit = 1024 * 1024
            if request.url.path == "/api/vision":
                limit = 300000
            if request.url.path in ("/api/export", "/api/batch", "/api/recall"):
                limit = 8 * 1024 * 1024
            if request.url.path == "/api/backup":
                limit = archives.ARCHIVE_MAX + 1024 * 1024
            if length > limit:
                return error(413, "本次提交内容过大")
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Cache-Control"] = "no-store" if api else "no-cache"
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; "
            "frame-src blob:; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'"
        )
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return error(422, "请检查输入格式")

    @app.exception_handler(IntegrityError)
    @app.exception_handler(DataError)
    async def invalid_data(request, exc):
        return error(422, "数据重复或引用无效，请检查分类、标签和附件")

    @app.exception_handler(OperationalError)
    async def unavailable(request, exc):
        return error(503, "暂时无法连接数据库")

    @app.get("/api/health")
    def health(request: Request):
        with request.app.state.db.connect() as conn:
            conn.execute(select(1))
        return {"ok": True}

    @app.get("/api/workspace", dependencies=[Depends(auth.require_user)])
    def workspace(request: Request, brief: bool = False, include_trash: bool = False):
        with request.app.state.db.begin() as conn:
            return service.snapshot(conn, brief=brief, include_trash=include_trash)

    @app.get("/api/revision", dependencies=[Depends(auth.require_user)])
    def current(request: Request):
        with request.app.state.db.begin() as conn:
            return {"revision": service.revision(conn)}

    @app.api_route(
        "/api/workspace",
        methods=["PUT", "PATCH"],
        dependencies=[Depends(auth.require_user)],
    )
    async def commit(request: Request):
        # Binary parts use attachment IDs. A PUT restores the entire workspace.
        multipart = request.headers.get("content-type", "").startswith(
            "multipart/form-data"
        )
        form = (
            request.form(max_files=2000, max_fields=1, max_part_size=32 * 1024 * 1024)
            if multipart
            else nullcontext()
        )
        async with form as data:
            uploads = {}
            if multipart:
                payload = data.get("payload")
                if not isinstance(payload, str):
                    raise HTTPException(422, "请提供记录数据")
                for key, item in data.multi_items():
                    if key == "payload":
                        continue
                    if (
                        key != "files"
                        or not isinstance(item, UploadFile)
                        or not item.filename
                        or item.filename in uploads
                    ):
                        raise HTTPException(422, "附件标识无效")
                    uploads[item.filename] = item
            else:
                payload = await request.body()
            model = Snapshot if request.method == "PUT" else Changes
            try:
                change = model.model_validate_json(payload)
            except ValidationError as exc:
                problem = exc.errors(include_input=False)[0]
                path = ".".join(map(str, problem["loc"]))
                raise HTTPException(
                    422, "数据格式不正确，请检查 " + (path or "导入文件")
                ) from None
            state = request.app.state
            try:
                return await run_in_threadpool(
                    service.save, state.db, state.config.files, change, uploads
                )
            except OSError as exc:
                raise HTTPException(
                    507, "保存附件失败，请检查服务器剩余空间和权限"
                ) from exc

    @app.get("/api/files/{key}", dependencies=[Depends(auth.require_user)])
    def download(key: str, request: Request):
        with request.app.state.db.begin() as conn:
            service.revision(conn)
            f = conn.execute(
                select(attachments)
                .join(service.records)
                .where(
                    attachments.c.id == key,
                    service.records.c.deleted_at.is_(None),
                    access.visible(),
                )
            ).first()
            if not f:
                raise HTTPException(404, "找不到附件")
            try:
                handle = (request.app.state.config.files / f.object_key).open("rb")
            except FileNotFoundError:
                raise HTTPException(404, "附件文件缺失") from None
        return StreamingResponse(
            stream(handle),
            media_type="application/octet-stream",
            headers={
                "Content-Length": str(f.size),
                "Content-Disposition": "attachment; filename*=UTF-8''"
                + quote(f.name, safe=""),
            },
        )

    if (ROOT / "dist" / "index.html").exists():
        app.mount("/", StaticFiles(directory=ROOT / "dist", html=True), name="frontend")
    return app


app = create_app()
