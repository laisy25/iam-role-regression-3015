"""pytest 夹具：会话级建库 + 用例级重灌种子。

数据库：有 `IAM_TEST_DATABASE_URL` / `IAM_DATABASE_URL` 就跑真实 PostgreSQL 16，
没有就退到仓库内 SQLite。两种后端只用到标准列类型，判定逻辑完全一致。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import db
from app.config import DEFAULT_MATRIX_PATH, Settings
from app.main import create_app
from app.matrix import RoleMatrix, load_matrix
from tests import support


@pytest.fixture(scope="session")
def matrix_path() -> Path:
    override = os.environ.get("IAM_ROLE_MATRIX", "").strip()
    return Path(override) if override else DEFAULT_MATRIX_PATH


@pytest.fixture(scope="session")
def matrix_text(matrix_path: Path) -> str:
    return matrix_path.read_text(encoding="utf-8")


@pytest.fixture(scope="session")
def matrix(matrix_path: Path) -> RoleMatrix:
    return load_matrix(matrix_path)


@pytest.fixture(scope="session")
def app(matrix: RoleMatrix, matrix_path: Path):
    settings = Settings.from_env().with_overrides(
        database_url=support.database_url(), matrix_path=matrix_path
    )
    application = create_app(settings, matrix=matrix)
    db.drop_schema()
    db.create_schema()
    yield application
    db.drop_schema()


@pytest.fixture(autouse=True)
def seeded(app, matrix: RoleMatrix) -> None:
    support.reseed(matrix)


@pytest.fixture
def client_a(app):
    """以会所 A 身份操作（被测员工唯一有任职的会所）。"""
    with TestClient(app, headers={"X-Site-Id": "A"}) as client:
        yield client


@pytest.fixture
def client_b(app):
    """把 X-Site-Id 切到会所 B：同一名员工在 B 没有任职。"""
    with TestClient(app, headers={"X-Site-Id": "B"}) as client:
        yield client


@pytest.fixture
def client_without_site(app):
    with TestClient(app) as client:
        yield client
