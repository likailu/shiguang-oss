from getpass import getpass

from sqlalchemy import delete, update

from backend.auth import hasher
from backend.config import Config
from backend.db import database, writing
from backend.schema import sessions, users


def reset(config=None):
    value = getpass("新的拾光密码（至少 10 位）: ")
    if len(value.strip()) < 10 or len(value) > 256 or value != getpass("再次输入: "):
        raise SystemExit("密码长度不符或不一致，未修改。")
    with writing(database((config or Config.env()).url)) as conn:
        if not conn.execute(
            update(users).values(password_hash=hasher.hash(value))
        ).rowcount:
            raise SystemExit("请先在网页创建账号。")
        conn.execute(delete(sessions))
    print("密码已更新，所有会话已退出。")


if __name__ == "__main__":
    reset()
