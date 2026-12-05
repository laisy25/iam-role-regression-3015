"""被测桩的数据模型。

字段按平台统一约定：id(UUID)、org_id、site_id、created_at、created_by、updated_at、
deleted_at（软删除）；金额以「分」存整数。这里只有本单探针需要的一张演示表，
正式表结构由数据中台工单的迁移维护，本工单不复制产品 schema。
"""

from __future__ import annotations

from datetime import datetime, timezone

from sqlalchemy import BigInteger, DateTime, Index, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Base(DeclarativeBase):
    pass


class OpportunityRecord(Base):
    __tablename__ = "opportunity_record"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    org_id: Mapped[str] = mapped_column(String(64), nullable=False)
    site_id: Mapped[str] = mapped_column(String(64), nullable=False)
    owner_id: Mapped[str] = mapped_column(String(64), nullable=False)
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False, default="new")
    amount_cents: Mapped[int] = mapped_column(BigInteger, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow
    )
    created_by: Mapped[str] = mapped_column(String(64), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, default=utcnow, onupdate=utcnow
    )
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    __table_args__ = (
        # 三档数据范围都从这三个列出发：org 只过滤 org_id，site 再加 site_id，self 再加 owner_id。
        Index("ix_opportunity_record_scope", "org_id", "site_id", "owner_id", "deleted_at"),
    )

    def __repr__(self) -> str:  # pragma: no cover - 排障用
        return f"<OpportunityRecord {self.id} site={self.site_id} owner={self.owner_id}>"
