---
name: codex-token-report
description: 按 SessionId 汇总本地 Codex 会话的 Token 消耗，查看主线程和子 Agent、各轮对话与逐次调用的输入、输出及缓存分布。用于查询当前或指定聊天用量、导出离线 HTML 报告或 JSON。Use for local Codex session token usage reports.
---

在用户工作目录运行本技能目录下的 `scripts/report.py`，将脚本路径解析为绝对路径。仅需 Python 3.10+ 标准库。脚本只读取本地日志。

- 查询当前会话用 `python "<技能目录>/scripts/report.py"`。默认使用 CODEX_THREAD_ID，排除正在执行的统计轮次。若无法确定当前 ID，向用户索取 ID，避免按修改时间猜测。
- 指定会话加 `--session ID`。按共享 SessionId 汇总主线程和可找到的子线程。指定时间加 `--before 2026-01-01T12:00:00+08:00`。要求实时快照时用 `--include-current`。
- 用户要求导出时默认加 `-o 报告.html`，生成极简手绘风格的单文件离线报告。已有文件请另取文件名。需要结构化明细时用 `-o usage.report.json`。省略 `-o` 时只打印摘要。
- HTML 默认按轮次和时间展示。若能从当前对话可靠确认主题，可先导出临时 JSON 获取 TurnId，再将对应关系写入临时 UTF-8 文件 `labels.json`，例如 `{"turn-id-1": "分析缓存命中率"}`。用相同的会话与截止时间参数，加 `--labels labels.json` 生成 HTML。仅填写可确认的简短脱敏主题，省略不确定的轮次、原文、姓名、路径和敏感标识。
- 汇报截止时间、SessionId、线程数、总量、缓存命中率及导出链接。交付 HTML 时说明可在浏览器中点击轮次展开调用明细，也可用浏览器打印或另存为 PDF。禁止把原始对话、工具内容或本地日志上传。
- 缓存输入已计入输入，推理已计入输出。累计量按相邻读数差值去重，每次正增量为一条用量记录。日志缺失或合并时，记录条数可能与实际请求数有差异。金额需要另有计价依据。
