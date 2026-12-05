# 工单 #3015 · 商机经理（opportunity_manager）角色越权回归

site 级内置角色 `opportunity_manager` 的权限回归测试：7 个允许项、12 个禁止项、
三档数据范围（org / site / self）与跨会所失效。被测桩用 FastAPI + `require_permission`
+ 探针路由 + `role_matrix.yml` 种子，数据落在真实 PostgreSQL 16.9（也可退回 SQLite）。

**实测：`97 passed in 1.08s`（Python 3.14 / pytest 9.2 / PostgreSQL 16.9）**
JUnit：`evidence/junit-role-opportunity-manager.xml`；HTTP 转录：`evidence/http-transcript.txt`。

## 目录

```
app/
  matrix.py        角色矩阵加载 + 加载期不变量校验（role → 权限点 → scope）
  permissions.py   require_permission 依赖（字面量 / 路径参数两种写法共用一套判定）
  records.py       三档数据范围的 SQL 谓词与写可见性（越权记录一律 404）
  api.py           /__probe__/{code}、/__probe__/{code}/records、PATCH 记录
  models.py        opportunity_record（金额存分、软删、org/site/owner）
  errors.py        403 permission_denied / 404 record_not_found 的统一错误体
role_matrix.yml    本单唯一权限事实来源：catalog 19 个权限点、角色、任职、虚构种子、contract
tests/
  test_role_opportunity_manager.py   验收 1–4 的参数化回归（83 例）
  test_role_matrix_fixture.py        矩阵自身不变量 + 5 个"改坏矩阵必须加载失败"的用例（14 例）
  conftest.py / support.py           建库、重灌种子、A/B 两种身份的 client
evidence/
  tests.txt        pytest 原样输出（UTF-8）
  junit-role-opportunity-manager.xml
  http-transcript.txt   真实 uvicorn 上的请求/响应转录
  pg-version.txt        实际数据库版本与列清单
scripts/
  run_tests.py     跑测试并落 evidence/tests.txt 与 JUnit
  collect_evidence.py  起 uvicorn、发真实 HTTP、写转录
```

## 跑起来

```bash
# 方式一：真实 PostgreSQL 16（证据就是这样跑的）
export IAM_TEST_DATABASE_URL='postgresql+psycopg://postgres@127.0.0.1:5432/iam3015'
python -m pip install -r requirements-dev.txt
python scripts/run_tests.py          # 等价于 python -m pytest --junitxml=...
python scripts/collect_evidence.py   # 需要空闲的 8099 端口

# 方式二：不装库，仓库内 SQLite（同一套用例、同一套断言）
unset IAM_TEST_DATABASE_URL IAM_DATABASE_URL
python -m pytest
```

`conftest.py` 在会话开始时 `drop_schema() + create_schema()`，每个用例前重灌 10 行种子
（会所 A 本人 3、会所 A 同事 3、会所 B 3、软删 1）。种子写在 `role_matrix.yml` 的
`test_data` 段，改数据不用改代码。

## 用例清单

一次 `python -m pytest` 收集 **97 个用例 = 主文件 83 例（HTTP 参数化）+ 矩阵文件 14 例**；
下表按组拆开，`97` 与 `83 + 14` 是同一批用例的两种口径。

| 组 | 用例 | 条数 | 断言要点 |
| --- | --- | --- | --- |
| 允许项 | `test_allowed_permission_gate_returns_200` | 7 | 200；回显 role=opportunity_manager、scope 与矩阵一致、principal=emp-opp-tester、site=A |
| 允许项 | `test_allowed_permission_records_probe_scope_counts` | 7 | 探针条数按 scope 分档：org 9 / site 6 / self 3 |
| 禁止项 | `test_forbidden_permission_returns_403` | 24 | 12 个权限点 × 2 条路径（gate、records）全 403 |
| 数据范围 | `test_org_scope_demand_read_probe_returns_nine_records` | 1 | 验收 2：9 条 |
| 数据范围 | `test_org_scope_demand_read_reaches_both_sites` | 1 | 9 条覆盖会所 A 与 B |
| 数据范围 | `test_self_scope_match_write_probe_returns_three_own_records` | 1 | 验收 2：本人 3 条、owner 全是本人 |
| 数据范围 | `test_site_scope_event_read_probe_returns_six_records` | 1 | site 范围只含会所 A 的 6 条 |
| 数据范围 | `test_soft_deleted_record_is_never_counted` | 1 | 10 行种子中软删的 1 条不进任何范围 |
| 数据范围 | `test_records_probe_amounts_are_cents` | 1 | 金额是「分」整数（120000 = 1200.00 元） |
| 写边界 | `test_self_scope_patch_own_record_returns_200` | 1 | 改自己的记录 200，再读回已生效 |
| 写边界 | `test_self_scope_patch_outside_self_returns_404` | 3 | 同事 / 另一会所 / 本人软删，全部 404 `record_not_found` |
| 写边界 | `test_write_probe_rejects_read_permission` | 1 | 读权限借道写探针 → 405 `permission_not_writable` |
| 验收 3 | `test_forbidden_assign_returns_permission_denied` | 1 | `opp.assign` → 403 且 `error == permission_denied` |
| 跨会所 | `test_cross_site_allowed_permission_returns_403` | 14 | 验收 4：7 个允许项 × 2 条路径，`reason=no_site_assignment` |
| 跨会所 | `test_cross_site_forbidden_permission_returns_403` | 12 | 会所 B 上 12 个禁止项同样 403 |
| 跨会所 | `test_cross_site_denial_hides_role` | 1 | 无任职时不回显任何角色 |
| 请求头 | `test_missing_site_header_returns_400`、`test_unknown_site_header_returns_400` | 2 | 缺 `X-Site-Id` / 未知会所 → 400 |
| 越权面 | `test_unknown_principal_at_site_a_is_denied` | 1 | 会所 A 上没有任职的人 → 403 `no_site_assignment` |
| 越权面 | `test_unknown_permission_code_returns_404` | 1 | 未登记权限码 → 404 `unknown_permission` |
| 依赖形态 | `test_literal_require_permission_route_returns_403` | 1 | 字面量 `require_permission("iam.user.read")` 同样 403 |
| 排障 | `test_failure_message_carries_role_permission_expected_actual` | 1 | 失败信息含角色、权限点、期望、实际状态码 |
| 矩阵 | `test_role_matrix_fixture.py` 全部 | 14 | contract 与任务书逐项一致、19 个权限点、只 1 条任职、5 种改坏矩阵必须 `MatrixError` |

矩阵侧的 14 例覆盖：允许/禁止集合与任务书一致、catalog 恰好 19 个、角色是 site 级、
授权集合恰好 7 个、只有会所 A 一条任职、可写权限点只有 2 个、会所 code/id 都能解析、
种子 3/3/3+1、以及「角色引用了 catalog 里没有的权限点」「scope 与 contract 不一致」
「把禁止项授给角色」「contract 引用了不存在的权限点」「会所 code 重复」五种坏矩阵必须加载失败。

## 三个关键判断

**跨会所 403 落在「先判任职，再判权限点」。** `opp.demand.read` 的 org 范围不是全局读权限，
而是会所 A 这条任职派生出来的：`X-Site-Id: B` 时会所 B 没有任职，判定在第一步就断了，
所以 7 个允许项全部 403，`reason=no_site_assignment`。若把 org 范围实现成"角色属性"而不是
"任职属性"，这条会静默变成 200——这正是本单要防的越权形态。

**越权记录返回 404，不返回 403。** `opp.match.write` 是 self 范围，PATCH 同事的记录时，
查询谓词里就带 `owner_id = 本人`，命不中即 404 `record_not_found`。用 403 会告诉对方
"这条记录存在，只是你不能改"，等于把记录 id 变成可枚举的探测面。

**读权限不能借探针写。** 探针的 PATCH 只接受矩阵里标注 `writable: true` 的权限点
（本单是 `opp.demand.write`、`opp.match.write`），`opp.demand.read` 打写路径直接 405。
否则一条读权限就能改数据，用例也会把"读/写"两种语义混在一起。

## 与其它工单的对接点

- `app/matrix.py` 是**接口桩**：正式实现里角色与任职来自 S2-IAM 的角色服务，
  `RoleMatrix.authorize()` 的返回结构（Grant：principal / org / site / role / code / scope）
  保持不变即可替换数据来源。
- 探针路由 `/__probe__/{code}`、`/__probe__/{code}/records` 由平台集成环境提供；
  本仓库自带同形态实现，路由名、`X-Site-Id` 头、403 错误体（`error=permission_denied`）
  与平台一致，接入时只需替换应用装配。
- `require_permission` 的字面量写法与本仓库一致；探针路由用路径参数取 code，
  两种写法共用 `_authorize()`，不会出现两套判定。

## 数据与保密

全部为虚构数据：1 个虚构集团（`org-group-fictional`）、会所 A / B、3 个虚构员工、10 条虚构商机，
金额是整数分。仓库内没有客户名称、没有真实企业或个人信息，也没有引入任何境外第三方 SDK。
