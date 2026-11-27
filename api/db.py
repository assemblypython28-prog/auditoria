"""api/db.py - engine, sessao e Base do SQLAlchemy."""
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from api import config


def normalizar_url(url: str) -> str:
    """Aceita as URLs no formato que Neon/CockroachDB/Heroku entregam."""
    if "cockroachlabs.cloud" in url or url.startswith("cockroachdb"):
        for prefixo in ("postgres://", "postgresql+psycopg2://", "postgresql://"):
            if url.startswith(prefixo):
                return url.replace(prefixo, "cockroachdb://", 1)
        return url
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql://", 1)
    return url


_url = normalizar_url(config.DATABASE_URL)
_args = {"check_same_thread": False} if _url.startswith("sqlite") else {}
engine = create_engine(_url, pool_pre_ping=True, connect_args=_args)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
