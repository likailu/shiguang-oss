import json
import os
from io import BytesIO
from time import monotonic, sleep
from zipfile import ZipFile

import pytest

from backend import vision

from .test_api import sample


def init(api):
    assert api.put("/api/workspace", json=sample()).status_code == 200


def upload(api, data, name="图.png", key="img", media="image/png", row_id="note"):
    row = sample()["entries"][0]
    row.update(
        id=row_id,
        cost=None,
        files=[{"id": key, "name": name, "size": len(data), "type": media}],
    )
    body = {"entries": [row], "revision": api.get("/api/revision").json()["revision"]}
    res = api.patch(
        "/api/workspace",
        data={"payload": json.dumps(body)},
        files={"files": (key, data)},
    )
    assert res.status_code == 200, res.text


def wait(api, key="img", page=1):
    end = monotonic() + 40
    while monotonic() < end:
        job = api.get(f"/api/scans/{key}?page={page}").json()
        if job["status"] not in ("queued", "running"):
            return job
        sleep(0.15)
    raise AssertionError(job)


def test_cloud_contract_and_correction(api, monkeypatch):
    init(api)
    events = []

    class Fake:
        def open(self, req, timeout):
            events.append(json.loads(req.data))
            assert req.full_url == "https://api.deepseek.com/chat/completions"
            assert req.headers["Authorization"] == "Bearer dummy-test"
            return BytesIO(
                json.dumps(
                    {
                        "choices": [
                            {
                                "message": {"content": "实付 220 元 订单 ZX157"},
                                "finish_reason": "stop",
                            }
                        ]
                    }
                ).encode()
            )

    monkeypatch.setattr(vision, "build_opener", lambda *args: Fake())
    assert api.put(
        "/api/vision", json={"key": "dummy-test", "enabled": True}
    ).json() == {"configured": True, "enabled": True}
    upload(api, b"\x89PNGdummy")
    j = wait(api)
    assert j["engine"] == "DeepSeek"
    assert events[-1]["model"] == "deepseek-flash" and events[-1]["messages"][0][
        "content"
    ][1]["image_url"]["url"].startswith("data:image/png;base64,")
    assert api.get("/api/records?q=ZX157").json()["total"] == 1
    assert (
        api.put(
            "/api/scans/img",
            json={"page": 1, "text": "订单 ZX159", "revision": 2, "token": j["token"]},
        ).status_code
        == 200
    )
    assert api.post("/api/scans/img", json={}).status_code == 200
    assert wait(api)["text"] == "订单 ZX159"
    assert len(events) == 2 and api.get("/api/records?q=ZX157").json()["total"] == 0
    zipdata = api.get("/api/backup").content
    assert b"dummy-test" not in zipdata and b"ZX159" in ZipFile(BytesIO(zipdata)).read(
        "workspace.json"
    )
    assert (
        api.patch(
            "/api/workspace", json={"revision": 3, "delete": ["note"]}
        ).status_code
        == 200
    )
    assert api.get("/api/scans/img").status_code == 404
    assert api.get("/api/records?q=ZX159").json()["total"] == 0
    assert (
        api.put(
            "/api/backup?revision=4", files={"archive": ("test.zip", zipdata)}
        ).status_code
        == 200
    )
    assert wait(api)["corrected"] and len(events) == 2
    assert api.get("/api/records?q=ZX159").json()["total"] == 1


@pytest.mark.skipif(os.getenv("SG_BROWSER_TEST") != "1", reason="macOS validation")
def test_mac_native_and_mixed_pdf(api):
    from playwright.sync_api import sync_playwright
    from pypdf import PdfReader, PdfWriter

    init(api)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chrome", headless=True)
        tab = browser.new_page(viewport={"width": 1100, "height": 340})
        tab.set_content(
            '<meta charset="utf-8"><div style="font:52px sans-serif;padding:40px">书房空调维修<br>Order 785623<br>实付 220 元</div>'
        )
        shot = tab.screenshot()
        import base64

        tab.set_content(
            '<img width="690" src="data:image/png;base64,'
            + base64.b64encode(shot).decode()
            + '">'
        )
        scan = PdfReader(BytesIO(tab.pdf()))
        tab.set_content("<h1>Text layer TC6524</h1>")
        native = PdfReader(BytesIO(tab.pdf()))
        browser.close()
    upload(api, shot)
    job = wait(api)
    assert "785623" in job["text"] and "空调" in job["text"], job
    writer = PdfWriter()
    for _ in range(12):
        writer.add_page(native.pages[0])
    writer.add_page(scan.pages[0])
    output = BytesIO()
    writer.write(output)
    upload(api, output.getvalue(), "混合.pdf", "pdf", "application/pdf")
    result = wait(api, "pdf", 13)
    assert result["total"] == 13 and "785623" in result["text"], result
    assert api.get("/api/records?q=TC6524").json()["total"] == 1
    assert api.get("/api/records?q=785623").json()["hits"]["note"] == {
        "file": "pdf",
        "page": 13,
        "field": "附件原文",
    }


def test_search_scoped_rollup(api):
    doc = sample()
    doc["entries"] = [
        doc["entries"][0]
        | {
            "id": f"r{i}",
            "title": "空调维修",
            "text": "TC8952" if i == 0 else "TC89523",
            "date": "2026-07-01" if i == 0 else "2026-07-03",
        }
        for i in range(20)
    ]
    assert api.put("/api/workspace", json=doc).status_code == 200
    result = api.get(
        "/api/records",
        params={"q": "TC8952", "metric": "cost", "summary": True, "size": 3},
    ).json()
    assert (
        result["total"] == 20
        and len(result["entries"]) == 3
        and result["entries"][0]["id"] == "r0"
    )
    assert result["sums"] == {"book": 46}
    assert api.get("/api/history/chat").json()["questions"][0]["text"] == "最近读什么"
    assert api.get(
        "/api/records", params={"q": "修空调", "metric": "cost", "summary": True}
    ).json()["sums"] == {"book": 46}


def test_confirm_duplicate_rebuild(api, monkeypatch):
    import hashlib

    init(api)
    text = (
        "商家：拾光咖啡\n日期 2026-09-18\n订单号 PAY16823\n原报价 260 元，实付 220 元"
    )
    monkeypatch.setattr(vision, "recognize", lambda *args: (text, "本机 OCR", ""))
    upload(api, b"dummy")
    wait(api)
    item = api.get("/api/review/note").json()["items"][0]
    assert item["amounts"] == [{"label": "实付", "amount": 220, "flow": "expense"}]
    assert (item["quote"], item["date"], item["order"], item["merchant"]) == (
        260,
        "2026-09-18",
        "PAY16823",
        "拾光咖啡",
    )
    assert api.get("/api/statistics?metric=cost").json()["total"] == 0
    row = api.get("/api/records/note").json()["entry"]
    reviewed = {"record": "note", "token": item["token"], "page": 1, "file": "img"}
    assert (
        api.patch(
            "/api/workspace",
            json={
                "revision": 2,
                "entries": [row | {"cost": 220, "metadata": {"订单号": item["order"]}}],
                "reviewed": reviewed,
            },
        ).status_code
        == 200
    )
    assert api.get("/api/review/note").json()["items"] == []
    assert api.get("/api/statistics?metric=cost").json()["total"] == 220
    digest = hashlib.sha256(b"dummy").hexdigest()
    assert (
        api.post("/api/duplicates", json={"hashes": [digest]}).json()[0]["id"] == "note"
    )
    assert api.post("/api/duplicates", json={"text": "实付 220 元"}).json() == []
    assert (
        api.post("/api/duplicates", json={"order": "PAY16823"}).json()[0]["id"]
        == "note"
    )
    upload(api, b"other", "second.png", "other", "image/png", "second")
    wait(api, "other")
    item = api.get("/api/review/second").json()["items"][0]
    assert item["matches"][0]["id"] == "note"
    assert (
        api.patch(
            "/api/workspace",
            json={
                "revision": 4,
                "links": [["second", "note"]],
                "reviewed": {
                    "record": "second",
                    "file": "other",
                    "token": item["token"],
                    "page": 1,
                },
            },
        ).status_code
        == 200
    )
    assert api.get("/api/review/note").json()["links"][0]["id"] == "second"
    content = api.get("/api/backup").content
    assert (
        api.put(
            "/api/backup?revision=5", files={"archive": ("sample.zip", content)}
        ).status_code
        == 200
    )
    assert api.get("/api/review/second").json()["items"] == []
    assert api.get("/api/review/note").json()["links"][0]["id"] == "second"
    assert api.post("/api/rebuild", json={}).status_code == 200
    assert api.get("/api/records?q=PAY16823").json()["total"] == 2
    assert api.get("/api/statistics?metric=cost").json()["total"] == 220


def test_purge_inflight(api, monkeypatch):
    import threading

    started, finish = threading.Event(), threading.Event()

    def slow(*args):
        started.set()
        finish.wait(8)
        return "从未保存的文字", "测试", ""

    init(api)
    monkeypatch.setattr(vision, "recognize", slow)
    upload(api, b"test")
    assert started.wait(5)
    try:
        assert (
            api.patch(
                "/api/workspace", json={"revision": 2, "delete": ["note"]}
            ).status_code
            == 200
        )
        assert (
            api.patch(
                "/api/workspace", json={"revision": 3, "purge": ["note"]}
            ).status_code
            == 200
        )
    finally:
        finish.set()
    sleep(0.3)
    assert api.get("/api/scans/img").status_code == 404
    assert api.get("/api/records?q=从未保存").json()["total"] == 0
    assert api.get("/api/storage").json()["attachments"] == 0


def test_offline_and_failed_cloud(api, monkeypatch):
    init(api)

    def failed(*args):
        raise vision.RecognitionError("DeepSeek 余额不足")

    monkeypatch.setattr(vision, "native", lambda *args: b"LOCAL-88")
    monkeypatch.setattr(vision, "call", failed)
    assert (
        api.put("/api/vision", json={"key": "invalid", "enabled": True}).status_code
        == 422
    )
    upload(api, b"\x89PNGdummy")
    assert wait(api)["engine"] == "本机 OCR"
    vision.save_config(api.app.state.config.files, "dummy-test", True)
    assert api.post("/api/scans/img", json={}).status_code == 200
    job = wait(api)
    assert "余额不足" in job["warning"] and job["text"] == "LOCAL-88"
    assert api.get("/api/records?q=LOCAL-88").json()["total"] == 1


def test_recover_interrupted_job(config, monkeypatch):
    from fastapi.testclient import TestClient
    from sqlalchemy import update

    from backend.db import writing
    from backend.main import create_app
    from backend.schema import scans

    from .test_api import HEADERS, SETUP

    monkeypatch.setattr(
        vision, "recognize", lambda *args: ("Recovered AC83041", "本机 OCR", "")
    )
    with TestClient(create_app(config), headers=HEADERS) as first:
        assert first.post("/api/auth/setup", json=SETUP).status_code == 200
        init(first)
        first.app.state.worker.close()
        upload(first, b"dummy")
        with writing(first.app.state.db) as conn:
            conn.execute(update(scans).values(status="running"))
    with TestClient(create_app(config), headers=HEADERS) as other:
        assert other.post("/api/auth/login", json=SETUP).status_code == 200
        assert wait(other)["status"] == "done"
        assert other.get("/api/records?q=AC83041").json()["total"] == 1
