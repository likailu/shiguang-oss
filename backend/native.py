"""Project-local PostgreSQL for Macs without Docker. Never uses a system cluster."""

import argparse
import os
import subprocess
import sys
import time
from importlib.resources import files
from pathlib import Path
from urllib.parse import quote

from backend.config import ROOT

BIN = Path(str(files("pgserver"))) / "pginstall" / "bin"
BASE = ROOT / ".runtime"
DATA = BASE / "postgres"
SOCK = BASE / "socket"


def run(name, *args, **kwargs):
    return subprocess.run([str(BIN / name), *map(str, args)], check=True, **kwargs)


def url(name):
    return f"postgresql+psycopg://shiguang@/{name}?host={quote(str(SOCK), safe='')}&port=55432"


def sql(statement):
    return run(
        "psql",
        "-h",
        SOCK,
        "-p",
        "55432",
        "-U",
        "postgres",
        "-d",
        "postgres",
        "-Atq",
        "-v",
        "ON_ERROR_STOP=1",
        "-c",
        statement,
        text=True,
        capture_output=True,
    ).stdout.strip()


def start():
    BASE.mkdir(exist_ok=True, mode=0o700)
    BASE.chmod(0o700)
    SOCK.mkdir(exist_ok=True, mode=0o700)
    SOCK.chmod(0o700)
    if not (DATA / "PG_VERSION").exists():
        run(
            "initdb",
            "-D",
            DATA,
            "-U",
            "postgres",
            "-E",
            "UTF8",
            "--locale=C",
            "--auth-local=trust",
            "--auth-host=scram-sha-256",
        )
        with (DATA / "postgresql.conf").open("a") as out:
            out.write(
                "\nlisten_addresses = ''\nport = 55432\nunix_socket_permissions = 0700\n"
            )
    if subprocess.run(
        [BIN / "pg_ctl", "-D", DATA, "status"], stdout=subprocess.DEVNULL, check=False
    ).returncode:
        # Use a private Unix socket, never open the database port to the LAN.
        import shlex

        run(
            "pg_ctl",
            "-D",
            DATA,
            "-w",
            "-l",
            BASE / "postgres.log",
            "-o",
            "-k " + shlex.quote(str(SOCK)),
            "start",
        )
    if not sql("SELECT 1 FROM pg_roles WHERE rolname='shiguang'"):
        sql("CREATE ROLE shiguang LOGIN")
    if not sql("SELECT 1 FROM pg_database WHERE datname='shiguang'"):
        sql("CREATE DATABASE shiguang OWNER shiguang")


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "command", choices=["start", "stop", "serve", "test", "reset-password"]
    )
    parser.add_argument("--port", type=int, default=5173)
    args = parser.parse_args()
    if args.command == "stop":
        run("pg_ctl", "-D", DATA, "-m", "fast", "stop")
        return
    start()
    os.environ.update(DATABASE_URL=url("shiguang"), SG_LOCAL_SETUP="1")
    if args.command == "serve":
        import uvicorn

        uvicorn.run(
            "backend.main:app",
            host="127.0.0.1",
            port=args.port,
            proxy_headers=False,
            access_log=False,
        )
    elif args.command == "test":
        name = "sg_test_" + str(time.time_ns())
        sql(f"CREATE DATABASE {name} OWNER shiguang")
        try:
            os.environ["TEST_DATABASE_URL"] = url(name)
            subprocess.run(
                [sys.executable, "-m", "pytest", "backend/tests", "-q"],
                check=True,
                cwd=ROOT,
            )
        finally:
            sql(f"DROP DATABASE {name} WITH (FORCE)")
    elif args.command == "reset-password":
        from backend.reset import reset

        reset()


if __name__ == "__main__":
    main()
