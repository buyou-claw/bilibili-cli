# PLAYBOOK — 把 Lauren Tan 那套搬进你自己的项目

> 这份文件只回答一个问题：**明天早上九点，你要动哪个文件。**
> 汇总稿讲"她怎么做"；这份讲"你的仓库里对应什么"。
> 本仓库（bilibili-cli）已按本文落地一套完整示范：`agentic/` 目录 + `tests/test_agentic_contracts.py`。

---

## 一、为什么"知道了但用不上"——三条硬伤

| 硬伤 | 表现 | 她的原话对应的机制 |
|---|---|---|
| 没有**验证入口** | 改完代码靠"看着对"+ 人肉点一遍；每次让 agent 现写验证脚本，写法还不一样 | 「最重要的技能是验证」「没有 CLI，agent 会把整个世界重新造一遍」 |
| 没有**功能地图** | agent 不知道你的应用有哪些功能、用户怎么到达；面对"一小块截图 + 三个问号"只能猜 | Control Glass = CLI + feature map |
| 没有**纠正→规则的回路** | 同一个错误被纠正五次，第六次还犯；纠正只停留在对话里 | 「每次纠正，就去改厨房」；五层约束阶梯 |

三个都缺，就会陷入"1:1 babysit"那一档——这正是她说最难走出来的地方。

---

## 二、五个落点（本仓库已实现，可直接照搬）

| # | 视频里的概念 | 本仓库的落地物 | 验收标准（可执行） |
|---|---|---|---|
| 1 | 验证技能 + CLI | `agentic/verify.py`（`map/surface/tests/live/debt/check/report`） | `verify check` 退出码 0；`report` 出信任分 |
| 2 | Control Glass 的 feature map | `agentic/feature_map.json` + `FEATURE_MAP.md`（从 click 注册表生成） | 命令改名后 `check` 必失败，`map --write` 后恢复 |
| 3 | 代码库即记忆 / 反模式像病毒 | `agentic/AGENTS.md`（目录即约束 5 条硬规则）+ `verify debt` 基线 | `debt` 出现退化即失败 |
| 4 | 五层约束阶梯 | ruff + mypy + CI（已有）→ `tests/test_agentic_contracts.py`（新增）→ `AGENTS.md`（rules）→ `SKILL.md`（skills） | 四层全部有对应物；style guide 只留最软的一层 |
| 5 | 纠正台账 / gardener | `agentic/CORRECTIONS.md`（症状 → 层级 → artifact） | `check` 校验每行合规；`converted` 必须有落点 |

**真实收益（本仓库实测，不是估算）**

- 用系统 python 跑测试：**63 项失败**；用 `.venv`：**209 项全绿** → agent 若不知道这条，会误判"项目坏了"并开始乱改。现在写进了 `AGENTS.md` §0 和 `verify.py:resolve_python()`。
- shell 常驻 `OUTPUT=json`：**17 项断言失败** → 这是环境泄漏，不是产品 bug。现在 `verify.py` 用 `ENV_TEST` 隔离，并被记进 `CORRECTIONS.md` C-002。
- 命令面 24 个入口 `--help` 全部 0 退出（`surface`），这条基线让"注册漏了/参数写错"在秒级暴露，而不是等到用户报错。

---

## 三、7 天试点（每天 30–60 分钟，只许做一件事）

| 天 | 动作 | 产出 | 完成判据 |
|---|---|---|---|
| D1 | 把你的"跑起来看结果"的步骤写成 3 条命令（测试 / 启动 / 冒烟），合并进一个 `verify.py` | `verify tests` `verify surface` | 两条命令能跑出 JSON 证据 |
| D2 | 从框架注册表（click 路由 / Django urlconf / FastAPI app / React Router）自动导出功能清单 | `feature_map.json` + `FEATURE_MAP.md` | 命令/路由数与注册表一致 |
| D3 | 加闸门：map 漂移即失败 | 一条测试（`test_feature_map_matches_cli`） | 故意改一个命令名，测试变红 |
| D4 | 写 `AGENTS.md`：解释器、目录、硬规则三条（其余先空着） | `AGENTS.md` | agent 读它能不踩 D1 之前踩的坑 |
| D5 | `debt` 扫一遍反模式（宽泛 except / print / TODO / type: ignore / 超长文件），存基线 | `debt_baseline.json` | 人为加一个 `except Exception`，`debt` 变红 |
| D6 | 建 `CORRECTIONS.md`，把本周被纠正的 3–5 件事写进去，标好层级 | 台账 ≥3 行 | `check` 通过；至少 1 行 `converted` |
| D7 | 跑 `report`，记录第一个信任分，写进周报 | `evidence/summary.json` | 有一个可比对的基线数字 |

第二周开始只做两件事：把 `open` 的台账条目逐条 `converted`；把 `debt` 基线一点点往下压。

---

## 四、四个指标（都能用现有文件算，不用新工具）

| 指标 | 定义 | 采集方式 |
|---|---|---|
| **信任分** | surface 30 + tests 40 + debt 15 + live 15 | `python agentic/verify.py report` → `trust_score` |
| **返工率** | 一周内"改完又被要求改"的 PR 数 / 总 PR 数 | git log + 你的 review 记录；周维度，不求精确 |
| **验证覆盖** | 有 `evidence/` 证据支撑的 PR 数 / 总 PR 数 | PR 模板加一行"证据链接"，统计填写率 |
| **环境改动占比** | 改 `agentic/ lint/ CI/ 架构` 的 PR 数 / 总 PR 数 | git 路径过滤：`git log --name-only` 按目录分类 |

判断标准（她给的阈值，朴素版）：环境改动占比长期 <10% → 你还在 1:1 babysit；20–30% → 正在爬阶梯；返工率同步下降才是真的爬上去了。

---

## 五、别照抄的三件事

1. **全面禁注释**。她的代码库是 TypeScript + 极严 lint + 内部框架，注释被当"不真正解决"的借口。你的仓库如果注释承载了业务缘由（合规、历史坑、协议怪癖），禁注释等于把知识删掉。**正确迁移**：禁的是"解释 workaround 的注释"，不是所有注释 —— 用 `TODO(why)` 之类的强制格式替代。
2. **全自动 merge（暗工厂）**。前提是 PR 可 revert + 验证循环能跑起来 + 你有回滚演练。**正确迁移**：先只对"文档 / 依赖升级 / 测试补全"三类低风险 PR 开放自动合并，其余保持人工闸门。
3. **一次上五层约束**。她花了几个月建厨房才敢开餐厅。**正确迁移**：先只有第 1（结构）+ 第 2（静态分析）；rules 与 skills 等你有 3 条以上重复纠正再写。

---

## 六、换技术栈的等价物（"跑应用看结果"的通用翻译）

| 你的栈 | CLI / 验证入口 | feature map 的数据源 | 反模式扫描的抓手 |
|---|---|---|---|
| Python CLI（本仓库） | `verify.py` 拉起子命令 + pytest | click 注册表 | ruff + 自定义正则基线 |
| Web 前端（React/Vue） | Playwright：真点一遍关键路径，取 trace + 截图 + 控制台错误 | 路由表 + Storybook 索引 | eslint 自定义规则 + bundle 体积基线 |
| 后端 API | 契约测试（OpenAPI/pytest）+ 本地起服务打真实请求 | OpenAPI spec / 路由清单 | mypy/ruff + 慢查询基线 + N+1 检测 |
| 数据管道 | `dbt build` + 数据质量断言（唯一性/非空/环比阈值） | dbt manifest / lineage | 空值率、行数突变的阈值告警 |
| 移动端 | 模拟器跑主流程 + 截图基线（golden） | 页面清单 + 深链表 | detekt/eslint + 体积/启动时长基线 |

一行总结：**feature map 永远来自"框架自己的注册表"，永远别手写**；验证入口永远是一个命令，不是一个文档。

---

## 七、给 agent 的固定指令模板（复制粘贴用）

```text
任务：<一句话目标>
1) 先读 agentic/AGENTS.md 与 agentic/FEATURE_MAP.md，确认功能在哪、参数是什么；不要猜。
2) 报告你的执行计划（≤5 步），再动手。
3) 改完必须跑：verify surface + verify tests + verify report，并把 evidence/summary.json 的关键字段贴回来。
4) 若这次纠正暴露了环境缺陷，在 agentic/CORRECTIONS.md 加一行，并说明改哪一层。
禁止：用系统 python；改掉检查来让它变绿；没有证据就说"已修复"。
```

---

## 八、30 天验收清单（逐条勾）

- [ ] `verify check` 在 CI 里跑，PR 红/绿由它决定
- [ ] 命令/路由/页面数 == feature map 条目数，且漂移会红
- [ ] `AGENTS.md` 的硬规则 ≤10 条，每条都能被机器检查（否则降级为 style guide）
- [ ] `CORRECTIONS.md` 里 `converted` ≥5 条，`open` 里没有超过两周的僵尸条目
- [ ] `debt` 基线比 30 天前低（哪怕只低 10%）
- [ ] 至少 1 个低风险类别的 PR 走通了"自动验证 + 人工抽样"而不是逐行 review
- [ ] 你能用一句话说出"我最常纠正 agent 的那件事，被哪一层规则挡住了"
