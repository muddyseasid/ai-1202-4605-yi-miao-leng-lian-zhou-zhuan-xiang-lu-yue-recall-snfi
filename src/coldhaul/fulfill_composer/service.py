import json
import sqlite3
from typing import Any, Dict, Optional, Sequence

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.multiway_recall.contracts import ColdCrateRecallResult
from coldhaul.probe_signals.contracts import ColdCrateSignalBundle
from coldhaul.fulfill_composer.contracts import ColdCrateRankingPlan
from coldhaul.fulfill_composer.crate_plan import cld_select_entries


class ColdCrateRankerService:
    def __init__(self, cld_conn: Optional[sqlite3.Connection] = None) -> None:
        self._cld_conn = cld_conn

    def is_cld_breaker_tripped(self) -> bool:
        if self._cld_conn is None:
            return False
        cld_row = self._cld_conn.execute(
            "SELECT cld_state_json FROM cld_runtime_state WHERE cld_state_key = ?",
            ("cld_experiment_breaker",),
        ).fetchone()
        return bool(json.loads(cld_row[0]).get("tripped", False)) if cld_row else False

    def trip_cld_breaker(self, cld_rsn: str, cld_at: str) -> Dict[str, Any]:
        if self._cld_conn is None:
            return {"tripped": True, "reason": cld_rsn}
        cld_doc = json.dumps({"tripped": True, "reason": cld_rsn}, ensure_ascii=False)
        with self._cld_conn:
            self._cld_conn.execute(
                "INSERT INTO cld_runtime_state (cld_state_key, cld_state_json, cld_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(cld_state_key) DO UPDATE SET cld_state_json=excluded.cld_state_json, cld_updated_at=excluded.cld_updated_at",
                ("cld_experiment_breaker", cld_doc, cld_at),
            )
            self._cld_conn.execute(
                "UPDATE cld_edition_ledger SET cld_generation = cld_generation + 1, cld_updated_at = ? WHERE cld_domain_slot = ?",
                (cld_at, "restriction"),
            )
        return {"tripped": True, "reason": cld_rsn}

    def reset_cld_breaker(self, cld_at: str) -> Dict[str, Any]:
        if self._cld_conn is None:
            return {"tripped": False}
        cld_doc = json.dumps({"tripped": False, "reason": ""}, ensure_ascii=False)
        with self._cld_conn:
            self._cld_conn.execute(
                "INSERT INTO cld_runtime_state (cld_state_key, cld_state_json, cld_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(cld_state_key) DO UPDATE SET cld_state_json=excluded.cld_state_json, cld_updated_at=excluded.cld_updated_at",
                ("cld_experiment_breaker", cld_doc, cld_at),
            )
        return {"tripped": False}

    def rank_cld_candidates(
        self,
        cld_rec: ColdCrateRecallResult,
        crate_units: Sequence[ColdCrateCatalogItem],
        cld_bundle: ColdCrateSignalBundle,
        cld_limit: int = 5,
        cld_subj: str = "",
        cld_layer: str = "",
        cld_at: str = "2026-12-02T10:00:00Z",
    ) -> ColdCrateRankingPlan:
        if not cld_rec.cld_hits:
            cld_ref = "CLD_REFUSED_NO_AUTHORIZED_EVIDENCE" if "fulfillment" == "dialog_rag" else ""
            return ColdCrateRankingPlan(cld_outcome_code=cld_rec.cld_status, cld_entries=(), cld_answer=cld_ref)
        cld_imap = {it.crate_id: it for it in crate_units}
        cld_ents = cld_select_entries(cld_rec.cld_hits, cld_imap, cld_bundle.cld_signals, cld_limit=cld_limit)
        cld_held = cld_rec.cld_issue_decision == "CLD_ISSUE_HOLD"
        cld_answer = ""
        if cld_held:
            cld_answer = (
                f"{cld_rec.cld_hold_reason}: 候选箱型仍有歧义，已保留候选并暂缓签发调拨回执，"
                "请补录完整箱型编号后重新判定。"
            )
        return ColdCrateRankingPlan(
            cld_outcome_code=cld_rec.cld_status,
            cld_entries=tuple(cld_ents),
            cld_issuance_held=cld_held,
            cld_hold_reason=cld_rec.cld_hold_reason,
            cld_hold_candidate_ids=cld_rec.cld_hold_candidate_ids,
            cld_answer=cld_answer,
        )
