# 验收对照 · 工单 #3015

四条验收原文与用例、断言、证据位置的对应关系。复跑命令统一为
`python -m pytest`（或 `python scripts/run_tests.py`，会同时刷新 JUnit）。

| 验收原文 | 用例 | 断言 | 证据 |
| --- | --- | --- | --- |
| 1. 参数化用例覆盖本单列出的 7 个允许项与 12 个禁止项，全部通过 | `tests/test_role_opportunity_manager.py::test_allowed_permission_gate_returns_200`（7 例）、`test_allowed_permission_records_probe_scope_count`（7 例）、`test_forbidden_permission_returns_403`（12 权限点 × 2 路径 = 24 例） | 允许项 200 且 scope 与矩阵一致；禁止项 403 且 `error=permission_denied`、不带任何记录/计数 | `evidence/tests.txt` 末行 `97 passed in 1.08s` |
| 2. 以会所 A 身份时 opp.demand.read 探针返回 9 条，opp.match.write 探针只返回本人 3 条 | `test_org_scope_demand_read_probe_returns_nine_records`、`test_org_scope_demand_read_reaches_both_sites`、`test_self_scope_match_write_probe_returns_three_own_records` | count 分别为 9 / 3；9 条覆盖 `site-hs-a` 与 `site-hs-b`；3 条的 owner 全是 `emp-opp-tester`；另有 `test_self_scope_patch_outside_self_returns_404` 断言 PATCH 同事记录 404 | `evidence/http-transcript.txt` 第 7、8、12 行 |
| 3. opp.assign 返回 403，响应体 error 为 permission_denied（测试断言） | `test_forbidden_assign_returns_permission_denied` | `status == 403`、`body["error"] == "permission_denied"`、`body["code"] == "opp.assign"`、`reason == permission_not_granted` | `evidence/http-transcript.txt` 第 10 行 |
| 4. 切到会所 B 后全部允许项返回 403（测试断言） | `test_cross_site_allowed_permission_returns_403`（7 允许项 × 2 路径 = 14 例）、`test_cross_site_forbidden_permission_returns_403`（12 例）、`test_cross_site_denial_hides_role` | 全部 403，`reason=no_site_assignment`，且不回显角色 | `evidence/http-transcript.txt` 第 14、15 行 |

## 补强项（不在四条验收里，但同类越权常在这里漏）

| 场景 | 用例 | 断言 |
| --- | --- | --- |
| 软删除记录 | `test_soft_deleted_record_is_never_counted` | 10 行种子 → org 9 / self 3；软删 id 不出现 |
| 读权限借道写 | `test_write_probe_rejects_read_permission` | 405 `permission_not_writable` |
| 未登记权限码 | `test_unknown_permission_code_returns_404` | 404 `unknown_permission`（拼错不等于越权） |
| 无任职员工 | `test_unknown_principal_at_site_a_is_denied` | 403 `no_site_assignment` |
| 缺 / 错 `X-Site-Id` | `test_missing_site_header_returns_400`、`test_unknown_site_header_returns_400` | 400，不回落到默认会所 |
| 矩阵漂移 | `tests/test_role_matrix_fixture.py` 14 例 | contract 与任务书一致；5 种坏矩阵必须 `MatrixError` |

## 与验收逐字对齐的常量

`tests/test_role_opportunity_manager.py` 顶部的 `EXPECTED_ALLOWED`（7 项，含 scope）与
`EXPECTED_FORBIDDEN`（12 项）是按任务书抄死的；`tests/test_role_matrix_fixture.py` 用
`TASK_ALLOWED` / `TASK_FORBIDDEN` 反向核对 `role_matrix.yml`。两处不一致任一处被改动都会红。
