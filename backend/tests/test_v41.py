import json

from backend.review import extract, transactions

from .test_api import sample
from .test_stage4 import init, upload


def test_long_text_ranking(api):
    doc = sample()
    files = [
        (
            "a",
            "服务记录.txt",
            ("空调服务记录\n" + "x" * 650000 + " 快速召回 TC765512").encode(),
        ),
        ("b", "收据.txt", "空调维修 实付 220 元".encode()),
    ]
    doc["entries"][0]["files"] = [
        {"id": key, "name": name, "type": "text/plain", "size": len(raw)}
        for key, name, raw in files
    ]
    assert (
        api.put(
            "/api/workspace",
            data={"payload": json.dumps(doc)},
            files=[("files", (key, raw)) for key, _, raw in files],
        ).status_code
        == 200
    )
    for stage in range(2):
        assert api.get("/api/records?q=TC765512").json()["total"] == 1
        assert (
            api.get("/api/records", params={"q": "空调 维修"}).json()["hits"]["note"][
                "file"
            ]
            == "b"
        )
        if not stage:
            backup = api.get("/api/backup").content
            assert (
                api.put(
                    "/api/backup?revision=1", files={"archive": ("archive.zip", backup)}
                ).status_code
                == 200
            )


def test_independent_receipt_decisions(api):
    init(api)
    for text, value, flow in [
        ("实际付款260元", 260, "expense"),
        ("退款金额：-20.00 元", 20, "refund"),
        ("退款成功 ￥80.00", 80, "refund"),
        ("支付成功\n-38.00", 38, "expense"),
    ]:
        fact = extract(text)["amounts"][0]
        assert (fact["amount"], fact["flow"]) == (value, flow)
    body = "订单号 AB123456 实付 220 元\n订单号 ZX987655 实付 150 元"
    assert [v["order"] for v in transactions(body)] == ["AB123456", "ZX987655"]
    upload(api, body.encode(), "orders.txt", "doc", "text/plain")
    items = api.get("/api/review/note").json()["items"]
    assert len(items) == 2
    decision = {
        "file": "doc",
        "part": 1,
        "record": "note",
        "token": items[1]["token"],
        "page": 1,
    }
    assert (
        api.patch(
            "/api/workspace", json={"revision": 2, "reviewed": decision}
        ).status_code
        == 200
    )
    assert (
        api.patch(
            "/api/workspace", json={"revision": 3, "reviewed": decision}
        ).status_code
        == 409
    )
    assert [v["order"] for v in api.get("/api/review/note").json()["items"]] == [
        "AB123456"
    ]
    decision["part"] = 0
    assert (
        api.patch(
            "/api/workspace", json={"revision": 3, "reviewed": decision}
        ).status_code
        == 200
    )
    assert not api.get("/api/review/note").json()["items"]


def test_vision_sample(api, monkeypatch):
    import base64

    from backend import vision

    sample_png = b"\x89PNGsynthetic"

    def check(key, image, mime):
        assert image == sample_png and key == "fake" and mime == "image/png"
        return "订单号 SG827315 实付 36.50"

    monkeypatch.setattr(vision, "call", check)
    assert (
        api.put(
            "/api/vision",
            json={
                "test": True,
                "key": "fake",
                "sample": base64.b64encode(sample_png).decode(),
            },
        ).status_code
        == 200
    )


def test_history_entries(api):
    init(api)
    row = sample()["entries"][0]
    for i, title in enumerate(["新名称", "再次改名"], start=1):
        assert (
            api.patch(
                "/api/workspace",
                json={"revision": i, "entries": [row | {"title": title}]},
            ).status_code
            == 200
        )
    first = api.get("/api/activity?key=note").json()["items"][1]
    assert first["restore"] and first["diffs"][0] == {
        "field": "标题",
        "old": "读书",
        "new": "新名称",
    }
    assert api.post("/api/activity/2", json={"revision": 3}).status_code == 409
    assert (
        api.post("/api/activity/2", json={"revision": 3, "key": "note"}).status_code
        == 200
    )
    assert api.get("/api/records/note").json()["entry"]["title"] == "读书"
    assert api.post("/api/activity/4", json={"revision": 4}).status_code == 200
    assert api.get("/api/records/note").json()["entry"]["title"] == "再次改名"


def test_duplicates_and_health(api, config):
    init(api)
    body = "订单号 SG731824 实付 18 元".encode()
    for key in ("x", "y"):
        upload(api, body, key + ".txt", key, "text/plain", key + "row")
    assert not api.get("/api/diagnostics").json()["issues"]
    assert len(api.get("/api/duplicates").json()["groups"]) == 1
    decision = {"keep": "yrow", "other": "xrow", "mode": "merge", "revision": 3}
    assert api.post("/api/resolve", json=decision).status_code == 200
    assert len(api.get("/api/records/yrow").json()["entry"]["files"]) == 2
    assert not api.get("/api/diagnostics").json()["issues"]
    assert api.post("/api/activity/4", json={"revision": 4}).status_code == 200
    assert api.get("/api/records/xrow").json()["entry"]["files"][0]["id"] == "x"
    assert (
        api.post(
            "/api/resolve", json=decision | {"mode": "ignore", "revision": 5}
        ).status_code
        == 200
    )
    assert not api.get("/api/duplicates").json()["groups"]
    backup = api.get("/api/backup").content
    assert (
        api.put(
            "/api/backup?revision=6", files={"archive": ("data.zip", backup)}
        ).status_code
        == 200
    )
    assert not api.get("/api/duplicates").json()["groups"]
    assert not api.get("/api/activity").json()["items"]
    files = list(config.files.iterdir())
    files[0].write_bytes(b"xxx")
    files[1].unlink()
    (config.files / "orphan").write_bytes(b"extra")
    assert {i["kind"] for i in api.get("/api/diagnostics").json()["issues"]} == {
        "未引用文件",
        "缺少原件",
        "原件校验不符",
    }


def test_export_filters(api):
    import csv
    import io

    from openpyxl import load_workbook

    doc = sample()
    a = doc["entries"][0]
    a["title"] = "=1+1"
    a["text"] = "一二三\n" * 10000
    doc["entries"].append(a | {"id": "minus", "title": "不导出", "cost": 1})
    assert api.put("/api/workspace", json=doc).status_code == 200
    rows = list(
        csv.reader(
            io.StringIO(
                api.post("/api/export?minimum=2&page=2&size=1").content.decode(
                    "utf-8-sig"
                )
            )
        )
    )
    assert len(rows) == 2 and rows[1][0] == "'=1+1"
    doc = load_workbook(
        io.BytesIO(api.post("/api/export?export=xlsx", json=["note"]).content)
    )
    assert doc.active["A2"].data_type == "s" and doc.active["H2"].value == 2.3
    assert "".join(r[3] for r in list(doc["长文本"].values)[1:]) == a["text"]
    data = api.post("/api/export?export=md&minimum=2").text
    assert "不导出" not in data and "一二三" in data


def test_undo_proof(api):
    init(api)
    upload(
        api,
        "订单号 SG731824 实付 18 元".encode(),
        "test.txt",
        "proof",
        "text/plain",
        "source",
    )
    item = api.get("/api/review/source").json()["items"][0]
    decision = {"file": "proof", "record": "source", "token": item["token"], "page": 1}
    assert (
        api.patch(
            "/api/workspace",
            json={"revision": 2, "links": [["note", "source"]], "reviewed": decision},
        ).status_code
        == 200
    )
    assert (
        api.post(
            "/api/resolve",
            json={"revision": 3, "keep": "note", "other": "source", "mode": "unlink"},
        ).status_code
        == 200
    )
    assert api.post("/api/activity/4", json={"revision": 4}).status_code == 200
    assert len(api.get("/api/review/source").json()["links"]) == 1
    assert api.post("/api/activity/3", json={"revision": 5}).status_code == 200
    assert len(api.get("/api/review/source").json()["items"]) == 1
    assert not api.get("/api/review/source").json()["links"]


def test_inbox_and_bulk(api):
    doc = sample()
    row = doc["entries"][0]
    doc["entries"] += [
        row
        | {
            "id": "p" + str(n),
            "source": "文件导入",
            "tags": [],
            "flow": "pending",
            "title": "进口资料" + str(n),
        }
        for n in range(13)
    ]
    doc["entries"].append(row | {"id": "demo", "source": "示例", "flow": "pending"})
    doc["categories"].append(doc["categories"][0] | {"id": "misc", "name": "归档"})
    assert api.put("/api/workspace", json=doc).status_code == 200
    upload(
        api,
        "订单号 ABC56789 实付 13.00 元".encode(),
        "ticket.txt",
        "ticket",
        "text/plain",
    )
    status = api.get("/api/inbox?kind=money&page=2").json()
    assert len(status["entries"]) == 3
    assert status["counts"] == {
        "money": 13,
        "sort": 13,
        "review": 1,
        "failed": 0,
        "duplicates": 0,
    }
    ids = api.get(
        "/api/records?onlyKeys=true&scope=personal&metric=pending&size=2"
    ).json()["ids"]
    assert len(ids) == 13 and "demo" not in ids
    change = {"revision": 2, "ids": ids, "mode": "add", "labels": ["新标签"]}
    assert api.post("/api/batch", json=change).status_code == 200
    assert api.get("/api/inbox").json()["counts"]["sort"] == 0
    assert api.post("/api/batch", json=change).status_code == 409
    assert (
        api.post(
            "/api/batch",
            json=change | {"revision": 3, "mode": "category", "category": "misc"},
        ).status_code
        == 200
    )
    assert api.get("/api/records?category=misc&tag=新标签").json()["total"] == 13
    assert (
        api.post(
            "/api/batch", json=change | {"revision": 4, "mode": "remove"}
        ).status_code
        == 200
    )
    assert api.get("/api/records?tag=新标签").json()["total"] == 0
    assert (
        api.post(
            "/api/batch", json=change | {"revision": 5, "mode": "trash"}
        ).status_code
        == 200
    )
    assert api.get("/api/inbox").json()["counts"]["money"] == 0
    assert api.post("/api/activity/6", json={"revision": 6}).status_code == 200
    assert api.get("/api/inbox").json()["counts"]["money"] == 13


def test_preferences_archive(api):
    init(api)
    prefs = sample()["prefs"]
    prefs["templates"] = [
        {
            "id": "t",
            "name": "随记",
            "title": "日记",
            "text": "天气",
            "categoryId": "book",
            "tags": ["旅行"],
            "fields": ["地点"],
            "flow": "expense",
        }
    ]
    prefs["queries"] = [
        {
            "id": "q",
            "name": "最近消费",
            "view": "library",
            "period": "7",
            "params": "metric=cost",
        }
    ]
    assert (
        api.patch("/api/workspace", json={"revision": 1, "prefs": prefs}).status_code
        == 200
    )
    data = api.get("/api/backup").content
    assert (
        api.put(
            "/api/backup?revision=2", files={"archive": ("data.zip", data)}
        ).status_code
        == 200
    )
    assert api.get("/api/workspace?brief=true").json()["prefs"] == prefs


def test_manual_correction_history(api, monkeypatch):
    from backend import vision

    from .test_stage4 import wait

    monkeypatch.setattr(vision, "recognize", lambda *_: ("订单号 ORDER999", "本机", ""))
    init(api)
    upload(api, b"synthetic")
    first = wait(api)
    assert (
        api.put(
            "/api/scans/img",
            json={
                "revision": 2,
                "page": 1,
                "text": "订单号 CORRECT007",
                "token": first["token"],
            },
        ).status_code
        == 200
    )
    assert api.get("/api/records?q=CORRECT007").json()["total"] == 1
    assert (
        api.get("/api/activity?key=note").json()["items"][0]["label"] == "修正识别文字"
    )
    assert api.post("/api/activity/3", json={"revision": 3}).status_code == 200
    assert api.get("/api/records?q=ORDER999").json()["total"] == 1
    assert api.get("/api/records?q=CORRECT007").json()["total"] == 0
    assert api.get("/api/scans/img").json()["text"] == "订单号 ORDER999"


def test_preserve_link_after_merge(api):
    doc = sample()
    row = doc["entries"][0]
    doc["entries"].extend(
        [
            row | {"id": key, "cost": cost, "metadata": {"订单号": "ORDER987"}}
            for key, cost in [("pay", 36), ("copy", 72)]
        ]
    )
    doc["links"] = [["copy", "note"]]
    assert api.put("/api/workspace", json=doc).status_code == 200
    assert (
        api.post(
            "/api/resolve",
            json={"keep": "pay", "other": "copy", "mode": "merge", "revision": 1},
        ).status_code
        == 200
    )
    assert api.get("/api/review/note").json()["links"][0]["id"] == "pay"
    assert (
        api.get("/api/records?metric=cost&summary=true").json()["sums"]["book"] == 38.3
    )
    assert api.post("/api/activity/2", json={"revision": 2}).status_code == 200
    assert api.get("/api/review/note").json()["links"][0]["id"] == "copy"
