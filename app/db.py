import os
from pathlib import Path

from sqlalchemy import create_engine, event
from sqlalchemy.orm import DeclarativeBase, sessionmaker

DATABASE_URL = os.environ.get("DATABASE_URL", "sqlite:///./data/app.db")

if DATABASE_URL.startswith("sqlite:///"):
    Path(DATABASE_URL.removeprefix("sqlite:///")).parent.mkdir(parents=True, exist_ok=True)

engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False})
if engine.dialect.name == "sqlite":
    # SQLite's LIKE/lower() only fold ASCII; register a Unicode-aware casefold for search.
    @event.listens_for(engine, "connect")
    def _register_casefold(dbapi_conn, _):
        dbapi_conn.create_function("casefold", 1, lambda v: v.casefold() if v is not None else None)

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def init_db() -> None:
    from . import models
    from .seed import seed

    Base.metadata.create_all(engine)
    with SessionLocal() as db:
        if not db.query(models.User).first():
            seed(db)
