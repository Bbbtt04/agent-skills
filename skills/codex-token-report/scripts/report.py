"""Aggregate local Codex rollout usage. Never serialize conversation content."""
import argparse
import json
import os
import sys
from datetime import datetime, timezone
from pathlib import Path

from tool_events import aggregate, tool_event
from attribution import associate, breakdown, skill_names

FIELDS = ("input_tokens", "cached_input_tokens", "output_tokens",
          "reasoning_output_tokens", "total_tokens")


def parse_time(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone()


def discover(home, target):
    """Only use the original header. Forked histories can contain more headers."""
    index = {}
    for folder in ("sessions", "archived_sessions"):
        for path in (home / folder).rglob("*.jsonl"):
            with path.open("rb") as stream:
                try:
                    event = json.loads(stream.readline())
                except (ValueError, UnicodeError):
                    continue
            if event.get("type") != "session_meta":
                continue
            meta = event["payload"]
            tid = meta.get("id") or meta.get("session_id")
            if not tid:
                continue
            source = meta.get("source")
            parent = None
            if isinstance(source, dict):
                parent = source.get("subagent", {}).get("thread_spawn", {}).get("parent_thread_id")
            index.setdefault(tid, (meta.get("session_id") or tid, parent, path))
    if target not in index and not any(s == target for s, _, _ in index.values()):
        raise ValueError("未找到这个 ID 的本地记录，请检查 --home 和 --session。")
    sid = index[target][0] if target in index else target
    selected = {t for t, (s, _, _) in index.items() if s == sid}
    # Older rollouts only recorded parent_thread_id.
    while True:
        children = {t for t, (s, parent, _) in index.items()
                    if parent in selected and s == t}
        if children <= selected:
            break
        selected.update(children)
    return sid, [(t, *index[t][1:]) for t in sorted(selected, key=lambda t: (t != sid, t))]


def events(path):
    with path.open("rb") as stream:
        for number, line in enumerate(stream, 1):
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except ValueError:
                if not line.endswith(b"\n"):
                    print("忽略正在写入的最后一行。", file=sys.stderr)
                    break
                raise ValueError(f"{path.name} 第 {number} 行损坏。") from None
            if event.get("type") == "event_msg":
                yield parse_time(event["timestamp"]), event["payload"]
            elif event.get("type") == "token_usage_record":
                yield parse_time(event["timestamp"]), dict(event["payload"], type="usage_record")


def active_start(path):
    start = None
    for stamp, event in events(path):
        if event.get("type") == "task_started":
            start = stamp
        elif event.get("type") in ("task_complete", "turn_aborted", "task_aborted"):
            start = None
    return start


def totals(items):
    result = {key: sum(item[key] for item in items) for key in FIELDS}
    result["uncached_input_tokens"] = result["input_tokens"] - result["cached_input_tokens"]
    result["cache_hit_rate"] = (result["cached_input_tokens"] / result["input_tokens"]
                                if result["input_tokens"] else None)
    return result


def read_thread(tid, parent, path, cutoff):
    turns = []
    by_id = {}
    seen_tools = set()
    responses = {}
    previous = dict.fromkeys(FIELDS, 0)
    turn = None
    for stamp, event in events(path):
        if stamp >= cutoff or event.get("thread_id") not in (None, tid):
            continue
        kind = event.get("type")
        if kind == "usage_record":
            count = (event.get("thread_token_usage") or {}).get("total_tokens")
            responses[(event.get("turn_id"), count)] = (stamp, event.get("usage") or {})
            continue
        tool = tool_event(event, stamp)
        if tool:
            key = event.get("item", {}).get("id") or event.get("call_id")
            if key and key in seen_tools:
                continue
            if key:
                seen_tools.add(key)
            target = by_id.get(event.get("turn_id")) or turn
            if target is None:
                target = dict(turn_id=event.get("turn_id") or f"{tid}-{len(turns)+1}",
                              started_at=stamp.isoformat(), ended_at=None, calls=[], tools=[])
                turns.append(target)
                by_id[target["turn_id"]] = target
                turn = target
            skills = skill_names(event)
            if skills:
                tool["skills"] = skills
            target["tools"].append(tool)
            continue
        if kind == "task_started" or (turn is None and kind == "token_count"):
            turn = dict(turn_id=event.get("turn_id") or f"{tid}-{len(turns)+1}",
                        started_at=stamp.isoformat(), ended_at=None, calls=[], tools=[])
            turns.append(turn)
            by_id[turn["turn_id"]] = turn
        if kind in ("task_complete", "turn_aborted", "task_aborted") and turn:
            turn["ended_at"] = stamp.isoformat()
            turn = None
        info = event.get("info")
        if kind != "token_count" or not info:
            continue
        cumulative = info.get("total_token_usage")
        if not cumulative or not all(k in cumulative for k in ("input_tokens","output_tokens","total_tokens")):
            raise ValueError(f"{tid} 缺少累计 Token 字段，无法可靠去重。")
        now = {k: cumulative.get(k, 0) for k in FIELDS}
        delta = {k: now[k] - previous[k] for k in FIELDS}
        if now == previous:
            continue
        if (min(delta.values()) < 0 or delta["cached_input_tokens"] > delta["input_tokens"]
                or delta["total_tokens"] != delta["input_tokens"] + delta["output_tokens"]):
            raise ValueError(f"{tid} 计数器重置或口径不符，请检查日志。")
        previous = now
        call = dict(timestamp=stamp.isoformat(), **delta)
        record = responses.get((turn["turn_id"], now["total_tokens"]))
        if record and all(record[1].get(k, 0) == delta[k] for k in FIELDS):
            call["response_at"] = record[0].isoformat()
        turn["calls"].append(call)
    turns = [t for t in turns if t["calls"] or t["tools"]]
    for t in turns:
        t["usage"] = totals(t["calls"])
        associate(t)
    return dict(thread_id=tid, parent_id=parent, turns=turns,
                usage=totals([t["usage"] for t in turns]))


def collect(home, target, cutoff=None, active=None):
    sid, members = discover(home, target)
    if cutoff is None and active:
        current = next((p for tid, _, p in members if tid == active), None)
        if current:
            cutoff = active_start(current)
    cutoff = cutoff or datetime.now(timezone.utc).astimezone()
    threads = [read_thread(*member, cutoff) for member in members]
    threads = [t for t in threads if t["turns"]]
    if not threads:
        raise ValueError("截止时间前没有 Token 记录。可指定 --include-current。")
    tools = [tool for thread in threads for turn in thread["turns"] for tool in turn["tools"]]
    children = [t for t in threads if t["thread_id"] != sid and t["parent_id"]]
    return dict(session_id=sid, cutoff=cutoff.isoformat(), threads=threads, tools=aggregate(tools),
                child_usage=totals([t["usage"] for t in children]),
                related_usage=breakdown(threads, totals),
                usage=totals([t["usage"] for t in threads]))


def save(report, path, labels=None):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix.lower() == ".json":
        content = json.dumps(report, ensure_ascii=False, indent=2)
    elif path.suffix.lower() == ".html":
        from html_report import render
        content = render(report, labels or {})
    else:
        raise ValueError("输出文件扩展名应为 .html 或 .json。")
    with path.open("x", encoding="utf8") as dest:
        dest.write(content)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    current = os.getenv("CODEX_THREAD_ID")
    parser.add_argument("--session", default=current, help="SessionId 或 ThreadId")
    parser.add_argument("--home", type=Path, default=Path(os.getenv("CODEX_HOME") or Path.home()/".codex"))
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--before", type=parse_time, help="ISO 8601，不含该时刻")
    group.add_argument("--include-current", action="store_true")
    parser.add_argument("-o", "--output", type=Path)
    parser.add_argument("--labels", type=Path, help="可选的 TurnId 到主题名称的 JSON 映射")
    args = parser.parse_args()
    if not args.session:
        parser.error("请提供 --session 或设置 CODEX_THREAD_ID。")
    try:
        data = collect(args.home, args.session, args.before, None if args.include_current else current)
        if args.output:
            labels = json.loads(args.labels.read_text(encoding="utf-8-sig")) if args.labels else {}
            if not isinstance(labels, dict) or not all(isinstance(v, str) for v in labels.values()):
                raise ValueError("标签文件应为 TurnId 到字符串的映射。")
            save(data, args.output, labels)
        print(json.dumps({k: v for k, v in data.items() if k != "threads"} |
                         {"thread_count": len(data["threads"])}, indent=2, ensure_ascii=False))
    except FileExistsError:
        parser.error("输出文件已存在，请使用新文件名。")
    except (OSError, ValueError, KeyError) as err:
        parser.error(str(err))


if __name__ == "__main__":
    main()
