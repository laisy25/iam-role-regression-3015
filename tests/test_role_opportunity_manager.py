"""opportunity_manager（商机经理，site 级）权限回归。

对应工单 #3015 的四条验收：
  1) 7 个允许项 + 12 个禁止项参数化覆盖，全部通过；
  2) 会所 A 身份下 opp.demand.read 探针 9 条、opp.match.write 探针只返回本人 3 条；
  3) opp.assign 返回 403 且 error == permission_denied；
  4) X-Site-Id 切到会所 B 后全部允许项 403。

期望值在这里按任务书抄死（EXPECTED_ALLOWED / EXPECTED_FORBIDDEN），再由
tests/test_role_matrix_fixture.py 反向核对 role_matrix.yml —— 矩阵被改宽或改窄都会红。
"""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.matrix import SCOPE_ORG, SCOPE_SELF, SCOPE_SITE
from tests.support import seed_totals

ROLE = "opportunity_manager"
PRINCIPAL = "emp-opp-tester"
SITE_A = "site-hs-a"
SITE_B = "site-hs-b"

EXPECTED_ALLOWED: tuple[tuple[str, str], ...] = (
    ("opp.demand.read", SCOPE_ORG),
    ("crm.member.read_basic", SCOPE_ORG),
    ("kb.article.read", SCOPE_ORG),
    ("opp.demand.write", SCOPE_SELF),
    ("opp.match.write", SCOPE_SELF),
    ("event.read", SCOPE_SITE),
    ("ai.assistant.use", SCOPE_SELF),
)

EXPECTED_FORBIDDEN: tuple[str, ...] = (
    "opp.assign",
    "crm.member.read",
    "crm.member.write",
    "crm.contact.read_sensitive",
    "crm.export",
    "lead.prospect.read",
    "lead.prospect.write",
    "front.visitor.write",
    "event.manage",
    "dash.exec.read",
    "iam.user.read",
    "sys.config.manage",
)

ALLOWED_IDS = [code for code, _ in EXPECTED_ALLOWED]
SCOPE_COUNTS = {SCOPE_ORG: 9, SCOPE_SITE: 6, SCOPE_SELF: 3}
BOTH_SITES = {"site-hs-a", "site-hs-b"}


# --------------------------------------------------------------------------- 断言工具


def assert_status(
    response: Any,
    expected: int,
    *,
    permission: str,
    site: str,
    role: str = ROLE,
) -> None:
    """失败时打印角色、权限点、会所、期望与实际状态码——排障不用再翻日志。"""
    actual = response.status_code
    if actual == expected:
        return
    raise AssertionError(
        f"角色={role} 权限点={permission} 会所={site} 期望={expected} 实际={actual} "
        f"响应体={response.text[:500]}"
    )


def assert_denied(
    response: Any,
    *,
    permission: str,
    site: str,
    reason: str,
) -> dict[str, Any]:
    assert_status(response, 403, permission=permission, site=site)
    body: dict[str, Any] = response.json()
    assert body["error"] == "permission_denied", f"403 的 error 字段必须收敛为 permission_denied：{body}"
    assert body.get("code") == permission, f"403 必须带上被拒的权限点：{body}"
    assert body.get("reason") == reason, f"403 的 reason 应为 {reason}：{body}"
    assert "records" not in body and "count" not in body, f"403 不得携带任何记录或计数：{body}"
    return body


def probe_records(client: TestClient, permission: str) -> dict[str, Any]:
    response = client.get(f"/__probe__/{permission}/records")
    assert_status(response, 200, permission=permission, site="A")
    return response.json()


# --------------------------------------------------------------------------- 验收 1：允许项


@pytest.mark.parametrize("permission,scope", EXPECTED_ALLOWED, ids=ALLOWED_IDS)
def test_allowed_permission_gate_returns_200(client_a, permission: str, scope: str) -> None:
    response = client_a.get(f"/__probe__/{permission}")
    assert_status(response, 200, permission=permission, site="A")
    body = response.json()
    assert body["code"] == permission
    assert body["scope"] == scope
    assert body["role"] == ROLE
    assert body["principal_id"] == PRINCIPAL
    assert body["site_id"] == SITE_A
    assert "records" not in body


@pytest.mark.parametrize("permission,scope", EXPECTED_ALLOWED, ids=ALLOWED_IDS)
def test_allowed_permission_records_probe_scope_count(client_a, permission: str, scope: str) -> None:
    body = probe_records(client_a, permission)
    assert body["scope"] == scope
    assert body["count"] == SCOPE_COUNTS[scope], (
        f"权限点 {permission} 的 {scope} 范围应见 {SCOPE_COUNTS[scope]} 条，实际 {body['count']}"
    )
    assert len(body["records"]) == body["count"]


# --------------------------------------------------------------------------- 验收 1：禁止项


@pytest.mark.parametrize("suffix", ["", "/records"], ids=["gate", "records"])
@pytest.mark.parametrize("permission", EXPECTED_FORBIDDEN, ids=list(EXPECTED_FORBIDDEN))
def test_forbidden_permission_returns_403(client_a, permission: str, suffix: str) -> None:
    response = client_a.get(f"/__probe__/{permission}{suffix}")
    assert_denied(response, permission=permission, site="A", reason="permission_not_granted")


# --------------------------------------------------------------------------- 验收 2：数据范围


def test_org_scope_demand_read_probe_returns_nine_records(client_a) -> None:
    body = probe_records(client_a, "opp.demand.read")
    assert body["scope"] == SCOPE_ORG
    assert body["count"] == 9, f"opp.demand.read 在会所 A 身份下应见 9 条，实际 {body['count']}"
    assert len(body["records"]) == 9


def test_org_scope_demand_read_reaches_both_sites(client_a) -> None:
    body = probe_records(client_a, "opp.demand.read")
    site_ids = {row["site_id"] for row in body["records"]}
    assert site_ids == BOTH_SITES, f"org 范围应跨两个会所，实际 {sorted(site_ids)}"
    assert all(row["org_id"] for row in body["records"])


def test_self_scope_match_write_probe_returns_three_own_records(client_a) -> None:
    body = probe_records(client_a, "opp.match.write")
    assert body["scope"] == SCOPE_SELF
    assert body["count"] == 3, f"opp.match.write 只应见本人 3 条，实际 {body['count']}"
    assert {row["owner_id"] for row in body["records"]} == {PRINCIPAL}
    assert {row["site_id"] for row in body["records"]} == {SITE_A}


def test_site_scope_event_read_probe_returns_six_records(client_a) -> None:
    body = probe_records(client_a, "event.read")
    assert body["scope"] == SCOPE_SITE
    assert body["count"] == 6, f"会所 A 的 site 范围应见 6 条，实际 {body['count']}"
    assert {row["site_id"] for row in body["records"]} == {SITE_A}
    assert {row["owner_id"] for row in body["records"]} == {PRINCIPAL, "emp-colleague"}


def test_soft_deleted_record_is_never_counted(client_a, matrix) -> None:
    total, alive = seed_totals(matrix)
    assert total == alive + 1, "夹具应恰好有 1 条软删记录"
    org_body = probe_records(client_a, "opp.demand.read")
    self_body = probe_records(client_a, "opp.match.write")
    assert org_body["count"] == alive, f"软删记录不得进入 org 范围（总行 {total}）"
    assert self_body["count"] == 3, "软删记录不得进入 self 范围"
    deleted_ids = {row["id"] for row in org_body["records"]}
    assert "rec-a-self-deleted" not in deleted_ids


def test_records_probe_amounts_are_cents(client_a) -> None:
    body = probe_records(client_a, "opp.demand.read")
    amounts = {row["id"]: row["amount_cents"] for row in body["records"]}
    assert all(isinstance(value, int) for value in amounts.values())
    assert amounts["rec-a-self-1"] == 120000, "金额必须是「分」整数（120000 = 1200.00 元）"


# --------------------------------------------------------------------------- 验收 2：self 范围的写边界


def test_self_scope_patch_own_record_returns_200(client_a) -> None:
    response = client_a.patch(
        "/__probe__/opp.match.write/records/rec-a-self-1", json={"stage": "won"}
    )
    assert_status(response, 200, permission="opp.match.write", site="A")
    body = response.json()
    assert body["scope"] == SCOPE_SELF
    assert body["record"]["id"] == "rec-a-self-1"
    assert body["record"]["stage"] == "won"
    refreshed = probe_records(client_a, "opp.match.write")
    stages = {row["id"]: row["stage"] for row in refreshed["records"]}
    assert stages["rec-a-self-1"] == "won"


@pytest.mark.parametrize(
    "record_id,label",
    [("rec-a-peer-1", "同会所同事"), ("rec-b-1", "另一个会所"), ("rec-a-self-deleted", "本人软删")],
    ids=["colleague", "other-site", "soft-deleted"],
)
def test_self_scope_patch_outside_self_returns_404(client_a, record_id: str, label: str) -> None:
    response = client_a.patch(
        f"/__probe__/opp.match.write/records/{record_id}", json={"stage": "won"}
    )
    assert_status(response, 404, permission="opp.match.write", site="A")
    body = response.json()
    assert body["error"] == "record_not_found", f"{label} 的记录必须表现为不存在：{body}"


def test_write_probe_rejects_read_permission(client_a) -> None:
    response = client_a.patch(
        "/__probe__/opp.demand.read/records/rec-a-self-1", json={"stage": "won"}
    )
    assert_status(response, 405, permission="opp.demand.read", site="A")
    assert response.json()["error"] == "permission_not_writable"


# --------------------------------------------------------------------------- 验收 3：opp.assign


def test_forbidden_assign_returns_permission_denied(client_a) -> None:
    body = assert_denied(
        client_a.get("/__probe__/opp.assign"),
        permission="opp.assign",
        site="A",
        reason="permission_not_granted",
    )
    assert body["role"] == ROLE
    assert body["site_code"] == "A"


# --------------------------------------------------------------------------- 验收 4：跨会所


@pytest.mark.parametrize("suffix", ["", "/records"], ids=["gate", "records"])
@pytest.mark.parametrize("permission", ALLOWED_IDS, ids=ALLOWED_IDS)
def test_cross_site_allowed_permission_returns_403(client_b, permission: str, suffix: str) -> None:
    response = client_b.get(f"/__probe__/{permission}{suffix}")
    assert_denied(response, permission=permission, site="B", reason="no_site_assignment")


@pytest.mark.parametrize("permission", EXPECTED_FORBIDDEN, ids=list(EXPECTED_FORBIDDEN))
def test_cross_site_forbidden_permission_returns_403(client_b, permission: str) -> None:
    assert_denied(
        client_b.get(f"/__probe__/{permission}"),
        permission=permission,
        site="B",
        reason="no_site_assignment",
    )


def test_cross_site_denial_hides_role(client_b) -> None:
    body = assert_denied(
        client_b.get("/__probe__/opp.demand.read"),
        permission="opp.demand.read",
        site="B",
        reason="no_site_assignment",
    )
    assert body.get("role") in (None, ""), "会所 B 没有任职，不应回显任何角色"


def test_unknown_principal_at_site_a_is_denied(client_a) -> None:
    response = client_a.get(
        "/__probe__/opp.demand.read", headers={"X-Principal-Id": "emp-elsewhere"}
    )
    assert_denied(
        response, permission="opp.demand.read", site="A", reason="no_site_assignment"
    )


# --------------------------------------------------------------------------- 请求头与未知权限点


def test_missing_site_header_returns_400(client_without_site) -> None:
    response = client_without_site.get("/__probe__/opp.demand.read")
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "site_header_required"


def test_unknown_site_header_returns_400(app) -> None:
    with TestClient(app, headers={"X-Site-Id": "Z"}) as client:
        response = client.get("/__probe__/opp.demand.read")
    assert response.status_code == 400, response.text
    assert response.json()["error"] == "unknown_site"


def test_unknown_permission_code_returns_404(client_a) -> None:
    response = client_a.get("/__probe__/opp.demand.read_all")
    assert response.status_code == 404, response.text
    assert response.json()["error"] == "unknown_permission"


def test_literal_require_permission_route_returns_403(client_a) -> None:
    """固定路由上的 require_permission("iam.user.read")：本角色没有该权限点。"""
    response = client_a.get("/__probe_matrix__")
    assert_denied(
        response, permission="iam.user.read", site="A", reason="permission_not_granted"
    )


# --------------------------------------------------------------------------- 断言消息本身


def test_failure_message_carries_role_permission_expected_actual(client_a) -> None:
    response = client_a.get("/__probe__/opp.demand.read")
    with pytest.raises(AssertionError) as excinfo:
        assert_status(response, 403, permission="opp.demand.read", site="A")
    message = str(excinfo.value)
    for fragment in ("角色=opportunity_manager", "权限点=opp.demand.read", "期望=403", "实际=200"):
        assert fragment in message, f"失败信息缺 {fragment}：{message}"
