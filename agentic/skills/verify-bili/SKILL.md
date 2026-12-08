---
name: verify-bili
description: 在本仓库修改代码后，用一条命令拿到"能跑、跑对了"的实证证据（feature map / surface / tests / debt），并在证据不全时禁止宣称完成。
---

# verify-bili — 验证技能

> 对应 Lauren Tan：「最该放进工具箱的技能就是验证」；「技能就是 Markdown，没有魔法」。
> 本文件是给人读的流程；机械部分全部固化成 `python agentic/verify.py`。

## 什么时候用它

- 修改了 `bili_cli/` 下任何文件之后（不含纯文档）。
- 新增/删除/改名任何 click 命令或参数之后。
- 你（agent）准备说"完成/通过/已修复"之前。
- 人类报 bug、你要先复现时。

## 三步循环（不要跳步）

```
1) 定位   python agentic/verify.py map --write      # 先看 feature map，确认功能在哪、参数是什么
2) 验证   python agentic/verify.py surface           # 所有命令 --help 是否仍可拉起（真实进程）
          python agentic/verify.py tests             # 209 项测试（用 .venv 解释器）
3) 留证   python agentic/verify.py report            # 生成 evidence/summary.json（信任分 + 缺口）
```

改到命令/参数时，`verify check` 会因 feature map digest 漂移而失败——这是设计，不是麻烦：
先跑 `map --write`，再跑 `check`，让"文档跟随实现"成为一条机械规则。

## 证据要求（硬性）

宣称完成时必须能贴出：

1. `evidence/summary.json` 里的 `trust_score` 与 `components`；
2. `evidence/tests.json` 的 `tests/failures` 与 `interpreter`；
3. 若动了命令面：`evidence/surface.json` 的 `checked/failed`；
4. 若改了行为：新增/修改的测试名 + 一句话说明它验证了什么。

证据缺失或缺一项 → 结论只能是"未验证"，不能是"应该没问题"。

## 常见误判（都是实测踩过的坑）

| 现象 | 真实原因 | 正确做法 |
|---|---|---|
| 209 项里 63 项失败 | 用了系统 python（C:\Python314），缺 pytest-asyncio | `verify.py` 已固定 `.venv` 解释器；手工跑也要用 `.venv/Scripts/python.exe -m pytest` |
| 17 项断言失败（`需要登录` 不在输出里） | 环境变量 `OUTPUT=json` 泄漏进测试 | 测试继承干净环境（`ENV_TEST`）；不要在 shell 里常驻 `OUTPUT=json` |
| `--help` 有输出但退出码非 0 | click 用法错误 | 看 `evidence/surface.json` 的 `stderr_head`，修参数定义 |
| `check` 报 map 漂移 | 命令变了没重生成 | `map --write` 后重跑 `check` |

## 什么时候停

- `check` 绿 + `report` 信任分 ≥ 90 → 可以进入 review。
- 只有 `tests` 绿、`surface` 没跑 → 命令面未验证，最多算"局部通过"。
- `debt` 出现退化（宽泛 except / print / type: ignore 变多）→ 先加规则止血，再说功能完成。

## 不要做的事

- 不要每次会话现写验证脚本（Lauren：「agent 会把整个世界重新造一遍」）。
- 不要把"我看了一眼代码觉得对"当证据。
- 不要为了让检查变绿去改检查；改的是代码或规则，并在 `CORRECTIONS.md` 记一行。
