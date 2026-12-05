"""数据访问：SQLAlchemy 2 引擎与会话。

默认指向真实 PostgreSQL 16（`IAM_DATABASE_URL`）；没有配置时退回仓库内的 SQLite 文件，
让 review 的人不必先装库也能跑。两种后端都只用到标准类型，不依赖方言特性。
"""

from __future__ import annotations

from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from sqlalchemy import Engine, create_engine
from sqlalchemy.orm import Session, sessionmaker

from app.config import Settings
from app.models import Base

_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None


def _connect_args(url: str) -> dict[str, object]:
    # TestClient 在另一条线程里跑应用，SQLite 默认的 check_same_thread=True 会误报。
    if url.startswith("sqlite"):
        return {"check_same_thread": False}
    return {}


def configure(database_url: str | None = None, *, echo: bool = False) -> Engine:
    """重建全局引擎。测试在 session 级调用一次，切库时旧连接会被 dispose。"""
    global _engine, _session_factory
    url = database_url or Settings.from_env().database_url
    if url.startswith("sqlite") and ":memory:" not in url:
        path = url.split("///", 1)[-1]
        if path and not path.startswith("file:"):
            Path(path).parent.mkdir(parents=True, exist_ok=True)
    if _engine is not None and str(_engine.url) != url:
        _engine.dispose()
    _engine = create_engine(url, echo=echo, pool_pre_ping=True, connect_args=_connect_args(url))
    _session_factory = sessionmaker(bind=_engine, expire_on_commit=False)
    return _engine


def engine() -> Engine:
    if _engine is None:
        raise RuntimeError("db.configure() 尚未调用")
    return _engine


def create_schema() -> None:
    Base.metadata.create_all(engine())


def drop_schema() -> None:
    Base.metadata.drop_all(engine())


def get_session() -> Iterator[Session]:
    """FastAPI 依赖：一次请求一个会话，异常时回滚。"""
    if _session_factory is None:
        raise RuntimeError("db.configure() 尚未调用")
    session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


@contextmanager
def session_scope() -> Iterator[Session]:
    """脚本 / 夹具用的会话。"""
    if _session_factory is None:
        raise RuntimeError("db.configure() 尚未调用")
    session = _session_factory()
    try:
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()
