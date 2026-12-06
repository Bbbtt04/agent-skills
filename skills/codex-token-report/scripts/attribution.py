"""Correlate tool completions with the next recorded model response in the same turn."""
from bisect import bisect_right
from collections import defaultdict
from datetime import datetime
import re

READ = re.compile(r"^\s*(?:Get-Content|cat|head|tail|less|rg|sed)\s", re.I)
SKILL = re.compile(r"(?:^|/)([a-z0-9][a-z0-9-]{0,63})/SKILL\.md(?=$|[\s'\"|;)])", re.I)


def skill_names(event):
    """Only export folder names from successful explicit SKILL.md read commands."""
    item = event.get("item") or event
    if item.get("type") not in ("CommandExecution", "exec_command_end"):
        return []
    if item.get("status") != "completed" and item.get("exit_code") != 0:
        return []
    command = item.get("command") or []
    if isinstance(command, list):
        if not command:
            return []
        shell = len(command) > 1 and command[-2].lower() in ("-c", "-command", "-lc")
        command = command[-1] if shell else " ".join(command)
    names = set()
    for line in command.splitlines():
        if READ.match(line):
            names.update(SKILL.findall(line.replace("\\", "/")))
    return sorted(names)


def associate(turn):
    # token_count may be written AFTER tools run. Only use response timestamps
    # verified against the same cumulative token counters.
    times = []
    for call in turn["calls"]:
        if "response_at" not in call:
            return
        times.append(datetime.fromisoformat(call["response_at"]))
    if times != sorted(times):
        return
    for tool in turn["tools"]:
        index = bisect_right(times, datetime.fromisoformat(tool["timestamp"]))
        if index < len(times):
            tool["next_call"] = index + 1


def breakdown(threads, totals):
    groups = defaultdict(lambda: defaultdict(lambda: {"events": 0, "matched": 0, "calls": {}}))
    for thread in threads:
        for turn in thread["turns"]:
            for tool in turn["tools"]:
                names = [(tool["category"], tool["server"], tool["name"])]
                names.extend(("Skill", None, name) for name in tool.get("skills", []))
                for category, server, name in names:
                    for key in (None, (server, name)):
                        row = groups[category][key]
                        row["events"] += 1
                        if tool.get("next_call"):
                            row["matched"] += 1
                            call = turn["calls"][tool["next_call"] - 1]
                            record = (thread["thread_id"], turn["turn_id"], tool["next_call"])
                            row["calls"][record] = call

    def summary(row):
        return dict(events=row["events"], matched=row["matched"], calls=len(row["calls"]),
                    usage=totals(list(row["calls"].values())) if row["calls"] else None)

    result = []
    for category in ("MCP", "Skill", "内置工具", "Agent 协作"):
        entries = groups[category]
        overall = summary(entries[None])
        items = [dict(server=key[0], name=key[1], **summary(row))
                 for key, row in entries.items() if key is not None]
        result.append(dict(category=category, items=items, **overall))
    return result
