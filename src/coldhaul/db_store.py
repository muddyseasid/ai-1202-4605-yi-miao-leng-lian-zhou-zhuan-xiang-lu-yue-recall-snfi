"""疫苗冷链周转箱履约召回 SQLite WAL 持久化存储层。"""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path
from typing import Dict, Optional, Tuple

DEFAULT_CLD_DB_REL = Path("data/coldhaul_ledger.sqlite3")
CLD_EDITION_SLOTS: Tuple[str, ...] = ("lexicon", "catalog", "restriction", "telemetry")


def resolve_cld_db_path(explicit_path: Optional[str] = None) -> Path:
    """按参数与环境变量 COLDHAUL_DB_PATH 解析 SQLite 数据库文件路径。"""
    raw_path = explicit_path or os.environ.get("COLDHAUL_DB_PATH", "").strip()
    if raw_path:
        return Path(raw_path).expanduser()
    return DEFAULT_CLD_DB_REL


def _build_cld_schema_statements() -> Tuple[str, ...]:
    """构造疫苗冷链周转箱履约召回所需的 9 张业务与版本台账表 DDL。"""
    return (
        """
        CREATE TABLE IF NOT EXISTS cld_edition_ledger (
            cld_domain_slot TEXT PRIMARY KEY,
            cld_generation INTEGER NOT NULL,
            cld_updated_at TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_lexicon_rules (
            cld_rule_id TEXT PRIMARY KEY,
            cld_alias_src TEXT NOT NULL,
            cld_canon_dst TEXT NOT NULL,
            cld_rule_prio INTEGER NOT NULL,
            cld_equiv_grp TEXT NOT NULL,
            cld_eff_start TEXT NOT NULL,
            cld_eff_end TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_active_coldboxes (
            crate_id TEXT PRIMARY KEY,
            coldbox_title TEXT NOT NULL,
            temp_band TEXT NOT NULL,
            coldbox_code TEXT NOT NULL,
            coldbox_tags_json TEXT NOT NULL,
            holdover_hours REAL NOT NULL,
            cld_base_score REAL NOT NULL,
            coldbox_exp_pos INTEGER NOT NULL,
            coldbox_is_new INTEGER NOT NULL,
            cld_win_start TEXT NOT NULL,
            cld_win_end TEXT NOT NULL,
            coldbox_meta_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_staged_coldboxes (
            cld_batch_id TEXT NOT NULL,
            crate_id TEXT NOT NULL,
            cld_snapshot_json TEXT NOT NULL,
            cld_updated_at TEXT NOT NULL,
            PRIMARY KEY (cld_batch_id, crate_id)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_catalog_snapshots (
            cld_generation INTEGER PRIMARY KEY,
            cld_source_action TEXT NOT NULL,
            cld_updated_at TEXT NOT NULL,
            cld_snapshot_json TEXT NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_restriction_rules (
            crate_id TEXT NOT NULL,
            cld_block_reason TEXT NOT NULL,
            cld_win_start TEXT NOT NULL,
            cld_win_end TEXT NOT NULL,
            cld_is_blocked INTEGER NOT NULL,
            PRIMARY KEY (crate_id, cld_win_start)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_telemetry_feed (
            crate_id TEXT NOT NULL,
            cld_obs_val REAL NOT NULL,
            cld_obs_unit TEXT NOT NULL,
            cld_schema_ver TEXT NOT NULL,
            cld_sampled_at TEXT NOT NULL,
            cld_arrived_at TEXT NOT NULL,
            cld_exp_arm TEXT NOT NULL,
            cld_arm_impr INTEGER NOT NULL,
            cld_arm_fail INTEGER NOT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_issued_receipts (
            cld_receipt_id TEXT PRIMARY KEY,
            cld_issued_at TEXT NOT NULL,
            cld_query_text TEXT NOT NULL,
            cld_outcome_code TEXT NOT NULL,
            cld_editions_json TEXT NOT NULL,
            cld_edition_digest TEXT NOT NULL,
            cld_result_ids_json TEXT NOT NULL,
            cld_feedback_cnt INTEGER NOT NULL DEFAULT 0,
            cld_issuance_held INTEGER NOT NULL DEFAULT 0,
            cld_hold_reason TEXT NOT NULL DEFAULT ''
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS cld_runtime_state (
            cld_state_key TEXT PRIMARY KEY,
            cld_state_json TEXT NOT NULL,
            cld_updated_at TEXT NOT NULL
        )
        """,
        "CREATE INDEX IF NOT EXISTS idx_cld_tel_item ON cld_telemetry_feed (crate_id, cld_sampled_at)",
        "CREATE INDEX IF NOT EXISTS idx_cld_rest_item ON cld_restriction_rules (crate_id, cld_is_blocked)",
    )


class ColdChainLedger:
    """管理疫苗冷链周转箱履约召回的 SQLite WAL 连接、表结构初始化与状态统计。"""

    def __init__(self, db_path: Path) -> None:
        self.cld_db_path = Path(db_path)
        self.cld_db_path.parent.mkdir(parents=True, exist_ok=True)
        self._cld_conn: sqlite3.Connection = sqlite3.connect(
            str(self.cld_db_path),
            check_same_thread=False,
            timeout=15.0,
        )
        self._cld_conn.execute("PRAGMA journal_mode=WAL")
        self._cld_conn.execute("PRAGMA synchronous=NORMAL")
        self._cld_conn.execute("PRAGMA foreign_keys=ON")
        self._cld_conn.execute("PRAGMA busy_timeout=5000")
        self.initialize_cld_schema()

    @property
    def connection(self) -> sqlite3.Connection:
        return self._cld_conn

    def initialize_cld_schema(self, init_at: str = "2026-12-01T00:00:00Z") -> None:
        with self._cld_conn:
            for ddl_sql in _build_cld_schema_statements():
                self._cld_conn.execute(ddl_sql)
            self._cld_migrate_receipt_hold_columns()
            for slot_name in CLD_EDITION_SLOTS:
                self._cld_conn.execute(
                    "INSERT OR IGNORE INTO cld_edition_ledger (cld_domain_slot, cld_generation, cld_updated_at) VALUES (?, ?, ?)",
                    (slot_name, 1, init_at),
                )

    def _cld_migrate_receipt_hold_columns(self) -> None:
        """对历史库幂等补齐回执暂缓签发列（CREATE TABLE IF NOT EXISTS 不会改既有表结构）。"""
        cld_cols = {row[1] for row in self._cld_conn.execute("PRAGMA table_info(cld_issued_receipts)").fetchall()}
        if "cld_issuance_held" not in cld_cols:
            self._cld_conn.execute(
                "ALTER TABLE cld_issued_receipts ADD COLUMN cld_issuance_held INTEGER NOT NULL DEFAULT 0"
            )
        if "cld_hold_reason" not in cld_cols:
            self._cld_conn.execute(
                "ALTER TABLE cld_issued_receipts ADD COLUMN cld_hold_reason TEXT NOT NULL DEFAULT ''"
            )

    def fetch_cld_counts(self) -> Dict[str, int]:
        """返回关键表当前记录数，用于健康检查与运维巡检。"""
        table_map = {
            "lexicon_rules": "cld_lexicon_rules",
            "coldboxes": "cld_active_coldboxes",
            "staged_rows": "cld_staged_coldboxes",
            "snapshots": "cld_catalog_snapshots",
            "restrictions": "cld_restriction_rules",
            "telemetry_points": "cld_telemetry_feed",
            "receipts": "cld_issued_receipts",
        }
        counts: Dict[str, int] = {}
        for label, tbl_name in table_map.items():
            row = self._cld_conn.execute(f"SELECT COUNT(1) FROM {tbl_name}").fetchone()
            counts[label] = int(row[0]) if row else 0
        return counts

    def read_cld_journal_mode(self) -> str:
        row = self._cld_conn.execute("PRAGMA journal_mode").fetchone()
        return str(row[0]).lower() if row else "unknown"

    def close(self) -> None:
        if self._cld_conn is not None:
            self._cld_conn.close()
