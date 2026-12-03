> 本地环境准备见 [RUNNING.md](RUNNING.md)。当前执行环境不提供 Docker，不要先尝试 `docker compose`。

# 疫苗冷链周转箱履约召回（`coldhaul`）

面向**医药冷链仓配调度员**的纯 Python 3.11 标准库后端服务，围绕**跨市冷链周转箱急调申请单**提供在线检索、目录暂存发布与回滚、禁售与窗口校验、双时点遥测兼容及回执审计能力，最终输出**剔除断链禁发箱型后的多路融合履约箱组方案**。

## 核心特性

- **零第三方依赖**：全程仅使用 Python 3.11 标准库（`sqlite3`、`http.server.ThreadingHTTPServer`、`dataclasses`、`argparse`、`unittest`），无需联网装包。
- **持久化状态与版本传播**：内置 SQLite WAL 账本与原子 JSON 回执导出，维护 `lexicon`、`catalog`、`restriction`、`telemetry` 四维世代号。
- **双形态交互**：提供结构化 CLI 子命令与 JSON HTTP API，内置 `sample_data/baseline_seed.json` 与 `sample_data/dirty_scenario.json`。

## 模块结构

- **M1 `chain_query`（冷链急调词典解析）**：解析温区代号与蓄冷剂别称并保留原始字符偏移。
- **M2 `box_inventory`（周转箱库存目录签发）**：维护周转箱可用批次的增量暂存、乐观锁发布与回滚。
- **M3 `compliance_block`（GSP 禁发与检定拦截）**：实时拦截检定超期、断链召回及禁运区域的周转箱。
- **M4 `multiway_recall`（倒排与温区图谱融合）**：对正文倒排与仓网共现两路异构分数执行 RRF+IPS 融合；急调单仅填部分箱型编号时，编号片段前缀与标签可独立辅助召回，标注证据通道并在温区锁定、候选歧义或正文-编号冲突时暂缓签发。
- **M5 `probe_signals`（探头续航双时点观测）**：接入冷链探头双时点保温时长并隔离未来或迟到数据。
- **M6 `fulfill_composer`（履约箱组综合编排）**：按续航余量、去偏融合秩与发运时限编排箱组清单。
- **M7 `waybill_ledger`（调拨回执与禁发追溯）**：签发绑定禁发世代与探头版本的调拨单并拒绝陈旧确认。

## 快速开始

```bash
# 1. 初始化数据并检查状态
PYTHONPATH=src python3 -m coldhaul init-db
PYTHONPATH=src python3 -m coldhaul status

# 2. 执行常规查询与脏数据退化演示
PYTHONPATH=src python3 -m coldhaul recall-boxes --query "二至八度冰排箱 跨市" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m coldhaul demo-dirty

# 3. 启动 HTTP 服务（默认端口 18244）
PYTHONPATH=src python3 -m coldhaul serve --host 0.0.0.0 --port 18244
```

## 运行测试

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## Docker Compose 部署

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18244/healthz
```

更多契约与运维细节请参阅 `docs/SPEC.md`、`docs/DEPTH.md` 与 `docs/RUNBOOK.md`。
