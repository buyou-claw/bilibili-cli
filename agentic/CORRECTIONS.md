# CORRECTIONS — 纠正台账（每次人工介入都要留一行）

> 规则来自 Lauren Tan：「每次你看到一件本可以更好的事，就退一步想，我怎么把它变成一条 lint 规则 / 怎么让代码库让这件事不可能发生。」
> `python agentic/verify.py check` 会校验本表：`layer` 必须是 codebase / static-analysis / rules / skills / style-guide 之一；`status=converted` 必须写出 `artifact`。

| id | 症状（可复现的描述） | layer | status | artifact | date |
|---|---|---|---|---|---|
| C-001 | 用系统 python 跑 `pytest` 得到 63 项失败，用 `.venv` 得到 209 项全绿；agent 会误判"项目坏了" | codebase | converted | `agentic/verify.py:resolve_python()` 固定 `.venv` 解释器；`agentic/AGENTS.md` §0 | 2026-11-11 |
| C-002 | shell 里常驻 `OUTPUT=json` 会让 `tests/test_cli.py` 17 项断言失败（期望"需要登录"文案，实际拿到 JSON） | static-analysis | open | 待办：在 `tests/conftest.py` 加 autouse fixture 显式 `monkeypatch.delenv("OUTPUT")`；当前由 `verify.py` 的 `ENV_TEST` 隔离 | 2026-11-11 |
| C-003 | 新增/改名命令后 `feature_map.json` 与 `cli.py` 漂移，agent 按旧 map 找功能 | static-analysis | converted | `tests/test_agentic_contracts.py::test_feature_map_matches_cli`（CI 自动拦） | 2026-11-11 |
| C-004 | 反面教材：`bili_cli/` 里现存 12 处 `except Exception` 与 8 处 `print(`，agent 倾向照抄 | codebase | open | 下一步：新增处由 `verify debt` 拦截增长；清理按文件批次进行，每清一个文件把 baseline 下调 | 2026-11-11 |

## 怎么用这张表

1. 先写症状，再写"应改哪一层"——顺序是硬的：能靠结构解决的不要靠 lint，能靠 lint 的不要靠 rules，能靠 rules 的不要靠 review。
2. `open` 的条目必须有下一步；连续两周没有动作的，要么降级成 style-guide（承认要靠人），要么删掉（承认不值得做）。
3. 每次 `status` 变 `converted`，在 `artifact` 写清"哪个文件、哪一行/哪个函数"——这是下次 agent 能自证的前提。
