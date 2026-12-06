"""Self-contained, offline HTML renderer. All variable text is escaped."""
from datetime import datetime
from html import escape
from pathlib import Path

from tool_events import aggregate


def pct(num, den):
    return f"{num / den:.2%}" if den else "—"


def stamp(value):
    return datetime.fromisoformat(value).strftime("%m/%d %H:%M:%S")


def tool_key(t):
    return t["category"], t["server"], t["name"]


def sources(report):
    total = report["usage"]["total_tokens"]

    def cells(usage):
        if usage is None:
            return '<td colspan="5">无可匹配记录</td>'
        return (f'<td>{usage["cached_input_tokens"]:,}</td>'
                f'<td>{usage["uncached_input_tokens"]:,}</td><td>{usage["output_tokens"]:,}</td>'
                f'<td><strong>{usage["total_tokens"]:,}</strong></td>'
                f'<td>{pct(usage["total_tokens"], total)}</td>')

    def heading(label, count):
        return (f'<thead><tr><th>{label}</th><th>{count}</th><th>缓存输入</th>'
                '<th>未缓存输入</th><th>输出</th><th>总 Token</th><th>占会话</th></tr></thead>')

    agents = []
    for j, thread in enumerate(report["threads"]):
        root = thread["thread_id"] == report["session_id"]
        number = j if report["threads"][0]["thread_id"] == report["session_id"] else j + 1
        label = "主线程" if root else f"子线程 {number}"
        calls = sum(len(turn["calls"]) for turn in thread["turns"])
        agents.append(f'<tr><td><a href="#thread-{j}">{label}</a></td>'
                      f'<td>{calls}</td>{cells(thread["usage"])}</tr>')
    children = [t for t in report["threads"] if t["parent_id"] and t["thread_id"] != report["session_id"]]
    if children:
        count = sum(len(turn["calls"]) for thread in children for turn in thread["turns"])
        agents.append(f'<tr class="subtotal"><td>子 Agent 小计</td><td>{count}</td>'
                      f'{cells(report["child_usage"])}</tr>')
    groups = []
    for index, group in enumerate(report["related_usage"]):
        label = {"Skill": "Skill 文档读取", "Agent 协作": "Agent 调度"}.get(group["category"], group["category"])
        children = []
        for item in group["items"]:
            server = escape(item["server"]) + " / " if item["server"] else ""
            children.append(f'<tr><td>{server}{escape(item["name"])}</td>'
                            f'<td>{item["matched"]}/{item["events"]}</td>{cells(item["usage"])}</tr>')
        if children:
            label = (f'<button class="fold" aria-expanded="false" aria-controls="rows-{index}">'
                     f'{label}</button>')
        groups.append(f'<tbody><tr><td>{label}</td><td>{group["matched"]}/{group["events"]}</td>'
                      f'{cells(group["usage"])}</tr></tbody>'
                      f'<tbody class="subrows" id="rows-{index}" hidden>{"".join(children)}</tbody>')
    return f"""<div class="sources">
    <h2>Agent 线程用量</h2><small>各线程独立计量。点击线程名查看轮次。</small>
    <div class="scroll"><table>{heading('执行线程','模型调用')}<tbody>{''.join(agents)}</tbody></table></div>
    <h2>工具与 Skill 关联用量</h2>
    <small>统计操作完成后同轮下一次模型调用的全部用量，含历史上下文。多项操作可关联同一次调用，类内去重，各行不可相加。</small>
    <div class="scroll"><table>{heading('来源','匹配 / 记录')}{''.join(groups)}</table></div>
    <small>点击来源展开明细。Skill 按显式读取 SKILL.md 识别，可能包含查阅文档。Agent 调度指启动和联系子线程后的模型用量。</small>
    </div>"""


def overview(tools, keys):
    if not tools:
        return '<p>这段日志没有可识别的工具完成记录。</p>'
    groups = []
    for category in ("MCP", "内置工具", "Agent 协作"):
        buttons = []
        for t in tools:
            if t["category"] != category:
                continue
            server = f'<small>{escape(t["server"])}</small>' if t["server"] else ""
            buttons.append(f"""<button class="filter" aria-pressed="false" data-key="{keys[tool_key(t)]}">
                {server}{escape(t['name'])} <b>× {t['count']}</b></button>""")
        if buttons:
            groups.append(f'<div class="group"><b>{category}</b><div>{"".join(buttons)}</div></div>')
    return f"""<div class="overview"><div class="line tools"><span>工具使用记录</span>
    <button id="clear" hidden>清除筛选</button></div>{''.join(groups)}
    <small id="note" aria-live="polite">选择工具可查看相关轮次。Token 按整轮统计，工具耗时可重叠。</small></div>"""


def timeline(tools, keys):
    if not tools:
        return '<small>本轮没有可识别的工具完成记录。</small>'
    states = {"completed": "完成", "failed": "失败", "cancelled": "取消", "declined": "拒绝"}
    rows = []
    for t in tools:
        ms = t["duration_ms"]
        elapsed = "—" if ms is None else (f"{ms} ms" if ms < 1000 else f"{ms/1000:.2f} s")
        status = states.get(t["status"], "—")
        name = escape(t["name"])
        if t["server"]:
            name = escape(t["server"]) + " / " + name
        if t.get("skills"):
            name += " · Skill 文档 " + escape(", ".join(t["skills"]))
        linked = t.get("next_call", "—")
        rows.append(f"""<tr data-tool="{keys[tool_key(t)]}"><td>{stamp(t['timestamp'])}</td>
        <td>{t['category']}</td><td>{name}</td><td>{status}</td><td>{elapsed}</td><td>{linked}</td></tr>""")
    return f"""<h3>工具记录</h3><div class="scroll"><table class="events"><thead>
    <tr><th>记录时间</th><th>类别</th><th>工具 / 操作</th><th>状态</th><th>耗时</th><th>关联模型序号</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div>"""


def turn_view(turn, index, total, peak, labels, keys):
    tid = turn["turn_id"]
    u = turn["usage"]
    amount = u["total_tokens"]
    label = escape(labels.get(tid) or f"第 {index} 轮")
    rows = []
    for i, call in enumerate(turn["calls"], 1):
        inputs, cached = call["input_tokens"], call["cached_input_tokens"]
        rows.append(f"""<tr><td>{i}</td><td>{stamp(call['timestamp'])}</td>
            <td>{cached:,}</td><td>{inputs-cached:,}</td><td>{call['output_tokens']:,}</td>
            <td>{call['reasoning_output_tokens']:,}</td><td>{call['total_tokens']:,}</td></tr>""")
    tools = turn["tools"]
    kinds = aggregate(tools)
    tags = " ".join(str(keys[tool_key(t)]) for t in kinds)
    names = " · ".join(escape(t["name"]) + f' ×{t["count"]}' for t in kinds)
    return f"""<details data-keys="{tags}">
    <summary><span class="name"><i>{index:02}</i><span>{label}
    <small>{stamp(turn['started_at'])} · 模型 {len(rows)} 次</small></span></span>
    <span class="track"><b style="width:{amount/max(peak,1):.4%}"></b></span>
    <strong>{amount:,}</strong><span class="share">{pct(amount,total)}</span>
    <small class="tags">{names}</small></summary>
    <div class="inside"><code>TurnId {escape(tid)}</code>
    <p>输入 {u['input_tokens']:,}　缓存命中率 {pct(u['cached_input_tokens'],u['input_tokens'])}　输出 {u['output_tokens']:,}</p>
    {timeline(tools, keys)}
    <h3>模型用量</h3><div class="scroll"><table><thead><tr><th>序号</th><th>记录时间</th><th>缓存输入</th>
    <th>未缓存输入</th><th>输出</th><th>其中推理</th><th>总量</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div></div></details>"""


def render(report, labels):
    css = Path(__file__).with_name("paper.css").read_text(encoding="utf8")
    u = report["usage"]
    total = u["total_tokens"]
    threads = report["threads"]
    keys = {tool_key(t): i for i, t in enumerate(report["tools"])}
    turns = [turn for thread in threads for turn in thread["turns"]]
    peak = max(t["usage"]["total_tokens"] for t in turns)
    calls = sum(len(t["calls"]) for t in turns)
    cutoff = datetime.fromisoformat(report["cutoff"])
    sections = []
    for j, thread in enumerate(threads):
        tid = thread["thread_id"]
        root = tid == report["session_id"]
        name = "主线程" if root else f"子线程 {j if threads[0]['thread_id']==report['session_id'] else j+1}"
        amount = thread["usage"]["total_tokens"]
        entries = "".join(turn_view(t, i, total, peak, labels, keys)
                          for i, t in enumerate(thread["turns"], 1))
        parent = thread["parent_id"]
        parent_text = f"　父线程 {escape(parent)}" if parent else ""
        sections.append(f"""<section id="thread-{j}"><div class="line"><h2>{name}</h2>
        <span>{len(thread['turns'])} 轮　<strong>{amount:,}</strong>　{pct(amount,total)}</span></div>
        <code>ThreadId {escape(tid)}{parent_text}</code>
        <div class="columns"><span>对话轮次</span><span>相对最高用量</span><span>Token</span><span>占会话</span></div>
        {entries}</section>""")
    parts = [("缓存输入", u["cached_input_tokens"]), ("未缓存输入", u["uncached_input_tokens"]),
             ("输出", u["output_tokens"])]
    legend = "".join(f'<li><span>{name}</span><strong>{n:,}</strong><span>{pct(n,total)}</span></li>'
                     for name, n in parts)
    offset = 0
    rings = []
    for color, (_, n) in zip(("#31756d", "#e39e4f"), parts[:2]):
        portion = n / max(u["input_tokens"], 1) * 100
        rings.append(f'<circle cx="80" cy="80" r="61" pathLength="100" stroke="{color}" '
                     f'stroke-dasharray="{portion} 100" stroke-dashoffset="{-offset}"/>')
        offset += portion
    rate = pct(u["cached_input_tokens"], u["input_tokens"])
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
    <meta name="viewport" content="width=device-width,initial-scale=1">
    <meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
    <title>Codex 会话 Token 消耗分布</title><style>{css}</style>
    <main><header><div><div class="kicker">CODEX　/　{cutoff:%Y.%m.%d}</div>
    <h1>会话 Token 消耗分布<svg viewBox="0 0 300 14" aria-hidden="true">
    <path d="M3 10 Q85 0 294 6 Q175 4 24 12" stroke="#e7ab54" stroke-width="4" fill="none"/></svg></h1></div>
    <button id="print">打印 / PDF</button></header>
    <code>SessionId {escape(report['session_id'])}</code>
    <div class="hero"><div><div class="hint">累计 Token</div><div class="total">{total:,}</div>
    <div class="meta">{len(threads)} 个线程　{len(turns)} 轮　模型 {calls} 次</div></div>
    <div class="ring"><svg viewBox="0 0 160 160" aria-hidden="true">
    <g transform="rotate(-90 80 80)" fill="none" stroke-width="21">{''.join(rings)}</g>
    <ellipse cx="80" cy="80" rx="74" ry="73" transform="rotate(-23 80 80)" fill="none" stroke="#263f3c" stroke-width="1.6"/>
    <path d="M31 24 Q75 -14 131 26 M11 104 Q24 147 69 153" fill="none" stroke="#263f3c"/></svg>
    <div><strong>{rate}</strong><small>输入命中率</small></div></div><div><small>用量构成　占总量比例</small><ul>{legend}</ul></div></div>
    {sources(report)}
    {overview(report["tools"], keys)}
    <div class="line tools"><span>按轮次查看用量</span><button id="toggle">全部展开</button></div>
    {''.join(sections)}
    <footer>统计截止于 {cutoff.isoformat(sep=' ',timespec='seconds')}（不含）。时间按导出设备时区显示。<br>
    缓存命中率按缓存输入占全部输入计算。各轮占比以全会话总量为分母。输出已包含推理用量。<br>
    每条累计用量增长记录计作一次模型调用。工具只统计本地日志中可识别的结构化事件，缺失字段显示为横线。</footer></main>
    <script>
    const items = [...document.querySelectorAll('details')];
    const toggle = document.getElementById('toggle');
    const expanded = () => items.every(item => item.hidden || item.open);
    const refresh = () => toggle.textContent = expanded() ? '全部收起' : '全部展开';
    toggle.onclick = () => {{
      const open = !expanded();
      items.forEach(item => {{ if (!item.hidden) item.open = open; }});
    }};
    items.forEach(item => item.ontoggle = refresh);
    const filters = [...document.querySelectorAll('.filter')];
    const clear = document.getElementById('clear');
    const note = document.getElementById('note');
    const hint = note?.textContent;
    function filter(key) {{
      filters.forEach(b => b.setAttribute('aria-pressed', String(b.dataset.key === key)));
      items.forEach(item => {{
        item.hidden = !!key && !item.dataset.keys.split(' ').includes(key);
        item.open = !!key && !item.hidden;
      }});
      document.querySelectorAll('section').forEach(s => s.hidden = !s.querySelector('details:not([hidden])'));
      document.querySelectorAll('[data-tool]').forEach(row => row.classList.toggle('match', row.dataset.tool === key));
      clear.hidden = !key;
      note.textContent = key ? '已展开相关轮次，匹配记录已标黄。汇总和占比仍按完整会话计算。' : hint;
      refresh();
    }}
    filters.forEach(b => b.onclick = () => filter(b.getAttribute('aria-pressed') === 'true' ? null : b.dataset.key));
    if (clear) clear.onclick = () => filter(null);
    document.querySelectorAll('.fold').forEach(button => {{
      button.onclick = () => {{
        const rows = document.getElementById(button.getAttribute('aria-controls'));
        rows.hidden = !rows.hidden;
        button.setAttribute('aria-expanded', String(!rows.hidden));
      }};
    }});
    document.querySelectorAll('.sources a').forEach(a => a.onclick = () => {{
      if (clear && !clear.hidden) filter(null);
    }});
    document.getElementById('print').onclick = () => window.print();
    </script></html>"""
