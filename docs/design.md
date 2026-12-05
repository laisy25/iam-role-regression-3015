# 设计说明 · 工单 #3015

## 一句话

这份交付不是一个业务模块，而是一条**可复跑的越权回归线**：把 `opportunity_manager`
的 19 个权限点、三档数据范围和跨会所失效钉在 83 条 HTTP 用例里，再用 14 条用例守住
矩阵本身不被改宽或改窄。

## 为什么矩阵要当 fixture，而不是当常量

任务书与本单矩阵必须能互相校验。做法是把**任务书口径**（7 允许 / 12 禁止 / 各自 scope）
写进 `role_matrix.yml` 的 `contract` 段，`app/matrix.py` 在加载期做五项不变量检查：

1. 角色里出现的每个权限点都必须在 `catalog` 里登记（防拼错）；
2. `catalog` 的每个权限点必须被 `contract` 的 allowed / forbidden 恰好覆盖一次（防漏测）；
3. allowed 与 forbidden 不相交；
4. `contract.allowed` 声明的 scope 必须与角色里声明的 scope 一致（防 self 漂成 org）；
5. 角色的授权集合必须恰好等于 `contract.allowed`，且不含任何禁止项。

任何一条被破坏，应用起不来、测试收集阶段就失败。另有一组 `test_matrix_rejects_*`
用例把"改坏矩阵"的 5 种典型手法逐一断言成 `MatrixError`，包括会所 code 重复。

## 判定顺序

```
X-Site-Id ──► site（未知 → 400）
                │
                ├─ 该员工在此会所有任职吗？ ──否──► 403 permission_denied / no_site_assignment
                │是
                ├─ 角色有这个权限点吗？ ────否──► 403 permission_denied / permission_not_granted
                │是
                └─ Grant(code, scope: org|site|self) ──► 探针按 scope 过滤记录
```

先判任职是刻意的：org 范围是"会所 A 的任职派生出来的"，不是员工身上的全局属性。
把顺序倒过来（先看角色再看会所）就会把跨会所请求放到 org 分支里，`X-Site-Id: B`
拿到 200 —— 这正是本单要挡的越权。

## 三档范围怎么落成 SQL

| scope | 谓词 | 会所 A 身份下可见 |
| --- | --- | --- |
| org | `org_id = ? AND deleted_at IS NULL` | 9 条（A 6 + B 3） |
| site | 再加 `site_id = ?` | 6 条 |
| self | 再加 `owner_id = ?` | 3 条 |

三个谓词都是同一函数 `_scoped()` 产出，读路径与写路径共用——写路径不可能出现
"读得到、写不了"或"读不到、写得了"的分叉。软删除在谓词里就过滤掉，种子 10 行
只有 9 行进任何范围。

## 为什么越权记录是 404

`opp.match.write` 的 scope 是 self。PATCH 同事的记录时，SQL 里已经带上
`owner_id = 本人`，查询返回空 → 404 `record_not_found`。这里不用 403，是因为
403 会告诉调用方"记录存在但你没权限"，把记录 id 变成可枚举的探测面；404 对
"不存在"和"不属于你"给出同一个答案。

## 探针不做真写入口

`PATCH /__probe__/{code}/records/{id}` 只接受 `catalog` 里标了 `writable: true`
的权限点（本单两个写权限）。用 `opp.demand.read` 打写路径返回 405
`permission_not_writable`。这样"读权限能改数据"这种最容易被忽视的越权形态在
探针层就无处藏身，用例也不会把读写语义混在一起。

## 数据库

证据跑在真实 PostgreSQL 16.9（`evidence/pg-version.txt` 有 `select version()` 原文与列清单），
`amount_cents` 是 `bigint`，时间列带时区。同时支持 SQLite，是为了让 review 的人
`pip install -r requirements-dev.txt && pytest` 就能复跑；两种后端只用到标准列类型，
范围谓词与 404 语义完全一致。生产 schema 由数据中台工单的迁移维护，本仓库只建
探针需要的演示表。

## 已知边界

- 本仓库不含 Alembic 迁移：演示表随 `create_schema()` 建，正式表归数据中台工单。
- 角色与任职数据是 YAML 桩；接 S2-IAM 时替换 `RoleMatrix` 的数据来源，Grant 结构不变。
- 只覆盖 `opportunity_manager` 一个角色；矩阵里的 `site_ops` 是对照角色，
  用来证明 `opp.assign`、`event.manage` 是"平台有、本角色无"，不是拼错的权限码。
