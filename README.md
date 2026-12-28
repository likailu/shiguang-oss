<h1 align="center">
  <img src="docs/brand/cover.png" width="100%" alt="拾光 Shiguang · 随手记下，随时找回。你的私人生活记忆库">
</h1>

<p align="center">
  <a href="#快速开始"><strong>快速开始</strong></a> ·
  <a href="https://github.com/likailu/shiguang-oss/archive/refs/heads/main.zip">下载源码</a> ·
  <a href="docs/guide.md">指南</a> ·
  <a href="#数据和隐私">隐私</a> ·
  <a href="README.en.md">English</a>
</p>

**拾光**把日常笔记、收据和文件放在自己的电脑里。记下谁来修过空调，附上收据。几个月后搜「修空调」，就能找到当时的记录、实付金额和原件。

记录、搜索和统计都能离线使用，无需云端账号或模型密钥。采用 [MIT 许可证](LICENSE)。

![拾光首页。可以直接记一笔、提问，或查看最近的记录。画面使用虚构示例。](docs/images/home.png)

## 试着问一件小事

全新空间自带 24 条虚构示例。打开「智能助手」，试试下面的问题。点击回答下方的参考记录，就能回到原文核对。

![问答示意。问「谁帮我修的空调？」，可查到云师傅更换了电容，实付 220 元。还可以找小禾推荐的民宿或打印机墨盒型号。](docs/brand/examples.svg)

本地问答按规则匹配和汇总已有记录。也可以按 `Ctrl+K` 或 `⌘K`，用关键词直接搜索标题、正文、附件文字和自定义字段。

## 从一张收据到每月开销

- **留好原件**　把图片、PDF 和其他附件放进记录，按分类、标签或人物整理。搜索命中已识别的文件文字时，可以回到对应页面。
- **核对金额**　分清支出、收入、退款和转账。点开图表中的某一天，逐笔核对明细，检查重复凭证。
- **带走数据**　用 Excel、CSV 或 Markdown 导出记录。需要保留附件原件时，使用完整 ZIP 备份。

![收支分析。虚构示例中，近 30 天支出 807.60 元，图表下方列出了每笔记录。](docs/images/insights.png)

## 快速开始

当前提供源码。以下本机安装步骤已在 **macOS** 上验证，使用 Python 3.12、Node.js 24 和 pnpm 11.25.0。首次安装需要联网。已有 Docker 环境也可以参考 [Docker Compose 私有部署](docs/guide.md#可选的-docker-compose-私有部署)。

### 1. 获取源码

[下载 ZIP](https://github.com/likailu/shiguang-oss/archive/refs/heads/main.zip) 并解压，在含 `package.json` 的目录打开终端。使用 Git 时运行以下命令即可。

```sh
git clone https://github.com/likailu/shiguang-oss.git
cd shiguang-oss
```

### 2. 构建并启动

> **已有拾光数据？** 在同一浏览器、同一地址打开空白空间时，拾光会尝试迁移旧版 IndexedDB 记录和附件。单独试用请使用独立浏览器配置，并在最后一行加上 `--port 5180`，然后访问 [试用地址](http://127.0.0.1:5180/)。

```sh
pnpm install --frozen-lockfile
pnpm run build
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-local.txt
.venv/bin/python -m backend.local
```

### 3. 打开个人空间

默认访问 [http://127.0.0.1:5173/](http://127.0.0.1:5173/)，设置个人空间密码。先问「谁帮我修的空调？」，再点开「书房空调维修」。开始记录自己的生活前，可以在「个人空间设置 → 数据管理」中移除示例。

保持终端窗口打开，按 `Ctrl+C` 停止。以后只需运行最后一行，或在 macOS 双击 [启动拾光.command](启动拾光.command)。从 ZIP 解压后如缺少执行权限，先运行 `chmod +x 启动拾光.command`。日常使用只需一个 Python 进程。

## 数据和隐私

本机版默认只监听 `127.0.0.1`。记录、标签、对话和密码哈希存放在 `.runtime/shiguang.sqlite3`，附件原件在 `.runtime/files/`。**登录密码不会加密磁盘文件或备份。** 请妥善保管这些文件。

| 处理方式 | 数据去向 |
| --- | --- |
| 本机识别 | macOS Vision 和扫描页渲染需要 Xcode 命令行工具。首次使用会在本机编译 Swift 辅助程序。 |
| 可选云端识别 | 默认关闭。启用 DeepSeek 后，非敏感记录的图片可能连同元数据一起发送，扫描 PDF 会发送待识别页的渲染图。接口测试和识别可能产生费用。 |
| 识别密钥 | 可通过环境变量 `DEEPSEEK_API_KEY` 提供。网页中保存的密钥以明文存放在 `.runtime/deepseek.json`。 |

敏感材料请在首次保存前标记为敏感，或保持云端识别关闭。事后标记无法撤回已发出的请求。升级或恢复前请手动导出完整备份，**恢复会替换当前空间**。详见[使用指南](docs/guide.md)。

## 开发与测试

前端使用 Vue 和 TypeScript，后端使用 FastAPI，本机版使用 SQLite。开发服务也会使用当前目录的本机数据，建议使用独立的源码副本。

<details>
<summary>展开查看开发、检查和测试命令</summary>

运行 `.venv/bin/python -m backend.local --port 8000`，另开终端运行 `pnpm run dev`。前端在 5173 端口提供热更新。

```sh
pnpm run check
pnpm run test
.venv/bin/python -m pip install pytest==9.2.0 httpx2==2.18.1 playwright==1.66.1
.venv/bin/python -m pytest -q backend/tests
```

SQLite 测试使用临时数据库。不要将 `TEST_DATABASE_URL` 指向任何有用的数据。可选浏览器与本机识别测试需要 macOS、Chrome、Xcode 命令行工具和已构建的前端。

```sh
pnpm run build
SG_BROWSER_TEST=1 .venv/bin/python -m pytest -q backend/tests/test_browser.py backend/tests/test_stage4.py
```

</details>

## 反馈与许可

欢迎在 [Issues](https://github.com/likailu/shiguang-oss/issues) 提交建议或报告问题。请注明操作系统、版本和复现步骤，使用虚构数据。请勿公开私人记录、密钥、完整日志或未脱敏截图，也请勿提交 `.runtime/`、备份和导出的明细。

[MIT 许可证](LICENSE) · [第三方声明](THIRD_PARTY_NOTICES.md) · [品牌素材](docs/brand/README.md)
