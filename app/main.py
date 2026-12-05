"""应用装配。

产品里这里会是平台自己的 FastAPI 应用；本工单只提供"接口桩 + 探针"，
把 require_permission、role_matrix.yml 与演示记录连起来，供回归用例打。
"""

from __future__ import annotations

from fastapi import FastAPI

from app import db
from app.api import router
from app.config import Settings
from app.errors import install_handlers
from app.matrix import RoleMatrix, load_matrix

APP_TITLE = "会员空间平台 · 权限探针桩（工单 #3015）"
APP_VERSION = "0.1.0"


def create_app(
    settings: Settings | None = None,
    *,
    matrix: RoleMatrix | None = None,
    database_url: str | None = None,
) -> FastAPI:
    settings = settings or Settings.from_env()
    resolved_matrix = matrix or load_matrix(settings.matrix_path)
    db.configure(database_url or settings.database_url)

    app = FastAPI(title=APP_TITLE, version=APP_VERSION)
    app.state.settings = settings
    app.state.matrix = resolved_matrix
    install_handlers(app)
    app.include_router(router)
    return app


# uvicorn app.main:app 用；测试走 create_app(...) 注入自己的矩阵与会话。
app = create_app()
