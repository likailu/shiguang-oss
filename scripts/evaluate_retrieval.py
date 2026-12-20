"""Reproducible local retrieval trial using only synthetic entries and a temporary SQLite."""

import json
import math
import os
import random
import re
import statistics
import subprocess
import tempfile
import time
import tracemalloc
from collections import Counter
from pathlib import Path

from fastapi.testclient import TestClient

from backend.config import ROOT, Config
from backend.main import create_app
from backend.tests.test_api import HEADERS, SAMPLE_PHONE, SETUP, sample

# Each row is a description, an optional confirmed user alias, and a held-out question.
CASES = [
    ("书房空调", "书房那台机器", "云师傅更换电容", "上次修书房那台机器找的谁？"),
    ("客厅路由器", "客厅无线网", "型号 AX3000", "客厅无线网的型号？"),
    ("喷墨打印机", "家里的打印机", "墨盒型号 PG840", "家里的打印机用哪款墨盒？"),
    ("山湖民宿", "小禾推荐的住处", "沿湖可以带狗", "小禾推荐的住处在哪里？"),
    ("蓝老师", "钢琴老师", f"电话 {SAMPLE_PHONE}", "钢琴老师的电话是多少？"),
    ("老家房子", "父母家", "楼下有访客车位", "父母家怎么停车？"),
    ("搬家清单", "换房计划", "收纳箱十二个", "换房计划要几个箱子？"),
    ("云盘订阅", "同步盘", "年度续费记录", "同步盘续费记录"),
    ("游泳馆", "小区泳池", "周一闭馆", "小区泳池哪天不开？"),
    ("华南项目", "南区改版", "排期调整到三月", "南区改版的排期"),
    ("儿科挂号", "复诊预约", "门诊楼四层", "复诊预约在哪里？"),
    ("通勤单车", "小白车", "内胎尺寸 700C", "小白车内胎尺寸"),
    ("洗衣机", "", "滤网清理步骤", "洗衣机"),
    ("备用画笔", "", "存放在画室展架", "备用画笔在哪里"),
    ("借书卡", "", "有效期到 2032 年", "借书卡何时到期？"),
    ("保险合同", "", "合同编号 PX123418", "PX123418"),
    ("耳机订单", "", "订单号 HF614568", "HF614568"),
    ("行李寄存", "", "提取码 BX77982", "BX77982"),
    ("办公室绿植", "", "浇水频率一周一次", "办公室绿植"),
    ("会议纪要", "", "复盘客户反馈", "查找会议纪要"),
    ("星湖照片", "", "傍晚在观景台拍摄", "星湖照片"),
    ("咖啡机", "", "双份浓缩模式", "咖啡机"),
    ("妈妈生日", "", "订了芝士蛋糕", "查找妈妈生日"),
    ("阅读笔记", "", "重读设计心理学", "阅读笔记"),
    ("运动鞋", "", "订单编号 SH885538", "SH885538"),
    ("地铁卡", "", "余额查询流程", "地铁卡"),
    ("书房灯泡", "", "色温三千开尔文", "书房灯泡"),
    ("旅行相册", "", "第一次去北海", "海边度假时拍的影像"),
    ("车辆保养", "", "换机油和机滤", "汽车做维护的资料"),
    ("小区停车证", "", "地下车库通行卡", "进地下停车场需要什么证件？"),
]
MISSING = [
    "火星船票 ZQ78431",
    "极地航行保险 AL10073",
    "书房空调的保修期？",
    "通勤单车的电话？",
    "蓝老师的地址？",
]


def unit(x):
    norm = math.sqrt(sum(v * v for v in x)) or 1
    return [v / norm for v in x]


def dot(x, y):
    return sum(a * b for a, b in zip(x, y))


def terms(s):
    s = "".join(re.findall(r"[一-龥A-Za-z0-9]", s.lower()))
    return Counter([*s, *[s[i : i + 2] for i in range(len(s) - 1)]])


def lsa(texts, questions):
    # Power iteration on the TF-IDF document Gram matrix. Fit only on documents.
    counts = list(map(terms, texts))
    weights = {
        k: 1 + math.log((len(texts) + 1) / (1 + sum(k in c for c in counts)))
        for k in sorted(set().union(*counts))
    }

    def vec(c):
        return unit([c.get(k, 0) * w for k, w in weights.items()])

    docs = list(map(vec, counts))
    matrix = [[dot(x, y) for x in docs] for y in docs]
    axes = []
    rand = random.Random(5)
    for _ in range(16):
        x = [rand.random() - 0.5 for _ in docs]
        for _ in range(40):
            x = [dot(row, x) for row in matrix]
            for old in axes:
                weight = dot(old, x)
                x = [v - weight * y for v, y in zip(x, old)]
            x = unit(x)
        axes.append(x)
    basis = [unit([dot(axis, col) for col in zip(*docs)]) for axis in axes]

    def project(vec):
        return unit([dot(vec, b) for b in basis])

    return (
        [project(x) for x in docs],
        lambda i: project(vec(terms(questions[i]))),
        len(json.dumps([weights, basis]).encode()),
    )


def run(api):
    queries = [c[3] for c in CASES] + MISSING
    base = sample()
    rows = [
        base["entries"][0]
        | {
            "id": "case-" + str(i),
            "text": text,
            "title": title,
            "tags": [],
            "cost": None,
            "metadata": {},
        }
        for i, (title, _, text, _) in enumerate(CASES)
    ]
    base["entries"] = rows
    plans = json.loads(
        subprocess.check_output(
            [
                "node",
                "--experimental-strip-types",
                "--input-type=module",
                "-e",
                """
import {questionParams} from './src/data/answers.ts'
const data=JSON.parse(process.argv[1])
console.log(JSON.stringify(data.q.map(text=>Object.fromEntries(questionParams({text,at:'2026-12-19T12:00:00'},data,'personal')))))
""",
                json.dumps({"categories": base["categories"], "q": queries}),
            ],
            cwd=ROOT,
            text=True,
        )
    )
    tracemalloc.start()
    docs = [title + " " + alias + " " + text for title, alias, text, _ in CASES]
    before = time.perf_counter()
    vectors, project, size = lsa(docs, queries)
    elapsed = (time.perf_counter() - before) * 1000
    peak = tracemalloc.get_traced_memory()[1]
    tracemalloc.stop()
    print(
        "LSA fit ms",
        round(elapsed, 1),
        "peak python bytes",
        peak,
        "estimated serialized basis bytes",
        size,
    )

    def rank(i, mode):
        q = queries[i]
        if mode:
            response = api.post("/api/recall", json={"text": q, "at": "2026-12-19"})
            response.raise_for_status()
            hit = response.json()
            if hit:
                if "没有找到明确" in hit["answer"] or "无法判断" in hit["answer"]:
                    return []
                return [row["id"] for row in hit["entries"][:3]]
        resp = api.get("/api/records", params=plans[i])
        resp.raise_for_status()
        found = [x["id"] for x in resp.json()["entries"][:3]]
        if mode == 2 and not re.search(r"[A-Z]{2}[0-9]+|1[3-9]\d{9}", q):
            target = project(i)
            scores = sorted(
                ((dot(target, vec), n) for n, vec in enumerate(vectors)), reverse=True
            )
            for score, n in scores:
                key = "case-" + str(n)
                if score >= 0.62 and key not in found:
                    found.append(key)
        return found[:3]

    for mode in range(3):
        if mode == 1:
            for n, (name, alias, _, _) in enumerate(CASES):
                rows[n]["context"] = {
                    "cards": [
                        {
                            "id": f"topic-{n}",
                            "name": name,
                            "kind": "物品",
                            "aliases": [alias] if alias else [],
                        }
                    ],
                    "facts": [],
                }
            base["revision"] = 1
        if mode != 2:
            api.put("/api/workspace", json=base).raise_for_status()
        times = []
        missed = []
        false = []
        for i, q in enumerate(queries):
            t = time.perf_counter()
            results = rank(i, mode)
            times.append((time.perf_counter() - t) * 1000)
            if i < len(CASES) and "case-" + str(i) not in results:
                missed.append(i + 1)
            if i >= len(CASES) and results:
                false.append(q)
        # Measure allocation separately so tracing never affects timings.
        import gc

        gc.collect()
        tracemalloc.start()
        for i in range(len(queries)):
            rank(i, mode)
        query_peak = tracemalloc.get_traced_memory()[1]
        tracemalloc.stop()
        with api.app.state.db.connect() as connection:
            pages = connection.exec_driver_sql("PRAGMA page_count").scalar_one()
            disk = pages * connection.exec_driver_sql("PRAGMA page_size").scalar_one()
        print(
            ("keywords", "dossiers", "dossiers+LSA")[mode],
            "peak query Python bytes",
            query_peak,
            "database bytes",
            disk,
            "hits",
            len(CASES) - len(missed),
            "missed",
            missed,
            "abstain",
            len(MISSING) - len(false),
            "p50 ms",
            round(statistics.median(times), 2),
            "p95 ms",
            round(sorted(times)[math.ceil(len(times) * 0.95) - 1], 2),
        )
        for term, index in [
            (SAMPLE_PHONE, 4),
            ("PX123418", 15),
            ("HF614568", 16),
            ("BX77982", 17),
            ("SH885538", 24),
        ]:
            assert api.get("/api/records", params={"q": term}).json()["entries"][0][
                "id"
            ] == "case-" + str(index)
        assert not false and (mode == 0 or len(missed) <= 3)


if __name__ == "__main__":
    os.environ.pop("DEEPSEEK_API_KEY", None)
    with tempfile.TemporaryDirectory() as temp:
        cfg = Config(
            f"sqlite+pysqlite:///{temp}/trial.sqlite3",
            Path(temp) / "files",
            bootstrap="test-bootstrap",
        )
        with TestClient(create_app(cfg), headers=HEADERS) as api:
            api.post("/api/auth/setup", json=SETUP).raise_for_status()
            run(api)
