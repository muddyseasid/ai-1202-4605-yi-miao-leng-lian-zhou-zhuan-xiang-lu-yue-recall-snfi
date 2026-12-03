# 疫苗冷链周转箱履约召回架构与工程深度登记

- **所属领域**：AI/ML — 搜索与推荐（多路召回与履约禁售联动）
- **服务角色**：面向医药冷链仓配调度员，承接跨市冷链周转箱急调申请单并输出剔除断链禁发箱型后的多路融合履约箱组方案
- **运行依赖**：Python 3.11 纯标准库（零第三方依赖），持久化基于 SQLite WAL 与原子 JSON 导出
- **跨模块版本传播**：词典（lexicon）、目录（catalog）、限制/授权（restriction）、遥测（telemetry）四维世代号经 SQLite 台账单调推进，并在回执核验与反馈提交时严格校对

## 功能模块

| 编号 | 模块名称 | 职责摘要 | 核心文件 | 验证测试 |
| --- | --- | --- | --- | --- |
| M1 | 冷链急调词典解析 | 解析温区代号与蓄冷剂别称并保留原始字符偏移。 | `src/coldhaul/chain_query/contracts.py`, `src/coldhaul/chain_query/cold_intent.py`, `src/coldhaul/chain_query/service.py` | `tests/test_chain_query.py` |
| M2 | 周转箱库存目录签发 | 维护周转箱可用批次的增量暂存、乐观锁发布与回滚。 | `src/coldhaul/box_inventory/contracts.py`, `src/coldhaul/box_inventory/crate_editions.py`, `src/coldhaul/box_inventory/service.py` | `tests/test_box_inventory.py` |
| M3 | GSP 禁发与检定拦截 | 实时拦截检定超期、断链召回及禁运区域的周转箱。 | `src/coldhaul/compliance_block/contracts.py`, `src/coldhaul/compliance_block/gsp_embargo.py`, `src/coldhaul/compliance_block/service.py` | `tests/test_compliance_block.py` |
| M4 | 倒排与温区图谱融合 | 对正文倒排与仓网共现两路异构分数执行 RRF+IPS 融合；支持编号片段前缀与标签独立辅助召回、证据通道标注、温区锁定及歧义/冲突暂缓签发。 | `src/coldhaul/multiway_recall/contracts.py`, `src/coldhaul/multiway_recall/rrf_fusion.py`, `src/coldhaul/multiway_recall/service.py` | `tests/test_multiway_recall.py`, `tests/test_fragment_recall.py` |
| M5 | 探头续航双时点观测 | 接入冷链探头双时点保温时长并隔离未来或迟到数据。 | `src/coldhaul/probe_signals/contracts.py`, `src/coldhaul/probe_signals/holdover_feed.py`, `src/coldhaul/probe_signals/service.py` | `tests/test_probe_signals.py` |
| M6 | 履约箱组综合编排 | 按续航余量、去偏融合秩与发运时限编排箱组清单。 | `src/coldhaul/fulfill_composer/contracts.py`, `src/coldhaul/fulfill_composer/crate_plan.py`, `src/coldhaul/fulfill_composer/service.py` | `tests/test_fulfill_composer.py` |
| M7 | 调拨回执与禁发追溯 | 签发绑定禁发世代与探头版本的调拨单并拒绝陈旧确认。 | `src/coldhaul/waybill_ledger/contracts.py`, `src/coldhaul/waybill_ledger/dispatch_audit.py`, `src/coldhaul/waybill_ledger/service.py` | `tests/test_waybill_ledger.py` |

## 深度陷阱登记表

| 陷阱编号 | 业务边界与故障场景 | 处理位置 | 验证测试 |
| --- | --- | --- | --- |
| TRAP-19 | 禁售与授权有效窗口严格按左闭右开 [start, end) 判定，起止边界不误放也不误杀 | `src/coldhaul/compliance_block/gsp_embargo.py` | `tests/test_compliance_block.py::TestColdCrateRestriction::test_half_open_window_boundary` |
| TRAP-23 | 目录发布与回滚校验预期世代号（乐观锁），冲突返回冲突异常，回滚时世代继续单调递增 | `src/coldhaul/box_inventory/service.py` | `tests/test_box_inventory.py::TestColdCrateCatalog::test_optimistic_lock_and_monotonic_restore` |
| TRAP-26 | 回执与审计快照经临时文件刷盘后原子替换写入，服务重启后可完整回读状态 | `src/coldhaul/waybill_ledger/dispatch_audit.py` | `tests/test_waybill_ledger.py::TestColdCrateAudit::test_atomic_receipt_export_and_reload` |
| TRAP-35 | 回执绑定词典/目录/限制/遥测四维世代摘要，任一上游变更后沿用旧回执立即拦截 | `src/coldhaul/waybill_ledger/service.py` | `tests/test_waybill_ledger.py::TestColdCrateAudit::test_stale_receipt_rejected_after_mutation` |
| TRAP-42 | 结合词条倒排与代码编码双路召回并采用倒数秩融合（RRF）生成稳定候选集 | `src/coldhaul/multiway_recall/rrf_fusion.py` | `tests/test_multiway_recall.py::TestColdCrateRecall::test_dual_channel_rrf_fusion` |
| TRAP-43 | 禁售/停权规则独立于目录快照持久化，目录回滚至旧世代后不会复活已禁售项 | `src/coldhaul/compliance_block/service.py` | `tests/test_compliance_block.py::TestColdCrateRestriction::test_restriction_survives_catalog_restore` |
| TRAP-45 | 严格匹配无命中时按预设层级记录放宽轨迹或返回明确零结果/拒答状态码 | `src/coldhaul/multiway_recall/rrf_fusion.py` | `tests/test_multiway_recall.py::TestColdCrateRecall::test_zero_result_or_relaxation_trace` |
| TRAP-50 | 监测实验分组流量配比偏斜（SRM）及异常失败率，超阈值立即触发护栏告警与熔断 | `src/coldhaul/probe_signals/holdover_feed.py` | `tests/test_probe_signals.py::TestColdCrateTelemetry::test_srm_guardrail_breach_detection` |
| TRAP-53 | 上游词典、目录、禁售或遥测任一变更均推进对应世代位并向回执与审计模块实时传播 | `src/coldhaul/waybill_ledger/service.py` | `tests/test_waybill_ledger.py::TestColdCrateAudit::test_edition_vector_propagation` |
| TRAP-54 | 脏查询、空白字符或过期凭据进入请求链时优雅退化并返回清晰可观测状态，不崩溃 | `src/coldhaul/chain_query/service.py` | `tests/test_chain_query.py::TestColdCrateLexicon::test_dirty_query_graceful_degradation` |
| TRAP-61 | 急调单仅填部分箱型编号时，编号片段以编码前缀独立命中（不依赖正文 BM25），合规箱经辅助召回进入候选；完整编号精确命中即唯一可签发 | `src/coldhaul/multiway_recall/rrf_fusion.py` | `tests/test_fragment_recall.py::TestColdCrateAuxiliaryRecall::test_partial_code_fragment_enters_candidates` |
| TRAP-62 | 正文文本与编号片段各自唯一指向不同箱型时识别 `CLD_BODY_CODE_TARGET_CONFLICT`，保留候选并暂缓签发，防止排序失真发错箱 | `src/coldhaul/multiway_recall/rrf_fusion.py` | `tests/test_fragment_recall.py::TestColdCrateAuxiliaryRecall::test_body_vs_code_conflict_holds_receipt` |
| TRAP-63 | 正文无命中时标签独立命中的合规箱仍从辅助通道进入候选；标签独立命中多个箱型则按 `CLD_TAG_STANDALONE_AMBIGUOUS` 暂缓 | `src/coldhaul/multiway_recall/rrf_fusion.py` | `tests/test_fragment_recall.py::TestColdCrateAuxiliaryRecall::test_tag_standalone_recall_when_body_misses` |
| TRAP-64 | 指定温区且同温区无结果时绝不放宽到异温区箱（移除跨温区回退），返回 `CLD_ZONE_NO_IN_BAND_CANDIDATE` 拒答 | `src/coldhaul/multiway_recall/rrf_fusion.py` | `tests/test_fragment_recall.py::TestColdCrateAuxiliaryRecall::test_specified_zone_never_recommends_other_band` |
| TRAP-65 | 同温区候选歧义（片段前缀多命中/标签多命中/正文编号冲突）时保留候选、暂缓调拨回执，回执标记 `issuance_held` 并拒绝确认，补录完整编号重新查询可改判 | `src/coldhaul/waybill_ledger/service.py` | `tests/test_end_to_end.py::TestColdCrateEndToEnd::test_partial_code_fragment_holds_receipt_over_http` |
