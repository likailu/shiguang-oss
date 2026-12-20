"""Single-process local server. No external database, Docker or Node runtime required."""

import argparse
import os

from backend.config import ROOT, Config

BASE = ROOT / ".runtime"
DATA = BASE / "shiguang.sqlite3"


def local_config():
    BASE.mkdir(exist_ok=True, mode=0o700)
    BASE.chmod(0o700)
    return Config(
        url=f"sqlite+pysqlite:///{DATA}",
        files=BASE / "files",
        local_setup=True,
    )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="拾光本机版")
    parser.add_argument(
        "command", nargs="?", default="serve", choices=["serve", "reset-password"]
    )
    parser.add_argument("--port", type=int, default=5173)
    args = parser.parse_args()
    config = local_config()
    if args.command == "reset-password":
        from backend.reset import reset

        if not DATA.is_file():
            raise SystemExit("请先在网页创建个人空间。")
        reset(config)
        return
    import uvicorn

    from backend.main import create_app

    uvicorn.run(
        create_app(config),
        host="127.0.0.1",
        port=args.port,
        proxy_headers=False,
        access_log=False,
    )


if __name__ == "__main__":
    main()
