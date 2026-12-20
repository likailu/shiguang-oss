"""Run via .venv/bin/python -m scripts.benchmark_search using temporary synthetic data."""

import gc
import json
import tracemalloc
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from fastapi.testclient import TestClient

from backend.config import Config
from backend.main import create_app
from backend.tests.test_api import HEADERS, SETUP, sample


def measure(api, urls):
    def run():
        begin = perf_counter()
        result = []
        for path in urls:
            response = api.get("/api/" + path)
            response.raise_for_status()
            result.append(response.content)
        return (
            round((perf_counter() - begin) * 1000, 1),
            sum(map(len, result)),
            json.loads(result[-1]),
        )

    run()
    times = [run()[0] for _ in range(3)]
    gc.collect()
    tracemalloc.start()
    _, size, data = run()
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(
        ", ".join(urls), size, "bytes,", median(times), "ms,", peak, "Python peak bytes"
    )
    return data


def main():
    with TemporaryDirectory() as directory:
        folder = Path(directory)
        cfg = Config(
            f"sqlite+pysqlite:///{folder / 'bench.sqlite3'}",
            folder / "files",
            bootstrap="test-bootstrap",
        )
        with TestClient(create_app(cfg), headers=HEADERS) as api:
            api.post("/api/auth/setup", json=SETUP).raise_for_status()
            doc = sample()
            doc["chats"][0]["questions"][0]["text"] = "空调维修支出"
            doc["entries"] = [
                doc["entries"][0]
                | {
                    "id": f"n{i}",
                    "title": ("空调维修" if i % 10 == 0 else "读书笔记") + str(i),
                }
                for i in range(10000)
            ]
            api.put("/api/workspace", json=doc).raise_for_status()
            old = measure(api, ["workspace?include_trash=false"])
            assert len(old["entries"]) == 10000
            new = measure(
                api,
                [
                    "history/chat",
                    "records?scope=personal&metric=cost&summary=true&size=12&q=空调维修",
                ],
            )
            assert (
                new["total"] == 1000
                and new["sums"]["book"] == 2300
                and len(new["entries"]) == 12
            )


if __name__ == "__main__":
    main()
