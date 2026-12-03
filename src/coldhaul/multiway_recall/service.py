from typing import Sequence

from coldhaul.chain_query.contracts import ColdCrateParsedQuery
from coldhaul.box_inventory.contracts import ColdCrateCatalogItem
from coldhaul.compliance_block.contracts import ColdCrateVisibilitySnapshot
from coldhaul.multiway_recall.contracts import ColdCrateRecallResult
from coldhaul.multiway_recall.rrf_fusion import cld_execute_recall


class ColdCrateRecallService:
    def retrieve_cld_candidates(
        self,
        cld_parsed: ColdCrateParsedQuery,
        crate_units: Sequence[ColdCrateCatalogItem],
        cld_vis: ColdCrateVisibilitySnapshot,
        cld_tzone: str = "",
        cld_bscale: float = 1.0,
        cld_sscale: float = 1.0,
    ) -> ColdCrateRecallResult:
        cld_vset = set(cld_vis.cld_visible_ids)
        cld_vitems = [it for it in crate_units if it.crate_id in cld_vset]
        return cld_execute_recall(
            cld_vis_items=cld_vitems,
            cld_qterms=cld_parsed.cld_terms,
            cld_tzone=cld_tzone,
            cld_all_masked=cld_vis.cld_all_masked,
            cld_mreason=cld_vis.cld_mask_reason,
            cld_bscale=cld_bscale,
            cld_sscale=cld_sscale,
        )
