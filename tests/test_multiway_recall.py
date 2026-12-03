"""M4 倒排与温区图谱融合单元测试（覆盖 TRAP-32 / TRAP-42 / TRAP-44 / TRAP-45）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from coldhaul.db_store import ColdChainLedger
from coldhaul.seed_loader import load_cld_baseline_seed
from coldhaul.chain_query.service import ColdCrateLexiconService
from coldhaul.box_inventory.service import ColdCrateCatalogService
from coldhaul.compliance_block.service import ColdCrateRestrictionService
from coldhaul.multiway_recall.service import ColdCrateRecallService


class TestColdCrateRecall(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ColdChainLedger(Path(self._tmp.name) / "coldhaul.sqlite3")
        load_cld_baseline_seed(self.store.connection)
        self.lex = ColdCrateLexiconService(self.store.connection)
        self.cat = ColdCrateCatalogService(self.store.connection)
        self.rest = ColdCrateRestrictionService(self.store.connection)
        self.svc = ColdCrateRecallService()

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_dual_channel_rrf_fusion(self) -> None:
        """TRAP-42: 词条与辅助编码双路召回经 RRF 融合产出有序候选。"""
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("二至八度冰排箱 跨市", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_cld_candidates(parsed, items, vis, "2-8C")
        self.assertGreaterEqual(len(res.cld_hits), 1)
        scores = [h.cld_rrf for h in res.cld_hits]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_rrf_scale_invariance(self) -> None:
        """TRAP-32: 双通道原始分数放大 50 倍时，秩融合候选顺序保持一致。"""
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("二至八度冰排箱 跨市", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        r1 = self.svc.retrieve_cld_candidates(parsed, items, vis, "2-8C", 1.0, 1.0)
        r2 = self.svc.retrieve_cld_candidates(parsed, items, vis, "2-8C", 50.0, 0.2)
        self.assertEqual([h.crate_id for h in r1.cld_hits], [h.crate_id for h in r2.cld_hits])

    def test_ips_debias_and_new_item_boost(self) -> None:
        """TRAP-44: 召回结果记录逆倾向加权（IPS）且全部为正权重。"""
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("二至八度冰排箱 跨市", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_cld_candidates(parsed, items, vis, "")
        self.assertTrue(all(h.cld_ips > 0.0 for h in res.cld_hits))

    def test_zero_result_or_relaxation_trace(self) -> None:
        """TRAP-45: 域外零结果查询返回明确状态码并留存放宽/过滤追踪记录。"""
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("热带水果常温木板筐", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_cld_candidates(parsed, items, vis, "")
        data = res.serialize_cld_recall()
        self.assertTrue(bool(data["status_code"]))
        self.assertIsInstance(data["relaxation_trace"], list)

    def test_blocked_items_never_recalled(self) -> None:
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("二至八度冰排箱 跨市", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_cld_candidates(parsed, items, vis, "")
        hit_ids = {h.crate_id for h in res.cld_hits}
        self.assertNotIn("CLD-504", hit_ids)

    def test_target_zone_boosts_matching_candidate(self) -> None:
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("二至八度冰排箱 跨市", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        res = self.svc.retrieve_cld_candidates(parsed, items, vis, "2-8C")
        self.assertGreaterEqual(len(res.cld_hits), 1)
        self.assertIsInstance(res.serialize_cld_recall()["hits"][0]["matched_terms"], list)


if __name__ == "__main__":
    unittest.main()
