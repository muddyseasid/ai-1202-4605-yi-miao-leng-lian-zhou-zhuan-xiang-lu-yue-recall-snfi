import re
import unicodedata
from typing import Dict, List, Sequence, Tuple

from coldhaul.chain_query.contracts import (
    ColdCrateOverlapWarning,
    ColdCrateTermRule,
    ColdCrateTokenSpan,
)

_CLD_TOKEN_RE = re.compile(r"[0-9a-zA-Z\u4e00-\u9fff][0-9a-zA-Z\u4e00-\u9fff._/-]*")


def cld_project_nfkc_offsets(coldbox_query: str) -> Tuple[List[Tuple[int, int]], str, List[str]]:
    cld_spans: List[Tuple[int, int]] = []
    cld_chars: List[str] = []
    cld_pos = 0
    cld_len = len(coldbox_query)
    while cld_pos < cld_len:
        cld_end = cld_pos + 1
        while cld_end < cld_len and unicodedata.combining(coldbox_query[cld_end]):
            cld_end += 1
        cld_cluster = coldbox_query[cld_pos:cld_end]
        cld_nfkc = unicodedata.normalize("NFKC", cld_cluster)
        cld_bare = "".join(ch for ch in cld_nfkc if not unicodedata.combining(ch))
        cld_low = cld_bare.lower()
        for cld_ch in cld_low:
            cld_chars.append(cld_ch)
            cld_spans.append((cld_pos, cld_end))
        cld_pos = cld_end
    return cld_spans, "".join(cld_chars), cld_chars


def cld_detect_rule_overlaps(cld_rules: Sequence[ColdCrateTermRule]) -> List[ColdCrateOverlapWarning]:
    cld_grouped: Dict[str, List[ColdCrateTermRule]] = {}
    for cld_rule in cld_rules:
        _, cld_k, _ = cld_project_nfkc_offsets(cld_rule.cld_alias_src)
        cld_grouped.setdefault(cld_k.strip(), []).append(cld_rule)
    cld_warns: List[ColdCrateOverlapWarning] = []
    for cld_src in sorted(cld_grouped):
        cld_ord = sorted(cld_grouped[cld_src], key=lambda r: (r.cld_eff_start, r.cld_eff_end, r.cld_rule_id))
        for cld_i in range(len(cld_ord)):
            cld_l = cld_ord[cld_i]
            for cld_j in range(cld_i + 1, len(cld_ord)):
                cld_r = cld_ord[cld_j]
                if cld_r.cld_eff_start < cld_l.cld_eff_end and cld_l.cld_eff_start < cld_r.cld_eff_end:
                    if cld_l.cld_canon_dst != cld_r.cld_canon_dst:
                        cld_warns.append(
                            ColdCrateOverlapWarning(
                                cld_alias_src=cld_src,
                                cld_first_rule=cld_l.cld_rule_id,
                                cld_second_rule=cld_r.cld_rule_id,
                                cld_ov_start=max(cld_l.cld_eff_start, cld_r.cld_eff_start),
                                cld_ov_end=min(cld_l.cld_eff_end, cld_r.cld_eff_end),
                            )
                        )
    return cld_warns


def cld_build_equivalence_classes(cld_rules: Sequence[ColdCrateTermRule]) -> Dict[str, Tuple[str, ...]]:
    cld_parent: Dict[str, str] = {}

    def cld_find(cld_node: str) -> str:
        while cld_parent[cld_node] != cld_node:
            cld_parent[cld_node] = cld_parent[cld_parent[cld_node]]
            cld_node = cld_parent[cld_node]
        return cld_node

    def cld_unite(cld_a: str, cld_b: str) -> None:
        cld_parent.setdefault(cld_a, cld_a)
        cld_parent.setdefault(cld_b, cld_b)
        cld_ra, cld_rb = cld_find(cld_a), cld_find(cld_b)
        if cld_ra != cld_rb:
            if cld_ra < cld_rb:
                cld_parent[cld_rb] = cld_ra
            else:
                cld_parent[cld_ra] = cld_rb

    for cld_rule in sorted(cld_rules, key=lambda r: r.cld_rule_id):
        _, cld_sn, _ = cld_project_nfkc_offsets(cld_rule.cld_alias_src)
        _, cld_cn, _ = cld_project_nfkc_offsets(cld_rule.cld_canon_dst)
        cld_sc, cld_cc = cld_sn.strip(), cld_cn.strip()
        if cld_sc and cld_cc:
            cld_unite(cld_sc, cld_cc)
            if cld_rule.cld_equiv_grp:
                cld_unite(cld_rule.cld_equiv_grp.lower(), cld_cc)

    cld_buckets: Dict[str, List[str]] = {}
    for cld_node in sorted(cld_parent):
        cld_buckets.setdefault(cld_find(cld_node), []).append(cld_node)
    cld_classes: Dict[str, Tuple[str, ...]] = {}
    for cld_members in cld_buckets.values():
        cld_sorted_m = tuple(sorted(set(cld_members)))
        cld_classes[cld_sorted_m[0]] = cld_sorted_m
    return cld_classes


def cld_select_best_rules(cld_rules: Sequence[ColdCrateTermRule], cld_at: str) -> Dict[str, ColdCrateTermRule]:
    cld_active: Dict[str, List[ColdCrateTermRule]] = {}
    for cld_rule in cld_rules:
        if cld_rule.cld_eff_start <= cld_at < cld_rule.cld_eff_end:
            _, cld_ns, _ = cld_project_nfkc_offsets(cld_rule.cld_alias_src)
            cld_key = cld_ns.strip()
            if cld_key:
                cld_active.setdefault(cld_key, []).append(cld_rule)
    cld_chosen: Dict[str, ColdCrateTermRule] = {}
    for cld_key, cld_cands in cld_active.items():
        cld_ranked = sorted(cld_cands, key=lambda r: (-r.cld_rule_prio, r.cld_rule_id))
        cld_chosen[cld_key] = cld_ranked[0]
    return cld_chosen


def cld_rewrite_with_spans(
    coldbox_query: str,
    cld_active_map: Dict[str, ColdCrateTermRule],
) -> Tuple[str, str, List[ColdCrateTokenSpan], List[str]]:
    cld_cspans, cld_norm_txt, _ = cld_project_nfkc_offsets(coldbox_query)
    cld_tok_spans: List[ColdCrateTokenSpan] = []
    cld_parts: List[str] = []
    cld_exp: List[str] = []
    cld_seen = set()

    for cld_m in _CLD_TOKEN_RE.finditer(cld_norm_txt):
        cld_ns, cld_ne = cld_m.start(), cld_m.end()
        if cld_ns >= len(cld_cspans) or cld_ne - 1 >= len(cld_cspans):
            continue
        cld_os = cld_cspans[cld_ns][0]
        cld_oe = cld_cspans[cld_ne - 1][1]
        cld_surf = coldbox_query[cld_os:cld_oe]
        cld_tn = cld_m.group(0)
        cld_hit_rule = cld_active_map.get(cld_tn)
        if cld_hit_rule is None:
            for cld_sk in sorted(cld_active_map, key=lambda k: (-len(k), k)):
                if cld_sk in cld_tn:
                    cld_hit_rule = cld_active_map[cld_sk]
                    break
        if cld_hit_rule is not None:
            _, cld_cn, _ = cld_project_nfkc_offsets(cld_hit_rule.cld_canon_dst)
            cld_rw = cld_cn.strip()
            cld_rid = cld_hit_rule.cld_rule_id
        else:
            cld_rw = cld_tn
            cld_rid = ""
        cld_tok_spans.append(
            ColdCrateTokenSpan(
                cld_surface=cld_surf,
                cld_normalized=cld_tn,
                cld_orig_start=cld_os,
                cld_orig_end=cld_oe,
                cld_rewritten=cld_rw,
                cld_rule_id=cld_rid,
            )
        )
        cld_parts.append(cld_rw)
        for cld_w in cld_rw.split():
            if cld_w and cld_w not in cld_seen:
                cld_seen.add(cld_w)
                cld_exp.append(cld_w)
        if cld_tn and cld_tn not in cld_seen:
            cld_seen.add(cld_tn)
            cld_exp.append(cld_tn)

    return cld_norm_txt, " ".join(cld_parts), cld_tok_spans, cld_exp


def cld_merge_dialog_context(cld_cur_terms: List[str], cld_history: List[str]) -> Tuple[str, ...]:
    cld_extra: List[str] = []
    for cld_hint in cld_history[:2]:
        cld_clean = cld_hint.strip()
        if cld_clean and cld_clean not in cld_cur_terms:
            cld_extra.append(cld_clean)
    return tuple(cld_extra)

