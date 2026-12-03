from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class ColdCrateEditionVector:
    cld_lex_g: int
    cld_cat_g: int
    cld_res_g: int
    cld_tel_g: int

    def serialize_cld_editions(self) -> Dict[str, int]:
        return {
            "lexicon": self.cld_lex_g,
            "catalog": self.cld_cat_g,
            "restriction": self.cld_res_g,
            "telemetry": self.cld_tel_g,
        }


@dataclass(frozen=True)
class WaybillVoucher:
    cld_receipt_id: str
    cld_issued_at: str
    cld_query_text: str
    cld_outcome_code: str
    cld_editions: ColdCrateEditionVector
    cld_edition_digest: str
    cld_item_ids: Tuple[str, ...] = field(default_factory=tuple)
    cld_feedback_cnt: int = 0
    cld_issuance_held: bool = False
    cld_hold_reason: str = ""

    def serialize_cld_receipt(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.cld_receipt_id,
            "issued_at": self.cld_issued_at,
            "query_text": self.cld_query_text,
            "outcome_code": self.cld_outcome_code,
            "editions": self.cld_editions.serialize_cld_editions(),
            "edition_digest": self.cld_edition_digest,
            "item_ids": list(self.cld_item_ids),
            "feedback_count": self.cld_feedback_cnt,
            "issuance_held": self.cld_issuance_held,
            "hold_reason": self.cld_hold_reason,
        }


@dataclass(frozen=True)
class ColdCrateReceiptCheck:
    cld_receipt_id: str
    cld_valid: bool
    cld_block_reason: str
    cld_mismatched: Tuple[str, ...] = field(default_factory=tuple)
    cld_bound_ed: Dict[str, int] = field(default_factory=dict)
    cld_live_ed: Dict[str, int] = field(default_factory=dict)
    cld_issuance_held: bool = False
    cld_hold_reason: str = ""

    def serialize_cld_check(self) -> Dict[str, Any]:
        return {
            "receipt_id": self.cld_receipt_id,
            "valid": self.cld_valid,
            "reason_code": self.cld_block_reason,
            "mismatched_slots": list(self.cld_mismatched),
            "bound_editions": dict(self.cld_bound_ed),
            "live_editions": dict(self.cld_live_ed),
            "issuance_held": self.cld_issuance_held,
            "hold_reason": self.cld_hold_reason,
        }
