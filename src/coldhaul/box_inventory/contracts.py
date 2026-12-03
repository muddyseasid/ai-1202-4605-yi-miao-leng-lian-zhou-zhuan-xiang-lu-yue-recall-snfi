from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class ColdCrateCatalogItem:
    crate_id: str
    coldbox_title: str
    temp_band: str
    coldbox_code: str
    cld_tags: Tuple[str, ...]
    holdover_hours: float
    cld_base_score: float
    coldbox_exp_pos: int
    coldbox_is_new: bool
    cld_win_start: str
    cld_win_end: str
    cld_meta: Dict[str, Any] = field(default_factory=dict)

    def serialize_cld_item(self) -> Dict[str, Any]:
        return {
            "crate_id": self.crate_id,
            "title": self.coldbox_title,
            "temp_band": self.temp_band,
            "spec_code": self.coldbox_code,
            "tags": list(self.cld_tags),
            "holdover_hours": self.holdover_hours,
            "cld_base_score": self.cld_base_score,
            "exposure_pos": self.coldbox_exp_pos,
            "is_new": self.coldbox_is_new,
            "window_start": self.cld_win_start,
            "window_end": self.cld_win_end,
            "extra_meta": dict(self.cld_meta),
        }


@dataclass(frozen=True)
class ColdCrateRejectedRow:
    cld_row_idx: int
    cld_cand_id: str
    cld_block_reason: str
    cld_detail: str

    def serialize_cld_rejected(self) -> Dict[str, Any]:
        return {
            "row_index": self.cld_row_idx,
            "candidate_id": self.cld_cand_id,
            "reason_code": self.cld_block_reason,
            "detail": self.cld_detail,
        }


@dataclass(frozen=True)
class ColdCrateStageSummary:
    cld_batch_id: str
    cld_accepted_n: int
    cld_rejected_rows: Tuple[ColdCrateRejectedRow, ...]

    def serialize_cld_stage(self) -> Dict[str, Any]:
        return {
            "batch_id": self.cld_batch_id,
            "accepted_count": self.cld_accepted_n,
            "rejected": [r.serialize_cld_rejected() for r in self.cld_rejected_rows],
        }


@dataclass(frozen=True)
class ColdCrateEditionRecord:
    cld_generation: int
    cld_item_n: int
    cld_source_action: str
    cld_pub_at: str

    def serialize_cld_edition(self) -> Dict[str, Any]:
        return {
            "generation": self.cld_generation,
            "item_count": self.cld_item_n,
            "source_action": self.cld_source_action,
            "published_at": self.cld_pub_at,
        }
