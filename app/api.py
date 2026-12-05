"""探针路由：`/__probe__/{code}` 与 `/__probe__/{code}/records`。

探针只做两件事：过一遍 require_permission，然后把"这个授权能看到哪些记录"如实返回。
它不带任何业务写入口，PATCH 只是数据范围的可写性探针（本单用它验 self 范围的 404）。
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app import records as record_repo
from app.db import get_session
from app.errors import ApiProblem
from app.matrix import Grant
from app.permissions import (
    require_permission,
    require_probe_permission,
    serialize_grant,
)

router = APIRouter()

STAGES = ("new", "following", "proposal", "won", "lost")


class RecordPatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, min_length=1, max_length=200)
    stage: str | None = Field(default=None, pattern="^(new|following|proposal|won|lost)$")
    amount_cents: int | None = Field(default=None, ge=0)


@router.get("/healthz")
def healthz() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/__probe_matrix__")
def probe_matrix(grant: Grant = Depends(require_permission("iam.user.read"))) -> dict[str, object]:
    """固定路由上的字面量依赖：商机经理没有 iam.user.read，应当 403。"""
    return serialize_grant(grant)


@router.get("/__probe__/{code}")
def probe_permission(code: str, grant: Grant = Depends(require_probe_permission())) -> dict[str, object]:
    body = serialize_grant(grant)
    body["code"] = code
    return body


@router.get("/__probe__/{code}/records")
def probe_records(
    code: str,
    grant: Grant = Depends(require_probe_permission()),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    visible = record_repo.list_visible(session, grant)
    return {
        "code": code,
        "role": grant.role_code,
        "scope": grant.scope,
        "count": len(visible),
        "records": [record_repo.serialize(record) for record in visible],
    }


@router.patch("/__probe__/{code}/records/{record_id}")
def probe_patch_record(
    code: str,
    record_id: str,
    payload: RecordPatch,
    request: Request,
    grant: Grant = Depends(require_probe_permission()),
    session: Session = Depends(get_session),
) -> dict[str, object]:
    # 写探针只接受矩阵里标了 writable 的权限点：不让一条"读"权限借探针改数据，
    # 否则用例会把读写语义搞混，也会把探针变成真实写入口。
    entry = request.app.state.matrix.catalog.get(code)
    if entry is None or not entry.writable:
        raise ApiProblem(
            f"权限点 {code} 不是可写权限，探针不提供写路径",
            status_code=405,
            error="permission_not_writable",
            code=code,
        )
    record = record_repo.update_visible(
        session,
        grant,
        record_id,
        title=payload.title,
        stage=payload.stage,
        amount_cents=payload.amount_cents,
    )
    return {
        "code": code,
        "scope": grant.scope,
        "record": record_repo.serialize(record),
    }
