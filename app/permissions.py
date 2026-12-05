"""require_permission 依赖：本单被测的核心判定。

调用方两种写法，行为完全一致（同一份 `_authorize`）：
  - `Depends(require_permission("opp.demand.read"))`  字面量，适合固定路由；
  - `Depends(require_probe_permission())`              权限点来自路径参数 {code}，探针路由用。

判定顺序是刻意的：
  1. 先解析会所（X-Site-Id），拿到 site 才有"在哪任职"的问题；
  2. 没有任职 → 403 no_site_assignment；有任职但角色没这个权限点 → 403 permission_not_granted；
  3. 权限点本身没登记在 catalog → 404（拼错权限码是配置错误，不是越权）。
先判任职再判权限点，是"跨会所一律 403"的落点：同一个人把 X-Site-Id 换成 B 之后，
B 会所的任职不存在，org 范围再宽也不生效。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from fastapi import Request

from app.config import Settings
from app.errors import BadRequest, PermissionDenied, UnknownPermission
from app.matrix import Grant, RoleMatrix, Site


@dataclass(frozen=True)
class RequestContext:
    principal_id: str
    site: Site
    matrix: RoleMatrix


def resolve_context(request: Request) -> RequestContext:
    matrix: RoleMatrix = request.app.state.matrix
    settings: Settings = request.app.state.settings
    site_token = request.headers.get(settings.site_header, "")
    if not site_token.strip():
        raise BadRequest(f"缺少 {settings.site_header} 头", error="site_header_required")
    site = matrix.site(site_token)
    if site is None:
        raise BadRequest(f"未知会所: {site_token!r}", error="unknown_site")
    principal_id = (
        request.headers.get(settings.principal_header, "") or settings.default_principal
    ).strip()
    if not principal_id:
        raise BadRequest(f"缺少 {settings.principal_header} 头", error="principal_required")
    return RequestContext(principal_id=principal_id, site=site, matrix=matrix)


def _authorize(context: RequestContext, code: str) -> Grant:
    if code not in context.matrix.catalog:
        raise UnknownPermission(f"权限点未在 catalog 登记: {code}", code=code)
    assignment = context.matrix.assignment_for(context.principal_id, context.site.id)
    grant, reason = context.matrix.authorize(context.principal_id, context.site, code)
    if grant is None:
        raise PermissionDenied(
            code=code,
            principal_id=context.principal_id,
            site_id=context.site.id,
            site_code=context.site.code,
            role_code=assignment.role_code if assignment is not None else None,
            reason=reason,
        )
    return grant


def require_permission(code: str) -> Callable[[Request], Grant]:
    """字面量权限点的依赖工厂。"""

    def dependency(request: Request) -> Grant:
        return _authorize(resolve_context(request), code)

    return dependency


def require_probe_permission() -> Callable[[Request], Grant]:
    """探针路由用：权限点取自路径参数 {code}。"""

    def dependency(request: Request) -> Grant:
        code = str(request.path_params.get("code", "")).strip()
        if not code:
            raise BadRequest("路径缺少权限点 code", error="missing_permission_code")
        return _authorize(resolve_context(request), code)

    return dependency


def serialize_grant(grant: Grant) -> dict[str, object]:
    return {
        "code": grant.code,
        "role": grant.role_code,
        "scope": grant.scope,
        "principal_id": grant.principal_id,
        "org_id": grant.org_id,
        "site_id": grant.site_id,
        "site_code": grant.site_code,
    }
