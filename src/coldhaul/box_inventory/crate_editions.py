import json
from typing import Any, Dict, List, Sequence, Tuple

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem, ColdCrateRejectedRow

_CLD_EMPTY_SENTINELS = {"", "-", "n/a", "null", "none", "未知"}


def cld_validate_stage_rows(
    cld_raw_batch: Sequence[Dict[str, Any]],
) -> Tuple[List[ColdCrateCatalogItem], List[ColdCrateRejectedRow]]:
    cld_ok: List[ColdCrateCatalogItem] = []
    cld_bad: List[ColdCrateRejectedRow] = []
    cld_seen_keys = set()

    for cld_idx, cld_rec in enumerate(cld_raw_batch):
        if not isinstance(cld_rec, dict):
            cld_bad.append(ColdCrateRejectedRow(cld_idx, "", "CLD_MALFORMED_ROW", "coldbox row must be dict"))
            continue
        cld_iid = str(cld_rec.get("crate_id", cld_rec.get("item_id", ""))).strip()
        cld_ttl = str(cld_rec.get("title", cld_rec.get("coldbox_title", ""))).strip()
        cld_zn = str(cld_rec.get("temp_band", cld_rec.get("zone", ""))).strip()
        cld_cd = str(cld_rec.get("spec_code", cld_rec.get("code", ""))).strip()

        if cld_iid.lower() in _CLD_EMPTY_SENTINELS:
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_MISSING_ID", "missing crate_id"))
            continue
        if cld_iid in cld_seen_keys:
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_DUPLICATE_BATCH_ID", "duplicate crate_id"))
            continue
        if cld_ttl.lower() in _CLD_EMPTY_SENTINELS or cld_zn.lower() in _CLD_EMPTY_SENTINELS or cld_cd.lower() in _CLD_EMPTY_SENTINELS:
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_MISSING_REQUIRED_FIELD", "coldbox title/zone/code missing"))
            continue

        cld_rtags = cld_rec.get("tags", [])
        if not isinstance(cld_rtags, list) or not [t for t in cld_rtags if str(t).strip()]:
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_EMPTY_TAGS", "coldbox tags empty"))
            continue
        cld_tags = tuple(str(t).strip() for t in cld_rtags if str(t).strip())

        try:
            cld_mv = float(cld_rec.get("holdover_hours", cld_rec.get("base_metric", -1.0)))
            cld_sv = float(cld_rec.get("cld_base_score", cld_rec.get("base_score", -1.0)))
            cld_ep = max(1, int(cld_rec.get("exposure_pos", 1)))
        except (TypeError, ValueError):
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_INVALID_NUMERIC", "invalid holdover_hours or score"))
            continue

        if cld_mv < 0.0:
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_NEGATIVE_METRIC", f"holdover_hours {cld_mv} < 0"))
            continue
        if not (0.0 <= cld_sv <= 1.0):
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_SCORE_OUT_OF_RANGE", f"cld_base_score {cld_sv} out of range"))
            continue

        cld_ws = str(cld_rec.get("window_start", "2026-01-01T00:00:00Z")).strip()
        cld_we = str(cld_rec.get("window_end", "2027-06-01T00:00:00Z")).strip()
        if cld_we <= cld_ws:
            cld_bad.append(ColdCrateRejectedRow(cld_idx, cld_iid, "CLD_INVALID_WINDOW", "cld_win_end <= cld_win_start"))
            continue

        cld_std_keys = {
            "crate_id", "item_id", "title", "coldbox_title", "temp_band", "zone",
            "spec_code", "code", "tags", "holdover_hours", "base_metric",
            "cld_base_score", "base_score", "exposure_pos", "is_new",
            "window_start", "window_end", "extra_meta",
        }
        cld_meta = dict(cld_rec.get("extra_meta", {})) if isinstance(cld_rec.get("extra_meta"), dict) else {}
        for cld_mk, cld_mv2 in cld_rec.items():
            if cld_mk not in cld_std_keys:
                cld_meta[cld_mk] = cld_mv2

        cld_seen_keys.add(cld_iid)
        cld_ok.append(
            ColdCrateCatalogItem(
                crate_id=cld_iid,
                coldbox_title=cld_ttl,
                temp_band=cld_zn,
                coldbox_code=cld_cd,
                cld_tags=cld_tags,
                holdover_hours=cld_mv,
                cld_base_score=cld_sv,
                coldbox_exp_pos=cld_ep,
                coldbox_is_new=bool(cld_rec.get("is_new", False)),
                cld_win_start=cld_ws,
                cld_win_end=cld_we,
                cld_meta=cld_meta,
            )
        )
    return cld_ok, cld_bad


def cld_serialize_catalog(crate_units: Sequence[ColdCrateCatalogItem]) -> str:
    cld_ord = sorted(crate_units, key=lambda x: x.crate_id)
    return json.dumps([it.serialize_cld_item() for it in cld_ord], ensure_ascii=False, sort_keys=True)


def cld_deserialize_catalog(cld_blob: str) -> List[ColdCrateCatalogItem]:
    cld_raw = json.loads(cld_blob)
    cld_out: List[ColdCrateCatalogItem] = []
    for cld_e in cld_raw:
        cld_out.append(
            ColdCrateCatalogItem(
                crate_id=str(cld_e["crate_id"]),
                coldbox_title=str(cld_e["title"]),
                temp_band=str(cld_e["temp_band"]),
                coldbox_code=str(cld_e["spec_code"]),
                cld_tags=tuple(cld_e["tags"]),
                holdover_hours=float(cld_e["holdover_hours"]),
                cld_base_score=float(cld_e["cld_base_score"]),
                coldbox_exp_pos=int(cld_e.get("exposure_pos", 1)),
                coldbox_is_new=bool(cld_e.get("is_new", False)),
                cld_win_start=str(cld_e["window_start"]),
                cld_win_end=str(cld_e["window_end"]),
                cld_meta=dict(cld_e.get("extra_meta", {})),
            )
        )
    return cld_out
