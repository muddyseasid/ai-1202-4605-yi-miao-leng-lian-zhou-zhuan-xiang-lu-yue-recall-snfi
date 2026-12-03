"""疫苗冷链周转箱履约召回主业务编排管道：串联 7 个独立子包并维护四维版本同步。"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from coldhaul.db_store import ColdChainLedger
from coldhaul.chain_query.service import ColdCrateLexiconService
from coldhaul.box_inventory.service import ColdCrateCatalogConflictError, ColdCrateCatalogService
from coldhaul.compliance_block.service import ColdCrateRestrictionService
from coldhaul.multiway_recall.service import ColdCrateRecallService
from coldhaul.probe_signals.service import ColdCrateTelemetryService
from coldhaul.fulfill_composer.service import ColdCrateRankerService
from coldhaul.waybill_ledger.service import ColdCrateAuditService, ColdCrateStaleReceiptError


class CrateRecallPipeline:
    """负责疫苗冷链周转箱履约召回的在线检索、暂存发布、回滚、禁售更新与回执核验。"""

    def __init__(self, store: ColdChainLedger) -> None:
        self.cld_store = store
        self.cld_lock = threading.RLock()
        conn = store.connection
        self.cld_lexicon = ColdCrateLexiconService(conn)
        self.cld_catalog = ColdCrateCatalogService(conn)
        self.cld_restriction = ColdCrateRestrictionService(conn)
        self.cld_recall = ColdCrateRecallService()
        self.cld_telemetry = ColdCrateTelemetryService(conn)
        self.cld_ranker = ColdCrateRankerService(conn)
        self.cld_audit = ColdCrateAuditService(conn)

    def read_cld_status(self) -> Dict[str, Any]:
        """汇总数据库模式、表记录数、四维世代与熔断状态。"""
        with self.cld_lock:
            editions = self.cld_audit.read_cld_editions()
            return {
                "service": "coldhaul",
                "title": "疫苗冷链周转箱履约召回",
                "mode": "fulfillment",
                "db_path": str(self.cld_store.cld_db_path),
                "journal_mode": self.cld_store.read_cld_journal_mode(),
                "editions": editions.serialize_cld_editions(),
                "active_schema": self.cld_telemetry.active_cld_schema(),
                "breaker_tripped": self.cld_ranker.is_cld_breaker_tripped(),
                "counts": self.cld_store.fetch_cld_counts(),
            }

    def execute_cld_query(
        self,
        query_text: str,
        at: str = "2026-12-02T10:00:00Z",
        zone: str = "",
        limit: int = 5,
        user_id: Optional[str] = None,
        subject_id: str = "",
        layer: str = "",
        history: Optional[Sequence[str]] = None,
        export_receipt_path: Optional[Path] = None,
    ) -> Dict[str, Any]:
        """执行从词典解析、禁售过滤、双路召回、双时点遥测到重排与回执签发的完整链路。"""
        with self.cld_lock:
            parsed = self.cld_lexicon.parse_cld_request(
                query_text,
                at,
                history,
            )
            items = self.cld_catalog.list_cld_items()
            cat_gen = self.cld_catalog.current_cld_cat_gen()
            visibility = self.cld_restriction.evaluate_cld_items(
                items,
                at,
                user_id,
            )
            recall_res = self.cld_recall.retrieve_cld_candidates(
                parsed,
                items,
                visibility,
                zone,
            )
            bundle = self.cld_telemetry.resolve_cld_bundle(items, at)
            plan = self.cld_ranker.rank_cld_candidates(
                recall_res,
                items,
                bundle,
                limit,
                subject_id,
                layer,
                at,
            )
            slip = self.cld_audit.issue_cld_receipt(
                parsed,
                visibility,
                plan,
                cat_gen,
                bundle.cld_tel_gen,
                at,
                export_receipt_path,
            )
            plan_data = plan.serialize_cld_plan()
            return {
                "service": "coldhaul",
                "evaluated_at": at,
                "outcome_code": plan_data["outcome_code"],
                "issuance_held": plan_data["issuance_held"],
                "hold_reason": plan_data["hold_reason"],
                "hold_candidate_ids": plan_data["hold_candidate_ids"],
                "fulfillable_boxes": plan_data["fulfillable_boxes"],
                "quota_allocation": plan_data["quota_allocation"],
                "experiment_arm": plan_data["experiment_arm"],
                "breaker_tripped": plan_data["breaker_tripped"],
                "breaker_reason": plan_data["breaker_reason"],
                "grounded_answer": plan_data["grounded_answer"],
                "query_analysis": parsed.serialize_cld_query(),
                "visibility": visibility.serialize_cld_visibility(),
                "recall": recall_res.serialize_cld_recall(),
                "telemetry": bundle.serialize_cld_bundle(),
                "receipt": slip.serialize_cld_receipt(),
            }

    def upsert_cld_lexicon_rule(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.cld_lock:
            return self.cld_lexicon.upsert_cld_rule(payload, at)

    def list_cld_lexicon_rules(self) -> List[Dict[str, Any]]:
        with self.cld_lock:
            return [r.serialize_cld_rule() for r in self.cld_lexicon.list_cld_rules()]

    def stage_cld_catalog_batch(
        self,
        batch_id: str,
        rows: Sequence[Dict[str, Any]],
        at: str,
    ) -> Dict[str, Any]:
        with self.cld_lock:
            summary = self.cld_catalog.stage_cld_batch(batch_id, rows, at)
            return summary.serialize_cld_stage()

    def publish_cld_catalog_batch(
        self,
        batch_id: str,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.cld_lock:
            edition = self.cld_catalog.publish_cld_batch(batch_id, expected_generation, at)
            return edition.serialize_cld_edition()

    def restore_cld_catalog_generation(
        self,
        target_generation: int,
        expected_generation: int,
        at: str,
    ) -> Dict[str, Any]:
        with self.cld_lock:
            edition = self.cld_catalog.restore_cld_generation(target_generation, expected_generation, at)
            return edition.serialize_cld_edition()

    def list_cld_catalog_items(self) -> List[Dict[str, Any]]:
        with self.cld_lock:
            return [it.serialize_cld_item() for it in self.cld_catalog.list_cld_items()]

    def set_cld_restriction(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.cld_lock:
            return self.cld_restriction.set_cld_restriction(payload, at)

    def upsert_cld_grant(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.cld_lock:
            return self.cld_restriction.upsert_cld_grant(payload, at)

    def ingest_cld_telemetry(self, payload: Dict[str, Any], at: str) -> Dict[str, Any]:
        with self.cld_lock:
            return self.cld_telemetry.ingest_cld_point(payload, at)

    def trip_cld_breaker(self, reason: str, at: str) -> Dict[str, Any]:
        with self.cld_lock:
            return self.cld_ranker.trip_cld_breaker(reason, at)

    def reset_cld_breaker(self, at: str) -> Dict[str, Any]:
        with self.cld_lock:
            return self.cld_ranker.reset_cld_breaker(at)

    def verify_cld_receipt(self, receipt_id: str) -> Dict[str, Any]:
        with self.cld_lock:
            chk = self.cld_audit.verify_cld_receipt(receipt_id)
            return chk.serialize_cld_check()

    def submit_cld_feedback(self, receipt_id: str, note: str, at: str) -> Dict[str, Any]:
        with self.cld_lock:
            return self.cld_audit.submit_cld_feedback(receipt_id, note, at)


ColdCratePipelineConflictError = ColdCrateCatalogConflictError
ColdCratePipelineStaleReceiptError = ColdCrateStaleReceiptError
