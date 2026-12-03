import math
import re
from typing import Dict, List, Sequence, Tuple

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.multiway_recall.contracts import (
    CLD_EVIDENCE_BODY,
    CLD_EVIDENCE_CODE,
    CLD_EVIDENCE_TAG,
    CLD_ISSUE_DIRECT,
    CLD_ISSUE_HOLD,
    CLD_ISSUE_REFUSED,
    ColdCrateRecallHit,
    ColdCrateRecallResult,
)

_CLD_DOC_TOK_RE = re.compile(r"[0-9a-zA-Z一-鿿]+")
# 编号片段特征：含数字的编码形 token（如 PCM-45L、36L、DRY-24），或长度>=4 的纯字母编码；
# 纯字母短缩写（如 GSP）视为标签/正文词，不误判为编号
_CLD_CODE_HAS_MARK_RE = re.compile(r"^[a-z0-9][a-z0-9.\-_/]{1,}$")
_CLD_CODE_PUNCT_RE = re.compile(r"[.\-_/]")
_CLD_PURE_ALPHA_RE = re.compile(r"^[a-z]{4,}$")


def cld_extract_code_fragments(cld_qterms: Sequence[str]) -> Tuple[str, ...]:
    """从解析后的查询词中抽取箱型编号片段（英文/数字编码形，排除中文正文词与短标签缩写）。"""
    cld_out: List[str] = []
    cld_seen = set()
    for cld_tm in cld_qterms:
        cld_cl = cld_tm.lower().strip()
        if not cld_cl or cld_cl in cld_seen:
            continue
        if any("一" <= ch <= "鿿" for ch in cld_cl):
            continue
        cld_has_digit = any(ch.isdigit() for ch in cld_cl)
        cld_punctuated = bool(_CLD_CODE_HAS_MARK_RE.match(cld_cl)) and bool(_CLD_CODE_PUNCT_RE.search(cld_cl))
        cld_long_alpha = bool(_CLD_PURE_ALPHA_RE.match(cld_cl))
        if cld_has_digit or cld_punctuated or cld_long_alpha:
            cld_seen.add(cld_cl)
            cld_out.append(cld_cl)
    return tuple(cld_out)


def cld_doc_tokens(crate_unit: ColdCrateCatalogItem) -> List[str]:
    cld_pass = str(crate_unit.cld_meta.get("passage", ""))
    cld_comb = f"{crate_unit.coldbox_title} {crate_unit.coldbox_code} {' '.join(crate_unit.cld_tags)} {cld_pass}".lower()
    cld_base = _CLD_DOC_TOK_RE.findall(cld_comb)
    cld_pcs = list(cld_base)
    for cld_tk in cld_base:
        if any("一" <= ch <= "鿿" for ch in cld_tk) and len(cld_tk) >= 2:
            for cld_bi in range(len(cld_tk) - 1):
                cld_pcs.append(cld_tk[cld_bi:cld_bi + 2])
    return cld_pcs


def cld_body_text_tokens(crate_unit: ColdCrateCatalogItem) -> List[str]:
    """正文文本（标题 + passage）词元，显式排除编码与标签，用于判定独立的正文证据通道。"""
    cld_pass = str(crate_unit.cld_meta.get("passage", ""))
    cld_comb = f"{crate_unit.coldbox_title} {cld_pass}".lower()
    cld_base = _CLD_DOC_TOK_RE.findall(cld_comb)
    cld_pcs = list(cld_base)
    for cld_tk in cld_base:
        if any("一" <= ch <= "鿿" for ch in cld_tk) and len(cld_tk) >= 2:
            for cld_bi in range(len(cld_tk) - 1):
                cld_pcs.append(cld_tk[cld_bi:cld_bi + 2])
    return cld_pcs


def cld_body_text_match_map(
    crate_units: Sequence[ColdCrateCatalogItem],
    cld_qterms: Sequence[str],
) -> Dict[str, Tuple[str, ...]]:
    """返回每个箱型在正文文本（标题/passage）上独立命中的查询词；标签/编码命中不计入。"""
    cld_exp_q = cld_query_subterms(cld_qterms)
    cld_out: Dict[str, Tuple[str, ...]] = {}
    for crate_unit in crate_units:
        cld_btoks = set(cld_body_text_tokens(crate_unit))
        cld_bblob = f"{crate_unit.coldbox_title} {crate_unit.cld_meta.get('passage', '')}".lower()
        cld_hit = tuple(sorted({q for q in cld_exp_q if q in cld_btoks or q in cld_bblob}))
        if cld_hit:
            cld_out[crate_unit.crate_id] = cld_hit
    return cld_out


def cld_query_subterms(cld_terms: Sequence[str]) -> List[str]:
    cld_out: List[str] = []
    cld_seen = set()
    for cld_tm in cld_terms:
        cld_cl = cld_tm.lower().strip()
        if cld_cl and cld_cl not in cld_seen:
            cld_seen.add(cld_cl)
            cld_out.append(cld_cl)
        if any("一" <= ch <= "鿿" for ch in cld_cl) and len(cld_cl) >= 2:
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


def _cld_rrf_body_pass(
    cld_pool: Sequence[ColdCrateCatalogItem],
    cld_qterms: Sequence[str],
    cld_tzone: str,
    cld_bscale: float,
    cld_sscale: float,
    cld_body_text_ids: set,
) -> List[ColdCrateRecallHit]:
    """正文倒排通道（BM25 主路 + 编码/标签辅助路 RRF 融合）；无标题/passage 证据的命中改标标签通道。"""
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
        cld_is_body = cld_iid in cld_body_text_ids
        cld_ev = (CLD_EVIDENCE_BODY,) if cld_is_body else (CLD_EVIDENCE_TAG,)
        cld_note = cld_nmap.get(cld_iid, "cld_rrf") if cld_is_body else "cld_tag_standalone_channel"
        cld_out.append(
            ColdCrateRecallHit(
                crate_id=cld_iid,
                cld_bm25=cld_bmap[cld_iid],
                cld_sec_raw=cld_smap.get(cld_iid, 0.0),
                cld_rrf=cld_rrf * (0.85 + 0.15 * cld_iw),
                cld_ips=cld_iw,
                cld_matched=cld_mmap.get(cld_iid, ()),
                cld_ch_note=cld_note,
                cld_tier=0 if cld_is_body else 1,
                cld_evidence=cld_ev,
                cld_tag_hits=() if cld_is_body else cld_mmap.get(cld_iid, ()),
            )
        )
    cld_out.sort(key=lambda h: (-h.cld_rrf, h.crate_id))
    return cld_out


class _CldAuxRecord:
    __slots__ = ("crate_id", "fragments", "tags", "has_exact", "frag_strength", "tag_strength")

    def __init__(self, crate_id: str) -> None:
        self.crate_id = crate_id
        self.fragments: List[str] = []
        self.tags: List[str] = []
        self.has_exact = False
        self.frag_strength = 0.0
        self.tag_strength = 0.0


def _cld_auxiliary_match(
    cld_pool: Sequence[ColdCrateCatalogItem],
    cld_qterms: Sequence[str],
    cld_fragments: Sequence[str],
    cld_body_text_ids: set,
) -> Dict[str, _CldAuxRecord]:
    """编号片段（编码前缀）与标签独立命中通道；标签仅在正文文本（标题/passage）未命中时独立生效。"""
    cld_records: Dict[str, _CldAuxRecord] = {}
    for crate_unit in cld_pool:
        cld_code = crate_unit.coldbox_code.lower()
        cld_tag_l = [t.lower() for t in crate_unit.cld_tags]
        cld_rec = _CldAuxRecord(crate_unit.crate_id)
        for cld_frag in cld_fragments:
            if cld_code == cld_frag:
                cld_rec.has_exact = True
                cld_rec.fragments.append(cld_frag)
                cld_rec.frag_strength = max(cld_rec.frag_strength, 1.0 + 0.01 * len(cld_frag))
            elif cld_code.startswith(cld_frag):
                cld_rec.fragments.append(cld_frag)
                cld_rec.frag_strength = max(cld_rec.frag_strength, 0.6 + 0.01 * len(cld_frag))
        # 标签独立命中：跳过编号片段词，且该箱正文文本未命中，保证标签通道独立
        if crate_unit.crate_id not in cld_body_text_ids:
            for cld_qt in cld_qterms:
                if not cld_qt or cld_qt in cld_fragments:
                    continue
                for cld_tg in cld_tag_l:
                    if cld_qt == cld_tg or (len(cld_qt) >= 2 and cld_qt in cld_tg):
                        cld_rec.tags.append(cld_qt)
                        cld_rec.tag_strength += 1.0 / float(max(1, len(cld_qt)))
                        break
        if cld_rec.fragments or cld_rec.tags:
            cld_records[crate_unit.crate_id] = cld_rec
    return cld_records


def _cld_auxiliary_pass(
    cld_pool: Sequence[ColdCrateCatalogItem],
    cld_qterms: Sequence[str],
    cld_fragments: Sequence[str],
    cld_body_text_ids: set,
) -> List[ColdCrateRecallHit]:
    """辅助召回通道：正文无命中时，编号片段或标签独立命中的合规箱仍进入候选。"""
    if not cld_pool:
        return []
    cld_records = _cld_auxiliary_match(cld_pool, cld_qterms, cld_fragments, cld_body_text_ids)
    if not cld_records:
        return []
    cld_imap = {it.crate_id: it for it in cld_pool}
    cld_ord = sorted(
        cld_records,
        key=lambda iid: (
            -(cld_records[iid].frag_strength + cld_records[iid].tag_strength),
            iid,
        ),
    )
    cld_out: List[ColdCrateRecallHit] = []
    for cld_rank, cld_iid in enumerate(cld_ord, start=1):
        cld_rec = cld_records[cld_iid]
        cld_ev: List[str] = []
        if cld_rec.fragments:
            cld_ev.append(CLD_EVIDENCE_CODE)
        if cld_rec.tags:
            cld_ev.append(CLD_EVIDENCE_TAG)
        if not cld_ev:
            continue
        cld_iw = cld_ips_weight(cld_imap[cld_iid].coldbox_exp_pos)
        # 辅助通道单路秩分，保留 IPS 去偏；显著弱于正文双路 RRF，避免排序失真发错箱
        cld_rrf = (1.0 / (60.0 + cld_rank)) * (0.85 + 0.15 * cld_iw)
        cld_note = "cld_code_fragment_channel" if CLD_EVIDENCE_CODE in cld_ev else "cld_tag_standalone_channel"
        cld_out.append(
            ColdCrateRecallHit(
                crate_id=cld_iid,
                cld_bm25=0.0,
                cld_sec_raw=cld_rec.frag_strength + cld_rec.tag_strength,
                cld_rrf=cld_rrf,
                cld_ips=cld_iw,
                cld_matched=tuple(sorted(set(cld_rec.fragments + cld_rec.tags))),
                cld_ch_note=cld_note,
                cld_tier=1,
                cld_evidence=tuple(cld_ev),
                cld_code_fragments=tuple(cld_rec.fragments),
                cld_tag_hits=tuple(cld_rec.tags),
            )
        )
    return cld_out


def _cld_merge_evidence(
    cld_body: Sequence[ColdCrateRecallHit],
    cld_aux: Sequence[ColdCrateRecallHit],
) -> List[ColdCrateRecallHit]:
    """合并正文与辅助通道：同一箱型聚合证据，正文秩优先，辅助证据不重排正文结果。"""
    cld_merged: Dict[str, ColdCrateRecallHit] = {}
    cld_aux_by_id = {h.crate_id: h for h in cld_aux}
    for cld_b in cld_body:
        cld_a = cld_aux_by_id.get(cld_b.crate_id)
        if cld_a is not None and CLD_EVIDENCE_CODE in cld_a.cld_evidence:
            cld_ev = tuple(dict.fromkeys(tuple(cld_b.cld_evidence) + (CLD_EVIDENCE_CODE,)))
            cld_merged[cld_b.crate_id] = ColdCrateRecallHit(
                crate_id=cld_b.crate_id,
                cld_bm25=cld_b.cld_bm25,
                cld_sec_raw=cld_b.cld_sec_raw + cld_a.cld_sec_raw,
                cld_rrf=cld_b.cld_rrf,
                cld_ips=cld_b.cld_ips,
                cld_matched=tuple(sorted(set(cld_b.cld_matched + cld_a.cld_matched))),
                cld_ch_note="cld_body_plus_code_fragment",
                cld_tier=cld_b.cld_tier,
                cld_evidence=cld_ev,
                cld_code_fragments=cld_a.cld_code_fragments,
                cld_tag_hits=(),
            )
        else:
            cld_merged[cld_b.crate_id] = cld_b
    for cld_a in cld_aux:
        if cld_a.crate_id not in cld_merged:
            cld_merged[cld_a.crate_id] = cld_a
    cld_out = list(cld_merged.values())
    cld_out.sort(key=lambda h: (-h.cld_rrf, h.crate_id))
    return cld_out


def _cld_evidence_ids(cld_hits: Sequence[ColdCrateRecallHit], cld_channel: str) -> Tuple[str, ...]:
    return tuple(h.crate_id for h in cld_hits if cld_channel in h.cld_evidence)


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
            cld_issue_decision=CLD_ISSUE_REFUSED,
        )
    if not cld_vis_items:
        return ColdCrateRecallResult(
            cld_status="CLD_CORPUS_EMPTY",
            cld_tier_used=0,
            cld_trace=("cld:visible_corpus_empty",),
            cld_hits=(),
            cld_issue_decision=CLD_ISSUE_REFUSED,
        )

    cld_fragments = cld_extract_code_fragments(cld_qterms)
    cld_body_terms = [t for t in cld_qterms if t not in cld_fragments]
    cld_trc: List[str] = ["cld:tier0_strict_visible_recall"]
    if cld_tzone:
        cld_trc.append(f"cld:zone_locked:{cld_tzone}")
    if cld_fragments:
        cld_trc.append("cld:code_fragment_detected:" + "|".join(cld_fragments))

    # 指定温区时仅在同温区池召回；同温区无结果绝不放宽到异温区箱
    cld_zone_pool = [it for it in cld_vis_items if not cld_tzone or it.temp_band == cld_tzone]
    if cld_tzone and not cld_zone_pool:
        cld_trc.append("cld:zone_no_in_band_candidate")
        return ColdCrateRecallResult(
            cld_status="CLD_ZONE_NO_IN_BAND_CANDIDATE",
            cld_tier_used=0,
            cld_trace=tuple(cld_trc),
            cld_hits=(),
            cld_code_fragments=cld_fragments,
            cld_issue_decision=CLD_ISSUE_REFUSED,
        )

    # 正文文本（标题/passage）独立命中映射：标签/编码命中不计入正文证据
    cld_body_text_map = cld_body_text_match_map(cld_zone_pool, cld_body_terms)
    cld_body_text_ids = set(cld_body_text_map.keys())

    # 正文通道分别跑全量词与剔除编号片段的纯正文词，后者用于区分“正文指向”与“编号指向”
    cld_body_full = _cld_rrf_body_pass(cld_zone_pool, cld_qterms, cld_tzone, cld_bscale, cld_sscale, cld_body_text_ids)
    cld_body_pure = _cld_rrf_body_pass(cld_zone_pool, cld_body_terms, cld_tzone, cld_bscale, cld_sscale, cld_body_text_ids)
    cld_body = cld_body_full or cld_body_pure
    # 仅保留确有正文文本证据的命中，避免标签/编码经全字段 BM25 伪装成正文命中
    cld_body = [h for h in cld_body if h.crate_id in cld_body_text_ids] or list(cld_body)

    cld_aux = _cld_auxiliary_pass(cld_zone_pool, cld_qterms, cld_fragments, cld_body_text_ids)

    if not cld_body and not cld_aux:
        cld_trc.append("cld:zero_relevant_hits")
        return ColdCrateRecallResult(
            cld_status="CLD_ZERO_RELEVANT_HITS",
            cld_tier_used=0,
            cld_trace=tuple(cld_trc),
            cld_hits=(),
            cld_code_fragments=cld_fragments,
            cld_issue_decision=CLD_ISSUE_REFUSED,
        )

    if cld_body:
        cld_trc.append("cld:body_inverted_hit")
    if cld_aux:
        cld_ev_notes = sorted({ch for h in cld_aux for ch in h.cld_evidence})
        cld_trc.append("cld:auxiliary_recall:" + "|".join(cld_ev_notes))

    cld_hits = _cld_merge_evidence(cld_body, cld_aux)
    # 正文文本唯一指向（基于标题/passage 证据，剔除仅靠标签/编码进入的箱型）
    cld_pure_body_ids = tuple(
        h.crate_id for h in cld_hits
        if CLD_EVIDENCE_BODY in h.cld_evidence and h.crate_id in cld_body_text_ids and not h.cld_code_fragments
    )
    cld_body_hit_ids = tuple(h.crate_id for h in cld_hits if h.crate_id in cld_body_text_ids)
    cld_code_ids = _cld_evidence_ids(cld_hits, CLD_EVIDENCE_CODE)
    cld_tag_ids = _cld_evidence_ids(cld_hits, CLD_EVIDENCE_TAG)

    # 歧义判定 1：编号片段前缀命中多个箱型（且无完整编码精确命中）
    cld_code_lookup = {it.crate_id: it.coldbox_code.lower() for it in cld_zone_pool}
    cld_exact_ids = {
        h.crate_id
        for h in cld_hits
        if CLD_EVIDENCE_CODE in h.cld_evidence
        and any(cld_code_lookup.get(h.crate_id) == f for f in h.cld_code_fragments)
    }
    cld_ambig_frag = bool(cld_fragments) and len(set(cld_code_ids)) > 1 and not cld_exact_ids
    # 歧义判定 2：正文文本无命中时，标签独立命中多个箱型
    cld_ambig_tag = (not cld_body_text_ids) and len(set(cld_tag_ids)) > 1
    cld_ambiguous = cld_ambig_frag or cld_ambig_tag

    # 冲突判定：正文文本与编号片段各自唯一指向不同箱型（编号片段须确实命中合规箱），防止排序失真发错箱
    cld_conflict = (
        bool(cld_fragments)
        and len(set(cld_pure_body_ids)) == 1
        and len(set(cld_code_ids)) == 1
        and set(cld_pure_body_ids) != set(cld_code_ids)
    )

    cld_hold = cld_ambiguous or cld_conflict
    cld_hold_reason = ""
    if cld_conflict:
        # 正文与编号各指一个确定箱型属于硬性冲突，优先于片段前缀歧义提示
        cld_hold_reason = "CLD_BODY_CODE_TARGET_CONFLICT"
        cld_trc.append("cld:body_code_target_conflict")
    elif cld_ambig_frag:
        cld_hold_reason = "CLD_CODE_FRAGMENT_AMBIGUOUS"
        cld_trc.append("cld:code_fragment_ambiguous")
    elif cld_ambig_tag:
        cld_hold_reason = "CLD_TAG_STANDALONE_AMBIGUOUS"
        cld_trc.append("cld:tag_standalone_ambiguous")
    if cld_hold:
        cld_status = "CLD_HOLD_PENDING_FULL_CODE"
        cld_decision = CLD_ISSUE_HOLD
        cld_tier_used = 1
    else:
        cld_status = "CLD_RELAXED_OK" if any(h.cld_tier > 0 for h in cld_hits) else "CLD_OK"
        cld_decision = CLD_ISSUE_DIRECT
        cld_tier_used = max((h.cld_tier for h in cld_hits), default=0)

    return ColdCrateRecallResult(
        cld_status=cld_status,
        cld_tier_used=cld_tier_used,
        cld_trace=tuple(cld_trc),
        cld_hits=tuple(cld_hits),
        cld_code_fragments=cld_fragments,
        cld_ambiguous=cld_ambiguous,
        cld_conflict=cld_conflict,
        cld_hold_reason=cld_hold_reason,
        cld_issue_decision=cld_decision,
        cld_hold_candidate_ids=tuple(h.crate_id for h in cld_hits) if cld_hold else (),
    )
