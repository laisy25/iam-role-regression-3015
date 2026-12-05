"""角色矩阵的加载、校验与查询。

矩阵是 fixture 而不是产品代码：本单验证的是 require_permission 的判定与数据范围。
因此矩阵自相矛盾（角色引用不存在的权限点、contract 与角色声明不一致、少一个权限点）
一律在加载期抛 MatrixError，而不是让测试静默换一套期望值。
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

import yaml

SCOPE_ORG = "org"
SCOPE_SITE = "site"
SCOPE_SELF = "self"
SCOPES: tuple[str, ...] = (SCOPE_ORG, SCOPE_SITE, SCOPE_SELF)


class MatrixError(ValueError):
    """矩阵结构错误或自相矛盾。"""


@dataclass(frozen=True)
class Site:
    id: str
    code: str
    name: str
    org_id: str


@dataclass(frozen=True)
class RolePermission:
    code: str
    scope: str


@dataclass(frozen=True)
class Role:
    code: str
    name: str
    level: str
    permissions: Mapping[str, RolePermission]

    def permission(self, code: str) -> RolePermission | None:
        return self.permissions.get(code)


@dataclass(frozen=True)
class Assignment:
    principal_id: str
    role_code: str
    site_id: str


@dataclass(frozen=True)
class CatalogEntry:
    code: str
    name: str
    resource: str
    writable: bool = False


@dataclass(frozen=True)
class Grant:
    """一次请求的判定结果：谁、在哪个会所、以哪个角色、拿到哪个权限点、什么数据范围。"""

    principal_id: str
    org_id: str
    site_id: str
    site_code: str
    role_code: str
    code: str
    scope: str


@dataclass(frozen=True)
class RoleMatrix:
    version: int
    org_id: str
    org_name: str
    sites: Mapping[str, Site]
    sites_by_id: Mapping[str, Site]
    roles: Mapping[str, Role]
    assignments: tuple[Assignment, ...]
    catalog: Mapping[str, CatalogEntry]
    allowed: Mapping[str, str]
    forbidden: tuple[str, ...]
    test_data: Mapping[str, Any]

    def site(self, token: str) -> Site | None:
        """按会所 code（A/B）或 id（site-hs-a）解析；大小写不敏感，空白忽略。"""
        cleaned = (token or "").strip()
        if not cleaned:
            return None
        by_code = self.sites.get(cleaned) or self.sites.get(cleaned.upper())
        if by_code is not None:
            return by_code
        return self.sites_by_id.get(cleaned)

    def role(self, code: str) -> Role | None:
        return self.roles.get(code)

    def assignment_for(self, principal_id: str, site_id: str) -> Assignment | None:
        for assignment in self.assignments:
            if assignment.principal_id == principal_id and assignment.site_id == site_id:
                return assignment
        return None

    def authorize(self, principal_id: str, site: Site, code: str) -> tuple[Grant | None, str]:
        """判定一次请求，返回 (授权, 原因)。

        原因只有三种：granted / no_site_assignment / permission_not_granted。
        区分二者是为了让买家在排障时能看出"这个人在这个会所没有任职"与
        "有任职但角色没有这个权限点"，而对外都收敛成 403 permission_denied。
        """
        assignment = self.assignment_for(principal_id, site.id)
        if assignment is None:
            return None, "no_site_assignment"
        role = self.roles.get(assignment.role_code)
        if role is None:  # 加载期已校验，这里只是防御
            raise MatrixError(f"assignment 指向未知角色: {assignment.role_code}")
        permission = role.permission(code)
        if permission is None:
            return None, "permission_not_granted"
        return (
            Grant(
                principal_id=principal_id,
                org_id=site.org_id,
                site_id=site.id,
                site_code=site.code,
                role_code=role.code,
                code=code,
                scope=permission.scope,
            ),
            "granted",
        )

    def principal(self, principal_id: str) -> Mapping[str, Any] | None:
        for principal in self.test_data.get("principals", []):
            if principal.get("id") == principal_id:
                return principal
        return None


def _text(value: Any, where: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise MatrixError(f"{where} 必须是非空字符串，实际是 {value!r}")
    return value.strip()


def _list(value: Any, where: str) -> list[Any]:
    if not isinstance(value, list):
        raise MatrixError(f"{where} 必须是列表，实际是 {type(value).__name__}")
    return value


def _mapping(value: Any, where: str) -> Mapping[str, Any]:
    if not isinstance(value, dict):
        raise MatrixError(f"{where} 必须是映射，实际是 {type(value).__name__}")
    return value


def load_matrix(path: str | Path) -> RoleMatrix:
    """从 YAML 文件加载；文件不存在或解析失败都属于配置错误。"""
    matrix_path = Path(path)
    if not matrix_path.is_file():
        raise MatrixError(f"角色矩阵不存在: {matrix_path}")
    return parse_matrix(matrix_path.read_text(encoding="utf-8"), source=str(matrix_path))


def parse_matrix(text: str, *, source: str = "<inline>") -> RoleMatrix:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:  # pragma: no cover - 只在故意破坏 YAML 时走到
        raise MatrixError(f"{source} 不是合法 YAML: {exc}") from exc
    if not isinstance(raw, dict):
        raise MatrixError(f"{source} 顶层必须是映射")

    version = raw.get("version")
    if version != 1:
        raise MatrixError(f"{source} 只支持 version: 1，实际是 {version!r}")

    org = _mapping(raw.get("org"), "org")
    org_id = _text(org.get("id"), "org.id")
    org_name = _text(org.get("name"), "org.name")

    sites: dict[str, Site] = {}
    sites_by_id: dict[str, Site] = {}
    for index, item in enumerate(_list(raw.get("sites"), "sites")):
        where = f"sites[{index}]"
        entry = _mapping(item, where)
        site = Site(
            id=_text(entry.get("id"), f"{where}.id"),
            code=_text(entry.get("code"), f"{where}.code").upper(),
            name=_text(entry.get("name"), f"{where}.name"),
            org_id=_text(entry.get("org_id", org_id), f"{where}.org_id"),
        )
        if site.code in sites:
            raise MatrixError(f"{where} 会所 code 重复: {site.code}")
        if site.id in sites_by_id:
            raise MatrixError(f"{where} 会所 id 重复: {site.id}")
        if site.org_id != org_id:
            raise MatrixError(f"{where} 属于别的 org: {site.org_id} != {org_id}")
        sites[site.code] = site
        sites_by_id[site.id] = site
    if len(sites) < 2:
        raise MatrixError("至少需要两个会所（本单要验证跨会所 403）")

    catalog: dict[str, CatalogEntry] = {}
    for index, item in enumerate(_list(raw.get("catalog"), "catalog")):
        where = f"catalog[{index}]"
        entry = _mapping(item, where)
        code = _text(entry.get("code"), f"{where}.code")
        if code in catalog:
            raise MatrixError(f"{where} 权限点重复: {code}")
        catalog[code] = CatalogEntry(
            code=code,
            name=_text(entry.get("name"), f"{where}.name"),
            resource=_text(entry.get("resource"), f"{where}.resource"),
            writable=bool(entry.get("writable", False)),
        )
    if not catalog:
        raise MatrixError("catalog 不能为空")

    roles: dict[str, Role] = {}
    for index, item in enumerate(_list(raw.get("roles"), "roles")):
        where = f"roles[{index}]"
        entry = _mapping(item, where)
        code = _text(entry.get("code"), f"{where}.code")
        if code in roles:
            raise MatrixError(f"{where} 角色重复: {code}")
        level = _text(entry.get("level"), f"{where}.level")
        if level not in (SCOPE_SITE, SCOPE_ORG):
            raise MatrixError(f"{where}.level 只能是 site 或 org，实际是 {level!r}")
        permissions: dict[str, RolePermission] = {}
        for perm_code, perm_raw in _mapping(entry.get("permissions"), f"{where}.permissions").items():
            perm_where = f"{where}.permissions.{perm_code}"
            if perm_code not in catalog:
                raise MatrixError(f"{perm_where} 不在 catalog 里（拼错或漏登记）")
            scope = _text(_mapping(perm_raw, perm_where).get("scope"), f"{perm_where}.scope")
            if scope not in SCOPES:
                raise MatrixError(f"{perm_where}.scope 非法: {scope!r}")
            permissions[perm_code] = RolePermission(code=perm_code, scope=scope)
        roles[code] = Role(
            code=code,
            name=_text(entry.get("name"), f"{where}.name"),
            level=level,
            permissions=permissions,
        )

    test_data = _mapping(raw.get("test_data", {}), "test_data")
    principal_ids = {
        _text(_mapping(item, f"test_data.principals[{i}]").get("id"), f"test_data.principals[{i}].id")
        for i, item in enumerate(_list(test_data.get("principals", []), "test_data.principals"))
    }

    assignments: list[Assignment] = []
    seen_assignments: set[tuple[str, str]] = set()
    for index, item in enumerate(_list(raw.get("assignments"), "assignments")):
        where = f"assignments[{index}]"
        entry = _mapping(item, where)
        principal_id = _text(entry.get("principal_id"), f"{where}.principal_id")
        role_code = _text(entry.get("role"), f"{where}.role")
        site_token = _text(entry.get("site"), f"{where}.site")
        site = sites.get(site_token.upper()) or sites_by_id.get(site_token)
        if site is None:
            raise MatrixError(f"{where}.site 不存在: {site_token!r}")
        if role_code not in roles:
            raise MatrixError(f"{where}.role 不存在: {role_code!r}")
        if principal_ids and principal_id not in principal_ids:
            raise MatrixError(f"{where}.principal_id 未在 test_data.principals 登记: {principal_id!r}")
        key = (principal_id, site.id)
        if key in seen_assignments:
            raise MatrixError(f"{where} 同一员工在同一会所重复任职: {key}")
        seen_assignments.add(key)
        assignments.append(Assignment(principal_id=principal_id, role_code=role_code, site_id=site.id))
    if not assignments:
        raise MatrixError("assignments 不能为空")

    contract = _mapping(raw.get("contract"), "contract")
    contract_role = _text(contract.get("role"), "contract.role")
    if contract_role not in roles:
        raise MatrixError(f"contract.role 不存在: {contract_role!r}")
    allowed: dict[str, str] = {}
    for index, item in enumerate(_list(contract.get("allowed"), "contract.allowed")):
        where = f"contract.allowed[{index}]"
        entry = _mapping(item, where)
        code = _text(entry.get("code"), f"{where}.code")
        scope = _text(entry.get("scope"), f"{where}.scope")
        if code in allowed:
            raise MatrixError(f"{where} 重复: {code}")
        if scope not in SCOPES:
            raise MatrixError(f"{where}.scope 非法: {scope!r}")
        allowed[code] = scope
    forbidden = tuple(
        _text(item, f"contract.forbidden[{index}]")
        for index, item in enumerate(_list(contract.get("forbidden"), "contract.forbidden"))
    )
    if len(set(forbidden)) != len(forbidden):
        raise MatrixError("contract.forbidden 有重复项")
    overlap = sorted(set(allowed) & set(forbidden))
    if overlap:
        raise MatrixError(f"contract 里同一权限点既允许又禁止: {overlap}")
    unknown = sorted((set(allowed) | set(forbidden)) - set(catalog))
    if unknown:
        raise MatrixError(f"contract 引用了 catalog 之外的权限点: {unknown}")
    unmentioned = sorted(set(catalog) - (set(allowed) | set(forbidden)))
    if unmentioned:
        raise MatrixError(f"catalog 里的权限点没进 contract（漏测）: {unmentioned}")

    role = roles[contract_role]
    role_codes = set(role.permissions)
    granted_forbidden = sorted(set(forbidden) & role_codes)
    if granted_forbidden:
        raise MatrixError(f"角色 {contract_role} 被授予了禁止项: {granted_forbidden}")
    if role_codes != set(allowed):
        raise MatrixError(
            f"角色 {contract_role} 的授权与 contract.allowed 不一致: "
            f"多 {sorted(role_codes - set(allowed))} / 少 {sorted(set(allowed) - role_codes)}"
        )
    wrong_scope = {
        code: (role.permissions[code].scope, allowed[code])
        for code in allowed
        if role.permissions[code].scope != allowed[code]
    }
    if wrong_scope:
        raise MatrixError(f"contract.allowed 的 scope 与角色声明不一致: {wrong_scope}")

    return RoleMatrix(
        version=version,
        org_id=org_id,
        org_name=org_name,
        sites=sites,
        sites_by_id=sites_by_id,
        roles=roles,
        assignments=tuple(assignments),
        catalog=catalog,
        allowed=allowed,
        forbidden=forbidden,
        test_data=test_data,
    )
