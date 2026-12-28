<h1 align="center">
  <img src="docs/brand/cover-en.png" width="100%" alt="Shiguang 拾光 · Save it now. Find it later. Local notes, files and expenses.">
</h1>

<p align="center">
  <a href="#quick-start"><strong>Quick start</strong></a> ·
  <a href="https://github.com/likailu/shiguang-oss/archive/refs/heads/main.zip">Source ZIP</a> ·
  <a href="#data-and-privacy">Privacy</a> ·
  <a href="README.md">中文</a>
</p>

**Shiguang** keeps notes, receipts and files on your computer. Save a repair receipt alongside a short note. Months later, you can look up who fixed the air conditioner, what you paid and the original receipt.

Everyday searches, notes and spending reports work offline. You don't need a cloud account or a model API key. The interface and built-in questions are in **Simplified Chinese**.

![Shiguang home screen showing quick entry, suggested questions and recent sample records](docs/images/home.png)

## Try the sample records

A fresh workspace includes 24 fictional records. In **智能助手** (Assistant), paste a question below, then open the referenced note to check the details. Answers use local rules and stored records.

| Try this in the app | What you'll find |
| --- | --- |
| 谁帮我修的空调？ | Who repaired the air conditioner. The technician replaced a capacitor and charged ¥220. |
| 小禾推荐的民宿 | A friend's recommendation for a dog-friendly guesthouse by the lake. |
| 打印机用什么墨盒？ | Which ink cartridges to buy and where the spares are stored. |

Press `Ctrl+K` or `⌘K` to search titles, notes, indexed attachment text and custom fields.

## Follow a payment back to the receipt

- Attach images, PDFs and other files to a record. Organize them by tag, category or person.
- Track expenses, income, refunds and transfers separately. Select a day in a chart to inspect the entries.
- Export records to Excel, CSV or Markdown. Use a full ZIP backup to include original attachments.

![Spending over 30 days with an itemized list of transactions, using fictional data](docs/images/insights.png)

## Quick start

This is a source distribution. The local setup below was tested on **macOS** with Python 3.12, Node.js 24 and pnpm 11.25.0. The first installation requires internet access. A [Docker Compose guide in Chinese](docs/guide.md#可选的-docker-compose-私有部署) is also available.

[Download and extract the ZIP](https://github.com/likailu/shiguang-oss/archive/refs/heads/main.zip) and open a terminal in the directory containing `package.json`, or use Git.

```sh
git clone https://github.com/likailu/shiguang-oss.git
cd shiguang-oss
```

> **Already using Shiguang?** An empty workspace can import legacy IndexedDB records and attachments from the same browser origin. To test separately, use a fresh browser profile, append `--port 5180` to the last command and open [the alternate address](http://127.0.0.1:5180/).

```sh
pnpm install --frozen-lockfile
pnpm run build
python3.12 -m venv .venv
.venv/bin/python -m pip install -r backend/requirements-local.txt
.venv/bin/python -m backend.local
```

Open [http://127.0.0.1:5173/](http://127.0.0.1:5173/) and set a workspace password. You can remove the examples in **个人空间设置 → 数据管理** (Workspace settings → Data management).

Keep the terminal open. Press `Ctrl+C` to stop. On subsequent starts, run only the last command or double-click [启动拾光.command](启动拾光.command) on macOS. If needed, run `chmod +x 启动拾光.command` after extracting the ZIP.

## Data and privacy

The local server binds to `127.0.0.1` by default. A single Python process serves the Vue interface and the FastAPI endpoints. SQLite stores local records, conversations, tags and password hashes in `.runtime/shiguang.sqlite3`. Original files live in `.runtime/files/`.

- **Local OCR** uses macOS Vision. Local image recognition and scanned page rendering require the Xcode Command Line Tools to compile a Swift helper on first use.
- **Cloud OCR** is off by default. If you enable DeepSeek, non-sensitive images may be sent with metadata, along with rendered pages of scanned PDFs. Connection tests and recognition may incur charges. Mark sensitive records before saving them. Marking a record later cannot recall an earlier request.
- **API keys** can be supplied via `DEEPSEEK_API_KEY`. Keys saved in the interface are stored in plain text in `.runtime/deepseek.json`.
- **Backups** can contain sensitive data. The workspace password does not encrypt local files or backups. Export a full backup before upgrading or restoring. Restoring replaces the current workspace.

## Feedback and license

[Report an issue](https://github.com/likailu/shiguang-oss/issues) with your OS, version and steps to reproduce using fictional data. Keep private records, unredacted screenshots, logs, keys, backups, exports and `.runtime/` out of issues and commits.

[User guide (Chinese)](docs/guide.md) · [Development and tests (Chinese)](README.md#开发与测试) · [MIT License](LICENSE) · [Third-party notices](THIRD_PARTY_NOTICES.md) · [Brand assets](docs/brand/README.md)
