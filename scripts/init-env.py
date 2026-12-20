"""Create credentials once, before the initial Docker Compose deployment."""

import os
from pathlib import Path
from secrets import token_urlsafe

target = Path(__file__).resolve().parents[1] / ".env"
try:
    descriptor = os.open(target, os.O_CREAT | os.O_WRONLY | os.O_EXCL, 0o600)
except FileExistsError:
    raise SystemExit(".env 已存在，保留原有配置。") from None
with os.fdopen(descriptor, "w") as output:
    for name in ("SG_ADMIN_PASSWORD", "SG_APP_PASSWORD", "SG_SETUP_TOKEN"):
        output.write(f"{name}={token_urlsafe(32)}\n")
    output.write("SG_BIND=127.0.0.1\nSG_PORT=5173\nSG_SECURE_COOKIE=0\n")
print("已生成 .env，请从文件中读取 SG_SETUP_TOKEN 用于首次设置密码。")
