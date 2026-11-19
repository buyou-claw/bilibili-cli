# AGENTS.md — 本仓库的"铺好的路"（paved path）

> 目标对应 Lauren Tan：「把代码库设计成让 agent 默认做对的事」，以及「每当你在纠正 agent，就从五层里找最有效的一层改环境」。
> 读它比读整个仓库便宜；冲突时以本文件 + `feature_map.json` 为准。

## 0. 先决条件（做错会浪费你半小时代码）

| 事项 | 正确做法 | 错误做法 |
|---|---|---|
| Python 解释器 | `.venv/Scripts/python.exe`（含 pytest / ruff / mypy） | 系统 `python`（C:\Python314，缺 pytest-asyncio，209 项会误报 63 项失败） |
| 测试命令 | `.venv/Scripts/python.exe -m pytest -q` | 直接 `pytest`（可能命中别的解释器） |
| 输出格式 | 命令里显式 `--json` / `--yaml` | 在 shell 里常驻 `OUTPUT=json`（会污染测试断言） |
| 网络/登录 | 默认离线：走 mock 与 `tests/`；真实 API 只在 `BILI_LIVE=1` 时探测 | 在单测里打真实接口 |

## 1. 目录即约束（新代码只能落在这里）

```
bili_cli/
  cli.py          # 只做注册：cli.add_command(...)；不写业务
  commands/       # 一个子命令一个文件；参数、输出、错误处理都在这里
  client.py       # 所有网络调用；命令层不许直接 import bilibili_api
  formatter.py    # 输出 envelope（ok/schema_version/data/error）与 rich/yaml/json 渲染
  auth.py         # 凭据读取/校验；命令层不碰 cookie 细节
  payloads.py     # 数据结构归一化
tests/            # 每个 command 文件对应 test_<name>.py
agentic/          # 验证入口与 agent 契约（本目录）
```

**硬规则**
1. 新增命令 = `commands/<name>.py` + `cli.py` 一行注册 + `tests/test_<name>.py` + `verify map --write`，四件事缺一不可。
2. 命令层禁止直接 `print()`；一律走 `formatter`（`debt` 会数 `print_call`）。
3. 禁止新增 `except Exception`（现存 12 处是待清债；`debt` 基线会拦增长）。
4. 网络错误必须映射到 `exceptions.py` 的既有类型，不许就地 raise RuntimeError。
5. 需要登录的命令必须在未登录时给固定文案 `需要登录`（测试依赖此契约）。

## 2. 验证闭环（宣称完成前必须跑）

```bash
python agentic/verify.py map --write     # 命令面变了才需要
python agentic/verify.py surface         # 24 个 --help 必须全 0
python agentic/verify.py tests           # 209 项必须全绿
python agentic/verify.py report          # trust_score 与缺口
```

完成定义（DoD）：`check` 绿 + `report` 信任分 ≥90 + 证据文件已更新。否则只能说"未验证"。

## 3. 纠正 → 规则（每一条人工介入都要落地）

当你被人纠正、或发现自己反复做同一件错事：

1. 在 `agentic/CORRECTIONS.md` 加一行：症状 / 应改哪一层 / 状态 / 落到哪个文件。
2. 优先改**最硬的一层**：代码库结构（让它不可能发生）> 静态分析（lint/mypy/CI）> rules（本文件）> skills > style guide（只靠人 review）。
3. 能在 `tests/test_agentic_contracts.py` 里加一条断言的，就不要只写文档。

## 4. 不要做的事

- 不要为了通过检查去改检查（`verify.py` 的阈值、baseline 都不是橡皮图章）。
- 不要在 `bili_cli/` 里引入新的第三方依赖而不更新 `pyproject.toml` + CI。
- 不要把 `agentic/evidence/` 提交进仓库（属运行产物，`.gitignore` 已排除）。
- 不要手改 `feature_map.json` / `FEATURE_MAP.md`（机器生成）。
