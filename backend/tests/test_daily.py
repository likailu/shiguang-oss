"""Regressions from daily use. Fixtures live only in the temporary workspace."""

import json

from backend import vision

from .test_api import sample
from .test_stage4 import upload, wait
from .test_v5 import access_key, dossier_data


def ask(api, text):
    reply = api.post("/api/recall", json={"text": text, "at": "2026-12-20"})
    reply.raise_for_status()
    return reply.json()["answer"]


def test_order_number_is_filtered_before_aggregation(api):
    doc = sample()
    doc["entries"] = [
        doc["entries"][0]
        | {
            "id": "n" + str(i),
            "title": title,
            "text": "订单号 " + order,
            "metadata": {"订单号": order},
            "cost": price,
        }
        for i, (order, price, title) in enumerate(
            [
                ("SG512345", 220, "咖啡"),
                ("SG51234507", 100, "发票"),
                ("SG51234598", 50, "订单SG512345退款"),
            ]
        )
    ]
    api.put("/api/workspace", json=doc).raise_for_status()
    for term in (
        "SG512345",
        "查订单号 SG512345",
        "订单号：sg512345",
        "订单编号SG512345",
    ):
        p = {"q": term, "metric": "cost", "summary": True, "series": True}
        result = api.get("/api/records", params=p).json()
        assert result["total"] == 1 and result["sums"] == {"book": 220}
        assert list(result["days"].values()) == [220]
        assert api.get("/api/records", params={"q": term, "onlyKeys": True}).json()[
            "ids"
        ] == ["n0"]
        report = api.post("/api/export", params=p)
        assert "咖啡" in report.text and "SG51234507" not in report.text
    assert api.get("/api/records", params={"q": "订单号 SG51234"}).json()["total"] == 0


def test_event_totals_counts_and_refund(api):
    doc = dossier_data()
    device = doc["entries"][0]["context"]["cards"][0]
    later = {
        "name": "秋季维修",
        "kind": "事件",
        "id": "new",
        "date": "2026-09-18",
        "aliases": [],
    }
    doc["entries"].extend(
        [
            doc["entries"][1]
            | {
                "text": "赵师傅",
                "title": "付款",
                "date": "2026-09-18",
                "cost": 190,
                "id": "another",
                "context": {"cards": [device, later]},
            },
            doc["entries"][1]
            | {
                "text": "退款30元",
                "title": "退款",
                "date": "2026-08-01",
                "cost": 30,
                "flow": "refund",
                "id": "refund",
            },
            doc["entries"][1]
            | {
                "text": "实付100元",
                "title": "付款",
                "date": "2025-05-01",
                "cost": 100,
                "id": "old",
                "context": {
                    "cards": [
                        device,
                        later
                        | {"id": "lastyear", "date": "2025-05-01", "name": "去年维修"},
                    ]
                },
            },
        ]
    )
    api.put("/api/workspace", json=doc).raise_for_status()
    assert "实付 ¥410" in ask(api, "今年书房空调维修一共花了多少")
    assert "共 2 次" in ask(api, "今年书房空调修过几次")
    assert "净支出 ¥380" in ask(api, "今年书房空调维修净支出多少")
    assert "¥190" in ask(api, "上次修书房那台机器花了多少")
    assert "¥190" in ask(api, "上次修书房那台机器一共花了多少")
    assert "¥100" in ask(api, "去年书房空调维修花了多少")
    assert "没有符合条件" in ask(api, "书房空调上个月花了多少")
    assert "没有符合条件" in ask(api, "这个月书房空调花了多少钱")
    assert "净支出 ¥190" in ask(api, "六月维修净支出多少")


def test_historical_order_address_uses_order_date(api):
    doc = dossier_data()
    context = doc["entries"][0]["context"]
    context["facts"][0]["end"] = "2025-07-01"
    context["facts"][1]["start"] = "2025-07-02"
    order = doc["entries"][2] | {
        "id": "order",
        "title": "书房空调订单",
        "text": "下单",
        "date": "2025-03-09",
        "context": {"cards": context["cards"][:1]},
    }
    doc["entries"].append(order)
    api.put("/api/workspace", json=doc).raise_for_status()
    q = "书房空调去年订单寄到哪"
    assert "上街" in ask(api, q) and "下街" not in ask(api, q)
    assert "下街" in ask(api, "书房空调现在的地址")
    order["text"] = "购买订单，发货到西街"
    api.patch(
        "/api/workspace", json={"revision": 1, "entries": [order]}
    ).raise_for_status()
    assert "西街" in ask(api, q)
    api.patch(
        "/api/workspace",
        json={
            "revision": 2,
            "entries": [order | {"id": "order2", "date": "2025-09-01"}],
        },
    ).raise_for_status()
    assert "多条" in ask(api, q)


def test_restored_event_has_current_name(api):
    doc = dossier_data()
    api.put("/api/workspace", json=doc).raise_for_status()
    api.patch(
        "/api/workspace", json={"delete": ["note"], "revision": 1}
    ).raise_for_status()
    card = doc["entries"][0]["context"]["cards"][1] | {
        "name": "六月空调维修",
        "aliases": ["六月换件"],
    }
    api.post("/api/catalog", json={"card": card, "revision": 2}).raise_for_status()
    api.patch(
        "/api/workspace", json={"restore": ["note"], "revision": 3}
    ).raise_for_status()
    rows = api.get("/api/catalog?key=event").json()["entries"]
    assert len(rows) == 3 and all(card in r["context"]["cards"] for r in rows)
    assert api.get("/api/records?q=六月换件").json()["total"] == 3


def test_generated_entries_follow_private_source(api):
    doc = sample()
    row = doc["entries"][0] | {
        "cost": None,
        "title": "测试设备维修",
        "metadata": {"订单号": "AB223344"},
    }
    doc["entries"] = [row, doc["entries"][0] | {"id": "plain", "cost": None}]
    api.put("/api/workspace", json=doc).raise_for_status()
    child = row | {
        "id": "money",
        "partOf": "note",
        "title": "支出 · 测试设备维修",
        "cost": 220,
    }
    api.patch(
        "/api/workspace",
        json={
            "revision": 1,
            "entries": [child],
            "links": [["money", "note"], ["note", "plain"]],
        },
    ).raise_for_status()
    auth = access_key(api)
    api.patch(
        "/api/workspace",
        json={"revision": 2, "entries": [row | {"sensitive": True, "area": "work"}]},
        headers=auth,
    ).raise_for_status()
    assert api.get("/api/records?q=AB223344").json()["total"] == 0
    assert api.get("/api/statistics?metric=cost").json()["total"] == 0
    assert api.get("/api/records/plain").status_code == 200
    assert "AB223344" not in api.post("/api/export").text
    assert api.get("/api/records/money").status_code == 404
    assert (
        api.get(
            "/api/records/money", headers=auth | {"X-Shiguang-Area": "life"}
        ).status_code
        == 404
    )
    assert api.get("/api/records/money", headers=auth).json()["entry"]["sensitive"]
    api.post("/api/activity/3", json={"revision": 3}, headers=auth).raise_for_status()
    assert api.get("/api/statistics?metric=cost").json()["total"] == 220


def test_sensitive_images_stay_local(api, monkeypatch):
    calls = []
    monkeypatch.setattr(vision, "config", lambda *_: ("dummy-test-only", True))

    def recognize(path, page, key):
        calls.append(bool(key))
        return ("识别内容", "模拟", "")

    monkeypatch.setattr(vision, "recognize", recognize)
    doc = sample()
    api.put("/api/workspace", json=doc).raise_for_status()
    row = doc["entries"][0] | {
        "sensitive": True,
        "files": [
            {"id": "proof", "name": "sample.png", "type": "image/png", "size": 4}
        ],
    }
    api.headers.update(access_key(api))
    api.patch(
        "/api/workspace",
        data={"payload": json.dumps({"revision": 1, "entries": [row]})},
        files={"files": ("proof", b"demo")},
    ).raise_for_status()
    assert wait(api, "proof")["status"] == "done"
    api.post("/api/scans/proof", json={}).raise_for_status()
    assert wait(api, "proof")["status"] == "done"
    assert calls == [False, False]
    assert api.get("/api/scans/proof").json()["localOnly"] is True


def test_modified_original_stops_zip(api, config):
    api.put("/api/workspace", json=sample()).raise_for_status()
    upload(api, b"alpha-001", "sample.txt", "probe", "text/plain")
    backup = api.get("/api/backup")
    backup.raise_for_status()
    (path,) = config.files.iterdir()
    assert path.read_bytes() == b"alpha-001"
    path.write_bytes(b"alpha-002")
    failed = api.get("/api/backup")
    assert failed.status_code == 422 and "原件校验不符" in failed.text
    assert path.read_bytes() == b"alpha-002"
    assert api.post(
        "/api/backup?revision=2", files={"archive": ("old.zip", backup.content)}
    ).json()["verified"]
