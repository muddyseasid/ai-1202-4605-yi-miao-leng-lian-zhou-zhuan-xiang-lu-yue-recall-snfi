import hashlib
import math
from typing import Dict, List, Sequence, Tuple

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.multiway_recall.contracts import ColdCrateRecallHit
from coldhaul.probe_signals.contracts import ColdCrateResolvedSignal
from coldhaul.fulfill_composer.contracts import ColdCrateRankedEntry


def cld_stable_softmax(cld_logits: Sequence[float], cld_temp: float = 1.0) -> List[float]:
    if not cld_logits:
        return []
    cld_t = max(1e-6, float(cld_temp))
    cld_sc = [float(x) / cld_t for x in cld_logits]
    cld_pk = max(cld_sc)
    cld_ex = [math.exp(x - cld_pk) for x in cld_sc]
    cld_dn = sum(cld_ex)
    if cld_dn <= 0.0:
        return [1.0 / len(cld_logits) for _ in cld_logits]
    return [v / cld_dn for v in cld_ex]


def cld_select_entries(
    cld_hits: Sequence[ColdCrateRecallHit],
    cld_imap: Dict[str, ColdCrateCatalogItem],
    cld_smap: Dict[str, ColdCrateResolvedSignal],
    cld_limit: int,
) -> List[ColdCrateRankedEntry]:
    cld_sc: List[Tuple[float, ColdCrateCatalogItem, ColdCrateRecallHit, ColdCrateResolvedSignal]] = []
    for cld_hit in cld_hits:
        crate_unit = cld_imap[cld_hit.crate_id]
        cld_sig = cld_smap[cld_hit.crate_id]
        cld_tp = cld_hit.cld_tier * 0.25
        cld_val = (cld_hit.cld_rrf * 32.0) + (crate_unit.cld_base_score * 1.2) + max(-0.4, min(0.4, cld_sig.cld_zscore * 0.15)) - cld_tp
        cld_sc.append((cld_val, crate_unit, cld_hit, cld_sig))
    cld_sc.sort(key=lambda r: (-r[0], r[1].crate_id))
    cld_prs = cld_stable_softmax([r[0] for r in cld_sc], cld_temp=1.0)
    cld_res: List[ColdCrateRankedEntry] = []
    for cld_idx, (cld_val, crate_unit, cld_hit, cld_sig) in enumerate(cld_sc[:cld_limit]):
        cld_rsn = "CLD_RELAXED_RANKED" if cld_hit.cld_tier > 0 else "CLD_DIRECT_RANKED"
        cld_res.append(
            ColdCrateRankedEntry(
                crate_id=crate_unit.crate_id,
                coldbox_title=crate_unit.coldbox_title,
                temp_band=crate_unit.temp_band,
                cld_score=cld_val,
                cld_prob=cld_prs[cld_idx],
                cld_sig_val=cld_sig.cld_canon_val,
                cld_sig_src=cld_sig.cld_src_kind,
                cld_fb_reason=cld_sig.cld_fb_reason,
                cld_dec_reason=cld_rsn,
            )
        )
    return cld_res

