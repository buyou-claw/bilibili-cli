# AGENTS.md

本仓库的 agent 契约分两层，**开工前按顺序读**：

1. `agentic/AGENTS.md` — 铺好的路：解释器、目录约束、硬规则、完成定义（DoD）。
2. `agentic/FEATURE_MAP.md` — 机器生成的功能地图：有哪些命令、参数是什么、哪些会改状态。

最小工作循环：

```bash
python agentic/verify.py map --write   # 命令面变了才需要
python agentic/verify.py surface       # 每个命令的 --help 必须退出码 0
python agentic/verify.py tests         # 必须全绿（用 .venv 解释器）
python agentic/verify.py report        # 出 trust_score；没有证据不许说"已修复"
```

要点：

- Python 解释器一律用 `.venv/Scripts/python.exe`；系统 python 缺 `pytest-asyncio`，会把 213 项全绿误报成 63 项失败。
- 不要常驻 `OUTPUT=json`；它会让 `tests/test_cli.py` 的 17 项断言失败（环境泄漏，不是产品 bug）。
- 每次被人纠正，在 `agentic/CORRECTIONS.md` 记一行，并尽量把它降级成会失败的测试或 lint 规则。
- 完整方法论与 7 天试点计划：`agentic/PLAYBOOK.md`。
