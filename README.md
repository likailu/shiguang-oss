# 拾光 Shiguang

用自己的电脑保存日常记录、收据和文件，按关键词、日期或关联人物找回原文。比如，给空调维修留下一条记录和一张收据，下次就能查到谁来修过、当时付了多少钱。

拾光面向个人使用。一个 Python 进程同时提供网页和接口，数据存入本机 SQLite。日常记录、搜索和统计可以离线使用，无需注册云端账号、配置外部数据库或提供模型密钥。

![拾光首页，展示快速记录、常用提问和最近记录](docs/images/home.png)

## 可以做什么

- **随手记录**　保存文字、图片、PDF 和其他附件，按分类、标签、分区和档案整理。
- **搜索和提问**　搜索标题、正文、附件文字和自定义字段。本地问答使用规则匹配，支持从回答回到原记录核对。
- **看清收支**　区分支出、收入、退款和转账。点击图表查看明细，核对金额或处理重复凭证。
- **自己管理数据**　可导出 Excel、CSV、Markdown，或手动备份整个空间及附件并恢复。

![示例数据的近 30 天支出趋势及对应明细](docs/images/insights.png)

两张截图都来自独立空白环境中的虚构示例。应用内的“示例”标记可帮助区分这些记录。

## 快速开始

以下命令在 macOS 上验证，使用 Python 3.12、Node.js 24 和 pnpm 11.25.0。通过本仓库的 **Code** 按钮克隆或下载源码，进入含有 `package.json` 的项目根目录。首次安装需要联网。

```sh
pnpm install --frozen-lockfile
pnpm run build
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-local.txt
.venv/bin/python -m backend.local
```

打开 [拾光本机页面](http://127.0.0.1:5173/)，设置个人空间密码。全新环境会生成 24 条示例。可以先问“最近 7 天跑了多远？”，再点击回答里的来源查看记录。可在「个人空间设置 → 数据管理」移除示例。

保持终端窗口打开。按 Ctrl+C 停止。以后只需运行最后一行命令，macOS 也可以双击 [启动拾光.command](启动拾光.command)。从 ZIP 解压后如果脚本没有执行权限，可运行 `chmod +x 启动拾光.command`。日常使用无需启动 Node.js。

> **已有其他拾光实例时**，不要在同一地址混用。空白空间会尝试从同一浏览器、同一来源的旧版 IndexedDB 迁移记录和附件。单独试用建议使用独立浏览器配置，并用 `.venv/bin/python -m backend.local --port 5180` 启动，再访问 [试用地址](http://127.0.0.1:5180/)。

## 数据和隐私

| 内容 | 默认处理方式 |
| --- | --- |
| 记录、标签、对话、密码哈希 | 保存在 `.runtime/shiguang.sqlite3` |
| 附件原件 | 保存在 `.runtime/files/` |
| 本机识别 | macOS Vision 和扫描页渲染需要 Xcode 命令行工具。首次使用会编译 Swift 辅助程序 |
| 可选云端识别 | 默认关闭。启用 DeepSeek 后，非敏感记录的图片可能连同元数据一起发送，扫描 PDF 会发送需识别页面的渲染图。测试接口和识别可能产生费用 |
| 识别密钥 | 可通过环境变量 `DEEPSEEK_API_KEY` 提供。网页中保存的密钥以明文存放在 `.runtime/deepseek.json`，请保护好本机目录 |

敏感材料请在首次保存前标记为敏感，或保持云端识别关闭。事后标记无法撤回已发出的请求。默认服务只监听本机回环地址。本机文件和手动导出的备份需要自行保护，登录密码不能代替磁盘加密。

请勿将 `.runtime/`、备份、导出的明细、密钥或个人截图提交到仓库。升级或恢复前建议手动导出完整备份，恢复会替换当前空间。详见[使用指南](docs/guide.md)，其中也包含密码重置、旧数据迁移和可选部署方式。

## 开发与测试

开发时运行 `.venv/bin/python -m backend.local --port 8000`，另开终端运行 `pnpm run dev`。前端在 5173 端口提供热更新。开发服务也会使用当前目录的本机数据，建议使用独立的源码副本。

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

## 反馈与许可

请通过本仓库的 Issues 提供复现步骤、操作系统和版本。请用虚构数据复现，勿贴出私人记录、密钥、完整日志或未脱敏的截图。

拾光的项目代码采用 [MIT 许可证](LICENSE)。第三方库和图标保留各自的许可，见[第三方声明](THIRD_PARTY_NOTICES.md)。
