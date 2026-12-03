"""M3 GSP 禁发与检定拦截单元测试（覆盖 TRAP-19 / TRAP-43）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from coldhaul.db_store import ColdChainLedger
from coldhaul.seed_loader import load_cld_baseline_seed
from coldhaul.box_inventory.service import ColdCrateCatalogService
from coldhaul.compliance_block.service import ColdCrateRestrictionService


class TestColdCrateRestriction(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ColdChainLedger(Path(self._tmp.name) / "coldhaul.sqlite3")
        load_cld_baseline_seed(self.store.connection)
        self.cat = ColdCrateCatalogService(self.store.connection)
        self.svc = ColdCrateRestrictionService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_half_open_window_boundary(self) -> None:
        """TRAP-19: 左闭右开有效窗 [start, end) 在起点生效、终点精确释放。"""
        self.svc.set_cld_restriction(
            {
                "item_id": "CLD-501",
                "reason": "CLD_WINDOW_TEST",
                "win_start": "2026-12-02T11:00:00Z",
                "win_end": "2026-12-02T12:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:50:00Z",
        )
        items = self.cat.list_cld_items()
        vis_start = self.svc.evaluate_cld_items(items, "2026-12-02T11:00:00Z", None)
        vis_end = self.svc.evaluate_cld_items(items, "2026-12-02T12:00:00Z", None)
        self.assertNotIn("CLD-501", vis_start.cld_visible_ids)
        self.assertIn("CLD-501", vis_end.cld_visible_ids)

    def test_restriction_survives_catalog_restore(self) -> None:
        """TRAP-43: 独立禁售约束不随目录回滚至旧世代而复活已禁售项。"""
        valid_rows = [{'item_id': 'CLD-506', 'title': '2-8度相变蓄冷疫苗箱 45L 蓝牙追踪箱', 'zone': '2-8C', 'code': 'PCM-45L-BT', 'tags': ['2-8度相变蓄冷疫苗箱', '45L', '跨市', '双探头'], 'base_metric': 84.0, 'base_score': 0.91, 'exposure_pos': 3, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.cat.stage_cld_batch("b-r1", valid_rows, "2026-12-02T11:00:00Z")
        self.cat.publish_cld_batch("b-r1", 1, "2026-12-02T11:05:00Z")
        self.svc.set_cld_restriction(
            {
                "item_id": "CLD-501",
                "reason": "CLD_PERSISTENT_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T11:06:00Z",
        )
        self.cat.restore_cld_generation(1, 2, "2026-12-02T11:07:00Z")
        vis = self.svc.evaluate_cld_items(self.cat.list_cld_items(), "2026-12-02T11:08:00Z", None)
        self.assertNotIn("CLD-501", vis.cld_visible_ids)
        self.assertNotIn("CLD-504", vis.cld_visible_ids)

    def test_set_restriction_increments_generation(self) -> None:
        g0 = self.svc.current_cld_rest_gen()
        res = self.svc.set_cld_restriction(
            {
                "item_id": "CLD-501",
                "reason": "CLD_TEMP_BLOCK",
                "win_start": "2026-02-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "suspended": True,
            },
            "2026-12-02T10:00:00Z",
        )
        self.assertEqual(res["restriction_generation"], g0 + 1)

    def test_release_restriction_restores_visibility(self) -> None:
        self.svc.set_cld_restriction(
            {
                "item_id": "CLD-504",
                "reason": "CLD_RELEASED",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": False,
            },
            "2026-12-02T10:00:00Z",
        )
        vis = self.svc.evaluate_cld_items(self.cat.list_cld_items(), "2026-12-02T10:10:00Z", None)
        self.assertIn("CLD-504", vis.cld_visible_ids)

    def test_grant_expiry_and_revocation(self) -> None:
        self.svc.upsert_cld_grant(
            {
                "user_id": "auditor-temp",
                "tenant": "default",
                "role": "reviewer",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2026-12-31T00:00:00Z",
                "revoked": True,
            },
            "2026-12-02T10:00:00Z",
        )
        grant = self.svc.get_cld_grant("auditor-temp")
        self.assertIsNotNone(grant)
        vis = self.svc.evaluate_cld_items(self.cat.list_cld_items(), "2026-12-02T10:05:00Z", "auditor-temp")
        self.assertTrue(vis.cld_all_masked)
        self.assertEqual(len(vis.cld_visible_ids), 0)

    def test_invalid_restriction_window_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.set_cld_restriction(
                {
                    "item_id": "CLD-501",
                    "win_start": "2026-12-10T00:00:00Z",
                    "win_end": "2026-12-01T00:00:00Z",
                },
                "2026-12-02T10:00:00Z",
            )


if __name__ == "__main__":
    unittest.main()
