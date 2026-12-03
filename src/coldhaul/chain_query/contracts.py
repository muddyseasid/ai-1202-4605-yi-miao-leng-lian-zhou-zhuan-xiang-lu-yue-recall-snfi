from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class ColdCrateTermRule:
    cld_rule_id: str
    cld_alias_src: str
    cld_canon_dst: str
    cld_rule_prio: int
    cld_equiv_grp: str
    cld_eff_start: str
    cld_eff_end: str

    def serialize_cld_rule(self) -> Dict[str, Any]:
        return {
            "rule_id": self.cld_rule_id,
            "source_phrase": self.cld_alias_src,
            "canonical_phrase": self.cld_canon_dst,
            "priority": self.cld_rule_prio,
            "equiv_group": self.cld_equiv_grp,
            "eff_start": self.cld_eff_start,
            "eff_end": self.cld_eff_end,
        }


@dataclass(frozen=True)
class ColdCrateTokenSpan:
    cld_surface: str
    cld_normalized: str
    cld_orig_start: int
    cld_orig_end: int
    cld_rewritten: str
    cld_rule_id: str = ""

    def serialize_cld_span(self) -> Dict[str, Any]:
        return {
            "surface": self.cld_surface,
            "normalized": self.cld_normalized,
            "orig_start": self.cld_orig_start,
            "orig_end": self.cld_orig_end,
            "rewritten": self.cld_rewritten,
            "rule_id": self.cld_rule_id,
        }


@dataclass(frozen=True)
class ColdCrateOverlapWarning:
    cld_alias_src: str
    cld_first_rule: str
    cld_second_rule: str
    cld_ov_start: str
    cld_ov_end: str

    def serialize_cld_overlap(self) -> Dict[str, Any]:
        return {
            "source_phrase": self.cld_alias_src,
            "first_rule_id": self.cld_first_rule,
            "second_rule_id": self.cld_second_rule,
            "overlap_start": self.cld_ov_start,
            "overlap_end": self.cld_ov_end,
        }


@dataclass(frozen=True)
class ColdCrateParsedQuery:
    coldbox_query: str
    cld_norm_query: str
    cld_rewritten_query: str
    cld_lex_gen: int
    cld_spans: Tuple[ColdCrateTokenSpan, ...] = field(default_factory=tuple)
    cld_terms: Tuple[str, ...] = field(default_factory=tuple)
    cld_equiv_map: Dict[str, Tuple[str, ...]] = field(default_factory=dict)
    cld_overlaps: Tuple[ColdCrateOverlapWarning, ...] = field(default_factory=tuple)
    cld_carryover: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_cld_query(self) -> Dict[str, Any]:
        return {
            "raw_text": self.coldbox_query,
            "normalized_text": self.cld_norm_query,
            "rewritten_text": self.cld_rewritten_query,
            "lexicon_generation": self.cld_lex_gen,
            "spans": [sp.serialize_cld_span() for sp in self.cld_spans],
            "expanded_terms": list(self.cld_terms),
            "equivalence_classes": {k: list(v) for k, v in self.cld_equiv_map.items()},
            "overlaps": [ow.serialize_cld_overlap() for ow in self.cld_overlaps],
            "context_carryover": list(self.cld_carryover),
        }
