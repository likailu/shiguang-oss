"""Verify the Compose database bootstrap in a disposable local PostgreSQL cluster."""

import os
import subprocess
from pathlib import Path
from secrets import token_urlsafe
from tempfile import TemporaryDirectory
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from backend.config import ROOT, Config
from backend.main import create_app


@pytest.mark.skipif(not os.getenv("TEST_DATABASE_URL"), reason="PostgreSQL only")
def test_database_bootstrap(tmp_path):
    from backend.native import BIN, run

    with TemporaryDirectory(dir=ROOT / ".runtime") as folder:
        data = Path(folder) / "pg"
        run(
            "initdb",
            "-D",
            data,
            "-U",
            "postgres",
            "--auth-local=trust",
            "--locale=C",
            "-E",
            "UTF8",
            stdout=subprocess.DEVNULL,
        )
        # No TCP listener. Private socket directory and disposable cluster.
        with (data / "postgresql.conf").open("a") as output:
            output.write(
                "\nlisten_addresses = ''\nunix_socket_directories = '"
                + folder.replace("'", "''")
                + "'\nport = 55434\n"
            )
        env = {
            **os.environ,
            "PATH": str(BIN) + os.pathsep + os.environ["PATH"],
            "SG_APP_PASSWORD": token_urlsafe(32),
            "PGHOST": folder,
            "PGPORT": "55434",
        }
        run("pg_ctl", "-D", data, "-w", "-l", Path(folder) / "postgres.log", "start")
        try:
            run(
                "psql",
                "-U",
                "postgres",
                "-d",
                "postgres",
                "-c",
                "CREATE DATABASE shiguang",
                env=env,
            )
            subprocess.run(["sh", ROOT / "scripts" / "init-db.sh"], env=env, check=True)
            url = (
                "postgresql+psycopg://shiguang@/shiguang?host="
                + quote(folder, safe="")
                + "&port=55434"
            )
            config = Config(url, tmp_path / "files", bootstrap=token_urlsafe(32))
            with TestClient(create_app(config)) as client:
                assert client.get("/api/health").status_code == 200
                assert client.get("/api/auth/status").json()["tokenRequired"]
                assert client.get("/api/workspace").status_code == 401
        finally:
            run("pg_ctl", "-D", data, "-m", "fast", "-w", "stop")
