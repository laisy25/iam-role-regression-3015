"""测试夹具的数据侧工具：库地址、种子行、清表。"""

from __future__ import annotations

import os
from datetime import datetime, timezone

from sqlalchemy import delete

from app import db
from app.config import DEFAULT_SQLITE_PATH, Settings
from app.matrix import RoleMatrix
from app.models import OpportunityRecord

# 固定时间戳：快照类断言不因跑测试的日期而漂移。
SEED_AT = datetime(2026, 11, 20, 9, 0, tzinfo=timezone.utc)


def database_url() -> str:
    """优先真实 PostgreSQL；否则退到仓库内 SQLite（README 写了两种跑法）。"""
    configured = (
        os.environ.get("IAM_TEST_DATABASE_URL", "").strip()
        or os.environ.get("IAM_DATABASE_URL", "").strip()
    )
    return configured or f"sqlite+pysqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"


def settings_for(database_url_value: str) -> Settings:
    return Settings.from_env().with_overrides(database_url=database_url_value)


def build_records(matrix: RoleMatrix) -> list[OpportunityRecord]:
    rows = matrix.test_data["records"]
    records: list[OpportunityRecord] = []
    for row in rows:
        deleted = bool(row.get("deleted"))
        records.append(
            OpportunityRecord(
                id=str(row["id"]),
                org_id=matrix.org_id,
                site_id=str(row["site"]),
                owner_id=str(row["owner"]),
                title=str(row["title"]),
                stage=str(row.get("stage", "new")),
                amount_cents=int(row.get("amount_cents", 0)),
                created_at=SEED_AT,
                created_by=str(row["owner"]),
                updated_at=SEED_AT,
                deleted_at=SEED_AT if deleted else None,
            )
        )
    return records


def reseed(matrix: RoleMatrix) -> None:
    with db.session_scope() as session:
        session.execute(delete(OpportunityRecord))
        session.add_all(build_records(matrix))


def seed_totals(matrix: RoleMatrix) -> tuple[int, int]:
    """(总行数, 未软删行数)。用例用它证明 9 条不是碰巧。"""
    rows = matrix.test_data["records"]
    total = len(rows)
    alive = sum(1 for row in rows if not row.get("deleted"))
    return total, alive
