# Agent Skills

按需安装的技能合集。每个技能单独放在 `skills/<技能名>/`，可独立使用。

| Skill | 用途 |
| --- | --- |
| [codex-token-report](skills/codex-token-report/SKILL.md) | 按 SessionId 统计本地 Codex 用量，导出单文件离线 HTML 报告或 JSON 明细 |

## 在 Codex 中安装

复制下面这句话到 Codex，完成后重新启动 Codex。

> 用 $skill-installer 从 https://github.com/Bbbtt04/agent-skills 安装 skills/codex-token-report。

在需要分析的聊天里输入

> 用 $codex-token-report 按 SessionId 汇总当前会话的 Token 消耗，导出离线 HTML 报告。

默认导出一份极简手绘风格的 HTML 文件。用浏览器离线打开，查看主线程、子 Agent 和每轮对话的用量，点击轮次展开调用明细。可直接通过浏览器打印或另存为 PDF。查询和导出仅需 Python 3.10+ 标准库。

## 查看工具和 MCP

在报告里点击工具名称，可筛选并展开使用它的轮次。黄色行显示对应的时间、服务名、操作、状态和耗时。点击「清除筛选」恢复完整会话。终端命令、文件修改、网页搜索和 Agent 协作分别计数。

统计基于本地日志中的结构化完成事件，兼容部分旧版事件。相同线程内按事件 ID 去重。工具清单、命令参数、搜索内容和返回值不进入报告。日志只提供模型用量，无法把一整轮 Token 精确分摊给各个工具。并行操作的耗时可能重叠。

## 如何理解关联用量

Agent 线程表展示逐线程实测值。子 Agent 小计包含已识别父线程的所有子线程。工具表用同线程、同轮次的下一条模型响应衡量关联用量，包含上下文。只有响应时间和累计计数可以交叉核对时才关联。旧日志缺少匹配记录时显示缺失。

例如两个 MCP 操作并行完成后，下一次模型请求用了 1,000 Token。两个操作明细都展示这次请求，MCP 汇总只记 1,000。若期间还读取了 Skill 文档，这次请求也会出现在 Skill 和内置工具下。不同分类的占比可以重叠，无法据此推断删除某项工具能节省多少。Skill 只从成功的显式 SKILL.md 读取命令识别，自动加载和间接读取可能缺失，查看文档也可能被计入。

## 命令行

```sh
git clone https://github.com/Bbbtt04/agent-skills.git
cd agent-skills
python skills/codex-token-report/scripts/report.py --session YOUR_SESSION_ID -o 报告.html
```

将 `YOUR_SESSION_ID` 换成实际 ID。可从本机 `~/.codex/sessions/` 下的 rollout 文件名末尾找到线程 UUID。在 Codex 提供 CODEX_THREAD_ID 的终端里可省略 `--session`。省略 `-o` 会打印摘要，指定 `-o usage.report.json` 会保存结构化明细。

| 选项 | 行为 |
| --- | --- |
| `--home PATH` | 指定包含 sessions 和 archived_sessions 的目录，默认读取 CODEX_HOME 或 ~/.codex |
| `--before 2026-01-01T12:00:00+08:00` | 只统计该时刻之前的记录 |
| `--include-current` | 包含正在执行的报告轮次，截至脚本取数时 |
| `--labels labels.json` | 为 HTML 报告添加轮次主题。文件为 UTF-8 JSON 对象，例如 `{"turn-id-1": "分析缓存命中率"}`。默认按轮次和时间展示 |

## 统计口径

- 同一个 SessionId 下可能有多个 ThreadId。脚本读取每份日志首行元数据，并用父子关系补充旧格式的子线程。默认排除运行本次统计的活动轮次。
- 每个线程独立计算累计用量的增量，跳过重复快照。每条增长记录计作一次调用，日志缺失或合并会影响调用数。总量等于输入加输出，命中率等于缓存输入除以输入总量。
- 数据来自本机现存日志。报告包含 ID、时间、计数和可选的自定义主题。请使用脱敏的简短主题，公开展示前按需遮挡 ID。用量无法直接推算订阅账单。

## 维护合集

克隆仓库后，在仓库根目录执行 `python install.py codex-token-report`，把该技能链接到本机 `~/.agents/skills/`。Windows 使用目录联接，macOS 和 Linux 使用软链接。之后在仓库里修改或执行 `git pull` 即可同步。已有同名目录时脚本会停止。

新增技能时创建 `skills/<技能名>/SKILL.md`，在上表添加说明，再执行 `python install.py <技能名>`。提交前可运行 `python -m unittest discover -s tests`。测试使用模拟日志。
