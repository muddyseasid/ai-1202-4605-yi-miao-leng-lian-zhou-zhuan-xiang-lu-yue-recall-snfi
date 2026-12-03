"""M2 周转箱库存目录签发单元测试（覆盖 TRAP-05 / TRAP-23）。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from coldhaul.db_store import ColdChainLedger
from coldhaul.seed_loader import load_cld_baseline_seed
from coldhaul.box_inventory.service import ColdCrateCatalogConflictError, ColdCrateCatalogService


class TestColdCrateCatalog(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.store = ColdChainLedger(Path(self._tmp.name) / "coldhaul.sqlite3")
        load_cld_baseline_seed(self.store.connection)
        self.svc = ColdCrateCatalogService(self.store.connection)

    def tearDown(self) -> None:
        self.store.close()
        self._tmp.cleanup()

    def test_stage_isolates_dirty_rows(self) -> None:
        """TRAP-05: 暂存批次自动隔离缺编号或非法坏行，同时保留合法行且不改在线目录。"""
        before_ids = {it.crate_id for it in self.svc.list_cld_items()}
        rows = [{'item_id': 'CLD-506', 'title': '2-8度相变蓄冷疫苗箱 45L 蓝牙追踪箱', 'zone': '2-8C', 'code': 'PCM-45L-BT', 'tags': ['2-8度相变蓄冷疫苗箱', '45L', '跨市', '双探头'], 'base_metric': 84.0, 'base_score': 0.91, 'exposure_pos': 3, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}, {'item_id': 'CLD-BAD', 'title': '负续航异常箱', 'zone': '2-8C', 'code': '', 'tags': [], 'base_metric': -10.0, 'base_score': 0.5}]
        summary = self.svc.stage_cld_batch("batch-dirty-01", rows, "2026-12-02T11:00:00Z")
        self.assertEqual(summary.cld_accepted_n, 1)
        self.assertEqual(len(summary.cld_rejected_rows), 1)
        after_ids = {it.crate_id for it in self.svc.list_cld_items()}
        self.assertEqual(before_ids, after_ids)

    def test_optimistic_lock_and_monotonic_restore(self) -> None:
        """TRAP-23: 发布与回滚强制校验预期世代，回滚后目录世代继续单调递增。"""
        valid_rows = [{'item_id': 'CLD-506', 'title': '2-8度相变蓄冷疫苗箱 45L 蓝牙追踪箱', 'zone': '2-8C', 'code': 'PCM-45L-BT', 'tags': ['2-8度相变蓄冷疫苗箱', '45L', '跨市', '双探头'], 'base_metric': 84.0, 'base_score': 0.91, 'exposure_pos': 3, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self.svc.stage_cld_batch("batch-v2", valid_rows, "2026-12-02T11:00:00Z")
        with self.assertRaises(ColdCrateCatalogConflictError):
            self.svc.publish_cld_batch("batch-v2", expected_gen := 99, "2026-12-02T11:01:00Z")
        pub = self.svc.publish_cld_batch("batch-v2", 1, "2026-12-02T11:02:00Z")
        self.assertEqual(pub.cld_generation, 2)
        with self.assertRaises(ColdCrateCatalogConflictError):
            self.svc.restore_cld_generation(1, 1, "2026-12-02T11:03:00Z")
        rest = self.svc.restore_cld_generation(1, 2, "2026-12-02T11:04:00Z")
        self.assertEqual(rest.cld_generation, 3)
        self.assertEqual(self.svc.current_cld_cat_gen(), 3)

    def test_publish_updates_active_catalog_and_snapshot(self) -> None:
        valid_rows = [{'item_id': 'CLD-506', 'title': '2-8度相变蓄冷疫苗箱 45L 蓝牙追踪箱', 'zone': '2-8C', 'code': 'PCM-45L-BT', 'tags': ['2-8度相变蓄冷疫苗箱', '45L', '跨市', '双探头'], 'base_metric': 84.0, 'base_score': 0.91, 'exposure_pos': 3, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        new_id = valid_rows[0]["item_id"]
        self.svc.stage_cld_batch("batch-live", valid_rows, "2026-12-02T11:00:00Z")
        ed = self.svc.publish_cld_batch("batch-live", 1, "2026-12-02T11:05:00Z")
        self.assertEqual(ed.cld_generation, 2)
        ids = {it.crate_id for it in self.svc.list_cld_items()}
        self.assertIn(new_id, ids)

    def test_publish_empty_batch_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.publish_cld_batch("non-existent-batch", 1, "2026-12-02T11:05:00Z")

    def test_restore_missing_generation_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.restore_cld_generation(999, 1, "2026-12-02T11:05:00Z")

    def test_stage_empty_batch_id_rejected(self) -> None:
        with self.assertRaises(ValueError):
            self.svc.stage_cld_batch("   ", [], "2026-12-02T11:05:00Z")


if __name__ == "__main__":
    unittest.main()
