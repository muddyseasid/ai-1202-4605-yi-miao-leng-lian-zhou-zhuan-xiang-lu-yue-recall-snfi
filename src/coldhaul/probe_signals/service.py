import sqlite3
from typing import Any, Dict, List, Sequence

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.probe_signals.contracts import ColdCrateSignalBundle, ColdCrateTelemetryPoint
from coldhaul.probe_signals.holdover_feed import (
    cld_compute_srm_guardrail,
    cld_convert_to_canonical_unit,
    cld_resolve_point_in_time_signals,
)


class ColdCrateTelemetryService:
    def __init__(self, cld_conn: sqlite3.Connection) -> None:
        self._cld_conn = cld_conn

    def current_cld_tel_gen(self) -> int:
        cld_row = self._cld_conn.execute(
            "SELECT cld_generation FROM cld_edition_ledger WHERE cld_domain_slot = ?",
            ("telemetry",),
        ).fetchone()
        return int(cld_row[0]) if cld_row else 1

    def active_cld_schema(self) -> str:
        cld_row = self._cld_conn.execute(
            "SELECT cld_state_json FROM cld_runtime_state WHERE cld_state_key = ?",
            ("cld_telemetry_schema",),
        ).fetchone()
        return str(cld_row[0]) if cld_row else "v2"

    def list_cld_points(self) -> List[ColdCrateTelemetryPoint]:
        cld_rows = self._cld_conn.execute(
            "SELECT crate_id, cld_obs_val, cld_obs_unit, cld_schema_ver, cld_sampled_at, cld_arrived_at, cld_exp_arm, cld_arm_impr, cld_arm_fail "
            "FROM cld_telemetry_feed ORDER BY cld_sampled_at ASC, cld_arrived_at ASC"
        ).fetchall()
        return [
            ColdCrateTelemetryPoint(
                crate_id=r[0],
                cld_obs_val=float(r[1]),
                cld_obs_unit=r[2],
                cld_schema_ver=r[3],
                cld_sampled_at=r[4],
                cld_arrived_at=r[5],
                cld_exp_arm=r[6],
                cld_arm_impr=int(r[7]),
                cld_arm_fail=int(r[8]),
            )
            for r in cld_rows
        ]

    def ingest_cld_point(self, cld_payload: Dict[str, Any], cld_at: str) -> Dict[str, Any]:
        cld_tid = str(cld_payload.get("crate_id", cld_payload.get("item_id", ""))).strip()
        cld_u = str(cld_payload.get("unit", "hr")).strip()
        cld_sv = str(cld_payload.get("schema_ver", "v2")).strip()
        cld_sa = str(cld_payload.get("sampled_at", cld_at)).strip()
        cld_ia = str(cld_payload.get("ingested_at", cld_at)).strip()
        cld_rv = float(cld_payload.get("value", cld_payload.get("raw_value", 0.0)))
        cld_cv, cld_cu = cld_convert_to_canonical_unit(cld_rv, cld_u)
        cld_arm = str(cld_payload.get("arm", "")).strip()
        cld_exp = int(cld_payload.get("exposures", 0))
        cld_fl = int(cld_payload.get("failures", 0))
        if not cld_tid:
            raise ValueError("CLD_MISSING_TELEMETRY_ID")
        with self._cld_conn:
            self._cld_conn.execute(
                "INSERT INTO cld_telemetry_feed "
                "(crate_id, cld_obs_val, cld_obs_unit, cld_schema_ver, cld_sampled_at, cld_arrived_at, cld_exp_arm, cld_arm_impr, cld_arm_fail) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (cld_tid, cld_rv, cld_u, cld_sv, cld_sa, cld_ia, cld_arm, cld_exp, cld_fl),
            )
            self._cld_conn.execute(
                "INSERT INTO cld_runtime_state (cld_state_key, cld_state_json, cld_updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(cld_state_key) DO UPDATE SET cld_state_json=excluded.cld_state_json, cld_updated_at=excluded.cld_updated_at",
                ("cld_telemetry_schema", cld_sv, cld_at),
            )
            self._cld_conn.execute(
                "UPDATE cld_edition_ledger SET cld_generation = cld_generation + 1, cld_updated_at = ? WHERE cld_domain_slot = ?",
                (cld_at, "telemetry"),
            )
        return {
            "crate_id": cld_tid,
            "canonical_value": cld_cv,
            "canonical_unit": cld_cu,
            "schema_ver": cld_sv,
            "telemetry_generation": self.current_cld_tel_gen(),
        }

    def resolve_cld_bundle(self, crate_units: Sequence[ColdCrateCatalogItem], cld_at: str) -> ColdCrateSignalBundle:
        cld_readings = self.list_cld_points()
        cld_res = cld_resolve_point_in_time_signals(crate_units, cld_readings, cld_at)
        cld_grd = cld_compute_srm_guardrail(cld_readings, cld_at)
        return ColdCrateSignalBundle(
            cld_tel_gen=self.current_cld_tel_gen(),
            cld_active_schema=self.active_cld_schema(),
            cld_signals=cld_res,
            cld_guardrail=cld_grd,
        )
