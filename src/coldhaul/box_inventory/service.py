import json
import sqlite3
from typing import Any, Dict, List, Sequence

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem, ColdCrateEditionRecord, ColdCrateStageSummary
from coldhaul.box_inventory.crate_editions import (
    cld_deserialize_catalog,
    cld_serialize_catalog,
    cld_validate_stage_rows,
)


class ColdCrateCatalogConflictError(RuntimeError):
    pass


class ColdCrateCatalogService:
    def __init__(self, cld_conn: sqlite3.Connection) -> None:
        self._cld_conn = cld_conn

    def current_cld_cat_gen(self) -> int:
        cld_row = self._cld_conn.execute(
            "SELECT cld_generation FROM cld_edition_ledger WHERE cld_domain_slot = ?",
            ("catalog",),
        ).fetchone()
        return int(cld_row[0]) if cld_row else 1

    def list_cld_items(self) -> List[ColdCrateCatalogItem]:
        cld_rows = self._cld_conn.execute(
            "SELECT crate_id, coldbox_title, temp_band, coldbox_code, coldbox_tags_json, holdover_hours, "
            "cld_base_score, coldbox_exp_pos, coldbox_is_new, cld_win_start, cld_win_end, coldbox_meta_json "
            "FROM cld_active_coldboxes ORDER BY crate_id ASC"
        ).fetchall()
        return [
            ColdCrateCatalogItem(
                crate_id=r[0],
                coldbox_title=r[1],
                temp_band=r[2],
                coldbox_code=r[3],
                cld_tags=tuple(json.loads(r[4])),
                holdover_hours=float(r[5]),
                cld_base_score=float(r[6]),
                coldbox_exp_pos=int(r[7]),
                coldbox_is_new=bool(r[8]),
                cld_win_start=r[9],
                cld_win_end=r[10],
                cld_meta=json.loads(r[11]),
            )
            for r in cld_rows
        ]

    def stage_cld_batch(self, cld_batch_id: str, cld_rows: Sequence[Dict[str, Any]], cld_at: str) -> ColdCrateStageSummary:
        cld_bid = cld_batch_id.strip()
        if not cld_bid:
            raise ValueError("CLD_EMPTY_BATCH_ID")
        cld_ok, cld_bad = cld_validate_stage_rows(cld_rows)
        with self._cld_conn:
            self._cld_conn.execute("DELETE FROM cld_staged_coldboxes WHERE cld_batch_id = ?", (cld_bid,))
            for crate_unit in cld_ok:
                self._cld_conn.execute(
                    "INSERT INTO cld_staged_coldboxes (cld_batch_id, crate_id, cld_snapshot_json, cld_updated_at) "
                    "VALUES (?, ?, ?, ?)",
                    (cld_bid, crate_unit.crate_id, json.dumps(crate_unit.serialize_cld_item(), ensure_ascii=False), cld_at),
                )
        return ColdCrateStageSummary(cld_batch_id=cld_bid, cld_accepted_n=len(cld_ok), cld_rejected_rows=tuple(cld_bad))

    def _save_cld_snapshot(self, cld_gen: int, cld_act: str, cld_at: str) -> ColdCrateEditionRecord:
        cld_cur = self.list_cld_items()
        cld_blob = cld_serialize_catalog(cld_cur)
        self._cld_conn.execute(
            "INSERT OR REPLACE INTO cld_catalog_snapshots (cld_generation, cld_source_action, cld_updated_at, cld_snapshot_json) "
            "VALUES (?, ?, ?, ?)",
            (cld_gen, cld_act, cld_at, cld_blob),
        )
        return ColdCrateEditionRecord(cld_generation=cld_gen, cld_item_n=len(cld_cur), cld_source_action=cld_act, cld_pub_at=cld_at)

    def _upsert_cld_row(self, crate_unit: ColdCrateCatalogItem) -> None:
        self._cld_conn.execute(
            "INSERT INTO cld_active_coldboxes "
            "(crate_id, coldbox_title, temp_band, coldbox_code, coldbox_tags_json, holdover_hours, "
            "cld_base_score, coldbox_exp_pos, coldbox_is_new, cld_win_start, cld_win_end, coldbox_meta_json) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?) "
            "ON CONFLICT(crate_id) DO UPDATE SET "
            "coldbox_title=excluded.coldbox_title, temp_band=excluded.temp_band, coldbox_code=excluded.coldbox_code, "
            "coldbox_tags_json=excluded.coldbox_tags_json, holdover_hours=excluded.holdover_hours, "
            "cld_base_score=excluded.cld_base_score, coldbox_exp_pos=excluded.coldbox_exp_pos, "
            "coldbox_is_new=excluded.coldbox_is_new, cld_win_start=excluded.cld_win_start, "
            "cld_win_end=excluded.cld_win_end, coldbox_meta_json=excluded.coldbox_meta_json",
            (
                crate_unit.crate_id,
                crate_unit.coldbox_title,
                crate_unit.temp_band,
                crate_unit.coldbox_code,
                json.dumps(list(crate_unit.cld_tags), ensure_ascii=False),
                crate_unit.holdover_hours,
                crate_unit.cld_base_score,
                crate_unit.coldbox_exp_pos,
                1 if crate_unit.coldbox_is_new else 0,
                crate_unit.cld_win_start,
                crate_unit.cld_win_end,
                json.dumps(crate_unit.cld_meta, ensure_ascii=False),
            ),
        )

    def publish_cld_batch(self, cld_batch_id: str, cld_exp_gen: int, cld_at: str) -> ColdCrateEditionRecord:
        cld_live = self.current_cld_cat_gen()
        if int(cld_exp_gen) != cld_live:
            raise ColdCrateCatalogConflictError(f"CLD_STALE_GENERATION: expected={cld_exp_gen} live={cld_live}")
        cld_staged = self._cld_conn.execute(
            "SELECT cld_snapshot_json FROM cld_staged_coldboxes WHERE cld_batch_id = ? ORDER BY crate_id ASC",
            (cld_batch_id,),
        ).fetchall()
        if not cld_staged:
            raise ValueError(f"CLD_EMPTY_STAGE_BATCH: {cld_batch_id}")
        with self._cld_conn:
            cld_has = self._cld_conn.execute("SELECT 1 FROM cld_catalog_snapshots WHERE cld_generation = ?", (cld_live,)).fetchone()
            if cld_has is None:
                self._save_cld_snapshot(cld_live, "baseline", cld_at)
            for (cld_pstr,) in cld_staged:
                crate_unit = cld_deserialize_catalog("[" + cld_pstr + "]")[0]
                self._upsert_cld_row(crate_unit)
            self._cld_conn.execute("DELETE FROM cld_staged_coldboxes WHERE cld_batch_id = ?", (cld_batch_id,))
            cld_next = cld_live + 1
            self._cld_conn.execute(
                "UPDATE cld_edition_ledger SET cld_generation = ?, cld_updated_at = ? WHERE cld_domain_slot = ?",
                (cld_next, cld_at, "catalog"),
            )
            return self._save_cld_snapshot(cld_next, f"publish:{cld_batch_id}", cld_at)

    def restore_cld_generation(self, cld_target_gen: int, cld_exp_gen: int, cld_at: str) -> ColdCrateEditionRecord:
        cld_live = self.current_cld_cat_gen()
        if int(cld_exp_gen) != cld_live:
            raise ColdCrateCatalogConflictError(f"CLD_STALE_GENERATION: expected={cld_exp_gen} live={cld_live}")
        cld_snap = self._cld_conn.execute(
            "SELECT cld_snapshot_json FROM cld_catalog_snapshots WHERE cld_generation = ?",
            (int(cld_target_gen),),
        ).fetchone()
        if cld_snap is None:
            raise ValueError(f"CLD_UNKNOWN_SNAPSHOT: {cld_target_gen}")
        crate_units = cld_deserialize_catalog(cld_snap[0])
        with self._cld_conn:
            self._cld_conn.execute("DELETE FROM cld_active_coldboxes")
            for crate_unit in crate_units:
                self._upsert_cld_row(crate_unit)
            cld_next = cld_live + 1
            self._cld_conn.execute(
                "UPDATE cld_edition_ledger SET cld_generation = ?, cld_updated_at = ? WHERE cld_domain_slot = ?",
                (cld_next, cld_at, "catalog"),
            )
            return self._save_cld_snapshot(cld_next, f"restore:{cld_target_gen}", cld_at)
