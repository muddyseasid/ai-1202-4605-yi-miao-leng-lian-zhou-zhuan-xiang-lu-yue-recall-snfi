from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class ColdCrateRankedEntry:
    crate_id: str
    coldbox_title: str
    temp_band: str
    cld_score: float
    cld_prob: float
    cld_sig_val: float
    cld_sig_src: str
    cld_fb_reason: str
    cld_dec_reason: str
    cld_ood: bool = False
    cld_exp_arm: str = ""
    cld_quote: str = ""
    cld_qstart: int = -1
    cld_qend: int = -1
    cld_members: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_cld_entry(self) -> Dict[str, Any]:
        cld_out: Dict[str, Any] = {
            "crate_id": self.crate_id,
            "title": self.coldbox_title,
            "temp_band": self.temp_band,
            "final_score": round(self.cld_score, 6),
            "calibrated_prob": round(self.cld_prob, 6),
            "signal": {
                "value": round(self.cld_sig_val, 6),
                "unit": "hr",
                "source": self.cld_sig_src,
                "fallback_reason": self.cld_fb_reason,
            },
            "decision_reason": self.cld_dec_reason,
            "ood_rejected": self.cld_ood,
        }
        if self.cld_exp_arm:
            cld_out["assigned_arm"] = self.cld_exp_arm
        if self.cld_quote:
            cld_out["citation"] = {
                "quote": self.cld_quote,
                "start": self.cld_qstart,
                "end": self.cld_qend,
            }
        if self.cld_members:
            cld_out["cluster_members"] = list(self.cld_members)
        return cld_out


@dataclass(frozen=True)
class ColdCrateRankingPlan:
    cld_outcome_code: str
    cld_entries: Tuple[ColdCrateRankedEntry, ...] = field(default_factory=tuple)
    cld_quotas: Dict[str, int] = field(default_factory=dict)
    cld_exp_arm: str = ""
    cld_tripped: bool = False
    cld_trip_msg: str = ""
    cld_answer: str = ""
    cld_issuance_held: bool = False
    cld_hold_reason: str = ""
    cld_hold_candidate_ids: Tuple[str, ...] = field(default_factory=tuple)

    def serialize_cld_plan(self) -> Dict[str, Any]:
        return {
            "outcome_code": self.cld_outcome_code,
            "fulfillable_boxes": [e.serialize_cld_entry() for e in self.cld_entries],
            "quota_allocation": dict(self.cld_quotas),
            "experiment_arm": self.cld_exp_arm,
            "breaker_tripped": self.cld_tripped,
            "breaker_reason": self.cld_trip_msg,
            "grounded_answer": self.cld_answer,
            "issuance_held": self.cld_issuance_held,
            "hold_reason": self.cld_hold_reason,
            "hold_candidate_ids": list(self.cld_hold_candidate_ids),
        }
