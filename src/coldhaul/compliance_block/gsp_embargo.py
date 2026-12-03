from typing import Dict, List, Optional, Sequence, Tuple

from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.compliance_block.contracts import (
    ColdCrateAccessGrant,
    ColdCrateGateDecision,
    ColdCrateRestrictionRule,
)


def cld_in_half_open(cld_at: str, cld_start: str, cld_end: str) -> bool:
    return cld_start <= cld_at < cld_end


def cld_verify_user_acl(
    crate_unit: ColdCrateCatalogItem,
    cld_grant: Optional[ColdCrateAccessGrant],
    cld_at: str,
) -> Optional[str]:
    if cld_grant is not None and cld_grant.cld_revoked:
        return "CLD_OPERATOR_SUSPENDED"
    return None


def cld_evaluate_visibility(
    crate_units: Sequence[ColdCrateCatalogItem],
    cld_rules: Sequence[ColdCrateRestrictionRule],
    cld_at: str,
    cld_grant: Optional[ColdCrateAccessGrant] = None,
) -> Tuple[List[str], List[ColdCrateGateDecision], bool, str]:
    cld_by_id: Dict[str, List[ColdCrateRestrictionRule]] = {}
    for cld_rule in cld_rules:
        cld_by_id.setdefault(cld_rule.crate_id, []).append(cld_rule)

    cld_vis: List[str] = []
    cld_blk: List[ColdCrateGateDecision] = []

    for crate_unit in sorted(crate_units, key=lambda x: x.crate_id):
        cld_irules = sorted(cld_by_id.get(crate_unit.crate_id, []), key=lambda r: (r.cld_win_start, r.cld_block_reason))
        cld_hit_reason: Optional[str] = None
        for cld_rule in cld_irules:
            if cld_rule.cld_is_blocked and cld_in_half_open(cld_at, cld_rule.cld_win_start, cld_rule.cld_win_end):
                cld_hit_reason = cld_rule.cld_block_reason
                break
        if cld_hit_reason is not None:
            cld_blk.append(ColdCrateGateDecision(crate_unit.crate_id, False, cld_hit_reason))
            continue

        if not cld_in_half_open(cld_at, crate_unit.cld_win_start, crate_unit.cld_win_end):
            cld_blk.append(ColdCrateGateDecision(crate_unit.crate_id, False, "CLD_OUTSIDE_EFFECTIVE_WINDOW"))
            continue

        cld_acl_err = cld_verify_user_acl(crate_unit, cld_grant, cld_at)
        if cld_acl_err is not None:
            cld_blk.append(ColdCrateGateDecision(crate_unit.crate_id, False, cld_acl_err))
            continue

        cld_vis.append(crate_unit.crate_id)

    if not crate_units:
        return [], cld_blk, False, "CLD_CORPUS_EMPTY"
    if not cld_vis:
        cld_top = cld_blk[0].cld_block_reason if cld_blk else "CLD_ALL_MASKED"
        return [], cld_blk, True, cld_top
    return cld_vis, cld_blk, False, ""
