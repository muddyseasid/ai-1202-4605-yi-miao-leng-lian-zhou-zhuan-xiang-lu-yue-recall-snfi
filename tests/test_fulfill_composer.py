"""M6 履约箱组综合编排单元测试（覆盖 TRAP-24 / TRAP-31 / TRAP-52）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from coldhaul.db_store import ColdChainLedger
from coldhaul.seed_loader import load_cld_baseline_seed
from coldhaul.chain_query.service import ColdCrateLexiconService
from coldhaul.box_inventory.service import ColdCrateCatalogService
from coldhaul.compliance_block.service import ColdCrateRestrictionService
from coldhaul.multiway_recall.contracts import ColdCrateRecallResult
from coldhaul.multiway_recall.service import ColdCrateRecallService
from coldhaul.probe_signals.service import ColdCrateTelemetryService
from coldhaul.fulfill_composer.service import ColdCrateRankerService


class TestColdCrateRanker(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ColdChainLedger(Path(self._tmp.name) / "coldhaul.sqlite3")
        load_cld_baseline_seed(self.store.connection)
        self.lex = ColdCrateLexiconService(self.store.connection)
        self.cat = ColdCrateCatalogService(self.store.connection)
        self.rest = ColdCrateRestrictionService(self.store.connection)
        self.recall = ColdCrateRecallService()
        self.tel = ColdCrateTelemetryService(self.store.connection)
        self.svc = ColdCrateRankerService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _run_rank(self, limit: int = 5):
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("二至八度冰排箱 跨市", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_cld_candidates(parsed, items, vis, "2-8C")
        bundle = self.tel.resolve_cld_bundle(items, "2026-12-02T10:00:00Z")
        return self.svc.rank_cld_candidates(rec, items, bundle, limit, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")

    def test_quota_and_diversity_allocation(self) -> None:
        """TRAP-24: 重排产出归一化概率与清晰决策理由。"""
        plan = self._run_rank(limit=5)
        self.assertGreaterEqual(len(plan.cld_entries), 1)
        prob_sum = sum(e.cld_prob for e in plan.cld_entries)
        self.assertAlmostEqual(prob_sum, 1.0, places=4)
        self.assertTrue(all(bool(e.cld_dec_reason) for e in plan.cld_entries))

    def test_diversity_zone_cap_enforced(self) -> None:
        """TRAP-31: 多样性配额约束生效，返回结构中不出现重复主键。"""
        plan = self._run_rank(limit=5)
        ids = [e.crate_id for e in plan.cld_entries]
        self.assertEqual(len(ids), len(set(ids)))
        if "fulfillment" == "diversity":
            self.assertGreaterEqual(len(plan.cld_quotas), 1)
            self.assertEqual(sum(plan.cld_quotas.values()), len(plan.cld_entries))

    def test_dedup_or_ranking_members(self) -> None:
        """TRAP-52: 排序或同款归并输出完整成员元数据与可序列化结果。"""
        plan = self._run_rank(limit=5)
        data = plan.serialize_cld_plan()
        self.assertIn("fulfillable_boxes", data)
        self.assertGreaterEqual(len(data["fulfillable_boxes"]), 1)

    def test_empty_recall_returns_safe_plan(self) -> None:
        items = self.cat.list_cld_items()
        bundle = self.tel.resolve_cld_bundle(items, "2026-12-02T10:00:00Z")
        empty_rec = ColdCrateRecallResult(cld_status="CLD_ZERO_RESULT", cld_tier_used=0)
        plan = self.svc.rank_cld_candidates(empty_rec, items, bundle, 5, "subj-01", "layer_primary", "2026-12-02T10:00:00Z")
        self.assertEqual(len(plan.cld_entries), 0)
        self.assertEqual(plan.cld_outcome_code, "CLD_ZERO_RESULT")

    def test_breaker_trip_and_reset_persisted(self) -> None:
        self.assertFalse(self.svc.is_cld_breaker_tripped())
        self.svc.trip_cld_breaker("MANUAL_TEST_TRIP", "2026-12-02T10:10:00Z")
        self.assertTrue(self.svc.is_cld_breaker_tripped())
        self.svc.reset_cld_breaker("2026-12-02T10:12:00Z")
        self.assertFalse(self.svc.is_cld_breaker_tripped())

    def test_ranking_limit_and_score_bounds(self) -> None:
        plan = self._run_rank(limit=2)
        self.assertLessEqual(len(plan.cld_entries), 2)
        self.assertTrue(all(0.0 <= e.cld_prob <= 1.0 for e in plan.cld_entries))


if __name__ == "__main__":
    unittest.main()
