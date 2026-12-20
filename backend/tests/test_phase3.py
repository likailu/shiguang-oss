"""Stage 3 regression checks. Use the per-test SQLite workspace fixture."""

import json
from io import BytesIO
from zipfile import ZipFile

from .test_api import sample


def test_scopes_search_and_partial_writes(api):
    doc = sample()
    row = doc["entries"][0]
    doc["entries"] = [
        row
        | {
            "id": f"r{i}",
            "title": "书房空调维修" if i == 0 else f"其他 {i}",
            "source": "示例" if i == 5 else "手动录入",
            "cost": 10 + i,
            "flow": flow,
        }
        for i, flow in enumerate(
            ["expense", "income", "refund", "transfer", "pending", "expense"]
        )
    ]
    assert api.put("/api/workspace", json=doc).status_code == 200
    b = api.get("/api/workspace?brief=true").json()
    assert (
        len(b["entries"]) == 5
        and b["counts"]["total"] == 6
        and b["counts"]["samples"] == 1
    )
    for m, v in [
        ("cost", 10),
        ("income", 11),
        ("refund", 12),
        ("transfer", 13),
        ("pending", 14),
        ("count", 5),
    ]:
        assert api.get("/api/statistics", params={"metric": m}).json()["total"] == v
    assert api.get("/api/statistics?scope=sample&metric=cost").json()["total"] == 15
    for q in ["书房空调", "空调 维修", "修空调", "空调修理", "查一下空调维修"]:
        result = api.get("/api/records", params={"q": q}).json()
        assert result["total"] == 1 and result["entries"][0]["id"] == "r0", q
    assert api.get("/api/records?metric=income&maximum=10").json()["total"] == 0
    assert (
        api.patch(
            "/api/workspace",
            json={
                "revision": 1,
                "ask": {"text": "继续", "id": "chat", "at": row["updatedAt"]},
            },
        ).status_code
        == 200
    )
    assert len(api.get("/api/history").json()["chats"][0]["questions"]) == 2
    assert (
        api.patch("/api/workspace", json={"revision": 2, "favorite": "r0"}).status_code
        == 200
    )
    assert api.get("/api/records/r0").json()["entry"]["favorite"] is False
    assert (
        api.patch("/api/workspace", json={"revision": 3, "delete": ["r0"]}).status_code
        == 200
    )
    assert api.get("/api/records", params={"q": "修空调"}).json()["total"] == 0
    assert api.get("/api/statistics?metric=cost").json()["total"] == 0


def test_archive_roundtrip_and_integrity(api, config):
    doc = sample()
    assert api.put("/api/workspace", json=doc).status_code == 200
    row = doc["entries"][0]
    for i, (start, end) in enumerate([(0, 1000), (1000, 2001)]):
        info = [
            {"id": f"f{k}", "name": f"附件{k}.txt", "type": "text/plain", "size": 5}
            for k in range(start, end)
        ]
        value = {
            "revision": i + 1,
            "entries": [row | {"id": f"batch{i}", "files": info}],
        }
        res = api.patch(
            "/api/workspace",
            data={"payload": json.dumps(value)},
            files=[("files", (f["id"], b"hello")) for f in info],
        )
        assert res.status_code == 200, res.text
    hits = api.get("/api/records?q=hello").json()
    assert hits["total"] == 2
    assert hits["snippets"]["batch0"] == "附件0.txt · hello"
    assert (
        api.patch(
            "/api/workspace", json={"revision": 3, "delete": ["batch0"]}
        ).status_code
        == 200
    )
    storage = api.get("/api/storage").json()
    assert storage["attachments"] == 2001 and storage["trashBytes"] == 5000
    archive = api.get("/api/backup").content

    def check(data, apply=False, rev=4):
        return api.request(
            "PUT" if apply else "POST",
            f"/api/backup?revision={rev}",
            files={"archive": ("backup.zip", data)},
        )

    summary = check(archive).json()
    assert summary["files"] == 2001 and summary["trash"] == 1 and summary["verified"]
    bad = BytesIO()
    with ZipFile(BytesIO(archive)) as z, ZipFile(bad, "w") as damaged:
        for name in z.namelist():
            damaged.writestr(name, b"wrong" if name == "files/f1" else z.read(name))
    assert check(bad.getvalue(), True).status_code == 422
    assert api.get("/api/revision").json()["revision"] == 4
    assert (
        api.patch(
            "/api/workspace", json={"revision": 4, "purge": ["batch0"]}
        ).status_code
        == 200
    )
    assert check(archive, True, 5).status_code == 200
    assert api.get("/api/storage").json()["attachments"] == 2001
    assert (
        api.patch(
            "/api/workspace", json={"revision": 6, "restore": ["batch0"]}
        ).status_code
        == 200
    )
    assert api.get("/api/files/f1").content == b"hello"
    assert all(p.read_bytes() == b"hello" for p in config.files.iterdir())
    assert len(list(config.files.iterdir())) == 2001


def test_legacy_archive(api):
    data = sample()
    data["entries"][0]["files"] = [
        {"id": "old", "name": "old.txt", "type": "text/plain", "size": 3}
    ]
    body = json.dumps({"data": data, "blobs": {"old": "YWJj"}})
    files = {"archive": ("old.json", body)}
    assert not api.post("/api/backup?revision=0", files=files).json()["verified"]
    assert api.put("/api/backup?revision=0", files=files).status_code == 200
    assert api.get("/api/files/old").content == b"abc"


def test_searchable_pdf_and_unreadable_attachment(api):
    from pypdf import PdfWriter
    from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

    output = BytesIO()
    pdf = PdfWriter()
    page = pdf.add_blank_page(width=400, height=400)
    font = DictionaryObject(
        {
            NameObject("/Type"): NameObject("/Font"),
            NameObject("/Subtype"): NameObject("/Type1"),
            NameObject("/BaseFont"): NameObject("/Helvetica"),
        }
    )
    page[NameObject("/Resources")] = DictionaryObject(
        {NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})}
    )
    content = DecodedStreamObject()
    content.set_data(b"BT /F1 12 Tf 10 20 Td (Order TC8193) Tj ET")
    page[NameObject("/Contents")] = content
    pdf.write(output)
    doc = sample()
    pdfs = {"f1": output.getvalue(), "f2": b"invalid pdf"}
    doc["entries"][0]["files"] = [
        {"id": k, "name": k + ".pdf", "type": "application/pdf", "size": len(data)}
        for k, data in pdfs.items()
    ]
    assert (
        api.put(
            "/api/workspace",
            data={"payload": json.dumps(doc)},
            files=[("files", (k, data)) for k, data in pdfs.items()],
        ).status_code
        == 200
    )
    from time import sleep

    for _ in range(150):
        if api.get("/api/scans/f1").json()["status"] == "done":
            break
        sleep(0.05)
    assert api.get("/api/records?q=tc8193").json()["snippets"] == {
        "note": "f1.pdf · Order TC8193"
    }
    assert api.get("/api/files/f2").content == pdfs["f2"]
    assert (
        api.patch(
            "/api/workspace",
            json={"revision": 1, "entries": [doc["entries"][0] | {"files": []}]},
        ).status_code
        == 200
    )
    assert api.get("/api/records?q=tc8193").json()["total"] == 0
