"""Synthetic V5 local inbox benchmark. No user space, network, or cloud key."""

import os
import statistics
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from backend.config import Config
from backend.main import create_app
from backend.tests.test_api import HEADERS, SETUP, sample
from backend.tests.test_stage4 import upload, wait


def main():
    os.environ.pop("DEEPSEEK_API_KEY", None)
    with tempfile.TemporaryDirectory() as temp:
        folder = Path(temp)
        cfg = Config(
            f"sqlite+pysqlite:///{folder / 'trial.sqlite3'}",
            folder / "files",
            bootstrap="test-bootstrap",
        )
        with TestClient(create_app(cfg), headers=HEADERS) as api:
            api.post("/api/auth/setup", json=SETUP).raise_for_status()
            doc = sample()
            row = doc["entries"][0] | {
                "cost": None,
                "tags": [],
                "metadata": {},
                "date": "2026-12-01",
            }
            doc["entries"] = [
                row
                | {
                    "id": "m" + str(i),
                    "title": "材料" + str(i),
                    "text": ("家用空调维修资料记录。" * 100)
                    + "订单号 SG"
                    + str(i + 100000),
                }
                for i in range(5000)
            ]
            api.put("/api/workspace", json=doc).raise_for_status()
            for kind in (
                "5000 notes",
                "plus long extracted text",
                "plus long text and OCR",
            ):
                if kind == "plus long text and OCR":
                    content = (
                        "收据 合成识别材料 " * 4000 + "订单号 SG100018 实付 238 元"
                    )
                    with patch(
                        "backend.vision.recognize",
                        return_value=(content, "模拟 OCR", ""),
                    ):
                        upload(api, b"dummy receipt", row_id="receipt")
                        assert wait(api)["status"] == "done"
                if kind == "plus long extracted text":
                    upload(
                        api,
                        ("家用空调维修资料记录。" * 50000 + "订单号 SG100017").encode(),
                        "manual.txt",
                        "manual",
                        "text/plain",
                    )
                for path in [
                    "/api/records?q=SG100017",
                    "/api/inbox",
                    "/api/duplicates",
                ]:
                    times = []
                    for _ in range(4):
                        t = time.perf_counter()
                        data = api.get(path)
                        data.raise_for_status()
                        times.append(1000 * (time.perf_counter() - t))
                    print(
                        kind,
                        path,
                        round(statistics.median(times[1:]), 1),
                        "ms",
                        flush=True,
                    )


if __name__ == "__main__":
    main()
