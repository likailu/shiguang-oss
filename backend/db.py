import json
from contextlib import contextmanager

from alembic import command
from alembic.config import Config as AlembicConfig
from sqlalchemy import create_engine, event, text
from sqlalchemy.engine import make_url

from backend.config import ROOT


def database(url):
    if make_url(url).get_backend_name() != "sqlite":
        return create_engine(
            url,
            pool_pre_ping=True,
            hide_parameters=True,
            connect_args={"connect_timeout": 6, "options": "-c timezone=UTC"},
        )

    engine = create_engine(
        url,
        hide_parameters=True,
        connect_args={"timeout": 15, "check_same_thread": False},
        # The search query also matches Chinese keys and values in JSON fields.
        json_serializer=lambda value: json.dumps(value, ensure_ascii=False),
    )

    @event.listens_for(engine, "connect")
    def configure(db, _):
        db.isolation_level = None
        db.execute("PRAGMA foreign_keys=ON")
        # concat_ws was only added to SQLite 3.44. Support older macOS builds.
        db.create_function(
            "concat_ws",
            -1,
            lambda sep, *items: sep.join(
                str(item) for item in items if item is not None
            ),
        )
        db.create_function("trim_scale", 1, lambda amount: amount)

    @event.listens_for(engine, "begin")
    def begin(conn):
        # Take the SQLite writer lock before reading the version, including at first setup.
        write = conn.get_execution_options().get("sg_write", False)
        conn.exec_driver_sql("BEGIN IMMEDIATE" if write else "BEGIN")

    return engine


@contextmanager
def writing(engine):
    with engine.connect() as conn:
        if engine.dialect.name == "sqlite":
            conn = conn.execution_options(sg_write=True)
        with conn.begin():
            yield conn


def migrate(engine):
    cfg = AlembicConfig(str(ROOT / "alembic.ini"))
    with writing(engine) as conn:
        if engine.dialect.name == "postgresql":
            conn.execute(text("SELECT pg_advisory_xact_lock(7420139)"))
        cfg.attributes["connection"] = conn
        command.upgrade(cfg, "head")
