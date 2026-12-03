import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, Optional

from coldhaul.chain_query.contracts import ColdCrateParsedQuery
from coldhaul.compliance_block.contracts import ColdCrateVisibilitySnapshot
from coldhaul.fulfill_composer.contracts import ColdCrateRankingPlan
from coldhaul.waybill_ledger.contracts import ColdCrateEditionVector, ColdCrateReceiptCheck, WaybillVoucher
from coldhaul.waybill_ledger.dispatch_audit import (
    cld_atomic_write_json,
    cld_build_receipt_id,
    cld_compare_editions,
    cld_compute_edition_digest,
)


class ColdCrateStaleReceiptError(RuntimeError):
    def __init__(self, cld_chk: ColdCrateReceiptCheck) -> None:
        super().__init__(cld_chk.cld_block_reason)
        self.cld_check = cld_chk


class ColdCrateAuditService:
    def __init__(self, cld_conn: sqlite3.Connection) -> None:
        self._cld_conn = cld_conn

    def read_cld_editions(self) -> ColdCrateEditionVector:
        cld_rows = self._cld_conn.execute("SELECT cld_domain_slot, cld_generation FROM cld_edition_ledger").fetchall()
        cld_vals = {str(sl): int(gn) for sl, gn in cld_rows}
        return ColdCrateEditionVector(
            cld_lex_g=cld_vals.get("lexicon", 1),
            cld_cat_g=cld_vals.get("catalog", 1),
            cld_res_g=cld_vals.get("restriction", 1),
            cld_tel_g=cld_vals.get("telemetry", 1),
        )

    def issue_cld_receipt(
        self,
        cld_parsed: ColdCrateParsedQuery,
        cld_vis: ColdCrateVisibilitySnapshot,
        cld_plan: ColdCrateRankingPlan,
        cld_cat_gen: int,
        cld_tel_gen: int,
        cld_at: str,
        cld_export: Optional[Path] = None,
    ) -> WaybillVoucher:
        cld_editions = ColdCrateEditionVector(
            cld_lex_g=cld_parsed.cld_lex_gen,
            cld_cat_g=cld_cat_gen,
            cld_res_g=cld_vis.cld_rest_gen,
            cld_tel_g=cld_tel_gen,
        )
        cld_iids = tuple(e.crate_id for e in cld_plan.cld_entries)
        cld_held = bool(cld_plan.cld_issuance_held)
        cld_hold_rsn = cld_plan.cld_hold_reason if cld_held else ""
        cld_dig = cld_compute_edition_digest(cld_editions, cld_iids, cld_plan.cld_outcome_code)
        cld_rid = cld_build_receipt_id(cld_at, cld_parsed.coldbox_query, cld_dig)
        with self._cld_conn:
            self._cld_conn.execute(
                "INSERT OR REPLACE INTO cld_issued_receipts "
                "(cld_receipt_id, cld_issued_at, cld_query_text, cld_outcome_code, cld_editions_json, cld_edition_digest, "
                "cld_result_ids_json, cld_feedback_cnt, cld_issuance_held, cld_hold_reason) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, COALESCE((SELECT cld_feedback_cnt FROM cld_issued_receipts WHERE cld_receipt_id = ?), 0), ?, ?)",
                (
                    cld_rid,
                    cld_at,
                    cld_parsed.coldbox_query,
                    cld_plan.cld_outcome_code,
                    json.dumps(cld_editions.serialize_cld_editions(), sort_keys=True),
                    cld_dig,
                    json.dumps(list(cld_iids), ensure_ascii=False),
                    cld_rid,
                    1 if cld_held else 0,
                    cld_hold_rsn,
                ),
            )
        cld_slip = WaybillVoucher(
            cld_receipt_id=cld_rid,
            cld_issued_at=cld_at,
            cld_query_text=cld_parsed.coldbox_query,
            cld_outcome_code=cld_plan.cld_outcome_code,
            cld_editions=cld_editions,
            cld_edition_digest=cld_dig,
            cld_item_ids=cld_iids,
            cld_feedback_cnt=0,
            cld_issuance_held=cld_held,
            cld_hold_reason=cld_hold_rsn,
        )
        if cld_export is not None:
            cld_atomic_write_json(cld_export, cld_slip.serialize_cld_receipt())
        return cld_slip

    def load_cld_receipt(self, cld_receipt_id: str) -> Optional[WaybillVoucher]:
        cld_row = self._cld_conn.execute(
            "SELECT cld_receipt_id, cld_issued_at, cld_query_text, cld_outcome_code, cld_editions_json, cld_edition_digest, "
            "cld_result_ids_json, cld_feedback_cnt, cld_issuance_held, cld_hold_reason "
            "FROM cld_issued_receipts WHERE cld_receipt_id = ?",
            (cld_receipt_id,),
        ).fetchone()
        if cld_row is None:
            return None
        cld_ed = json.loads(cld_row[4])
        return WaybillVoucher(
            cld_receipt_id=cld_row[0],
            cld_issued_at=cld_row[1],
            cld_query_text=cld_row[2],
            cld_outcome_code=cld_row[3],
            cld_editions=ColdCrateEditionVector(
                cld_lex_g=int(cld_ed["lexicon"]),
                cld_cat_g=int(cld_ed["catalog"]),
                cld_res_g=int(cld_ed["restriction"]),
                cld_tel_g=int(cld_ed["telemetry"]),
            ),
            cld_edition_digest=cld_row[5],
            cld_item_ids=tuple(json.loads(cld_row[6])),
            cld_feedback_cnt=int(cld_row[7]),
            cld_issuance_held=bool(cld_row[8]),
            cld_hold_reason=str(cld_row[9] or ""),
        )

    def verify_cld_receipt(self, cld_receipt_id: str) -> ColdCrateReceiptCheck:
        cld_slip = self.load_cld_receipt(cld_receipt_id)
        if cld_slip is None:
            return ColdCrateReceiptCheck(cld_receipt_id=cld_receipt_id, cld_valid=False, cld_block_reason="CLD_RECEIPT_NOT_FOUND")
        cld_live = self.read_cld_editions()
        cld_chk = cld_compare_editions(cld_receipt_id, cld_slip.cld_editions, cld_live)
        if cld_slip.cld_issuance_held:
            return ColdCrateReceiptCheck(
                cld_receipt_id=cld_receipt_id,
                cld_valid=False,
                cld_block_reason="CLD_RECEIPT_ISSUANCE_HELD",
                cld_mismatched=cld_chk.cld_mismatched,
                cld_bound_ed=cld_chk.cld_bound_ed,
                cld_live_ed=cld_chk.cld_live_ed,
                cld_issuance_held=True,
                cld_hold_reason=cld_slip.cld_hold_reason,
            )
        return ColdCrateReceiptCheck(
            cld_receipt_id=cld_receipt_id,
            cld_valid=cld_chk.cld_valid,
            cld_block_reason=cld_chk.cld_block_reason,
            cld_mismatched=cld_chk.cld_mismatched,
            cld_bound_ed=cld_chk.cld_bound_ed,
            cld_live_ed=cld_chk.cld_live_ed,
            cld_issuance_held=False,
        )

    def submit_cld_feedback(self, cld_receipt_id: str, cld_note: str, cld_at: str) -> Dict[str, Any]:
        cld_chk = self.verify_cld_receipt(cld_receipt_id)
        if not cld_chk.cld_valid:
            raise ColdCrateStaleReceiptError(cld_chk)
        with self._cld_conn:
            self._cld_conn.execute(
                "UPDATE cld_issued_receipts SET cld_feedback_cnt = cld_feedback_cnt + 1 WHERE cld_receipt_id = ?",
                (cld_receipt_id,),
            )
            self._cld_conn.execute(
                "INSERT INTO cld_runtime_state (cld_state_key, cld_state_json, cld_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(cld_state_key) DO UPDATE SET cld_state_json=excluded.cld_state_json, cld_updated_at=excluded.cld_updated_at",
                (f"cld_fb:{cld_receipt_id}", json.dumps({"note": cld_note, "at": cld_at}, ensure_ascii=False), cld_at),
            )
        cld_upd = self.load_cld_receipt(cld_receipt_id)
        return {
            "receipt_id": cld_receipt_id,
            "accepted": True,
            "feedback_count": cld_upd.cld_feedback_cnt if cld_upd else 1,
            "live_editions": cld_chk.cld_live_ed,
        }
