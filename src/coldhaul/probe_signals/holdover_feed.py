from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
import math
from typing import Dict, List, Sequence, Tuple

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.probe_signals.contracts import (
    ColdCrateGuardrailSummary,
    ColdCrateResolvedSignal,
    ColdCrateTelemetryPoint,
)

_CLD_PRI_UNIT = "hr"
_CLD_ALT_UNIT = "min"
_CLD_ALT_SCALE = Decimal("0.0166666667")


def cld_convert_to_canonical_unit(cld_val: float, cld_unit: str) -> Tuple[float, str]:
    cld_cu = cld_unit.strip()
    cld_dv = Decimal(str(cld_val))
    if cld_cu == _CLD_PRI_UNIT:
        cld_q = cld_dv.quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(cld_q), _CLD_PRI_UNIT
    if cld_cu == _CLD_ALT_UNIT:
        cld_c = (cld_dv * _CLD_ALT_SCALE).quantize(Decimal("0.000001"), rounding=ROUND_HALF_UP)
        return float(cld_c), _CLD_PRI_UNIT
    raise ValueError(f"CLD_UNSUPPORTED_UNIT: {cld_cu}")


def cld_welford_standardize(cld_vals: Dict[str, float], cld_eps: float = 1e-9) -> Dict[str, float]:
    if not cld_vals:
        return {}
    cld_keys = sorted(cld_vals)
    cld_n = 0
    cld_mu = 0.0
    cld_m2 = 0.0
    for cld_k in cld_keys:
        cld_x = float(cld_vals[cld_k])
        cld_n += 1
        cld_d1 = cld_x - cld_mu
        cld_mu += cld_d1 / cld_n
        cld_d2 = cld_x - cld_mu
        cld_m2 += cld_d1 * cld_d2
    cld_var = max(0.0, cld_m2 / cld_n)
    cld_den = math.sqrt(cld_var + cld_eps)
    return {cld_k: (float(cld_vals[cld_k]) - cld_mu) / cld_den for cld_k in cld_keys}


def cld_time_decay(cld_samp_iso: str, cld_at: str, cld_hl_h: float = 24.0) -> float:
    cld_t0 = datetime.fromisoformat(cld_samp_iso.replace("Z", "+00:00"))
    cld_t1 = datetime.fromisoformat(cld_at.replace("Z", "+00:00"))
    cld_age = max(0.0, (cld_t1 - cld_t0).total_seconds() / 3600.0)
    return math.exp(-math.log(2.0) * cld_age / max(1.0, cld_hl_h))


def cld_compute_srm_guardrail(
    cld_readings: Sequence[ColdCrateTelemetryPoint],
    cld_at: str,
) -> ColdCrateGuardrailSummary:
    _ = (cld_readings, cld_at)
    return ColdCrateGuardrailSummary()


def cld_resolve_point_in_time_signals(
    crate_units: Sequence[ColdCrateCatalogItem],
    cld_readings: Sequence[ColdCrateTelemetryPoint],
    cld_at: str,
) -> Dict[str, ColdCrateResolvedSignal]:
    cld_latest: Dict[str, ColdCrateTelemetryPoint] = {}
    cld_late = set()
    for cld_obs in cld_readings:
        if cld_obs.cld_sampled_at <= cld_at and cld_obs.cld_arrived_at <= cld_at:
            cld_prev = cld_latest.get(cld_obs.crate_id)
            if cld_prev is None or (cld_obs.cld_sampled_at, cld_obs.cld_arrived_at) >= (cld_prev.cld_sampled_at, cld_prev.cld_arrived_at):
                cld_latest[cld_obs.crate_id] = cld_obs
        else:
            cld_late.add(cld_obs.crate_id)

    cld_nums: Dict[str, float] = {}
    cld_st: Dict[str, Tuple[str, str, str, float]] = {}
    for crate_unit in sorted(crate_units, key=lambda x: x.crate_id):
        cld_obs = cld_latest.get(crate_unit.crate_id)
        if cld_obs is not None:
            try:
                cld_cv, _ = cld_convert_to_canonical_unit(cld_obs.cld_obs_val, cld_obs.cld_obs_unit)
                cld_dc = cld_time_decay(cld_obs.cld_sampled_at, cld_at)
                cld_nums[crate_unit.crate_id] = cld_cv
                cld_st[crate_unit.crate_id] = ("telemetry_live", cld_obs.cld_schema_ver, "", cld_dc)
                continue
            except ValueError:
                pass
        cld_fbr = "CLD_TELEMETRY_LATE_FALLBACK" if crate_unit.crate_id in cld_late else "CLD_CATALOG_NOMINAL_FALLBACK"
        cld_nums[crate_unit.crate_id] = float(crate_unit.holdover_hours)
        cld_st[crate_unit.crate_id] = ("catalog_fallback", "nominal", cld_fbr, 1.0)

    cld_zmap = cld_welford_standardize(cld_nums)
    cld_res: Dict[str, ColdCrateResolvedSignal] = {}
    for cld_iid in sorted(cld_nums):
        cld_sk, cld_sv, cld_fb, cld_dc = cld_st[cld_iid]
        cld_res[cld_iid] = ColdCrateResolvedSignal(
            crate_id=cld_iid,
            cld_canon_val=cld_nums[cld_iid],
            cld_obs_unit=_CLD_PRI_UNIT,
            cld_zscore=cld_zmap.get(cld_iid, 0.0),
            cld_src_kind=cld_sk,
            cld_schema_ver=cld_sv,
            cld_fb_reason=cld_fb,
            cld_decay=cld_dc,
        )
    return cld_res
