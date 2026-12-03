import json
import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.compliance_block.contracts import (
    ColdCrateAccessGrant,
    ColdCrateRestrictionRule,
    ColdCrateVisibilitySnapshot,
)
from coldhaul.compliance_block.gsp_embargo import cld_evaluate_visibility


class ColdCrateRestrictionService:
    def __init__(self, cld_conn: sqlite3.Connection) -> None:
        self._cld_conn = cld_conn

    def current_cld_rest_gen(self) -> int:
        cld_row = self._cld_conn.execute(
            "SELECT cld_generation FROM cld_edition_ledger WHERE cld_domain_slot = ?",
            ("restriction",),
        ).fetchone()
        return int(cld_row[0]) if cld_row else 1

    def list_cld_restrictions(self) -> List[ColdCrateRestrictionRule]:
        cld_rows = self._cld_conn.execute(
            "SELECT crate_id, cld_block_reason, cld_win_start, cld_win_end, cld_is_blocked "
            "FROM cld_restriction_rules ORDER BY crate_id ASC, cld_win_start ASC"
        ).fetchall()
        return [
            ColdCrateRestrictionRule(
                crate_id=r[0],
                cld_block_reason=r[1],
                cld_win_start=r[2],
                cld_win_end=r[3],
                cld_is_blocked=bool(r[4]),
            )
            for r in cld_rows
        ]

    def set_cld_restriction(self, cld_payload: Dict[str, Any], cld_at: str) -> Dict[str, Any]:
        cld_tid = str(cld_payload.get("crate_id", cld_payload.get("item_id", ""))).strip()
        cld_rc = str(cld_payload.get("reason", cld_payload.get("reason_code", "CLD_MANUAL_HOLD"))).strip()
        cld_ws = str(cld_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        cld_we = str(cld_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        cld_sp = bool(cld_payload.get("suspended", True))
        if not cld_tid or cld_we <= cld_ws:
            raise ValueError("CLD_INVALID_RESTRICTION")
        with self._cld_conn:
            self._cld_conn.execute(
                "INSERT INTO cld_restriction_rules (crate_id, cld_block_reason, cld_win_start, cld_win_end, cld_is_blocked) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(crate_id, cld_win_start) DO UPDATE SET "
                "cld_block_reason=excluded.cld_block_reason, cld_win_end=excluded.cld_win_end, cld_is_blocked=excluded.cld_is_blocked",
                (cld_tid, cld_rc, cld_ws, cld_we, 1 if cld_sp else 0),
            )
            self._cld_conn.execute(
                "UPDATE cld_edition_ledger SET cld_generation = cld_generation + 1, cld_updated_at = ? WHERE cld_domain_slot = ?",
                (cld_at, "restriction"),
            )
        return {"crate_id": cld_tid, "suspended": cld_sp, "restriction_generation": self.current_cld_rest_gen()}

    def upsert_cld_grant(self, cld_payload: Dict[str, Any], cld_at: str) -> Dict[str, Any]:
        cld_uid = str(cld_payload.get("user_id", "")).strip()
        cld_ten = str(cld_payload.get("tenant", "")).strip()
        cld_rol = str(cld_payload.get("role", "")).strip()
        cld_ws = str(cld_payload.get("win_start", "2026-01-01T00:00:00Z")).strip()
        cld_we = str(cld_payload.get("win_end", "2027-01-01T00:00:00Z")).strip()
        cld_rev = bool(cld_payload.get("revoked", False))
        if not cld_uid or cld_we <= cld_ws:
            raise ValueError("CLD_INVALID_GRANT")
        cld_k = f"cld_grant:{cld_uid}"
        cld_doc = json.dumps(
            {"user_id": cld_uid, "tenant": cld_ten, "role": cld_rol, "win_start": cld_ws, "win_end": cld_we, "revoked": cld_rev},
            ensure_ascii=False,
        )
        with self._cld_conn:
            self._cld_conn.execute(
                "INSERT INTO cld_runtime_state (cld_state_key, cld_state_json, cld_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(cld_state_key) DO UPDATE SET cld_state_json=excluded.cld_state_json, cld_updated_at=excluded.cld_updated_at",
                (cld_k, cld_doc, cld_at),
            )
            self._cld_conn.execute(
                "UPDATE cld_edition_ledger SET cld_generation = cld_generation + 1, cld_updated_at = ? WHERE cld_domain_slot = ?",
                (cld_at, "restriction"),
            )
        return {"user_id": cld_uid, "revoked": cld_rev, "restriction_generation": self.current_cld_rest_gen()}

    def get_cld_grant(self, cld_uid: Optional[str]) -> Optional[ColdCrateAccessGrant]:
        if not cld_uid:
            return None
        cld_row = self._cld_conn.execute(
            "SELECT cld_state_json FROM cld_runtime_state WHERE cld_state_key = ?",
            (f"cld_grant:{cld_uid}",),
        ).fetchone()
        if cld_row is None:
            return None
        cld_d = json.loads(cld_row[0])
        return ColdCrateAccessGrant(
            cld_user_id=str(cld_d["user_id"]),
            cld_tenant=str(cld_d["tenant"]),
            cld_role=str(cld_d["role"]),
            cld_win_start=str(cld_d["win_start"]),
            cld_win_end=str(cld_d["win_end"]),
            cld_revoked=bool(cld_d["revoked"]),
        )

    def evaluate_cld_items(
        self,
        crate_units: Sequence[ColdCrateCatalogItem],
        cld_at: str,
        cld_uid: Optional[str] = None,
    ) -> ColdCrateVisibilitySnapshot:
        cld_gr = self.get_cld_grant(cld_uid)
        cld_vids, cld_blk, cld_am, cld_mr = cld_evaluate_visibility(
            crate_units, self.list_cld_restrictions(), cld_at, cld_grant=cld_gr
        )
        return ColdCrateVisibilitySnapshot(
            cld_rest_gen=self.current_cld_rest_gen(),
            cld_visible_ids=tuple(cld_vids),
            cld_blocked=tuple(cld_blk),
            cld_all_masked=cld_am,
            cld_mask_reason=cld_mr,
        )
