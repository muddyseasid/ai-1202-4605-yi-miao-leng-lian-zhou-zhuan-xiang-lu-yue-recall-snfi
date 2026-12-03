# 疫苗冷链周转箱履约召回运行与验收手册

## 1. 本地直接运行（零装包）

```bash
PYTHONPATH=src python3 -m coldhaul init-db --force
PYTHONPATH=src python3 -m coldhaul status
PYTHONPATH=src python3 -m coldhaul recall-boxes --query "二至八度冰排箱 跨市" --at "2026-12-02T10:00:00Z"
PYTHONPATH=src python3 -m coldhaul demo-dirty
```

## 2. 本地测试验证

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -p "test_*.py" -v
pytest -q
```

## 3. 容器化启动与重启持久化检查

```bash
docker compose up -d --build
curl -s http://127.0.0.1:18244/healthz
curl -s http://127.0.0.1:18244/routes
docker compose restart
curl -s http://127.0.0.1:18244/api/v1/editions
docker compose down -v --remove-orphans
```

## 4. 常见问题排查

- **409 冲突（目录发布或回滚失败）**：先请求 `GET /api/v1/editions` 获取最新 `catalog` 世代号，再填入 `expected_generation`。
- **409 陈旧回执（反馈被拒）**：词典、目录、禁售约束或遥测读数之一发生过更新，需重新调用 `/api/v1/coldboxes` 获取新回执。
- **409 暂缓回执（`CLD_RECEIPT_ISSUANCE_HELD`）**：响应 `issuance_held=true`，说明编号片段前缀命中多个箱型（`CLD_CODE_FRAGMENT_AMBIGUOUS`）、标签独立命中多箱（`CLD_TAG_STANDALONE_AMBIGUOUS`）或正文与编号各指一个箱型（`CLD_BODY_CODE_TARGET_CONFLICT`）。候选保留在 `hold_candidate_ids`，此时不签发调拨回执；请补录完整箱型编号后重新调用 `/api/v1/coldboxes`，新回执 `issuance_held=false` 即可正常核验与反馈。
- **同温区零结果（`CLD_ZONE_NO_IN_BAND_CANDIDATE` / `CLD_ZERO_RELEVANT_HITS`）**：指定温区内没有合规命中箱，系统不会推荐任何异温区箱；请核对 `zone` 或放宽查询词后重试。
- **SQLite 路径覆盖**：通过环境变量 `COLDHAUL_DB_PATH` 或命令行 `--db` 指定独立数据文件路径。
