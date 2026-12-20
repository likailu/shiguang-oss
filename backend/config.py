import os
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Config:
    url: str
    files: Path
    secure: bool = False
    bootstrap: str = ""
    local_setup: bool = False
    session_days: int = 7

    @classmethod
    def env(cls):
        url = os.environ.get("DATABASE_URL")
        if not url:
            from sqlalchemy import URL

            url = URL.create(
                "postgresql+psycopg",
                username="shiguang",
                password=os.environ["POSTGRES_PASSWORD"],
                host="db",
                database="shiguang",
            ).render_as_string(hide_password=False)
        return cls(
            url,
            Path(
                os.environ.get("SG_FILES", ROOT / ".runtime" / "attachments")
            ).resolve(),
            os.getenv("SG_SECURE_COOKIE") == "1",
            os.getenv("SG_SETUP_TOKEN", ""),
            os.getenv("SG_LOCAL_SETUP") == "1",
        )
