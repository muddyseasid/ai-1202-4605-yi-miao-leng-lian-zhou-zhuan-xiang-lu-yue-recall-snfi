import hashlib
import json
import os
from pathlib import Path
from typing import Dict, List, Sequence

from coldhaul.waybill_ledger.contracts import ColdCrateEditionVector, ColdCrateReceiptCheck


def cld_compute_edition_digest(cld_editions: ColdCrateEditionVector, cld_iids: Sequence[str], cld_outc: str) -> str:
    cld_body = json.dumps(
        {"editions": cld_editions.serialize_cld_editions(), "items": list(cld_iids), "outcome": cld_outc, "pkg": "coldhaul"},
        sort_keys=True,
        ensure_ascii=False,
    )
    return hashlib.sha256(cld_body.encode("utf-8")).hexdigest()[:24]


def cld_build_receipt_id(cld_at: str, coldbox_query: str, cld_dig: str) -> str:
    cld_seed = f"{cld_at}|{coldbox_query}|{cld_dig}|WBL"
    return "WBL-" + hashlib.sha256(cld_seed.encode("utf-8")).hexdigest()[:12].upper()


def cld_compare_editions(
    cld_receipt_id: str,
    cld_bound: ColdCrateEditionVector,
    cld_live: ColdCrateEditionVector,
) -> ColdCrateReceiptCheck:
    cld_bm = cld_bound.serialize_cld_editions()
    cld_lm = cld_live.serialize_cld_editions()
    cld_diffs: List[str] = [sl for sl in ("lexicon", "catalog", "restriction", "telemetry") if cld_bm[sl] != cld_lm[sl]]
    if cld_diffs:
        return ColdCrateReceiptCheck(
            cld_receipt_id=cld_receipt_id,
            cld_valid=False,
            cld_block_reason="CLD_STALE_EDITION_MISMATCH",
            cld_mismatched=tuple(cld_diffs),
            cld_bound_ed=cld_bm,
            cld_live_ed=cld_lm,
        )
    return ColdCrateReceiptCheck(
        cld_receipt_id=cld_receipt_id,
        cld_valid=True,
        cld_block_reason="CLD_RECEIPT_VALID",
        cld_mismatched=(),
        cld_bound_ed=cld_bm,
        cld_live_ed=cld_lm,
    )


def cld_atomic_write_json(cld_dst: Path, cld_payload: Dict[str, object]) -> Path:
    cld_dst.parent.mkdir(parents=True, exist_ok=True)
    cld_tmp = cld_dst.with_suffix(cld_dst.suffix + ".tmp")
    cld_tmp.write_text(json.dumps(cld_payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(cld_tmp, cld_dst)
    return cld_dst
