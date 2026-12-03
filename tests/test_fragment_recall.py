"""M4 急调单编号片段 / 标签辅助召回与歧义暂缓签发测试。

覆盖业务规则：
- 仅填部分箱型编号时，编号片段独立命中也能从辅助召回进入候选；
- 正文与编号片段各指一个箱型时识别冲突并暂缓签发，避免排序失真发错箱；
- 正文未命中时，编号片段或标签独立命中的合规箱进入候选；
- 指定温区且同温区无结果时，绝不推荐异温区箱；
- 同温区候选仍有歧义时保留候选、暂缓调拨回执，补录完整编号后可改判。
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from typing import List

from coldhaul.db_store import ColdChainLedger
from coldhaul.seed_loader import load_cld_baseline_seed
from coldhaul.chain_query.service import ColdCrateLexiconService
from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.box_inventory.service import ColdCrateCatalogService
from coldhaul.compliance_block.service import ColdCrateRestrictionService
from coldhaul.multiway_recall.contracts import (
    CLD_EVIDENCE_BODY,
    CLD_EVIDENCE_CODE,
    CLD_EVIDENCE_TAG,
    CLD_ISSUE_DIRECT,
    CLD_ISSUE_HOLD,
    CLD_ISSUE_REFUSED,
)
from coldhaul.multiway_recall.service import ColdCrateRecallService
from coldhaul.multiway_recall.rrf_fusion import cld_extract_code_fragments

AT = "2026-12-02T10:00:00Z"


def _make_item(
    crate_id: str,
    title: str,
    zone: str,
    code: str,
    tags: List[str],
) -> ColdCrateCatalogItem:
    return ColdCrateCatalogItem(
        crate_id=crate_id,
        coldbox_title=title,
        temp_band=zone,
        coldbox_code=code,
        cld_tags=tuple(tags),
        holdover_hours=72.0,
        cld_base_score=0.85,
        coldbox_exp_pos=1,
        coldbox_is_new=False,
        cld_win_start="2026-01-01T00:00:00Z",
        cld_win_end="2027-06-01T00:00:00Z",
        cld_meta={},
    )


# 受控目录：同温区两个共享编号前缀的箱型 + 一个异温区箱 + 正文可区分的目标
SYNTH_ITEMS = [
    _make_item("BX-A1", "相变蓄冷疫苗箱 45L 蓝牙追踪箱", "2-8C", "PCM-45L-BT", ["相变蓄冷疫苗箱", "45L", "双探头"]),
    _make_item("BX-A2", "相变蓄冷疫苗箱 45L 长干线保温箱", "2-8C", "PCM-45L-LT", ["相变蓄冷疫苗箱", "45L", "干线"]),
    _make_item("BX-B1", "相变蓄冷疫苗箱 20L 基层快运箱", "2-8C", "PCM-20L-D", ["相变蓄冷疫苗箱", "20L", "基层"]),
    _make_item("BX-C1", "深冷双探头周转箱 24L", "-20C", "DRY-24L-C", ["深冷双探头周转箱", "24L", "GSP"]),
]


class TestCodeFragmentExtraction(unittest.TestCase):
    def test_digit_and_punctuated_tokens_are_fragments(self) -> None:
        self.assertEqual(
            cld_extract_code_fragments(["PCM-45L", "36L", "dry-24", "二至八度冰排箱", "跨市"]),
            ("pcm-45l", "36l", "dry-24"),
        )

    def test_short_alpha_tag_word_is_not_fragment(self) -> None:
        # GSP/GSP 等短缩写属于标签词，不应被当作箱型编号片段
        self.assertEqual(cld_extract_code_fragments(["GSP", "干线"]), ())

    def test_long_alpha_code_recognized(self) -> None:
        self.assertEqual(cld_extract_code_fragments(["PCMA"]), ("pcma",))


class TestColdCrateAuxiliaryRecall(unittest.TestCase):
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

    def _recall(self, query: str, zone: str = "", items=None):
        items = SYNTH_ITEMS if items is None else items
        parsed = self.lex.parse_cld_request(query, AT)
        vis = self.rest.evaluate_cld_items(items, AT, None)
        return self.svc.retrieve_cld_candidates(parsed, items, vis, zone)

    def test_partial_code_fragment_enters_candidates(self) -> None:
        """急调单只填部分编号：PCM-45 前缀命中两个合规箱，进入候选且暂缓签发。"""
        res = self._recall("PCM-45", zone="2-8C")
        hit_ids = {h.crate_id for h in res.cld_hits}
        self.assertEqual(hit_ids, {"BX-A1", "BX-A2"})
        self.assertTrue(all(CLD_EVIDENCE_CODE in h.cld_evidence for h in res.cld_hits))
        self.assertTrue(res.cld_ambiguous)
        self.assertEqual(res.cld_issue_decision, CLD_ISSUE_HOLD)
        self.assertEqual(res.cld_hold_reason, "CLD_CODE_FRAGMENT_AMBIGUOUS")
        self.assertEqual(set(res.cld_hold_candidate_ids), {"BX-A1", "BX-A2"})

    def test_full_code_resolves_to_single_issuable_box(self) -> None:
        """补录完整编号后唯一命中，可直接签发。"""
        res = self._recall("PCM-45L-BT", zone="2-8C")
        self.assertEqual([h.crate_id for h in res.cld_hits], ["BX-A1"])
        self.assertFalse(res.cld_ambiguous)
        self.assertFalse(res.cld_conflict)
        self.assertEqual(res.cld_issue_decision, CLD_ISSUE_DIRECT)

    def test_body_vs_code_conflict_holds_receipt(self) -> None:
        """正文（基层，唯一指向 BX-B1）与完整编号（PCM-45L-BT，唯一指向 BX-A1）各指一个箱型：识别冲突并暂缓。"""
        res = self._recall("基层 PCM-45L-BT", zone="2-8C")
        self.assertTrue(res.cld_conflict)
        self.assertEqual(res.cld_hold_reason, "CLD_BODY_CODE_TARGET_CONFLICT")
        self.assertEqual(res.cld_issue_decision, CLD_ISSUE_HOLD)
        hit_ids = {h.crate_id for h in res.cld_hits}
        # 两个指向不同箱型的候选都被保留，等待补录完整编号
        self.assertEqual(hit_ids, {"BX-B1", "BX-A1"})
        self.assertEqual(set(res.cld_hold_candidate_ids), {"BX-B1", "BX-A1"})
        body_hit = next(h for h in res.cld_hits if h.crate_id == "BX-B1")
        code_hit = next(h for h in res.cld_hits if h.crate_id == "BX-A1")
        self.assertIn(CLD_EVIDENCE_BODY, body_hit.cld_evidence)
        self.assertNotIn(CLD_EVIDENCE_CODE, body_hit.cld_evidence)
        self.assertIn(CLD_EVIDENCE_CODE, code_hit.cld_evidence)
        self.assertNotIn(CLD_EVIDENCE_BODY, code_hit.cld_evidence)

    def test_specified_zone_never_recommends_other_band(self) -> None:
        """指定 2-8C 温区时，异温区 -20C 箱即使编号片段命中也不得推荐。"""
        res = self._recall("DRY-24", zone="2-8C")
        self.assertEqual(res.cld_hits, ())
        self.assertEqual(res.cld_issue_decision, CLD_ISSUE_REFUSED)
        self.assertIn("cld:zone_locked:2-8c", [t.lower() for t in res.cld_trace])
        self.assertNotIn("BX-C1", {h.crate_id for h in res.cld_hits})

    def test_zone_with_empty_band_refuses_without_cross_band_fallback(self) -> None:
        """同温区无任何候选时返回拒答状态，不放宽到异温区。"""
        only_cold = [it for it in SYNTH_ITEMS if it.temp_band == "-20C"]
        res = self._recall("相变蓄冷疫苗箱", zone="2-8C", items=only_cold)
        self.assertEqual(res.cld_hits, ())
        self.assertEqual(res.cld_status, "CLD_ZONE_NO_IN_BAND_CANDIDATE")
        self.assertEqual(res.cld_issue_decision, CLD_ISSUE_REFUSED)

    def test_tag_standalone_recall_when_body_misses(self) -> None:
        """正文无命中时，标签独立命中的合规箱从辅助召回进入候选。"""
        # 受控目录标题均不含 GSP，仅 BX-C1 标签带 GSP；不指定温区以允许该箱进入
        res = self._recall("GSP", zone="")
        hit_ids = {h.crate_id for h in res.cld_hits}
        self.assertIn("BX-C1", hit_ids)
        tag_hit = next(h for h in res.cld_hits if h.crate_id == "BX-C1")
        self.assertIn(CLD_EVIDENCE_TAG, tag_hit.cld_evidence)

    def test_tag_ambiguity_holds_when_multiple_tag_matches(self) -> None:
        """正文无命中且标签独立命中多个箱型时保留候选并暂缓签发。"""
        items = [
            _make_item("T1", "普通周转箱甲", "2-8C", "ZZ-1", ["急调专用标签"]),
            _make_item("T2", "普通周转箱乙", "2-8C", "ZZ-2", ["急调专用标签"]),
        ]
        res = self._recall("急调专用标签", zone="2-8C", items=items)
        self.assertTrue(res.cld_ambiguous)
        self.assertEqual(res.cld_hold_reason, "CLD_TAG_STANDALONE_AMBIGUOUS")
        self.assertEqual(res.cld_issue_decision, CLD_ISSUE_HOLD)
        self.assertEqual(set(res.cld_hold_candidate_ids), {"T1", "T2"})

    def test_re_adjudicate_with_full_code_after_hold(self) -> None:
        """暂缓后补录完整编号再次查询，应改判为可签发。"""
        held = self._recall("PCM-45", zone="2-8C")
        self.assertEqual(held.cld_issue_decision, CLD_ISSUE_HOLD)
        resolved = self._recall("PCM-45L-LT", zone="2-8C")
        self.assertEqual(resolved.cld_issue_decision, CLD_ISSUE_DIRECT)
        self.assertEqual([h.crate_id for h in resolved.cld_hits], ["BX-A2"])

    def test_blocked_box_never_enters_auxiliary_recall(self) -> None:
        """禁发箱即使编号片段命中也不得从辅助召回进入候选。"""
        self.rest.set_cld_restriction(
            {"item_id": "BX-A1", "reason": "GSP_CALIBRATION_EXPIRED",
             "win_start": "2026-01-01T00:00:00Z", "win_end": "2027-01-01T00:00:00Z", "suspended": True},
            AT,
        )
        res = self._recall("PCM-45L-BT", zone="2-8C")
        self.assertNotIn("BX-A1", {h.crate_id for h in res.cld_hits})

    def test_evidence_channels_are_annotated(self) -> None:
        """命中结果带证据通道标注，便于调度员核对来源。"""
        res = self._recall("相变 PCM-45L-BT", zone="2-8C")
        hit = next(h for h in res.cld_hits if h.crate_id == "BX-A1")
        self.assertIn(CLD_EVIDENCE_CODE, hit.cld_evidence)
        self.assertIn(CLD_EVIDENCE_BODY, hit.cld_evidence)
        self.assertIn("pcm-45l-bt", hit.cld_code_fragments)
        data = res.serialize_cld_recall()
        self.assertIn("evidence_channels", data["hits"][0])
        self.assertIn("issuance_decision", data)


if __name__ == "__main__":
    unittest.main()
