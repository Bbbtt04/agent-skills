"""Allowlisted telemetry only. Do not parse executable text or tool results."""
from collections import Counter

NAMES = {
    "CommandExecution": "终端命令",
    "FileChange": "文件修改",
    "ImageView": "查看图片",
    "WebSearch": "网页搜索",
    "WebSearchCall": "网页搜索",
    "ImageGeneration": "生成图片",
}
LEGACY = {"exec_command_end": "CommandExecution", "patch_apply_end": "FileChange",
          "web_search_end": "WebSearch", "mcp_tool_call_end": "McpToolCall"}


def tool_event(event, stamp):
    kind = event["type"]
    if kind == "item_completed":
        item = event["item"]
        activity = item.get("type")
    elif kind in LEGACY:
        activity = LEGACY[kind]
        item = event
    else:
        return None

    name = NAMES.get(activity)
    group, server = "内置工具", None
    if activity == "McpToolCall":
        invocation = item.get("invocation") or item
        server = invocation.get("server") or "未知服务"
        name = invocation.get("tool") or "未知工具"
        group = "MCP"
    elif activity == "Extension":
        name = item.get("kind")
        if name == "web.search":
            name = "网页搜索"
    elif activity == "SubAgentActivity":
        group = "Agent 协作"
        name = {"started": "启动子 Agent", "interacted": "联系子 Agent"}.get(item.get("kind"))
    if not name:
        return None

    status = item.get("status")
    if not status and isinstance(item.get("exit_code"), int):
        status = "completed" if item["exit_code"] == 0 else "failed"
    if not status and isinstance(item.get("result"), dict):
        result = item["result"]
        if "Err" in result or result.get("isError") is True:
            status = "failed"
        elif "Ok" in result:
            status = "completed"
    start, end = event.get("started_at_ms"), event.get("completed_at_ms")
    duration = item.get("duration")
    ms = None
    if isinstance(start, int) and isinstance(end, int) and end >= start:
        ms = end - start
    elif isinstance(duration, dict) and "secs" in duration:
        ms = round(duration["secs"] * 1000 + duration.get("nanos", 0) / 1e6)
    return dict(timestamp=stamp.isoformat(), category=group, server=server, name=name,
                status=status if status in ("completed", "failed", "cancelled", "declined") else None,
                duration_ms=ms)


def aggregate(tools):
    counts = Counter((t["category"], t["server"], t["name"]) for t in tools)
    return [dict(category=category, server=server, name=name, count=count)
            for (category, server, name), count in counts.most_common()]
