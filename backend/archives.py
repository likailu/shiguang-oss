"""Manual portable archives. Never extract paths supplied by an archive."""

import base64
import binascii
import json
import shutil
from dataclasses import dataclass
from hashlib import sha256
from io import BytesIO
from tempfile import TemporaryFile
from zipfile import ZIP_STORED, BadZipFile, LargeZipFile, ZipFile, is_zipfile

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from . import access, service
from .auth import require_user
from .models import Snapshot
from .schema import attachments, relations

router = APIRouter(prefix="/api", dependencies=[Depends(require_user)])
ARCHIVE_MAX = 8 * 1024**3
MANIFEST_MAX = 128 * 1024**2
BLOCK = 1024**2


def check(ok, detail="备份格式不正确或校验失败，未替换现有数据"):
    if not ok:
        raise HTTPException(422, detail)


def digest(reader, size, writer=None):
    h = sha256()
    used = 0
    while part := reader.read(BLOCK):
        used += len(part)
        check(used <= size, "文件比预期大，请核对附件")
        h.update(part)
        if writer:
            writer.write(part)
    check(used == size, "文件不完整，请核对附件")
    return h.hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()


def archive(state, out):
    with (
        state.db.begin() as conn,
        ZipFile(out, "w", compression=ZIP_STORED, allowZip64=True) as z,
    ):
        access.require_all(conn, backup=True)
        data = service.snapshot(conn, include_trash=True)
        check(data, "当前空间还未初始化")
        total = sum(f["size"] for r in data["entries"] for f in r["files"])
        check(total < ARCHIVE_MAX, "附件总量达到 8 GiB，无法生成完整备份")
        if conn.dialect.name == "sqlite":
            from .scans import archive_scans

            data["scans"] = archive_scans(conn)
        data["links"] = [
            [r.source_id, r.target_id]
            for r in conn.execute(
                select(relations).where(relations.c.kind == "evidence")
            )
        ]
        data["ignoredPairs"] = [
            [r.source_id, r.target_id]
            for r in conn.execute(
                select(relations).where(relations.c.kind == "ignored")
            )
        ]
        raw = encode(data)
        check(len(raw) <= MANIFEST_MAX, "记录清单超过 128 MiB，无法生成完整备份")
        hashes = {"workspace.json": sha256(raw).hexdigest()}
        z.writestr("workspace.json", raw)
        for f in conn.execute(select(attachments)):
            name = "files/" + f.id
            with (
                (state.config.files / f.object_key).open("rb") as src,
                z.open(name, "w") as dst,
            ):
                hashes[name] = digest(src, f.size, dst)
                check(
                    not f.digest or hashes[name] == f.digest,
                    f"原件校验不符，已停止备份。请检查附件「{f.name}」",
                )
        z.writestr("checksums.json", encode(hashes))
    check(out.tell() <= ARCHIVE_MAX, "备份总量超过本机版 8 GiB 上限")
    out.seek(0)


def blocks(file):
    with file:
        while block := file.read(BLOCK):
            yield block


@router.get("/backup")
def export(request: Request):
    out = TemporaryFile()  # noqa: SIM115 - blocks() owns it until the response completes.
    try:
        archive(request.app.state, out)
    except Exception as e:
        out.close()
        if isinstance(e, OSError):
            raise HTTPException(507, "导出失败，请核对原件和磁盘空间") from e
        raise
    return StreamingResponse(
        blocks(out),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="shiguang.zip"'},
    )


@dataclass
class Part:
    size: int
    source: object
    key: str

    @property
    def file(self):
        if isinstance(self.source, ZipFile):
            return self.source.open(self.key)
        return BytesIO(base64.b64decode(self.source[self.key], validate=True))


def validate(data, source, hashes=None):
    snapshot = Snapshot.model_validate(data)
    cats = {c.id for c in snapshot.categories}
    tags = set(snapshot.tags)
    parts = {}
    for r in snapshot.entries:
        check(r.categoryId in cats and set(r.tags) <= tags, "备份中存在无效分类或标签")
        for f in r.files:
            name = "files/" + f.id if hashes is not None else f.id
            if hashes is not None:
                check(name in hashes and source.getinfo(name).file_size == f.size)
            else:
                check(
                    name in source
                    and isinstance(source[name], str)
                    and len(source[name]) == ((f.size + 2) // 3) * 4
                )
            part = Part(f.size, source, name)
            with part.file as reader:
                value = digest(reader, f.size)
            if hashes is not None:
                check(value == hashes[name], "附件内容校验失败，已停止恢复")
            parts[f.id] = part
    if hashes is not None:
        check(set(hashes) == {"workspace.json", *("files/" + i for i in parts)})
    else:
        check(set(source) == set(parts))
    check(set(snapshot.scans) <= set(parts))
    return snapshot, parts


def read_manifest(z, name):
    info = z.getinfo(name)
    check(info.file_size <= MANIFEST_MAX)
    return z.read(info)


def process(state, file, rev, apply):
    def finish(data, parts, verified):
        size = sum(part.size for part in parts.values())
        check(size <= ARCHIVE_MAX, "附件总量超过 8 GiB")
        if shutil.disk_usage(state.config.files).free < size + len(
            encode(data.model_dump(mode="json"))
        ):
            raise HTTPException(507, "空间不足，无法安全恢复")
        if apply:
            data.revision = rev
            return service.save(state.db, state.config.files, data, parts)
        return {
            "records": sum(not r.deletedAt for r in data.entries),
            "trash": sum(bool(r.deletedAt) for r in data.entries),
            "chats": len(data.chats),
            "files": len(parts),
            "bytes": size,
            "verified": verified,
        }

    try:
        check(0 < file.size <= ARCHIVE_MAX, "备份文件为空或超过 8 GiB")
        if is_zipfile(file.file):
            with ZipFile(file.file) as z:
                infos = z.infolist()
                check(len(z.namelist()) == len(set(z.namelist())))
                check(sum(i.file_size for i in infos) <= ARCHIVE_MAX)
                check(
                    all(
                        i.compress_type == ZIP_STORED and not i.flag_bits & 1
                        for i in infos
                    )
                )
                hashes = json.loads(read_manifest(z, "checksums.json"))
                check(
                    isinstance(hashes, dict)
                    and set(z.namelist()) == set(hashes) | {"checksums.json"}
                )
                raw = read_manifest(z, "workspace.json")
                check(
                    sha256(raw).hexdigest() == hashes["workspace.json"],
                    "记录清单校验失败，已停止恢复",
                )
                return finish(*validate(json.loads(raw), z, hashes), True)
        check(file.size <= 512 * 1024**2, "旧版 JSON 超过 512 MiB，需先转换为 ZIP")
        file.file.seek(0)
        old = json.load(file.file)
        check(isinstance(old, dict) and isinstance(old.get("blobs"), dict))
        return finish(*validate(old["data"], old["blobs"]), False)
    except (
        ValueError,
        KeyError,
        TypeError,
        BadZipFile,
        LargeZipFile,
        EOFError,
        binascii.Error,
        RecursionError,
    ) as e:
        raise HTTPException(422, "备份文件无效或已损坏，原数据未替换") from e
    except OSError as e:
        raise HTTPException(507, "读取失败，请检查磁盘空间") from e


@router.api_route("/backup", methods=["POST", "PUT"])
async def restore(request: Request, revision: int):
    with request.app.state.db.begin() as conn:
        access.require_all(conn, backup=True)
    async with request.form(max_files=1, max_fields=1) as form:
        file = form.get("archive")
        check(isinstance(file, UploadFile), "请提供完整的拾光备份")
        return await run_in_threadpool(
            process, request.app.state, file, revision, request.method == "PUT"
        )
