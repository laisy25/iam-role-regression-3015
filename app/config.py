"""运行配置：只从环境变量读，缺省值仅用于本地与 CI 的等价验证。"""

from __future__ import annotations

import os
from dataclasses import dataclass, replace
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MATRIX_PATH = REPO_ROOT / "role_matrix.yml"
DEFAULT_SQLITE_PATH = REPO_ROOT / ".data" / "iam3015.db"

SITE_HEADER = "X-Site-Id"
PRINCIPAL_HEADER = "X-Principal-Id"


@dataclass(frozen=True)
class Settings:
    database_url: str
    matrix_path: Path
    default_principal: str = "emp-opp-tester"
    site_header: str = SITE_HEADER
    principal_header: str = PRINCIPAL_HEADER

    def with_overrides(self, **overrides: object) -> "Settings":
        allowed = {k: v for k, v in overrides.items() if v is not None}
        return replace(self, **allowed)

    @classmethod
    def from_env(cls) -> "Settings":
        database_url = os.environ.get("IAM_DATABASE_URL", "").strip() or (
            f"sqlite+pysqlite:///{DEFAULT_SQLITE_PATH.as_posix()}"
        )
        matrix_path = Path(
            os.environ.get("IAM_ROLE_MATRIX", "").strip() or DEFAULT_MATRIX_PATH
        )
        return cls(
            database_url=database_url,
            matrix_path=matrix_path,
            default_principal=os.environ.get("IAM_DEFAULT_PRINCIPAL", "").strip()
            or "emp-opp-tester",
        )
