"""端到端集成测试：覆盖 HTTP API、CLI 子命令、乐观锁、回滚、陈旧回执 409 与重启持久化。"""

from __future__ import annotations

import io
import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from typing import Any, Dict, Tuple

from coldhaul.cli import run_cld_cli
from coldhaul.db_store import ColdChainLedger
from coldhaul.http_app import create_cld_http_server
from coldhaul.pipeline import CrateRecallPipeline
from coldhaul.seed_loader import load_cld_baseline_seed


class TestColdCrateEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db_path = Path(self._tmp.name) / "coldhaul_e2e.sqlite3"
        self.store = ColdChainLedger(self.db_path)
        load_cld_baseline_seed(self.store.connection)
        self.pipe = CrateRecallPipeline(self.store)
        self.server = create_cld_http_server("127.0.0.1", 0, self.pipe)
        self.port = int(self.server.server_address[1])
        self._thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        self._thread.start()

    def tearDown(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self._thread.join(timeout=2.0)
        self.store.close()
        self._tmp.cleanup()

    def _http(self, method: str, path: str, body: Dict[str, Any] | None = None) -> Tuple[int, Dict[str, Any]]:
        url = f"http://127.0.0.1:{self.port}{path}"
        data = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5.0) as resp:
                return int(resp.status), json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            return int(err.code), json.loads(err.read().decode("utf-8"))

    def test_http_healthz_routes_and_query(self) -> None:
        st, hz = self._http("GET", "/healthz")
        self.assertEqual(st, 200)
        self.assertEqual(hz["status"], "ok")
        self.assertEqual(hz["journal_mode"], "wal")

        st, rt = self._http("GET", "/routes")
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(rt["routes"]), 10)

        st, qr = self._http(
            "POST",
            "/api/v1/coldboxes",
            {'text': '二至八度冰排箱 跨市', 'at': '2026-12-02T10:00:00Z', 'zone': '2-8C'},
        )
        self.assertEqual(st, 200)
        self.assertGreaterEqual(len(qr["fulfillable_boxes"]), 1)
        self.assertTrue(bool(qr["receipt"]["receipt_id"]))

    def test_http_stage_publish_restore_and_conflict(self) -> None:
        rows = [{'item_id': 'CLD-506', 'title': '2-8度相变蓄冷疫苗箱 45L 蓝牙追踪箱', 'zone': '2-8C', 'code': 'PCM-45L-BT', 'tags': ['2-8度相变蓄冷疫苗箱', '45L', '跨市', '双探头'], 'base_metric': 84.0, 'base_score': 0.91, 'exposure_pos': 3, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}, {'item_id': 'CLD-BAD', 'title': '负续航异常箱', 'zone': '2-8C', 'code': '', 'tags': [], 'base_metric': -10.0, 'base_score': 0.5}]
        st, stg = self._http("POST", "/api/v1/catalog/stage", {"batch_id": "e2e-b1", "rows": rows, "at": "2026-12-02T11:00:00Z"})
        self.assertEqual(st, 200)
        self.assertEqual(stg["accepted_count"], 1)
        self.assertEqual(len(stg["rejected"]), 1)

        st_bad, _ = self._http("POST", "/api/v1/catalog/publish", {"batch_id": "e2e-b1", "expected_generation": 9, "at": "2026-12-02T11:01:00Z"})
        self.assertEqual(st_bad, 409)

        st_ok, pub = self._http("POST", "/api/v1/catalog/publish", {"batch_id": "e2e-b1", "expected_generation": 1, "at": "2026-12-02T11:02:00Z"})
        self.assertEqual(st_ok, 200)
        self.assertEqual(pub["generation"], 2)

        st_res, rest = self._http("POST", "/api/v1/catalog/restore", {"target_generation": 1, "expected_generation": 2, "at": "2026-12-02T11:03:00Z"})
        self.assertEqual(st_res, 200)
        self.assertEqual(rest["generation"], 3)

    def test_http_stale_receipt_returns_409_and_reload_persists(self) -> None:
        st, qr = self._http("POST", "/api/v1/coldboxes", {'text': '二至八度冰排箱 跨市', 'at': '2026-12-02T10:00:00Z', 'zone': '2-8C'})
        self.assertEqual(st, 200)
        rid = qr["receipt"]["receipt_id"]

        st_v1, v1 = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_v1, 200)
        self.assertTrue(v1["valid"])

        self._http(
            "POST",
            "/api/v1/lexicon",
            {
                "rule_id": "L-E2E-01",
                "source": "联调别名",
                "canonical": "联调规范词",
                "priority": 15,
                "equiv_group": "e2e-grp",
                "at": "2026-12-02T11:10:00Z",
            },
        )
        st_fb, fb = self._http("POST", f"/api/v1/receipts/{rid}/feedback", {"note": "stale", "at": "2026-12-02T11:11:00Z"})
        self.assertEqual(st_fb, 409)
        self.assertFalse(fb["check"]["valid"])

    def test_http_restriction_survives_restore(self) -> None:
        rows = [{'item_id': 'CLD-506', 'title': '2-8度相变蓄冷疫苗箱 45L 蓝牙追踪箱', 'zone': '2-8C', 'code': 'PCM-45L-BT', 'tags': ['2-8度相变蓄冷疫苗箱', '45L', '跨市', '双探头'], 'base_metric': 84.0, 'base_score': 0.91, 'exposure_pos': 3, 'is_new': True, 'window_start': '2026-01-01T00:00:00Z', 'window_end': '2027-06-01T00:00:00Z'}]
        self._http("POST", "/api/v1/catalog/stage", {"batch_id": "e2e-b2", "rows": rows, "at": "2026-12-02T11:00:00Z"})
        self._http("POST", "/api/v1/catalog/publish", {"batch_id": "e2e-b2", "expected_generation": 1, "at": "2026-12-02T11:01:00Z"})
        self._http(
            "POST",
            "/api/v1/restrictions",
            {
                "item_id": "CLD-501",
                "reason": "CLD_E2E_HOLD",
                "win_start": "2026-01-01T00:00:00Z",
                "win_end": "2027-01-01T00:00:00Z",
                "suspended": True,
                "at": "2026-12-02T11:02:00Z",
            },
        )
        self._http("POST", "/api/v1/catalog/restore", {"target_generation": 1, "expected_generation": 2, "at": "2026-12-02T11:03:00Z"})
        st, qr = self._http("POST", "/api/v1/coldboxes", {'text': '二至八度冰排箱 跨市', 'at': '2026-12-02T10:00:00Z', 'zone': '2-8C'})
        self.assertEqual(st, 200)
        returned_ids = {item["crate_id"] for item in qr["fulfillable_boxes"]}
        self.assertNotIn("CLD-501", returned_ids)

    def test_cli_status_query_and_dirty_demo(self) -> None:
        cli_db = str(Path(self._tmp.name) / "cli_demo.sqlite3")
        buf = io.StringIO()
        with redirect_stdout(buf):
            rc = run_cld_cli(["--db", cli_db, "status"])
        self.assertEqual(rc, 0)
        st_data = json.loads(buf.getvalue())
        self.assertEqual(st_data["editions"]["catalog"], 1)

        buf2 = io.StringIO()
        with redirect_stdout(buf2):
            rc2 = run_cld_cli(["--db", cli_db, "demo-dirty"])
        self.assertEqual(rc2, 0)
        dirty_out = json.loads(buf2.getvalue())
        self.assertGreaterEqual(len(dirty_out["stage_isolation"]["rejected"]), 1)

    def test_archetype_specific_flow(self) -> None:
        if "fulfillment" == "experiment":
            late_q = dict({'text': '二至八度冰排箱 跨市', 'at': '2026-12-02T10:00:00Z', 'zone': '2-8C'})
            late_q["at"] = "2026-12-02T20:00:00Z"
            st, qr = self._http("POST", "/api/v1/coldboxes", late_q)
            self.assertEqual(st, 200)
            self.assertTrue(qr["breaker_tripped"])
            self.assertEqual(qr["experiment_arm"], "control")
        elif "fulfillment" == "dialog_rag":
            revoked_q = dict({'text': '二至八度冰排箱 跨市', 'at': '2026-12-02T10:00:00Z', 'zone': '2-8C'})
            revoked_q["user_id"] = "guest-expired"
            st, qr = self._http("POST", "/api/v1/coldboxes", revoked_q)
            self.assertEqual(st, 200)
            self.assertEqual(len(qr["fulfillable_boxes"]), 0)
            self.assertTrue(bool(qr["grounded_answer"]))
        else:
            st, ed = self._http("GET", "/api/v1/editions")
            self.assertEqual(st, 200)
            self.assertEqual(ed["editions"]["lexicon"], 1)

    def test_reopen_store_persists_editions_and_receipts(self) -> None:
        st, qr = self._http("POST", "/api/v1/coldboxes", {'text': '二至八度冰排箱 跨市', 'at': '2026-12-02T10:00:00Z', 'zone': '2-8C'})
        self.assertEqual(st, 200)
        rid = qr["receipt"]["receipt_id"]
        reopened = ColdChainLedger(self.db_path)
        try:
            pipe2 = CrateRecallPipeline(reopened)
            chk = pipe2.verify_cld_receipt(rid)
            self.assertTrue(chk["valid"])
        finally:
            reopened.close()

    def test_http_bad_request_and_not_found_handled(self) -> None:
        st404, _ = self._http("GET", "/api/v1/does-not-exist")
        self.assertEqual(st404, 404)
        st400, _ = self._http("POST", "/api/v1/catalog/stage", {"batch_id": "bad", "rows": "not-a-list"})
        self.assertEqual(st400, 400)

    def test_partial_code_fragment_holds_receipt_over_http(self) -> None:
        """急调单只填共享前缀的部分编号：候选保留、调拨回执暂缓、反馈被拦截，补全编号后可改判。"""
        st, qr = self._http(
            "POST",
            "/api/v1/coldboxes",
            {"text": "PCM-45L", "at": "2026-12-02T10:00:00Z", "zone": "2-8C"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(qr["issuance_held"])
        self.assertEqual(qr["hold_reason"], "CLD_CODE_FRAGMENT_AMBIGUOUS")
        self.assertGreaterEqual(len(qr["hold_candidate_ids"]), 2)
        self.assertTrue(all(b["crate_id"] in qr["hold_candidate_ids"] for b in qr["fulfillable_boxes"]))
        self.assertTrue(qr["receipt"]["issuance_held"])
        rid = qr["receipt"]["receipt_id"]

        # 暂缓回执不可核验为有效，也不允许提交确认反馈
        st_v, vch = self._http("GET", f"/api/v1/receipts/{rid}")
        self.assertEqual(st_v, 409)
        self.assertTrue(vch["issuance_held"])
        st_fb, fb = self._http("POST", f"/api/v1/receipts/{rid}/feedback", {"note": "force", "at": "2026-12-02T10:05:00Z"})
        self.assertEqual(st_fb, 409)
        self.assertEqual(fb["check"]["reason_code"], "CLD_RECEIPT_ISSUANCE_HELD")

        # 补录完整编号后重新判定：可签发，新回执有效
        st2, qr2 = self._http(
            "POST",
            "/api/v1/coldboxes",
            {"text": "PCM-45L-BT", "at": "2026-12-02T10:06:00Z", "zone": "2-8C"},
        )
        self.assertEqual(st2, 200)
        self.assertFalse(qr2["issuance_held"])
        rid2 = qr2["receipt"]["receipt_id"]
        st3, vch2 = self._http("GET", f"/api/v1/receipts/{rid2}")
        self.assertEqual(st3, 200)
        self.assertTrue(vch2["valid"])

    def test_specified_zone_never_returns_other_band_box(self) -> None:
        """指定温区同温区无结果时返回空候选与拒答决策，绝不推荐异温区箱。"""
        st, qr = self._http(
            "POST",
            "/api/v1/coldboxes",
            {"text": "DRY-24", "at": "2026-12-02T10:00:00Z", "zone": "2-8C"},
        )
        self.assertEqual(st, 200)
        self.assertEqual(qr["fulfillable_boxes"], [])
        self.assertEqual(qr["recall"]["issuance_decision"], "CLD_ISSUE_REFUSED")
        self.assertIn("cld:zone_locked:2-8c", [t.lower() for t in qr["recall"]["relaxation_trace"]])

    def test_body_code_conflict_holds_issuance(self) -> None:
        """正文与编号各指不同箱型（36L→CLD-501，完整编号 PCM-20L-D→CLD-505）时保留候选并暂缓签发。"""
        st, qr = self._http(
            "POST",
            "/api/v1/coldboxes",
            {"text": "36L PCM-20L-D", "at": "2026-12-02T10:00:00Z", "zone": "2-8C"},
        )
        self.assertEqual(st, 200)
        self.assertTrue(qr["issuance_held"])
        self.assertIn(qr["hold_reason"], {"CLD_BODY_CODE_TARGET_CONFLICT", "CLD_TAG_STANDALONE_AMBIGUOUS"})
        self.assertTrue(qr["receipt"]["issuance_held"])
        self.assertGreaterEqual(len(qr["hold_candidate_ids"]), 2)
        hit_ids = {b["crate_id"] for b in qr["fulfillable_boxes"]}
        self.assertIn("CLD-501", hit_ids)
        self.assertIn("CLD-505", hit_ids)


if __name__ == "__main__":
    unittest.main()
