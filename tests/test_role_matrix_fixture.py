"""角色矩阵 fixture 自身的不变量。

这些用例不碰 HTTP，只回答一个问题：role_matrix.yml 还能不能代表本单口径。
矩阵被改宽（多授权）、被改窄（漏授权）、范围从 self 漂到 org、或往里塞一个禁止项，
都会在这里或 test_role_opportunity_manager.py 里变红。
"""

from __future__ import annotations

import pytest

from app.matrix import SCOPE_ORG, SCOPE_SELF, SCOPE_SITE, MatrixError, parse_matrix
from tests.support import seed_totals

ROLE = "opportunity_manager"
TASK_ALLOWED = {
    "opp.demand.read": SCOPE_ORG,
    "crm.member.read_basic": SCOPE_ORG,
    "kb.article.read": SCOPE_ORG,
    "opp.demand.write": SCOPE_SELF,
    "opp.match.write": SCOPE_SELF,
    "event.read": SCOPE_SITE,
    "ai.assistant.use": SCOPE_SELF,
}
TASK_FORBIDDEN = {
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
}


def test_contract_allowed_matches_task_spec(matrix) -> None:
    assert dict(matrix.allowed) == TASK_ALLOWED


def test_contract_forbidden_matches_task_spec(matrix) -> None:
    assert set(matrix.forbidden) == TASK_FORBIDDEN
    assert len(matrix.forbidden) == 12


def test_catalog_covers_exactly_nineteen_permission_codes(matrix) -> None:
    assert set(matrix.catalog) == set(TASK_ALLOWED) | TASK_FORBIDDEN
    assert len(matrix.catalog) == 19


def test_role_is_site_level_and_named_as_expected(matrix) -> None:
    role = matrix.role(ROLE)
    assert role is not None
    assert role.level == SCOPE_SITE
    assert role.name == "商机经理"


def test_role_grants_exactly_the_seven_allowed_codes(matrix) -> None:
    role = matrix.role(ROLE)
    assert role is not None
    assert set(role.permissions) == set(TASK_ALLOWED)
    assert not (set(role.permissions) & TASK_FORBIDDEN)


def test_only_one_assignment_and_only_at_site_a(matrix) -> None:
    assert len(matrix.assignments) == 1
    assignment = matrix.assignments[0]
    assert assignment.principal_id == "emp-opp-tester"
    assert assignment.role_code == ROLE
    assert assignment.site_id == "site-hs-a"
    assert matrix.assignment_for("emp-opp-tester", "site-hs-b") is None


def test_only_two_codes_are_writable(matrix) -> None:
    writable = {code for code, entry in matrix.catalog.items() if entry.writable}
    assert writable == {"opp.demand.write", "opp.match.write"}


def test_site_lookup_accepts_code_and_id(matrix) -> None:
    assert matrix.site("A") is not None and matrix.site("A").id == "site-hs-a"
    assert matrix.site("a") is not None and matrix.site("a").code == "A"
    assert matrix.site("site-hs-b") is not None and matrix.site("site-hs-b").code == "B"
    assert matrix.site("Z") is None
    assert matrix.site("") is None


def test_seed_distribution_is_three_three_three_plus_one_deleted(matrix) -> None:
    rows = matrix.test_data["records"]
    total, alive = seed_totals(matrix)
    assert (total, alive) == (10, 9)
    by_site_owner: dict[tuple[str, str], int] = {}
    for row in rows:
        if row.get("deleted"):
            continue
        key = (str(row["site"]), str(row["owner"]))
        by_site_owner[key] = by_site_owner.get(key, 0) + 1
    assert by_site_owner == {
        ("site-hs-a", "emp-opp-tester"): 3,
        ("site-hs-a", "emp-colleague"): 3,
        ("site-hs-b", "emp-site-b"): 3,
    }


# --------------------------------------------------------------- 矩阵损坏必须加载期失败


def test_matrix_rejects_role_permission_missing_from_catalog(matrix_text: str) -> None:
    broken = matrix_text.replace(
        "      crm.member.read_basic: {scope: org}\n",
        "      crm.member.read_basic_typo: {scope: org}\n",
    )
    assert broken != matrix_text
    with pytest.raises(MatrixError, match="catalog"):
        parse_matrix(broken)


def test_matrix_rejects_scope_mismatch_with_contract(matrix_text: str) -> None:
    broken = matrix_text.replace(
        "      opp.match.write: {scope: self}\n",
        "      opp.match.write: {scope: site}\n",
    )
    assert broken != matrix_text
    with pytest.raises(MatrixError, match="scope"):
        parse_matrix(broken)


def test_matrix_rejects_granted_forbidden_code(matrix_text: str) -> None:
    broken = matrix_text.replace(
        "      ai.assistant.use: {scope: self}\n",
        "      ai.assistant.use: {scope: self}\n      opp.assign: {scope: site}\n",
    )
    assert broken != matrix_text
    with pytest.raises(MatrixError, match="禁止项"):
        parse_matrix(broken)


def test_matrix_rejects_contract_code_not_in_catalog(matrix_text: str) -> None:
    broken = matrix_text.replace(
        '  - {code: "opp.assign",', '  - {code: "opp.assign.typo",'
    )
    assert broken != matrix_text
    with pytest.raises(MatrixError, match="catalog"):
        parse_matrix(broken)


def test_matrix_rejects_duplicate_site_code(matrix_text: str) -> None:
    broken = matrix_text.replace('    code: "B"\n', '    code: "A"\n')
    assert broken != matrix_text
    with pytest.raises(MatrixError, match="重复"):
        parse_matrix(broken)
