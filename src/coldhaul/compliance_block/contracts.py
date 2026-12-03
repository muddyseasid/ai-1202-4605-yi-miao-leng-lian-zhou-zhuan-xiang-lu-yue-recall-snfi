from dataclasses import dataclass, field
from typing import Any, Dict, Tuple


@dataclass(frozen=True)
class ColdCrateRestrictionRule:
    crate_id: str
    cld_block_reason: str
    cld_win_start: str
    cld_win_end: str
    cld_is_blocked: bool

    def serialize_cld_restriction(self) -> Dict[str, Any]:
        return {
            "crate_id": self.crate_id,
            "reason_code": self.cld_block_reason,
            "win_start": self.cld_win_start,
            "win_end": self.cld_win_end,
            "suspended": self.cld_is_blocked,
        }


@dataclass(frozen=True)
class ColdCrateAccessGrant:
    cld_user_id: str
    cld_tenant: str
    cld_role: str
    cld_win_start: str
    cld_win_end: str
    cld_revoked: bool

    def serialize_cld_grant(self) -> Dict[str, Any]:
        return {
            "user_id": self.cld_user_id,
            "tenant": self.cld_tenant,
            "role": self.cld_role,
            "win_start": self.cld_win_start,
            "win_end": self.cld_win_end,
            "revoked": self.cld_revoked,
        }


@dataclass(frozen=True)
class ColdCrateGateDecision:
    crate_id: str
    cld_allowed: bool
    cld_block_reason: str

    def serialize_cld_decision(self) -> Dict[str, Any]:
        return {
            "crate_id": self.crate_id,
            "allowed": self.cld_allowed,
            "reason_code": self.cld_block_reason,
        }


@dataclass(frozen=True)
class ColdCrateVisibilitySnapshot:
    cld_rest_gen: int
    cld_visible_ids: Tuple[str, ...] = field(default_factory=tuple)
    cld_blocked: Tuple[ColdCrateGateDecision, ...] = field(default_factory=tuple)
    cld_all_masked: bool = False
    cld_mask_reason: str = ""

    def serialize_cld_visibility(self) -> Dict[str, Any]:
        return {
            "restriction_generation": self.cld_rest_gen,
            "visible_ids": list(self.cld_visible_ids),
            "blocked": [b.serialize_cld_decision() for b in self.cld_blocked],
            "all_masked": self.cld_all_masked,
            "mask_reason": self.cld_mask_reason,
        }
