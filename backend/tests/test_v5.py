from .test_api import SAMPLE_PHONE, sample


def test_count_once(api):
    doc = sample()
    row = doc["entries"][0] | {"cost": 220, "metadata": {"订单号": "AB88001"}}
    doc["entries"] = [row, row | {"id": "pay"}]
    doc["links"] = [["pay", "note"]]
    assert api.put("/api/workspace", json=doc).status_code == 200

    def total():
        return api.get("/api/statistics?metric=cost").json()["total"]

    assert total() == 440 and api.get("/api/duplicates").json()["total"] == 1
    choice = {"revision": 1, "keep": "pay", "other": "note", "mode": "once"}
    assert api.post("/api/resolve", json=choice).status_code == 200
    assert total() == 220 and api.get("/api/duplicates").json()["total"] == 0
    assert (
        api.get("/api/records?metric=cost&summary=true").json()["sums"]["book"] == 220
    )
    assert api.post("/api/activity/2", json={"revision": 2}).status_code == 200
    assert total() == 440
    assert (
        api.post(
            "/api/resolve", json=choice | {"mode": "both", "revision": 3}
        ).status_code
        == 200
    )
    assert total() == 440 and api.get("/api/duplicates").json()["total"] == 0


def test_triage(api):
    doc = sample()
    doc["entries"][0].update(tags=[], source="文件导入")
    assert api.put("/api/workspace", json=doc).status_code == 200
    for i, (action, expected) in enumerate(
        [("later", 0), ("reopen", 1), ("done", 0), ("reopen", 1)], start=1
    ):
        assert (
            api.post(
                "/api/triage", json={"id": "note", "mode": action, "revision": i}
            ).status_code
            == 200
        )
        assert api.get("/api/inbox").json()["counts"]["sort"] == expected


def test_payments_by_month(api):
    from .test_stage4 import init, upload

    init(api)
    upload(
        api,
        "订单号 TOOL1234 原报价 260 元 实付 220 元 退款 30 元".encode(),
        "order.txt",
        "proof",
        "text/plain",
    )
    first = api.get("/api/review/note").json()["items"][0]
    assert len(first["amounts"]) == 2
    source = api.get("/api/records/note").json()["entry"]
    lines = [
        source
        | {
            "id": kind,
            "flow": kind,
            "date": day,
            "cost": cost,
            "files": [],
            "partOf": "note",
            "metadata": {"订单号": "TOOL1234"},
        }
        for kind, cost, day in [
            ("expense", 220, "2026-01-21"),
            ("refund", 30, "2026-02-15"),
        ]
    ]
    patch = {
        "revision": 2,
        "entries": lines,
        "links": [["note", line["id"]] for line in lines],
        "reviewed": {
            "record": "note",
            "file": "proof",
            "page": 1,
            "token": first["token"],
        },
    }
    assert api.patch("/api/workspace", json=patch).status_code == 200
    assert api.patch("/api/workspace", json=patch | {"revision": 3}).status_code == 409
    assert api.get("/api/statistics?metric=net").json()["total"] == 190
    assert api.get("/api/statistics?metric=cost&end=2026-01-31").json()["total"] == 220
    assert (
        api.get("/api/statistics?metric=refund&start=2026-02-01").json()["total"] == 30
    )
    assert api.get("/api/inbox").json()["counts"]["review"] == 0
    assert api.get("/api/duplicates").json()["total"] == 0
    assert api.post("/api/activity/3", json={"revision": 3}).status_code == 200
    assert api.get("/api/inbox").json()["counts"]["review"] == 1
    assert api.get("/api/statistics?metric=net").json()["total"] == 0


def access_key(api):
    from .test_api import PASSWORD

    return {
        "X-Shiguang-Private": api.post(
            "/api/access/unlock", json={"password": PASSWORD}
        ).json()["token"]
    }


def test_sensitive_access(api):
    from .test_stage4 import init, upload

    init(api)
    upload(api, b"secretfile 98765", "private.txt", "private", "text/plain")
    row = api.get("/api/records/note").json()["entry"]
    row.update(
        title="hidden title", text="secretfile", cost=290, area="work", sensitive=True
    )
    command = {"revision": 2, "entries": [row]}
    assert api.patch("/api/workspace", json=command).status_code == 403
    auth = access_key(api)
    assert api.patch("/api/workspace", json=command, headers=auth).status_code == 200
    assert api.get("/api/records/note", headers=auth).json()["entry"]["sensitive"]
    assert api.get("/api/files/private", headers=auth).status_code == 200
    assert api.get("/api/statistics?metric=cost", headers=auth).json()["total"] == 290
    assert (
        api.get(
            "/api/records/note", headers=auth | {"X-Shiguang-Area": "life"}
        ).status_code
        == 404
    )
    for path in [
        "records/note",
        "files/private",
        "scans/private",
        "review/note",
        "history/chat",
    ]:
        assert api.get("/api/" + path).status_code == 404, path
    for path in [
        "workspace",
        "workspace?brief=true",
        "history",
        "records?q=98765",
        "files",
        "inbox",
        "activity?key=note",
        "catalog",
    ]:
        result = api.get("/api/" + path)
        assert (
            result.status_code == 200
            and "secretfile" not in result.text
            and "hidden title" not in result.text
        ), path
    assert api.get("/api/workspace?brief=true").json()["counts"]["total"] == 0
    assert api.get("/api/statistics?metric=cost").json()["total"] == 0
    assert api.get("/api/storage").json()["attachments"] == 0
    assert api.post("/api/workspace", json={}).status_code == 405
    assert (
        api.patch(
            "/api/workspace", json={"delete": ["note"], "revision": 3}
        ).status_code
        == 404
    )
    assert api.get("/api/backup").status_code == 403
    assert api.get("/api/backup", headers=auth).status_code == 403
    assert (
        api.get("/api/backup", headers=auth | {"X-Shiguang-Full": "1"}).status_code
        == 200
    )
    assert "secretfile" not in api.post("/api/export").text
    api.post("/api/access/lock", json={}).raise_for_status()
    assert api.get("/api/records/note", headers=auth).status_code == 404


def dossier_data():
    doc = sample()
    device = {
        "id": "cooler",
        "name": "书房空调",
        "kind": "物品",
        "aliases": ["书房那台机器"],
    }
    event = {
        "id": "event",
        "name": "六月维修",
        "kind": "事件",
        "date": "2026-06-10",
        "aliases": [],
    }
    old = {
        "card": "cooler",
        "field": "地址",
        "value": "上街",
        "start": "2025-02-01",
        "end": "2026-05-01",
        "confirmed": True,
    }
    fresh = {
        "card": "cooler",
        "field": "地址",
        "value": "下街",
        "start": "2026-05-02",
        "confirmed": True,
    }
    doc["entries"] = [
        doc["entries"][0]
        | {
            "id": key,
            "title": title,
            "text": text,
            "context": {"cards": cards, "facts": facts},
            "cost": cost,
            "metadata": {},
        }
        for key, title, text, cards, facts, cost in [
            (
                "first",
                "六月报修",
                f"云师傅报价 260 元，电话 {SAMPLE_PHONE}",
                [device, event],
                [old, fresh],
                None,
            ),
            ("pay", "收据", "实付 220 元", [event], [], 220),
            ("note", "维修随记", "云师傅换了电容", [event], [], None),
        ]
    ]
    return doc


def test_dossier(api):
    doc = dossier_data()
    assert api.put("/api/workspace", json=doc).status_code == 200
    assert api.get("/api/catalog?q=那台机器").json()["items"][0]["count"] == 3
    data = api.get("/api/catalog?key=cooler&at=2025-12-01").json()
    assert len(data["entries"]) == 3
    assert [f["value"] for f in data["facts"] if f["status"] == "有效"] == ["上街"]
    card = doc["entries"][0]["context"]["cards"][1]
    assert (
        api.post(
            "/api/catalog", json={"revision": 1, "card": card | {"name": "换电容"}}
        ).status_code
        == 200
    )
    assert api.get("/api/records?q=换电容").json()["total"] == 3
    assert api.post("/api/activity/2", json={"revision": 2}).status_code == 200
    assert api.get("/api/catalog?key=event").json()["card"]["name"] == "六月维修"
    backup = api.get("/api/backup").content
    assert (
        api.put(
            "/api/backup?revision=3", files={"archive": ("data.zip", backup)}
        ).status_code
        == 200
    )
    assert api.get("/api/catalog?key=cooler").json()["total"] == 3


def test_cited_answer(api):
    doc = dossier_data()
    assert api.put("/api/workspace", json=doc).status_code == 200

    def ask(text, history=None):
        result = api.post(
            "/api/recall",
            json={"text": text, "at": "2026-12-19", "history": history or []},
        )
        assert result.status_code == 200
        return result.json()

    q = "上次修书房那台机器找的谁，花了多少？"
    result = ask(q)
    assert all(
        term in result["answer"]
        for term in ("云师傅", "实付 ¥220", "报价 · ¥260", "2026-06-10")
    )
    assert any(ref["record"] == "pay" for ref in result["refs"])
    assert SAMPLE_PHONE in ask("他的电话呢？", [q])["answer"]
    assert "无法判断" in ask("还有保修吗？", [q, "他的电话呢？"])["answer"]
    assert "上街" in ask("书房空调去年的地址")["answer"]
    assert "上街" in ask("去年订单寄到哪", ["书房空调现在的地址"])["answer"]
    assert "下街" in ask("书房空调现在的地址")["answer"]
    doc["revision"] = 1
    later = {
        "name": "第二次维修",
        "kind": "事件",
        "id": "next",
        "date": "2026-09-18",
        "aliases": [],
    }
    device = doc["entries"][0]["context"]["cards"][0]
    doc["entries"].append(
        doc["entries"][1]
        | {
            "id": "other",
            "cost": 190,
            "text": "赵师傅维修",
            "context": {"cards": [device, later]},
        }
    )
    assert api.put("/api/workspace", json=doc).status_code == 200
    latest = ask(q)
    assert (
        "赵师傅" in latest["answer"]
        and "220" not in latest["answer"]
        and "190" in latest["answer"]
    )


def test_upgrade_v41_and_fresh_zip(tmp_path, monkeypatch):
    from hashlib import sha256
    from io import BytesIO
    from zipfile import ZipFile

    from alembic import command
    from alembic.config import Config as AlembicConfig
    from fastapi.testclient import TestClient

    from backend.config import ROOT, Config
    from backend.db import database, writing
    from backend.main import create_app

    from .test_api import HEADERS, SETUP
    from .test_stage4 import init, upload, wait

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)

    def client(name):
        cfg = Config(
            f"sqlite+pysqlite:///{tmp_path / (name + '.db')}",
            tmp_path / name,
            bootstrap="test-bootstrap",
        )
        return TestClient(create_app(cfg), headers=HEADERS)

    data = b"payment SG0829 22O.00"
    with client("upgrade") as api:
        api.post("/api/auth/setup", json=SETUP).raise_for_status()
        init(api)
        upload(api, data, "payment.txt", "proof", "text/plain")
        job = wait(api, "proof")
        api.put(
            "/api/scans/proof",
            json={
                "page": 1,
                "text": "实付 SG0829 220 元",
                "revision": 2,
                "token": job["token"],
            },
        ).raise_for_status()
        row = api.get("/api/records/note").json()["entry"]
        row.update(cost=220)
        api.patch(
            "/api/workspace", json={"entries": [row], "revision": 3}
        ).raise_for_status()
        legacy = api.get("/api/backup").content
        with ZipFile(BytesIO(legacy)) as archive:
            for name in archive.namelist():
                if name.endswith(".json"):
                    assert not any(
                        key in archive.read(name)
                        for key in [
                            b'"context":',
                            b'"area":',
                            b'"booked":',
                            b'"sensitive":',
                        ]
                    )
    # Only remove V5 schema fields on this disposable single-user fixture.
    engine = database(f"sqlite+pysqlite:///{tmp_path / 'upgrade.db'}")
    with writing(engine) as conn:
        cfg = AlembicConfig(str(ROOT / "alembic.ini"))
        cfg.attributes["connection"] = conn
        command.downgrade(cfg, "0006")
        assert (
            conn.exec_driver_sql("select version_num from alembic_version").scalar_one()
            == "0006"
        )
    engine.dispose()

    def check_original(api, headers):
        response = api.get("/api/files/proof", headers=headers)
        assert sha256(response.content).digest() == sha256(data).digest()
        assert (
            api.get("/api/scans/proof", headers=headers).json()["text"]
            == "实付 SG0829 220 元"
        )
        assert api.get("/api/records?q=SG0829", headers=headers).json()["total"] == 1
        assert (
            api.get("/api/statistics?metric=net", headers=headers).json()["total"]
            == 220
        )

    with client("upgrade") as api:
        api.post("/api/auth/login", json=SETUP).raise_for_status()
        check_original(api, {})
        auth = access_key(api)
        row.update(
            sensitive=True, area="work", context=dossier_data()["entries"][0]["context"]
        )
        quote = row | {
            "id": "quote",
            "title": "报价",
            "text": "报价260元",
            "cost": 260,
            "booked": False,
            "files": [],
            "context": {"cards": row["context"]["cards"][1:]},
        }
        api.patch(
            "/api/workspace",
            json={"entries": [row, quote], "revision": 4, "links": [["note", "quote"]]},
            headers=auth,
        ).raise_for_status()
        backup = api.get("/api/backup", headers=auth | {"X-Shiguang-Full": "1"})
        backup.raise_for_status()
    for name, body in [("old-zip", legacy), ("new-zip", backup.content)]:
        with client(name) as api:
            api.post("/api/auth/setup", json=SETUP).raise_for_status()
            api.put(
                "/api/backup?revision=0", files={"archive": ("backup.zip", body)}
            ).raise_for_status()
            if name == "old-zip":
                check_original(api, {})
                assert api.get("/api/records").json()["total"] == 1
            else:
                assert api.get("/api/records").json()["total"] == 0
                assert api.get("/api/files/proof").status_code == 404
                assert (
                    api.post(
                        "/api/recall",
                        json={
                            "text": "书房空调现在的地址",
                            "at": "2026-12-19",
                            "history": [],
                        },
                    ).json()
                    is None
                )
                auth = access_key(api)
                assert (
                    api.get(
                        "/api/records", headers=auth | {"X-Shiguang-Area": "life"}
                    ).json()["total"]
                    == 0
                )
                assert (
                    api.get(
                        "/api/records", headers=auth | {"X-Shiguang-Area": "work"}
                    ).json()["total"]
                    == 2
                )
                assert (
                    api.get("/api/catalog?key=event", headers=auth).json()["total"] == 2
                )
                assert (
                    len(
                        api.get("/api/catalog?key=cooler", headers=auth).json()["facts"]
                    )
                    == 2
                )
                check_original(api, auth)


def test_merge_keeps_sources_and_scope(api):
    doc = dossier_data()
    doc["entries"] = doc["entries"][:2]
    for row in doc["entries"]:
        row["metadata"] = {"订单号": "SG77931"}
    api.put("/api/workspace", json=doc).raise_for_status()
    merge = {"revision": 1, "keep": "pay", "other": "first", "mode": "merge"}
    api.post("/api/resolve", json=merge).raise_for_status()
    assert api.get("/api/catalog?key=cooler").json()["facts"][0]["record"] == "pay"
    api.post("/api/activity/2", json={"revision": 2}).raise_for_status()
    assert api.get("/api/catalog?key=cooler").json()["facts"][0]["record"] == "first"
    doc["entries"][0]["area"] = "work"
    api.patch(
        "/api/workspace", json={"revision": 3, "entries": doc["entries"]}
    ).raise_for_status()
    assert api.post("/api/resolve", json=merge | {"revision": 4}).status_code == 409


def test_inbox_distinguishes_files(api):
    import json

    from sqlalchemy import update

    from backend.db import writing
    from backend.schema import scans

    doc = sample()
    keys = ["a", "b", "c"]
    doc["entries"][0]["files"] = [
        {"id": k, "name": k + ".txt", "size": 1, "type": "text/plain"} for k in keys
    ]
    api.put(
        "/api/workspace",
        data={"payload": json.dumps(doc)},
        files=[("files", (k, b"x")) for k in keys],
    ).raise_for_status()

    def mark(key, status):
        with writing(api.app.state.db) as conn:
            conn.execute(
                update(scans).where(scans.c.file_id == key).values(status=status)
            )

    mark("a", "failed")
    mark("b", "partial")
    mark("c", "idle")

    def inbox():
        return api.get("/api/inbox?kind=failed").json()

    assert inbox()["counts"]["idle"] == 1
    assert {j["id"] for j in inbox()["files"]["note"]} == set(keys)
    mark("a", "done")
    assert {j["id"] for j in inbox()["files"]["note"]} == {"b", "c"}
    mark("b", "done")
    assert inbox()["counts"]["failed"] == 0
    assert api.get("/api/inbox?kind=idle").json()["files"]["note"] == [
        {"id": "c", "status": "idle"}
    ]


def test_interrupted_large_file_restore(api, config, monkeypatch):
    from hashlib import sha256

    from backend import search

    from .test_stage4 import init, upload

    init(api)
    original = b"SG-EVIDENCE-005" * 1024 * 1024
    upload(api, original, "evidence.bin", "evidence", "application/octet-stream")
    archive = api.get("/api/backup")
    archive.raise_for_status()
    api.patch(
        "/api/workspace", json={"revision": 2, "delete": ["note"]}
    ).raise_for_status()
    before = set(config.files.iterdir())

    def failure(*args):
        raise OSError("simulated interruption while rebuilding index")

    with monkeypatch.context() as patch:
        patch.setattr(search, "sync_index", failure)
        failed = api.put(
            "/api/backup?revision=3", files={"archive": ("backup.zip", archive.content)}
        )
        assert failed.status_code == 507
    assert api.get("/api/revision").json()["revision"] == 3
    assert api.get("/api/records").json()["total"] == 0
    assert set(config.files.iterdir()) == before
    api.put(
        "/api/backup?revision=3", files={"archive": ("backup.zip", archive.content)}
    ).raise_for_status()
    assert (
        sha256(api.get("/api/files/evidence").content).digest()
        == sha256(original).digest()
    )


def test_ambiguous_and_conflicting_sources(api):
    doc = dossier_data()
    context = doc["entries"][0]["context"]
    fresh = context["facts"][-1]
    context["facts"].extend(
        [
            fresh | {"value": "西街"},
            {"card": "cooler", "field": "地址", "value": "北街", "confirmed": True},
        ]
    )
    doc["entries"][2]["context"] = {
        "cards": [{"id": "private2", "kind": "物品", "name": "书房空调", "aliases": []}]
    }
    api.put("/api/workspace", json=doc).raise_for_status()
    data = api.get("/api/catalog?key=cooler&at=2026-12-18").json()
    states = {f["value"]: f["status"] for f in data["facts"]}
    assert states == {
        "上街": "已失效",
        "下街": "冲突",
        "西街": "冲突",
        "北街": "缺少生效日",
    }

    def ask(q):
        return api.post("/api/recall", json={"text": q, "at": "2026-12-18"}).json()

    assert len(ask("书房空调的地址")["choices"]) == 2
    reply = ask("书房那台机器的地址")["answer"]
    assert all(term in reply for term in ("西街", "下街", "冲突"))
    assert "北街" not in reply
