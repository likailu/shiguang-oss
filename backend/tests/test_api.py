import json

from fastapi.testclient import TestClient

from backend.main import create_app

# Generated pattern for local text parsing only. Never dial or send messages.
SAMPLE_PHONE = "14" + "0" * 9
PASSWORD = "test-only-1234"
SETUP = {"password": PASSWORD, "token": "test-bootstrap"}
HEADERS = {"X-Shiguang": "1"}


def sample():
    at = "2026-07-01T07:00:00.000Z"
    return {
        "version": 1,
        "revision": 0,
        "categories": [
            {
                "id": "book",
                "name": "阅读",
                "fields": ["来源"],
                "color": "#00aabb",
                "dark": "#aaaaaa",
                "icon": "book",
            }
        ],
        "tags": ["产品", "工作"],
        "chats": [
            {
                "id": "chat",
                "questions": [{"text": "最近读什么", "at": at}],
                "sample": False,
            }
        ],
        "prefs": {
            "name": "测试",
            "theme": "dark",
            "art": True,
            "compact": False,
            "suggestions": True,
            "confirmClassification": True,
            "model": "",
            "endpoint": "",
        },
        "entries": [
            {
                "id": "note",
                "title": "读书",
                "text": "产品设计 50%",
                "date": "2026-07-01",
                "time": "15:00",
                "createdAt": at,
                "updatedAt": at,
                "categoryId": "book",
                "cost": 2.3,
                "km": None,
                "metadata": {"来源": "王小明"},
                "tags": ["工作", "产品"],
                "favorite": True,
                "files": [],
                "source": "手动录入",
            }
        ],
    }


def test_auth(config):
    with TestClient(create_app(config)) as c:
        assert c.get("/api/health").json() == {"ok": True}
        assert c.get("/api/workspace").status_code == 401
        assert c.get("/api/files/abc").status_code == 401
        assert c.get("/api/records").status_code == 401
        assert c.post("/api/auth/setup", json=SETUP).status_code == 403
        c.headers.update(HEADERS)
        assert c.get("/api/auth/status").json()["tokenRequired"]
        assert c.post("/api/auth/setup", json={"password": PASSWORD}).status_code == 403
        assert (
            c.post("/api/auth/setup", json=SETUP | {"password": "tiny"}).status_code
            == 422
        )
        response = c.post("/api/auth/setup", json=SETUP)
        assert (
            response.status_code == 200
            and "httponly" in response.headers["set-cookie"].lower()
        )
        assert c.post("/api/auth/setup", json=SETUP).status_code == 409
        session = c.cookies.get("sg_session")
        assert (
            c.post(
                "/api/auth/password",
                json={"current": PASSWORD, "password": PASSWORD + "1"},
            ).status_code
            == 200
        )
        with TestClient(create_app(config), cookies={"sg_session": session}) as other:
            assert other.get("/api/workspace").status_code == 401
        assert c.post("/api/auth/logout").status_code == 200
        assert c.post("/api/auth/login", json=SETUP).status_code == 401
        assert (
            c.post("/api/auth/login", json={"password": PASSWORD + "1"}).status_code
            == 200
        )


def test_data(api, config):
    c = api
    assert c.get("/api/workspace").json() is None
    original = sample()
    response = c.put("/api/workspace", json=original)
    assert response.status_code == 200, response.text
    assert c.get("/api/workspace").json() == original | {"revision": 1}
    assert c.put("/api/workspace", json=original).status_code == 409
    copy = original["entries"][0] | {
        "id": "note2",
        "date": "2026-07-02",
        "favorite": False,
        "tags": ["工作"],
        "cost": 1.01,
    }
    assert (
        c.patch("/api/workspace", json={"revision": 1, "entries": [copy]}).status_code
        == 200
    )
    for filters, total in [
        ({"q": "王小明 阅读 50% 2.3"}, 1),
        ({"q": "_"}, 0),
        ({"favorite": True}, 1),
        ({"tag": ["工作", "产品"]}, 1),
        ({"start": "2026-07-02"}, 1),
        ({"category": "invalid"}, 0),
    ]:
        assert c.get("/api/records", params=filters).json()["total"] == total
    assert c.get("/api/records?page=2&size=1").json()["entries"][0]["id"] == "note"
    assert c.get("/api/records/note2").json()["entry"] == copy
    assert c.get("/api/statistics?metric=cost").json() == {
        "revision": 2,
        "total": 3.31,
        "days": {"2026-07-01": 2.3, "2026-07-02": 1.01},
        "categories": {"book": 3.31},
    }
    assert (
        c.patch("/api/workspace", json={"revision": 2, "tags": ["产品"]}).status_code
        == 422
    )
    assert c.get("/api/revision").json()["revision"] == 2
    assert (
        c.patch(
            "/api/workspace",
            json={
                "revision": 2,
                "delete": ["note"],
                "entries": [copy | {"title": "更新"}],
                "chats": [],
            },
        ).status_code
        == 200
    )
    with TestClient(create_app(config), headers=HEADERS) as restarted:
        assert restarted.post("/api/auth/login", json=SETUP).status_code == 200
        data = restarted.get("/api/workspace").json()
        assert data["entries"] == [copy | {"title": "更新"}] and not data["chats"]
        assert restarted.get("/api/records/note").status_code == 404


def test_attachment(api, config):
    c = api
    doc = sample()
    e = doc["entries"][0]
    f = {"id": "attachment", "name": "../示例.txt", "size": 3, "type": "text/plain"}
    e["files"] = [f]

    def save(payload, content):
        return c.put(
            "/api/workspace",
            data={"payload": json.dumps(payload)},
            files={"files": ("attachment", content)},
        )

    assert c.put("/api/workspace", json=doc).status_code == 422
    assert save(doc, b"ab").status_code == 422
    assert save(doc, b"abc").status_code == 200
    assert c.get("/api/files/attachment").content == b"abc"
    assert c.get("/api/records", params={"q": "示例.txt"}).json()["total"] == 1
    assert (
        c.patch(
            "/api/workspace", json={"revision": 1, "entries": [e | {"favorite": False}]}
        ).status_code
        == 200
    )
    doc["revision"] = 2
    assert save(doc | {"tags": []}, b"def").status_code == 422
    assert len(list(config.files.iterdir())) == 1
    assert c.get("/api/files/attachment").content == b"abc"
    assert save(doc, b"def").status_code == 200
    assert c.get("/api/files/attachment").content == b"def"
    assert len(list(config.files.iterdir())) == 1
    assert (
        c.patch("/api/workspace", json={"revision": 3, "delete": ["note"]}).status_code
        == 200
    )
    assert c.get("/api/files/attachment").status_code == 404
    assert len(list(config.files.iterdir())) == 1
    assert c.get("/api/records?trash=true").json()["total"] == 1
    assert (
        c.patch("/api/workspace", json={"revision": 4, "restore": ["note"]}).status_code
        == 200
    )
    assert c.get("/api/files/attachment").content == b"def"
    assert (
        c.patch("/api/workspace", json={"revision": 5, "purge": ["note"]}).status_code
        == 422
    )
    assert (
        c.patch("/api/workspace", json={"revision": 5, "delete": ["note"]}).status_code
        == 200
    )
    assert (
        c.patch("/api/workspace", json={"revision": 6, "purge": ["note"]}).status_code
        == 200
    )
    assert not list(config.files.iterdir())


def test_change_tags_and_category(api):
    data = sample()
    assert api.put("/api/workspace", json=data).status_code == 200
    book = data["categories"][0]
    entry = data["entries"][0]
    moved = entry | {"categoryId": "new", "tags": ["改名"]}
    result = api.patch(
        "/api/workspace",
        json={
            "revision": 1,
            "categories": [book | {"id": "new", "name": "其他"}],
            "tags": ["改名"],
            "entries": [moved],
        },
    )
    assert result.status_code == 200
    assert api.get("/api/workspace").json()["entries"] == [moved]
    invalid = moved | {"cost": -1}
    assert (
        api.patch(
            "/api/workspace", json={"revision": 2, "entries": [invalid]}
        ).status_code
        == 422
    )
    assert api.get("/api/revision").json() == {"revision": 2}


def test_parallel_edit(api):
    from concurrent.futures import ThreadPoolExecutor

    data = sample()
    assert api.put("/api/workspace", json=data).status_code == 200

    def submit(title):
        entry = data["entries"][0] | {"title": title}
        return api.patch(
            "/api/workspace", json={"revision": 1, "entries": [entry]}
        ).status_code

    with ThreadPoolExecutor(2) as pool:
        statuses = list(pool.map(submit, ["电脑", "手机"]))
    assert sorted(statuses) == [200, 409]
    winner = "电脑" if statuses[0] == 200 else "手机"
    assert api.get("/api/records/note").json()["entry"]["title"] == winner
