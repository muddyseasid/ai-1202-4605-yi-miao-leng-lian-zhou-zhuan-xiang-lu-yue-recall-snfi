from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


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
        }


@dataclass(frozen=True)
class ColdCrateRecallResult:
    cld_status: str
    cld_tier_used: int
    cld_trace: Tuple[str, ...] = field(default_factory=tuple)
    cld_hits: Tuple[ColdCrateRecallHit, ...] = field(default_factory=tuple)

    def serialize_cld_recall(self) -> Dict[str, Any]:
        return {
            "status_code": self.cld_status,
            "relaxation_tier": self.cld_tier_used,
            "relaxation_trace": list(self.cld_trace),
            "hits": [h.serialize_cld_hit() for h in self.cld_hits],
        }
