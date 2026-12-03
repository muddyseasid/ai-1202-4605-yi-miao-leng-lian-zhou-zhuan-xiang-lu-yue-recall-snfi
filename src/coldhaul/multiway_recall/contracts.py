from dataclasses import dataclass, field
from typing import Any, Dict, Tuple

# 召回证据通道：正文倒排、编号片段、标签独立命中
CLD_EVIDENCE_BODY = "body_inverted"
CLD_EVIDENCE_CODE = "code_fragment"
CLD_EVIDENCE_TAG = "tag_standalone"

# 签发决策：可直接签发 / 暂缓签发（候选歧义）/ 拒答（无合规证据）
CLD_ISSUE_DIRECT = "CLD_ISSUE_DIRECT"
CLD_ISSUE_HOLD = "CLD_ISSUE_HOLD"
CLD_ISSUE_REFUSED = "CLD_ISSUE_REFUSED"


@dataclass(frozen=True)
class ColdCrateRecallHit:
    crate_id: str
    cld_bm25: float
    cld_sec_raw: float
    cld_rrf: float
    cld_ips: float
    cld_matched: Tuple[str, ...]
    cld_ch_note: str
    cld_tier: int = 0
    cld_evidence: Tuple[str, ...] = (CLD_EVIDENCE_BODY,)
    cld_code_fragments: Tuple[str, ...] = ()
    cld_tag_hits: Tuple[str, ...] = ()

    def serialize_cld_hit(self) -> Dict[str, Any]:
        return {
            "crate_id": self.crate_id,
            "bm25_raw": round(self.cld_bm25, 6),
            "secondary_raw": round(self.cld_sec_raw, 6),
            "rrf_score": round(self.cld_rrf, 6),
            "ips_weight": round(self.cld_ips, 6),
            "matched_terms": list(self.cld_matched),
            "channel_note": self.cld_ch_note,
            "relaxation_tier": self.cld_tier,
            "evidence_channels": list(self.cld_evidence),
            "matched_code_fragments": list(self.cld_code_fragments),
            "matched_tags": list(self.cld_tag_hits),
        }


@dataclass(frozen=True)
class ColdCrateRecallResult:
    cld_status: str
    cld_tier_used: int
    cld_trace: Tuple[str, ...] = field(default_factory=tuple)
    cld_hits: Tuple[ColdCrateRecallHit, ...] = field(default_factory=tuple)
    cld_code_fragments: Tuple[str, ...] = ()
    cld_ambiguous: bool = False
    cld_conflict: bool = False
    cld_hold_reason: str = ""
    cld_issue_decision: str = CLD_ISSUE_DIRECT
    cld_hold_candidate_ids: Tuple[str, ...] = ()

    def serialize_cld_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.cld_status,
            "relaxation_tier": self.cld_tier_used,
            "relaxation_trace": list(self.cld_trace),
            "hits": [h.serialize_cld_hit() for h in self.cld_hits],
            "code_fragments": list(self.cld_code_fragments),
            "ambiguous": self.cld_ambiguous,
            "evidence_conflict": self.cld_conflict,
            "hold_reason": self.cld_hold_reason,
            "issuance_decision": self.cld_issue_decision,
            "hold_candidate_ids": list(self.cld_hold_candidate_ids),
        }
