import math
import re
from typing import Dict, List, Sequence, Tuple

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.multiway_recall.contracts import ColdCrateRecallHit, ColdCrateRecallResult

_CLD_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff]+")


def cld_doc_tokens(crate_unit: ColdCrateCatalogItem) -> List[str]:
    cld_pass = str(crate_unit.cld_meta.get("passage", ""))
    cld_comb = f"{crate_unit.coldbox_title} {crate_unit.coldbox_code} {' '.join(crate_unit.cld_tags)} {cld_pass}".lower()
    cld_base = _CLD_DOC_TOK_RE.findall(cld_comb)
    cld_pcs = list(cld_base)
    for cld_tk in cld_base:
        if any("\u4e00" <= ch <= "\u9fff" for ch in cld_tk) and len(cld_tk) >= 2:
            for cld_bi in range(len(cld_tk) - 1):
                cld_pcs.append(cld_tk[cld_bi:cld_bi + 2])
    return cld_pcs


def cld_query_subterms(cld_terms: Sequence[str]) -> List[str]:
    cld_out: List[str] = []
    cld_seen = set()
    for cld_tm in cld_terms:
        cld_cl = cld_tm.lower().strip()
        if cld_cl and cld_cl not in cld_seen:
            cld_seen.add(cld_cl)
            cld_out.append(cld_cl)
        if any("\u4e00" <= ch <= "\u9fff" for ch in cld_cl) and len(cld_cl) >= 2:
            for cld_bi in range(len(cld_cl) - 1):
                cld_bg = cld_cl[cld_bi:cld_bi + 2]
                if cld_bg not in cld_seen:
                    cld_seen.add(cld_bg)
                    cld_out.append(cld_bg)
    return cld_out


def cld_bm25_scores(
    crate_units: Sequence[ColdCrateCatalogItem],
    cld_qterms: Sequence[str],
    cld_bscale: float = 1.0,
) -> Tuple[Dict[str, float], Dict[str, Tuple[str, ...]]]:
    cld_ndocs = len(crate_units)
    if cld_ndocs == 0:
        return {}, {}
    cld_exp_q = cld_query_subterms(cld_qterms)
    cld_tok_map = {it.crate_id: cld_doc_tokens(it) for it in crate_units}
    cld_avg = sum(len(t) for t in cld_tok_map.values()) / float(cld_ndocs)
    if cld_avg <= 0.0:
        return {}, {}
    cld_df: Dict[str, int] = {}
    for cld_tlist in cld_tok_map.values():
        for cld_ut in set(cld_tlist):
            cld_df[cld_ut] = cld_df.get(cld_ut, 0) + 1

    cld_scores: Dict[str, float] = {}
    cld_m_map: Dict[str, Tuple[str, ...]] = {}
    for crate_unit in crate_units:
        cld_dtoks = cld_tok_map[crate_unit.crate_id]
        cld_dlen = len(cld_dtoks)
        cld_tf: Dict[str, int] = {}
        for cld_t in cld_dtoks:
            cld_tf[cld_t] = cld_tf.get(cld_t, 0) + 1
        cld_tot = 0.0
        cld_matched: List[str] = []
        cld_blob = f"{crate_unit.coldbox_title} {crate_unit.coldbox_code} {' '.join(crate_unit.cld_tags)} {crate_unit.cld_meta.get('passage', '')}".lower()
        for cld_qt in cld_exp_q:
            cld_fr = cld_tf.get(cld_qt, 0)
            if cld_fr == 0 and cld_qt in cld_blob:
                cld_fr = 1
            if cld_fr > 0:
                cld_matched.append(cld_qt)
                cld_dfv = cld_df.get(cld_qt, 1)
                cld_idf = math.log(1.0 + (cld_ndocs - cld_dfv + 0.5) / (cld_dfv + 0.5))
                cld_den = cld_fr + 1.5 * (0.25 + 0.75 * (cld_dlen / cld_avg))
                cld_tot += cld_idf * (cld_fr * 2.5) / cld_den
        if cld_tot > 0.0:
            cld_scores[crate_unit.crate_id] = cld_tot * cld_bscale
            cld_m_map[crate_unit.crate_id] = tuple(sorted(set(cld_matched)))
    return cld_scores, cld_m_map


def cld_secondary_channel_score(
    crate_unit: ColdCrateCatalogItem,
    cld_qterms: Sequence[str],
    cld_tzone: str,
    cld_sscale: float = 1.0,
) -> Tuple[float, str]:
    cld_cl = crate_unit.coldbox_code.lower()
    cld_tt = " ".join(crate_unit.cld_tags).lower()
    cld_ph = 0.50 if any(t and (t in cld_cl or cld_cl.startswith(t)) for t in cld_qterms) else 0.0
    cld_th = sum(1 for t in cld_qterms if t and t in cld_tt)
    cld_co = cld_th / float(max(1, len(cld_qterms)))
    cld_zb = 0.35 if (cld_tzone and crate_unit.temp_band == cld_tzone) else 0.0
    return (cld_ph + 0.5 * cld_co + cld_zb) * cld_sscale, "cld_fulfillment_channel"


def cld_ips_weight(cld_exp_pos: int) -> float:
    cld_p = max(1, int(cld_exp_pos))
    cld_prop = 1.0 / math.log2(cld_p + 1.0)
    return min(2.0, 1.0 / cld_prop)


def _cld_dual_pass(
    cld_vis_items: Sequence[ColdCrateCatalogItem],
    cld_qterms: Sequence[str],
    cld_tzone: str,
    cld_bscale: float,
    cld_sscale: float,
    cld_tier: int,
) -> List[ColdCrateRecallHit]:
    cld_pool = [it for it in cld_vis_items if not cld_tzone or it.temp_band == cld_tzone]
    if not cld_pool:
        return []
    cld_bmap, cld_mmap = cld_bm25_scores(cld_pool, cld_qterms, cld_bscale=cld_bscale)
    if not cld_bmap:
        return []
    cld_smap: Dict[str, float] = {}
    cld_nmap: Dict[str, str] = {}
    for crate_unit in cld_pool:
        if crate_unit.crate_id in cld_bmap:
            cld_sv, cld_nt = cld_secondary_channel_score(crate_unit, cld_qterms, cld_tzone, cld_sscale=cld_sscale)
            cld_smap[crate_unit.crate_id] = cld_sv
            cld_nmap[crate_unit.crate_id] = cld_nt

    cld_bord = sorted(cld_bmap, key=lambda iid: (-cld_bmap[iid], iid))
    cld_sord = sorted(cld_smap, key=lambda iid: (-cld_smap[iid], iid))
    cld_brk = {iid: idx + 1 for idx, iid in enumerate(cld_bord)}
    cld_srk = {iid: idx + 1 for idx, iid in enumerate(cld_sord)}
    cld_imap = {it.crate_id: it for it in cld_pool}

    cld_out: List[ColdCrateRecallHit] = []
    for cld_iid in cld_bord:
        cld_ra = cld_brk[cld_iid]
        cld_rb = cld_srk.get(cld_iid, len(cld_sord) + 1)
        cld_rrf = (1.0 / (60.0 + cld_ra)) + (1.0 / (60.0 + cld_rb))
        cld_iw = cld_ips_weight(cld_imap[cld_iid].coldbox_exp_pos)
        cld_out.append(
            ColdCrateRecallHit(
                crate_id=cld_iid,
                cld_bm25=cld_bmap[cld_iid],
                cld_sec_raw=cld_smap.get(cld_iid, 0.0),
                cld_rrf=cld_rrf * (0.85 + 0.15 * cld_iw),
                cld_ips=cld_iw,
                cld_matched=cld_mmap.get(cld_iid, ()),
                cld_ch_note=cld_nmap.get(cld_iid, "cld_rrf"),
                cld_tier=cld_tier,
            )
        )
    cld_out.sort(key=lambda h: (-h.cld_rrf, h.crate_id))
    return cld_out


def cld_execute_recall(
    cld_vis_items: Sequence[ColdCrateCatalogItem],
    cld_qterms: Sequence[str],
    cld_tzone: str = "",
    cld_all_masked: bool = False,
    cld_mreason: str = "",
    cld_bscale: float = 1.0,
    cld_sscale: float = 1.0,
) -> ColdCrateRecallResult:
    if cld_all_masked:
        return ColdCrateRecallResult(
            cld_status=cld_mreason or "CLD_ALL_MASKED",
            cld_tier_used=0,
            cld_trace=("cld:all_candidates_masked",),
            cld_hits=(),
        )
    if not cld_vis_items:
        return ColdCrateRecallResult(
            cld_status="CLD_CORPUS_EMPTY",
            cld_tier_used=0,
            cld_trace=("cld:visible_corpus_empty",),
            cld_hits=(),
        )
    cld_trc: List[str] = ["cld:tier0_strict_visible_recall"]
    cld_rhits = _cld_dual_pass(cld_vis_items, cld_qterms, cld_tzone, cld_bscale, cld_sscale, cld_tier=0)

    if not cld_rhits and cld_tzone:
        cld_rhits = _cld_dual_pass(cld_vis_items, cld_qterms, "", cld_bscale, cld_sscale, cld_tier=0)

    if not cld_rhits:
        cld_trc.append("cld:zero_relevant_hits")
        return ColdCrateRecallResult(
            cld_status="CLD_ZERO_RELEVANT_HITS",
            cld_tier_used=0,
            cld_trace=tuple(cld_trc),
            cld_hits=(),
        )
    cld_tu = cld_rhits[0].cld_tier
    cld_code = "CLD_RELAXED_OK" if cld_tu > 0 else "CLD_OK"
    return ColdCrateRecallResult(
        cld_status=cld_code,
        cld_tier_used=cld_tu,
        cld_trace=tuple(cld_trc),
        cld_hits=tuple(cld_rhits),
    )
