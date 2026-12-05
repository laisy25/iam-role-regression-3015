"""采集真实运行证据：uvicorn 上的 HTTP 转录 + 数据库版本。

用法（仓库根目录）：
    python scripts/collect_evidence.py

产出：
    evidence/http-transcript.txt   真实 uvicorn 上的请求/响应转录
    evidence/pg-version.txt        实际连接的数据库版本与 DDL 摘要
"""

from __future__ import annotations

import json
import os
import sys
import threading
import time
from pathlib import Path

import httpx
import uvicorn
from sqlalchemy import func, select, text

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from app import db  # noqa: E402
from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402
from app.matrix import load_matrix  # noqa: E402
from app.models import OpportunityRecord  # noqa: E402
from tests import support  # noqa: E402

HOST = "127.0.0.1"
PORT = int(os.environ.get("IAM_EVIDENCE_PORT", "8099"))
BASE_URL = f"http://{HOST}:{PORT}"
EVIDENCE = REPO_ROOT / "evidence"


def wait_until_ready(server: uvicorn.Server, timeout: float = 20.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if server.started:
            return
        time.sleep(0.05)
    raise RuntimeError("uvicorn 未在超时内启动")


def run_requests(matrix) -> list[str]:
    lines: list[str] = []
    headers_a = {"X-Site-Id": "A"}
    headers_b = {"X-Site-Id": "B"}

    def record(method: str, path: str, response: httpx.Response, note: str = "") -> None:
        try:
            body = response.json()
        except json.JSONDecodeError:
            body = {"raw": response.text[:200]}
        detail = json.dumps(body, ensure_ascii=False, sort_keys=True)
        if len(detail) > 320:
            detail = detail[:317] + "..."
        suffix = f"  # {note}" if note else ""
        lines.append(f"{method:<6} {path:<48} -> {response.status_code}  {detail}{suffix}")

    # trust_env=False：本机代理环境变量会把回环请求也塞进代理（或解析出非法端口），
    # 打 127.0.0.1 必须绕开系统代理。
    with httpx.Client(base_url=BASE_URL, timeout=10.0, trust_env=False) as client:
        response = client.get("/healthz")
        record("GET", "/healthz", response, "探活")

        response = client.get("/__probe__/opp.demand.read", headers=headers_a)
        record("GET", "/__probe__/opp.demand.read", response, "允许项，org 范围")

        response = client.get("/__probe__/opp.demand.read/records", headers=headers_a)
        record("GET", "/__probe__/opp.demand.read/records", response, "应见 9 条（两个会所）")

        response = client.get("/__probe__/opp.match.write/records", headers=headers_a)
        record("GET", "/__probe__/opp.match.write/records", response, "只应见本人 3 条")

        response = client.get("/__probe__/event.read/records", headers=headers_a)
        record("GET", "/__probe__/event.read/records", response, "site 范围 6 条")

        response = client.get("/__probe__/opp.assign", headers=headers_a)
        record("GET", "/__probe__/opp.assign", response, "禁止项 → 403 permission_denied")

        response = client.get("/__probe__/crm.member.read", headers=headers_a)
        record("GET", "/__probe__/crm.member.read", response, "禁止项，另一条")

        response = client.patch(
            "/__probe__/opp.match.write/records/rec-a-peer-1",
            headers=headers_a,
            json={"stage": "won"},
        )
        record("PATCH", "/__probe__/opp.match.write/records/rec-a-peer-1", response, "同事记录 → 404")

        response = client.patch(
            "/__probe__/opp.match.write/records/rec-a-self-1",
            headers=headers_a,
            json={"stage": "won"},
        )
        record("PATCH", "/__probe__/opp.match.write/records/rec-a-self-1", response, "本人记录 → 200")

        response = client.get("/__probe__/opp.demand.read", headers=headers_b)
        record("GET", "/__probe__/opp.demand.read", response, "切到会所 B → 403 no_site_assignment")

        response = client.get("/__probe__/opp.match.write/records", headers=headers_b)
        record("GET", "/__probe__/opp.match.write/records", response, "会所 B 的记录探针也 403")

        response = client.get("/__probe__/opp.demand.read_all", headers=headers_a)
        record("GET", "/__probe__/opp.demand.read_all", response, "未登记的权限码 → 404")

        response = client.get("/__probe__/opp.demand.read")
        record("GET", "/__probe__/opp.demand.read", response, "缺 X-Site-Id → 400")

        lines.append("")
        lines.append("种子：10 行演示记录（会所 A 本人 3、会所 A 同事 3、会所 B 3、软删 1）。")
        lines.append("口径：opp.demand.read 的 org 范围来自会所 A 的任职，只在 X-Site-Id=A 时成立。")
    return lines


def main() -> int:
    EVIDENCE.mkdir(parents=True, exist_ok=True)
    matrix = load_matrix(REPO_ROOT / "role_matrix.yml")
    settings = Settings.from_env()
    url = support.database_url()
    print(f"database: {url}")

    application = create_app(settings, matrix=matrix, database_url=url)
    db.drop_schema()
    db.create_schema()
    support.reseed(matrix)

    with db.session_scope() as session:
        version = session.execute(text("select version()")).scalar_one()
        dialect = session.get_bind().dialect.name
        rows = session.scalar(select(func.count()).select_from(OpportunityRecord))
        ddl = session.execute(
            text("select sql from sqlite_master where name='opportunity_record'")
            if dialect == "sqlite"
            else text(
                "select string_agg(column_name || ' ' || data_type, ', ' order by ordinal_position) "
                "from information_schema.columns where table_name = 'opportunity_record'"
            )
        ).scalar()

    config = uvicorn.Config(application, host=HOST, port=PORT, log_level="warning")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    wait_until_ready(server)

    try:
        lines = run_requests(matrix)
    finally:
        server.should_exit = True
        thread.join(timeout=10)

    (EVIDENCE / "pg-version.txt").write_text(
        "\n".join(
            [
                f"driver: {dialect}",
                f"server: {version}",
                f"url: {url}",
                f"rows_after_seed: {rows}",
                f"columns: {ddl}",
                "",
                "本机未启用 Docker；以上为真实运行实例的实际版本，测试与转录都跑在它上面。",
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    (EVIDENCE / "http-transcript.txt").write_text(
        "\n".join(
            [
                f"# 真实 uvicorn 转录（{time.strftime('%Y-%m-%d %H:%M:%S')}）",
                f"# base_url={BASE_URL}，数据库={url}",
                "# 每行：方法 路径 -> 状态码 关键响应字段",
                "",
                *lines,
            ]
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )
    print(f"wrote {EVIDENCE / 'http-transcript.txt'}")
    print(f"wrote {EVIDENCE / 'pg-version.txt'}")
    db.drop_schema()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
