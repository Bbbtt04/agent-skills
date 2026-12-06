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

    def test_parallel_tools_share_one_next_response(self):
        def mcp(name):
            return {"type": "item_completed", "item": {"type": "McpToolCall",
                    "id": name, "server": "example", "tool": name}}
        read = {"type": "item_completed", "item": {"type": "CommandExecution",
                "command": ["bash", "-lc", "cat /private/skills/hello/SKILL.md"],
                "status": "completed"}}
        self.log("tools", [{"type": "task_started", "turn_id": "t"},
                           mcp("a"), mcp("b"), read, usage(1), usage(2), mcp("c")])
        path = self.home/"sessions"/"tools.jsonl"
        lines = path.read_text().splitlines()
        for i, stamp in [(2, "04.500"), (1, "00.500")]:
            rec = {"type": "token_usage_record", "timestamp": f"2025-01-01T00:00:{stamp}Z",
                   "payload": {"turn_id": "t", "thread_id": "tools",
                               "usage": usage(1)["info"]["total_token_usage"],
                               "thread_token_usage": usage(i)["info"]["total_token_usage"]}}
            lines.insert(5 if i == 1 else 6, json.dumps(rec))
        path.write_text("\n".join(lines))
        data = collect(self.home, "tools")
        mcp_group, skills, builtin, agents = data["related_usage"]
        self.assertEqual((mcp_group["events"], mcp_group["matched"], mcp_group["calls"]), (3, 2, 1))
        self.assertEqual(data["threads"][0]["turns"][0]["tools"][0]["next_call"], 2)
        self.assertEqual(mcp_group["usage"]["total_tokens"], 11)
        self.assertEqual(skills["items"][0]["name"], "hello")
        self.assertEqual(builtin["usage"], skills["usage"])
        self.assertIsNone(agents["usage"])
        self.assertNotIn("private", json.dumps(data))
        self.assertEqual(data["usage"]["total_tokens"], 22)

    def test_tools_are_scoped_deduplicated_and_redacted(self):
        call = {"type": "item_completed", "turn_id": "one", "thread_id": "demo",
                "started_at_ms": 100, "completed_at_ms": 132,
                "item": {"id": "call1", "type": "McpToolCall", "server": "demo-mcp",
                         "tool": "lookup<test>", "arguments": "secret", "result": "secret"}}
        self.log("demo", [{"type": "task_started", "turn_id": "one"}, usage(1),
                          {"type": "task_complete"}, call, call, dict(call, thread_id="other"),
                          {"type": "exec_command_end", "call_id": "cmd", "exit_code": 1,
                           "command": "secret", "turn_id": "one"}])
        data = collect(self.home, "demo")
        tools = data["threads"][0]["turns"][0]["tools"]
        self.assertEqual(len(tools), 2)
        self.assertEqual(tools[0]["duration_ms"], 32)
        self.assertEqual(tools[1]["status"], "failed")
        self.assertEqual(data["tools"][0]["count"], 1)
        self.assertIsNone(data["related_usage"][0]["usage"])
        self.assertNotIn("secret", json.dumps(data))
        path = self.home/"tools.html"
        save(data, path)
        self.assertIn("lookup&lt;test&gt;", path.read_text(encoding="utf8"))

    def test_offline_html(self):
        path = self.home/"report.html"
        save(collect(self.home, "root"), path, {"one": "<script>bad()</script>"})
        page = path.read_text(encoding="utf8")
        self.assertIn("&lt;script&gt;", page)
        self.assertNotIn("<script>bad()", page)
        self.assertEqual(page.count("<details"), 3)
        self.assertNotIn("https://", page)
