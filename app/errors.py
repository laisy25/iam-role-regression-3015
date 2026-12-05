"""统一的错误体。

对外只暴露扁平 JSON：`{"error": "...", "message": "...", ...}`。
两个刻意的选择：
  - 403 的 error 固定为 permission_denied（本单验收第 3 条断言它），
    细原因是 `reason` 字段，方便排障但不改变状态码语义；
  - 越权访问别人的记录返回 404 而不是 403，避免把"记录是否存在"变成探测面。
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


class ApiProblem(Exception):
    status_code = 400
    error = "bad_request"

    def __init__(
        self,
        message: str = "",
        *,
        status_code: int | None = None,
        error: str | None = None,
        **extra: object,
    ) -> None:
        super().__init__(message or self.error)
        self.message = message or self.error
        if status_code is not None:
            self.status_code = status_code
        if error:
            self.error = error
        self.extra = extra

    def payload(self) -> dict[str, object]:
        body: dict[str, object] = {"error": self.error, "message": self.message}
        body.update({k: v for k, v in self.extra.items() if v is not None})
        return body


class BadRequest(ApiProblem):
    status_code = 400
    error = "bad_request"


class PermissionDenied(ApiProblem):
    status_code = 403
    error = "permission_denied"

    def __init__(
        self,
        *,
        code: str,
        principal_id: str,
        site_id: str,
        site_code: str,
        role_code: str | None,
        reason: str,
    ) -> None:
        super().__init__(
            f"角色 {role_code or '-'} 在会所 {site_code} 没有权限点 {code}",
            reason=reason,
            code=code,
            principal_id=principal_id,
            site_id=site_id,
            site_code=site_code,
            role=role_code,
        )


class RecordNotFound(ApiProblem):
    status_code = 404
    error = "record_not_found"


class UnknownPermission(ApiProblem):
    status_code = 404
    error = "unknown_permission"


def install_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiProblem)
    async def _handle(_: Request, exc: ApiProblem) -> JSONResponse:  # pragma: no cover - 由 HTTP 用例覆盖
        return JSONResponse(status_code=exc.status_code, content=exc.payload())
