import sqlite3
from typing import Any, Dict, List, Optional, Sequence

from coldhaul.chain_query.contracts import ColdCrateParsedQuery, ColdCrateTermRule
from coldhaul.chain_query.cold_intent import (
    cld_build_equivalence_classes,
    cld_detect_rule_overlaps,
    cld_merge_dialog_context,
    cld_rewrite_with_spans,
    cld_select_best_rules,
)


class ColdCrateLexiconService:
    def __init__(self, cld_conn: sqlite3.Connection) -> None:
        self._cld_conn = cld_conn

    def current_cld_lex_gen(self) -> int:
        cld_row = self._cld_conn.execute(
            "SELECT cld_generation FROM cld_edition_ledger WHERE cld_domain_slot = ?",
            ("lexicon",),
        ).fetchone()
        return int(cld_row[0]) if cld_row else 1

    def list_cld_rules(self) -> List[ColdCrateTermRule]:
        cld_rows = self._cld_conn.execute(
            "SELECT cld_rule_id, cld_alias_src, cld_canon_dst, cld_rule_prio, cld_equiv_grp, cld_eff_start, cld_eff_end "
            "FROM cld_lexicon_rules ORDER BY cld_rule_prio DESC, cld_rule_id ASC"
        ).fetchall()
        return [
            ColdCrateTermRule(
                cld_rule_id=r[0],
                cld_alias_src=r[1],
                cld_canon_dst=r[2],
                cld_rule_prio=int(r[3]),
                cld_equiv_grp=r[4],
                cld_eff_start=r[5],
                cld_eff_end=r[6],
            )
            for r in cld_rows
        ]

    def upsert_cld_rule(self, cld_payload: Dict[str, Any], cld_at: str) -> Dict[str, Any]:
        cld_rid = str(cld_payload.get("rule_id", "")).strip()
        cld_src = str(cld_payload.get("source", cld_payload.get("source_phrase", ""))).strip()
        cld_dst = str(cld_payload.get("canonical", cld_payload.get("canonical_phrase", ""))).strip()
        if not cld_rid or not cld_src or not cld_dst:
            raise ValueError("CLD_INVALID_LEXICON_RULE")
        cld_prio = int(cld_payload.get("priority", 10))
        cld_grp = str(cld_payload.get("equiv_group", "")).strip()
        cld_es = str(cld_payload.get("eff_start", "2026-01-01T00:00:00Z")).strip()
        cld_ee = str(cld_payload.get("eff_end", "2027-01-01T00:00:00Z")).strip()
        if cld_ee <= cld_es:
            raise ValueError("CLD_INVALID_EFFECTIVE_WINDOW")
        with self._cld_conn:
            self._cld_conn.execute(
                "INSERT INTO cld_lexicon_rules "
                "(cld_rule_id, cld_alias_src, cld_canon_dst, cld_rule_prio, cld_equiv_grp, cld_eff_start, cld_eff_end) "
                "VALUES (?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(cld_rule_id) DO UPDATE SET "
                "cld_alias_src=excluded.cld_alias_src, cld_canon_dst=excluded.cld_canon_dst, "
                "cld_rule_prio=excluded.cld_rule_prio, cld_equiv_grp=excluded.cld_equiv_grp, "
                "cld_eff_start=excluded.cld_eff_start, cld_eff_end=excluded.cld_eff_end",
                (cld_rid, cld_src, cld_dst, cld_prio, cld_grp, cld_es, cld_ee),
            )
            self._cld_conn.execute(
                "UPDATE cld_edition_ledger SET cld_generation = cld_generation + 1, cld_updated_at = ? WHERE cld_domain_slot = ?",
                (cld_at, "lexicon"),
            )
        cld_gen = self.current_cld_lex_gen()
        cld_ovs = cld_detect_rule_overlaps(self.list_cld_rules())
        return {
            "rule_id": cld_rid,
            "lexicon_generation": cld_gen,
            "overlap_count": len(cld_ovs),
            "overlaps": [o.serialize_cld_overlap() for o in cld_ovs],
        }

    def parse_cld_request(
        self,
        coldbox_query: str,
        cld_at: str,
        cld_history: Optional[Sequence[str]] = None,
    ) -> ColdCrateParsedQuery:
        cld_rules = self.list_cld_rules()
        cld_amap = cld_select_best_rules(cld_rules, cld_at)
        cld_ntxt, cld_rtxt, cld_sp, cld_exp = cld_rewrite_with_spans(coldbox_query, cld_amap)
        cld_carry = cld_merge_dialog_context(cld_exp, list(cld_history or ()))
        for cld_ct in cld_carry:
            if cld_ct not in cld_exp:
                cld_exp.append(cld_ct)
        cld_eq = cld_build_equivalence_classes(cld_rules)
        cld_ovs = cld_detect_rule_overlaps(cld_rules)
        return ColdCrateParsedQuery(
            coldbox_query=coldbox_query,
            cld_norm_query=cld_ntxt,
            cld_rewritten_query=cld_rtxt,
            cld_lex_gen=self.current_cld_lex_gen(),
            cld_spans=tuple(cld_sp),
            cld_terms=tuple(cld_exp),
            cld_equiv_map=cld_eq,
            cld_overlaps=tuple(cld_ovs),
            cld_carryover=cld_carry,
        )
