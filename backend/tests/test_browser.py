"""Run against a fresh temporary database and a clean browser profile."""

import json
import os
import socket
import time
from io import BytesIO
from threading import Thread
from zipfile import ZipFile

import pytest
import uvicorn

from backend.config import ROOT, Config
from backend.main import create_app

from .test_api import PASSWORD, SAMPLE_PHONE, sample

CALLBACK = f"回访电话 {SAMPLE_PHONE[:3]} {SAMPLE_PHONE[3:7]} {SAMPLE_PHONE[7:]}"

pytestmark = pytest.mark.skipif(
    os.getenv("SG_BROWSER_TEST") != "1", reason="opt-in browser test"
)


@pytest.mark.parametrize("workflow", ["full", "organize", "v5"])
def test_ui(config, workflow):
    from playwright.sync_api import sync_playwright

    assert (ROOT / "dist" / "index.html").is_file()
    cfg = Config(config.url, config.files, local_setup=True)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(create_app(cfg), log_level="warning", proxy_headers=False)
        )
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            with sync_playwright() as pw:
                # Use software rendering for the canvas on headless macOS sessions.
                browser = pw.chromium.launch(
                    channel="chrome", headless=True, args=["--disable-gpu"]
                )
                try:
                    flow = {
                        "full": exercise,
                        "organize": exercise_organize,
                        "v5": exercise_v5,
                    }[workflow]
                    flow(browser, f"http://127.0.0.1:{port}/")
                finally:
                    browser.close()
        finally:
            server.should_exit = True
            thread.join(10)


def exercise(browser, url):
    from playwright.sync_api import expect

    errors = []
    expect.set_options(timeout=20000)
    page = browser.new_page(viewport={"width": 1280, "height": 850})
    page.set_default_timeout(20000)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "response",
        lambda r: errors.append(f"{r.status} {r.url}") if r.status >= 400 else None,
    )
    page.on(
        "console", lambda msg: errors.append(msg.text) if msg.type == "error" else None
    )

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def click(label):
        button(label).click()

    page.goto(url)
    expect(button("设置密码并进入")).to_be_visible()
    # Emulate a v1 workspace with a user file and an older client revision.
    doc = sample()
    doc["revision"] = 9
    doc["entries"][0]["files"] = [
        {"id": "v1-file", "name": "原始附件.txt", "type": "text/plain", "size": 6}
    ]
    page.evaluate(
        """doc => new Promise((resolve,reject)=>{
        const req=indexedDB.open("shiguang-personal",1)
        req.onupgradeneeded=()=>{req.result.createObjectStore("space");req.result.createObjectStore("files")}
        req.onerror=()=>reject(req.error)
        req.onsuccess=()=>{
            const db=req.result,tx=db.transaction(["space","files"],"readwrite")
            tx.objectStore("space").put(doc,"local")
            tx.objectStore("files").put(new Blob(["legacy"]),"v1-file")
            tx.oncomplete=()=>{db.close();resolve()}
            tx.onerror=()=>reject(tx.error)
        }
    })""",
        doc,
    )
    page.get_by_label("新密码", exact=True).fill(PASSWORD)
    page.get_by_label("确认密码").fill(PASSWORD)
    click("设置密码并进入")
    click("文件管理")
    page.locator(".sg-record").first.click()
    expect(page.locator("pre")).to_have_text("legacy")
    click("关闭预览")
    page.locator("input[type=file]").set_input_files(
        {"name": "测试.txt", "mimeType": "text/plain", "buffer": b"browser upload"}
    )
    click("保存记录")
    expect(button("编辑记录")).to_be_visible()
    click("关闭面板")
    page.reload()
    expect(page.locator(".sg-record")).to_have_count(2)
    page.locator(".sg-record").filter(has_text="测试.txt").click()
    expect(page.locator("pre")).to_have_text("browser upload")
    with page.expect_download() as download:
        click("下载附件")
    assert download.value.path().read_bytes() == b"browser upload"
    click("关闭预览")
    click("数据中心")
    with page.expect_response(
        lambda res: "/api/records?" in res.url and "q=" in res.url
    ):
        page.get_by_label("搜索记录").fill("王小明 产品")
    expect(page.locator(".sg-row")).to_have_count(1)
    click("新建记录")
    page.get_by_placeholder("给记录起个标题").fill("浏览器测试")
    page.get_by_placeholder("写下原始内容…").fill("测试内容")
    click("保存记录")
    click("编辑记录")
    page.get_by_placeholder("给记录起个标题").fill("更新标题")
    click("保存记录")
    click("切换收藏")
    click("关闭面板")
    click("我的收藏")
    expect(page.get_by_text("更新标题", exact=True)).to_be_visible()
    with page.expect_response(lambda res: "/api/statistics?" in res.url):
        click("数据分析")
    click("记录")
    expect(page.locator(".sg-body canvas").first).to_be_visible()
    click("个人空间设置")
    click("数据管理")
    with page.expect_download() as download:
        click("导出备份")
    backup = download.value.path().read_bytes()
    with ZipFile(BytesIO(backup)) as z:
        assert len(json.loads(z.read("workspace.json"))["entries"]) == 3
    with page.expect_download() as legacy:
        click("导出旧版浏览器数据")
    assert json.loads(legacy.value.path().read_bytes())["data"]["revision"] == 9
    page.once("dialog", lambda d: d.accept())
    with page.expect_response(lambda res: res.request.method == "PUT"):
        page.locator("input[type=file]").set_input_files(
            {"name": "test.zip", "mimeType": "application/zip", "buffer": backup}
        )
    click("个人设置")
    click("退出登录")
    expect(button("登录")).to_be_visible()
    page.close()
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(url)
    page.get_by_label("个人空间密码").fill(PASSWORD)
    click("登录")
    click("打开导航")
    click("数据中心")
    expect(page.get_by_text("更新标题", exact=True)).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.set_viewport_size({"width": 1152, "height": 800})
    click("智能助手")
    page.get_by_label("输入问题或记录").fill("近 30 天花了多少？")
    click("发送")
    page.wait_for_url("**/#/chat/*")
    page.reload()
    expect(page.get_by_text("近 30 天花了多少？", exact=True).first).to_be_visible()
    click("个人空间设置")
    click("数据管理")
    page.once("dialog", lambda d: d.accept())
    click("载入示例")
    expect(button("移除示例")).to_be_visible()
    click("数据中心")
    expect(page.locator(".sg-row")).to_have_count(8)
    click("下一页")
    expect(page.get_by_text("2 / 4", exact=True)).to_be_visible()
    click("个人空间设置")
    click("数据管理")
    page.once("dialog", lambda d: d.accept())
    click("移除示例")
    expect(button("载入示例")).to_be_visible()
    click("数据中心")
    expect(page.locator(".sg-row")).to_have_count(3)
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.keyboard.press("Control+k")
    search = page.get_by_role("searchbox", name="全局搜索")
    search.fill("更新标题")
    expect(page.locator(".hit")).to_have_count(1)
    search.press("Enter")
    expect(button("编辑记录")).to_be_visible()
    click("删除")
    click("移到回收站")
    click("个人空间设置")
    click("数据管理")
    expect(page.get_by_text("本机存储")).to_be_visible()
    page.get_by_role("button", name="回收站", exact=False).click()
    page.locator(".trash-line").filter(has_text="更新标题").get_by_role(
        "button", name="恢复", exact=True
    ).click()
    click("数据中心")
    expect(page.get_by_text("更新标题", exact=True)).to_be_visible()
    page.keyboard.press("Alt+n")
    page.get_by_placeholder("给记录起个标题").fill("恢复草稿")
    page.get_by_placeholder("写下原始内容…").fill("未完成的文字")
    click("关闭面板")
    click("保留草稿")
    page.reload()
    click("草稿箱")
    page.get_by_text("恢复草稿", exact=True).click()
    expect(page.get_by_placeholder("写下原始内容…")).to_have_value("未完成的文字")
    page.keyboard.press("Control+Enter")
    expect(button("编辑记录")).to_be_visible()
    click("关闭面板")
    click("文件管理")
    page.locator("input[type=file]").set_input_files(
        [
            {"name": f"批量{i}.txt", "mimeType": "text/plain", "buffer": b"hello"}
            for i in range(2)
        ]
    )
    click("分别保存")
    expect(page.locator(".sg-record")).to_have_count(4)
    click("智能助手")
    page.get_by_label("输入问题或记录").fill("今天收到报销 300 元")
    click("发送")
    expect(page.get_by_label("金额类型")).to_have_value("income")
    click("保存记录")
    expect(button("编辑记录")).to_be_visible()
    click("关闭面板")
    click("数据分析")
    click("收入")
    expect(page.locator(".sg-money")).to_have_text("¥300")
    click("支出")
    expect(page.locator(".sg-money")).to_have_text("¥0")
    click("数据中心")
    page.evaluate("""() => {
      const clip=new DataTransfer()
      clip.items.add(new File([new Uint8Array([12,34,56])],"截图.png",{type:"image/png"}))
      window.dispatchEvent(new ClipboardEvent("paste",{clipboardData:clip,cancelable:true}))
    }""")
    expect(page.get_by_placeholder("给记录起个标题")).to_have_value("截图.png")
    click("保存记录")
    expect(button("编辑记录")).to_be_visible()
    click("关闭面板")
    page.keyboard.press("Control+k")
    search = page.get_by_role("searchbox", name="全局搜索")
    search.fill("browser upload")
    expect(page.locator(".hit")).to_have_count(1)
    search.press("Enter")
    expect(page.get_by_role("dialog", name="附件预览")).to_be_visible()
    click("关闭预览")
    expect(search).to_have_value("browser upload")
    click("关闭搜索")
    click("智能助手")
    calls = []
    page.on("request", lambda req: calls.append(req.url))
    page.get_by_label("输入问题或记录").fill("browser upload")
    click("发送")
    expect(page.locator(".sg-source").first).to_be_visible()
    assert not any(url.endswith("/api/workspace?include_trash=false") for url in calls)
    page.locator(".sg-source").first.click()
    expect(page.get_by_role("dialog", name="附件预览")).to_be_visible()
    click("关闭预览")
    click("个人空间设置")
    click("AI 配置")
    expect(page.get_by_label("DeepSeek API Key")).to_be_visible()
    click("文件管理")
    sample_doc = {
        "name": "收据.txt",
        "mimeType": "text/plain",
        "buffer": "商家：拾光咖啡\n订单号 PAY16823\n原报价 260 元，实付 220 元".encode(),
    }
    page.locator("input[type=file]").set_input_files(sample_doc)
    click("保存记录")
    expect(page.get_by_text("待确认信息", exact=True)).to_be_visible()
    click("确认保存")
    expect(page.locator(".sg-drawer .sg-money")).to_have_text("支出 ¥220")
    click("关闭面板")
    page.locator("input[type=file]").set_input_files(sample_doc)
    click("保存记录")
    expect(button("关联已有记录")).to_be_visible()
    click("关联已有记录")
    expect(page.get_by_text("关联凭证 · 收据.txt", exact=False)).to_be_visible()
    click("关闭面板")
    click("数据分析")
    expect(page.locator(".sg-money")).to_have_text("¥220")
    # Test 20 non-sensitive notes and 10 questions on this isolated database.
    cases = [
        ("修空调", "书房空调维修", "云师傅更换电容"),
        ("空调 维修", "书房空调维修", "云师傅更换电容"),
        ("小禾推荐的民宿", "小禾的湖边民宿", "可以带小狗"),
        ("打印机用什么墨盒？", "打印机耗材", "黑色墨盒 805"),
        ("借书卡何时到期？", "借书卡到期日", "有效期至 2032 年"),
        ("为什么推迟导入？", "周会决策", "批量导入延期两周"),
        ("查找会员续费", "云盘会员续费", "按月订阅"),
        ("最近的读书笔记", "历史读书笔记", "读书"),
        ("ZX153691", "家电凭证", "订单编号 ZX153691"),
        ("备用画笔", "备用画笔位置", "画室展架"),
    ]
    docs = list(dict.fromkeys((title, body) for _, title, body in cases))
    docs.extend((f"普通材料{i}", "用于区分结果") for i in range(20 - len(docs)))
    space = page.request.get(url + "api/workspace?brief=true").json()
    entries = [
        sample()["entries"][0]
        | {
            "id": f"accept-{i}",
            "title": title,
            "text": text,
            "cost": None,
            "tags": [],
            "metadata": {},
            "categoryId": space["categories"][0]["id"],
        }
        for i, (title, text) in enumerate(docs)
    ]
    assert page.request.patch(
        url + "api/workspace",
        data={"revision": space["revision"], "entries": entries},
        headers={"X-Shiguang": "1"},
    ).ok
    page.reload()
    for q, title, _ in cases:
        click("智能助手")
        page.get_by_label("输入问题或记录").fill(q)
        click("发送")
        expect(page.locator(".sg-sources")).to_contain_text(title)
    click("智能助手")
    page.get_by_label("输入问题或记录").fill("找一下没有录入的船票 AX9976")
    click("发送")
    expect(page.locator(".sg-answer")).to_contain_text("未找到")
    assert not errors


def exercise_organize(browser, url):
    from playwright.sync_api import expect

    expect.set_options(timeout=20000)
    page = browser.new_page(viewport={"width": 1152, "height": 800})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on(
        "response",
        lambda r: (
            errors.append(str(r.status) + " " + r.url) if r.status >= 400 else None
        ),
    )

    def button(label):
        return page.get_by_role("button", name=label, exact=True)

    def click(label):
        button(label).click()

    doc = sample()
    row = doc["entries"][0]
    doc["entries"] = [
        row
        | {
            "id": f"test-{i}",
            "title": f"普通材料{i}",
            "tags": [],
            "text": "用于区分结果",
            "cost": None,
            "metadata": {"订单号": "SG12345"} if i < 2 else {},
        }
        for i in range(11)
    ]
    from .test_api import HEADERS

    assert page.request.post(
        url + "api/auth/setup", data={"password": PASSWORD}, headers=HEADERS
    ).ok
    assert page.request.put(url + "api/workspace", data=doc, headers=HEADERS).ok
    page.goto(url)
    organize_records(page, url, click, button)
    assert not errors
    page.close()


def organize_records(page, url, click, button):
    from playwright.sync_api import expect

    click("数据中心")
    search = page.get_by_label("搜索记录")
    search.fill("普通材料")
    expect(page.locator(".sg-record")).to_have_count(8)
    page.once("dialog", lambda dialog: dialog.accept("我的材料"))
    click("保存筛选")
    expect(button("我的材料")).to_be_visible()
    page.reload()
    click("我的材料")
    expect(search).to_have_value("普通材料")
    expect(page.locator(".sg-record")).to_have_count(8)
    click("多选")
    click("全选本页")
    click("下一页")
    expect(page.locator(".sg-record")).to_have_count(3)
    page.locator(".sg-record").first.click()
    expect(page.get_by_text("已选 9 条", exact=True)).to_be_visible()
    click("全选 11 条")
    expect(page.get_by_text("已选 11 条", exact=True)).to_be_visible()
    with page.expect_download() as data:
        page.get_by_label("导出记录").select_option("csv")
    assert data.value.path().read_bytes().decode("utf-8-sig").count("普通材料") == 11
    page.get_by_label("批量标签").fill("整理完成")
    page.once("dialog", lambda dialog: dialog.accept())
    click("确认操作")
    expect(button("多选")).to_be_visible()
    click("个人空间设置")
    click("数据管理")
    click("运行检查")
    expect(page.get_by_text("未发现问题", exact=False)).to_be_visible()
    page.get_by_text("最近操作与撤销", exact=True).click()
    page.locator(".history summary").filter(has_text="批量修改").first.click()
    expect(page.locator(".diff").filter(has_text="整理完成").first).to_be_visible()
    page.once("dialog", lambda dialog: dialog.accept())
    click("撤销这次操作")
    expect(
        page.locator(".history summary").filter(has_text="撤销").nth(1)
    ).to_be_visible()
    assert (
        page.request.get(url + "api/records", params={"tag": "整理完成"}).json()[
            "total"
        ]
        == 0
    )
    click("数据中心")
    click("新建记录")
    page.get_by_placeholder("给记录起个标题").fill("例行记录")
    page.get_by_placeholder("写下原始内容…").fill(CALLBACK)
    page.once("dialog", lambda dialog: dialog.accept("回访计划"))
    click("存为模板")
    expect(page.get_by_text("已保存模板 · 回访计划")).to_be_visible()
    click("保存记录")
    expect(button("复制电话")).to_be_visible()
    click("复制电话")
    expect(page.get_by_text("电话已复制", exact=True)).to_be_visible()
    click("关闭面板")
    click("新建记录")
    page.get_by_label("记录模板").select_option(label="回访计划")
    click("应用模板")
    expect(page.get_by_placeholder("写下原始内容…")).to_have_value(CALLBACK)
    click("关闭面板")
    click("放弃修改")
    click("待处理")
    expect(page.get_by_role("heading", name="待处理")).to_be_visible()
    page.get_by_role("button", name="可能重复", exact=False).click()
    expect(button("忽略这对").first).to_be_visible()
    page.set_viewport_size({"width": 390, "height": 844})
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")


def exercise_v5(browser, url):
    from playwright.sync_api import expect

    from .test_api import HEADERS
    from .test_v5 import dossier_data

    expect.set_options(timeout=15000)
    page = browser.new_page(viewport={"width": 1200, "height": 820})
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))

    def click(label):
        page.get_by_role("button", name=label, exact=True).click()

    assert page.request.post(
        url + "api/auth/setup", data={"password": PASSWORD}, headers=HEADERS
    ).ok
    assert page.request.put(
        url + "api/workspace", data=dossier_data(), headers=HEADERS
    ).ok
    page.goto(url + "#/library")
    click("智能助手")
    page.get_by_label("输入问题或记录").fill("上次修书房那台机器找的谁，花了多少？")
    click("发送")
    expect(page.locator(".sg-answer")).to_contain_text("实付 ¥220")
    expect(page.locator(".sg-answer")).to_contain_text("云师傅")
    page.locator("button.sg-link").filter(has_text="实付 · ¥220").first.click()
    expect(page.get_by_role("button", name="编辑记录", exact=True)).to_be_visible()
    click("关闭面板")
    page.get_by_label("输入问题或记录").fill("他的电话呢？")
    click("发送")
    expect(page.locator(".sg-answer").last).to_contain_text(SAMPLE_PHONE)
    click("新对话")
    page.get_by_label("输入问题或记录").fill("最近四周每周跑了多少公里？")
    click("发送")
    expect(page.locator(".sg-answer")).to_contain_text("按周一")
    expect(page.locator("button.sg-source").filter(has_text="无记录")).to_have_count(4)
    page.locator("button.sg-source").filter(has_text="无记录").first.click()
    page.wait_for_url("**/#/library**")
    click("档案与事件")
    page.get_by_placeholder("搜索名称、别名或事件").fill("那台机器")
    page.locator(".sg-source").filter(has_text="书房空调").click()
    expect(page.locator(".sg-record")).to_have_count(3)
    page.get_by_label("档案生效日期").fill("2025-05-01")
    expect(page.locator(".sg-box").filter(has_text="上街").last).to_be_visible()
    page.locator(".sg-record").filter(has_text="维修随记").click()
    page.get_by_text("关联档案与事件", exact=False).first.click()
    page.get_by_label("档案类型").select_option("人物")
    page.get_by_placeholder("档案或事件名称").fill("云师傅")
    click("新建并关联")
    expect(page.get_by_role("button", name="人物 · 云师傅")).to_be_visible()
    click("关闭面板")
    click("分区与隐私 · 全部分区")
    page.get_by_label("验证个人空间密码").fill(PASSWORD)
    click("解锁敏感内容")
    expect(page.get_by_text("全部分区 · 已解锁")).to_be_visible()
    page.locator(".sg-record").filter(has_text="维修随记").click()
    click("编辑记录")
    page.get_by_label("敏感记录").check()
    page.get_by_label("所属分区").select_option("work")
    click("保存记录")
    expect(page.locator(".sg-meta").filter(has_text="敏感").first).to_be_visible()
    click("关闭面板")
    click("分区与隐私 · 全部分区")
    click("立即锁定")
    expect(page.locator(".sg-record")).to_have_count(2)
    page.reload()
    expect(page.locator(".sg-record")).to_have_count(2)
    expect(page.locator(".sg-record").filter(has_text="维修随记")).to_have_count(0)
    page.locator(".sg-record").filter(has_text="收据").click()
    page.set_viewport_size({"width": 390, "height": 844})
    click("补记付款或退款")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    submissions = []

    def delay_save(route):
        if route.request.method == "PATCH":
            submissions.append(route.request.url)
            time.sleep(0.75)
        route.continue_()

    page.route("**/api/workspace", delay_save)
    page.get_by_label("明细金额").fill("30")
    page.once("dialog", lambda d: d.accept())
    click("保存 1 笔明细")
    expect(page.get_by_text("关联凭证 · 退款", exact=False).first).to_be_visible()
    click("关闭面板")
    assert len(submissions) == 1
    assert page.request.get(url + "api/statistics?metric=net").json()["total"] == 190
    assert not errors
    page.close()
