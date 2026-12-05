"""探针背后的记录可见性。

三档数据范围落成三条 SQL 谓词（都带 org_id 与 deleted_at IS NULL）：
  - org  ：只看 org_id（本单口径：会所 A 的任职派生 org 范围，所以能看到 A、B 两个会所共 9 条）；
  - site ：org_id + site_id；
  - self ：org_id + site_id + owner_id。

写路径先走读路径再改：PATCH 一条不在可见集合里的记录 → 404（不是 403），
因为"这条记录对你不存在"和"你有权限但被拒"对越权探测来说信息量完全不同。
"""

from __future__ import annotations

from collections.abc import Sequence

from sqlalchemy import Select, select
from sqlalchemy.orm import Session

from app.errors import RecordNotFound
from app.matrix import SCOPE_ORG, SCOPE_SELF, SCOPE_SITE, Grant
from app.models import OpportunityRecord, utcnow


def _scoped(statement: Select[tuple[OpportunityRecord]], grant: Grant) -> Select[tuple[OpportunityRecord]]:
    statement = statement.where(
        OpportunityRecord.org_id == grant.org_id,
        OpportunityRecord.deleted_at.is_(None),
    )
    if grant.scope == SCOPE_ORG:
        return statement
    if grant.scope == SCOPE_SITE:
        return statement.where(OpportunityRecord.site_id == grant.site_id)
    if grant.scope == SCOPE_SELF:
        return statement.where(
            OpportunityRecord.site_id == grant.site_id,
            OpportunityRecord.owner_id == grant.principal_id,
        )
    raise ValueError(f"未知数据范围: {grant.scope!r}")


def list_visible(session: Session, grant: Grant) -> Sequence[OpportunityRecord]:
    statement = _scoped(select(OpportunityRecord), grant).order_by(
        OpportunityRecord.site_id, OpportunityRecord.owner_id, OpportunityRecord.id
    )
    return session.scalars(statement).all()


def find_visible(session: Session, grant: Grant, record_id: str) -> OpportunityRecord:
    statement = _scoped(select(OpportunityRecord), grant).where(OpportunityRecord.id == record_id)
    record = session.scalars(statement).one_or_none()
    if record is None:
        raise RecordNotFound(
            f"记录 {record_id} 不在权限点 {grant.code} 的可见范围内",
            record_id=record_id,
            code=grant.code,
        )
    return record


def update_visible(
    session: Session,
    grant: Grant,
    record_id: str,
    *,
    title: str | None = None,
    stage: str | None = None,
    amount_cents: int | None = None,
) -> OpportunityRecord:
    record = find_visible(session, grant, record_id)
    if title is not None:
        record.title = title
    if stage is not None:
        record.stage = stage
    if amount_cents is not None:
        record.amount_cents = amount_cents
    record.updated_at = utcnow()
    session.flush()
    return record


def serialize(record: OpportunityRecord) -> dict[str, object]:
    return {
        "id": record.id,
        "org_id": record.org_id,
        "site_id": record.site_id,
        "owner_id": record.owner_id,
        "title": record.title,
        "stage": record.stage,
        "amount_cents": record.amount_cents,
    }
