import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/"skills"/"codex-token-report"/"scripts"))
from report import collect, save


def usage(n):
    return {"type": "token_count", "info": {"total_token_usage": {
        "input_tokens": 10*n, "cached_input_tokens": 8*n, "output_tokens": n,
        "total_tokens": 11*n, "reasoning_output_tokens": 0}}}


class ReportTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        (self.home/"sessions").mkdir()
        (self.home/"archived_sessions").mkdir()
        self.log("root", [{"type": "task_started", "turn_id": "one"}, usage(1),
                          usage(1), usage(3), {"type": "task_complete"},
                          {"type": "task_started", "turn_id": "two"}, usage(4)])
        self.log("child", [usage(2)], "root", "root", archived=True)
        self.log("other", [usage(99)])

    def log(self, tid, items, sid=None, parent=None, archived=False):
        meta = {"id": tid, "session_id": sid or tid}
        if parent:
            meta["source"] = {"subagent": {"thread_spawn": {"parent_thread_id": parent}}}
        rows = [{"type": "session_meta", "payload": meta}]
        rows += [{"type": "event_msg", "payload": item,
                  "timestamp": f"2025-01-01T00:00:{i:02d}Z"} for i, item in enumerate(items)]
        folder = self.home / ("archived_sessions" if archived else "sessions")
        (folder/(tid+".jsonl")).write_text("".join(json.dumps(row)+"\n" for row in rows))

    def test_shared_id_active_cutoff_and_repeated_snapshot(self):
        data = collect(self.home, "child", active="root")
        self.assertEqual(data["session_id"], "root")
        self.assertEqual(data["usage"]["total_tokens"], 55)
        self.assertEqual(data["usage"]["cache_hit_rate"], .8)
        self.assertEqual(len(data["threads"][0]["turns"][0]["calls"]), 2)
        self.assertEqual(collect(self.home, "root")["usage"]["total_tokens"], 66)

    def test_recursive_legacy_and_private_content(self):
        self.log("nested", [{"type": "user_message", "message": "secret"}, usage(1)], parent="child")
        data = collect(self.home, "root")
        self.assertEqual(data["usage"]["total_tokens"], 77)
        path = self.home/"out.json"
        save(data, path)
        self.assertNotIn("secret", path.read_text())
        with self.assertRaises(FileExistsError):
            save(data, path)

    def test_counter_reset(self):
        self.log("broken", [usage(2), usage(1)])
        with self.assertRaises(ValueError):
            collect(self.home, "broken")

    def test_offline_html(self):
        path = self.home/"report.html"
        save(collect(self.home, "root"), path, {"one": "<script>bad()</script>"})
        page = path.read_text(encoding="utf8")
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>bad()", page)
        self.assertEqual(page.count("<details"), 3)
        self.assertNotIn("https://", page)
