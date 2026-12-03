"""M7 调拨回执与禁发追溯单元测试（覆盖 TRAP-26 / TRAP-35 / TRAP-53）。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from coldhaul.db_store import ColdChainLedger
from coldhaul.seed_loader import load_cld_baseline_seed
from coldhaul.chain_query.service import ColdCrateLexiconService
from coldhaul.box_inventory.service import ColdCrateCatalogService
from coldhaul.compliance_block.service import ColdCrateRestrictionService
from coldhaul.multiway_recall.service import ColdCrateRecallService
from coldhaul.probe_signals.service import ColdCrateTelemetryService
from coldhaul.fulfill_composer.service import ColdCrateRankerService
from coldhaul.waybill_ledger.service import ColdCrateAuditService, ColdCrateStaleReceiptError


class TestColdCrateAudit(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "coldhaul.sqlite3"
        self.store = ColdChainLedger(self.db_path)
        load_cld_baseline_seed(self.store.connection)
        self.lex = ColdCrateLexiconService(self.store.connection)
        self.cat = ColdCrateCatalogService(self.store.connection)
        self.rest = ColdCrateRestrictionService(self.store.connection)
        self.recall = ColdCrateRecallService()
        self.tel = ColdCrateTelemetryService(self.store.connection)
        self.ranker = ColdCrateRankerService(self.store.connection)
        self.svc = ColdCrateAuditService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def _issue_sample(self, export_path: Path | None = None):
        items = self.cat.list_cld_items()
        parsed = self.lex.parse_cld_request("二至八度冰排箱 跨市", "2026-12-02T10:00:00Z")
        vis = self.rest.evaluate_cld_items(items, "2026-12-02T10:00:00Z", None)
        rec = self.recall.retrieve_cld_candidates(parsed, items, vis, "2-8C")
        bundle = self.tel.resolve_cld_bundle(items, "2026-12-02T10:00:00Z")
        plan = self.ranker.rank_cld_candidates(rec, items, bundle, 5, "subj-audit", "layer_a", "2026-12-02T10:00:00Z")
        return self.svc.issue_cld_receipt(
            parsed, vis, plan, self.cat.current_cld_cat_gen(), bundle.cld_tel_gen, "2026-12-02T10:00:00Z", export_path
        )

    def test_atomic_receipt_export_and_reload(self) -> None:
        """TRAP-26: 原子 JSON 导出回执且重建数据库连接后可完整回读。"""
        out_file = Path(self._tmp.name) / "receipt_export.json"
        slip = self._issue_sample(export_path=out_file)
        self.assertTrue(out_file.is_file())
        exported = json.loads(out_file.read_text(encoding="utf-8"))
        self.assertEqual(exported["receipt_id"], slip.cld_receipt_id)
        reopened = ColdChainLedger(self.db_path)
        try:
            reloaded = ColdCrateAuditService(reopened.connection).load_cld_receipt(slip.cld_receipt_id)
            self.assertIsNotNone(reloaded)
            self.assertEqual(reloaded.cld_edition_digest, slip.cld_edition_digest)
        finally:
            reopened.close()

    def test_stale_receipt_rejected_after_mutation(self) -> None:
        """TRAP-35: 上游词典变更推进世代后，沿用旧回执提交反馈立即触发陈旧异常。"""
        slip = self._issue_sample()
        self.lex.upsert_cld_rule(
            {
                "rule_id": "L-MUT-01",
                "source": "变更验证词",
                "canonical": "新版标准词",
                "priority": 12,
                "equiv_group": "grp-mut",
                "eff_start": "2026-01-01T00:00:00Z",
                "eff_end": "2027-01-01T00:00:00Z",
            },
            "2026-12-02T10:30:00Z",
        )
        chk = self.svc.verify_cld_receipt(slip.cld_receipt_id)
        self.assertFalse(chk.cld_valid)
        self.assertIn("lexicon", chk.cld_mismatched)
        with self.assertRaises(ColdCrateStaleReceiptError):
            self.svc.submit_cld_feedback(slip.cld_receipt_id, "stale-note", "2026-12-02T10:35:00Z")

    def test_edition_vector_propagation(self) -> None:
        """TRAP-53: 限制项更新推进 restriction 世代并反映在四维版本向量中。"""
        ed0 = self.svc.read_cld_editions()
        self.rest.set_cld_restriction(
            {
                "item_id": "CLD-501",
                "reason": "CLD_PROP_TEST",
                "win_start": "2026-05-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:20:00Z",
        )
        ed1 = self.svc.read_cld_editions()
        self.assertEqual(ed1.cld_res_g, ed0.cld_res_g + 1)

    def test_feedback_accepted_on_live_receipt(self) -> None:
        slip = self._issue_sample()
        res = self.svc.submit_cld_feedback(slip.cld_receipt_id, "confirm_ok", "2026-12-02T10:05:00Z")
        self.assertTrue(res["accepted"])
        self.assertEqual(res["feedback_count"], 1)

    def test_missing_receipt_returns_not_found(self) -> None:
        chk = self.svc.verify_cld_receipt("WBL-MISSING-000")
        self.assertFalse(chk.cld_valid)
        self.assertEqual(chk.cld_block_reason, "CLD_RECEIPT_NOT_FOUND")

    def test_receipt_digest_deterministic(self) -> None:
        s1 = self._issue_sample()
        s2 = self._issue_sample()
        self.assertEqual(s1.cld_edition_digest, s2.cld_edition_digest)
        self.assertEqual(s1.cld_receipt_id, s2.cld_receipt_id)


if __name__ == "__main__":
    unittest.main()
