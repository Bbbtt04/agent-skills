---
name: codex-token-report
description: 按 SessionId 查询本地 Codex 聊天使用了哪些工具、MCP 和子 Agent，统计调用次数、耗时、状态及分轮 Token 与缓存分布，导出离线 HTML 或 JSON。Use for Codex session tool and token reports.
---

在用户工作目录运行本技能目录下的 `scripts/report.py`，将脚本路径解析为绝对路径。仅需 Python 3.10+ 标准库。脚本只读取本地日志。

- 查询当前会话用 `python "<技能目录>/scripts/report.py"`。默认使用 CODEX_THREAD_ID，排除正在执行的统计轮次。若无法确定当前 ID，向用户索取 ID，避免按修改时间猜测。
- 查询工具时读取摘要中的 tools，区分内置工具、MCP 的 server 和 name、Agent 协作。需要定位时按 JSON 中 threads[].turns[].tools 查看时间、状态和耗时。只报告可核实的事件，不能用整轮 Token 推算某个工具的独立消耗。
- 追问消耗来源时，child_usage 是有父线程的子 Agent 实测小计。related_usage 是操作完成后同线程同轮下一条模型响应的全部用量，含历史上下文。每类去重，各类可能重叠，不能相加或当作独立费用。Skill 只识别显式查阅 SKILL.md 的命令。缺失匹配时报告未知。
- 指定会话加 `--session ID`。按共享 SessionId 汇总主线程和可找到的子线程。指定时间加 `--before 2026-01-01T12:00:00+08:00`。要求实时快照时用 `--include-current`。
- 用户要求导出时默认加 `-o 报告.html`，生成极简手绘风格的单文件离线报告。已有文件请另取文件名。需要结构化明细时用 `-o usage.report.json`。省略 `-o` 时只打印摘要。
- HTML 默认按轮次和时间展示。若能从当前对话可靠确认主题，可先导出临时 JSON 获取 TurnId，再将对应关系写入临时 UTF-8 文件 `labels.json`，例如 `{"turn-id-1": "分析缓存命中率"}`。用相同的会话与截止时间参数，加 `--labels labels.json` 生成 HTML。仅填写可确认的简短脱敏主题，省略不确定的轮次、原文、姓名、路径和敏感标识。
- 汇报截止时间、SessionId、线程数、总量、缓存命中率及导出链接。交付 HTML 时说明可在浏览器中点击轮次展开调用明细，也可用浏览器打印或另存为 PDF。禁止把原始对话、工具内容或本地日志上传。
- 缓存输入已计入输入，推理已计入输出。累计量按相邻读数差值去重，每次正增量为一条用量记录。日志缺失或合并时，记录条数可能与实际请求数有差异。金额需要另有计价依据。
