"""Self-contained, offline HTML renderer. All variable text is escaped."""
from datetime import datetime
from html import escape
from pathlib import Path


def pct(num, den):
    return f"{num / den:.2%}" if den else "—"


def stamp(value):
    return datetime.fromisoformat(value).strftime("%m/%d %H:%M:%S")


def turn_view(turn, index, total, peak, labels):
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
    return f"""<details>
    <summary><span class="name"><i>{index:02}</i><span>{label}
    <small>{stamp(turn['started_at'])} · {len(rows)} 次调用</small></span></span>
    <span class="track"><b style="width:{amount/max(peak,1):.4%}"></b></span>
    <strong>{amount:,}</strong><span class="share">{pct(amount,total)}</span></summary>
    <div class="inside"><code>TurnId {escape(tid)}</code>
    <p>输入 {u['input_tokens']:,}　缓存命中率 {pct(u['cached_input_tokens'],u['input_tokens'])}　输出 {u['output_tokens']:,}</p>
    <div class="scroll"><table><thead><tr><th>序号</th><th>记录时间</th><th>缓存输入</th>
    <th>未缓存输入</th><th>输出</th><th>其中推理</th><th>总量</th></tr></thead>
    <tbody>{''.join(rows)}</tbody></table></div></div></details>"""


def render(report, labels):
    css = Path(__file__).with_name("paper.css").read_text(encoding="utf8")
    u = report["usage"]
    total = u["total_tokens"]
    threads = report["threads"]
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
        entries = "".join(turn_view(t, i, total, peak, labels)
                          for i, t in enumerate(thread["turns"], 1))
        parent = thread["parent_id"]
        parent_text = f"　父线程 {escape(parent)}" if parent else ""
        sections.append(f"""<section><div class="line"><h2>{name}</h2>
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
    <div class="meta">{len(threads)} 个线程　{len(turns)} 轮　{calls} 次调用</div></div>
    <div class="ring"><svg viewBox="0 0 160 160" aria-hidden="true">
    <g transform="rotate(-90 80 80)" fill="none" stroke-width="21">{''.join(rings)}</g>
    <ellipse cx="80" cy="80" rx="74" ry="73" transform="rotate(-23 80 80)" fill="none" stroke="#263f3c" stroke-width="1.6"/>
    <path d="M31 24 Q75 -14 131 26 M11 104 Q24 147 69 153" fill="none" stroke="#263f3c"/></svg>
    <div><strong>{rate}</strong><small>输入命中率</small></div></div><div><small>用量构成　占总量比例</small><ul>{legend}</ul></div></div>
    <div class="line tools"><span>按轮次查看用量</span><button id="toggle">全部展开</button></div>
    {''.join(sections)}
    <footer>统计截止于 {cutoff.isoformat(sep=' ',timespec='seconds')}（不含）。时间按导出设备时区显示。<br>
    缓存命中率按缓存输入占全部输入计算。各轮占比以全会话总量为分母。输出已包含推理用量。<br>
    每条累计用量增长记录计作一次调用。数据来自本机 Codex 日志。</footer></main>
    <script>
    const items = [...document.querySelectorAll('details')];
    const toggle = document.getElementById('toggle');
    const expanded = () => items.every(item => item.open);
    toggle.onclick = () => {{
      const open = !expanded();
      items.forEach(item => item.open = open);
    }};
    items.forEach(item => item.ontoggle = () => toggle.textContent = expanded() ? '全部收起' : '全部展开');
    document.getElementById('print').onclick = () => window.print();
    </script></html>"""
