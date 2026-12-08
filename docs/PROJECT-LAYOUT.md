# 项目布局（本地开发视图）

本仓库是 `bilibili-cli`（B 站命令行 + Agent Skill）的源码克隆，同时被当作**本地知识整理工作区**使用。
本文件说明各目录的归属与清理规则；与上游（`public-clis/bilibili-cli`）保持一致的只有「上游代码」一栏。

## 目录地图

```
bilibili-cli/
├── bili_cli/               # ★ 上游代码：Python 包（cli / client / auth / payloads / formatter）
├── tests/                  # ★ 上游代码：pytest 用例（test_*.py，conftest.py）
├── docs/                   # 本仓库文档（QR 登录实测记录、本文件）
│   ├── bilibili-qr-login.md
│   └── PROJECT-LAYOUT.md
├── skills/                 # ← 外部 Skill（vendored，纯拷贝，无嵌套 .git）
│   ├── README.md           #   上手用法 + 上游同步步骤
│   └── bili-up-analyst/    #   UP 主认知档案流水线（依赖本项目的 bili_cli）
├── tools/                  # ← 本地工具脚本（不进包）
│   ├── bili_login_server.py    # 自刷新扫码登录页（http://127.0.0.1:8765/）
│   ├── bili_auth_status.py     # 查看当前凭证剩余有效期
│   └── artifacts/              #   运行时产物：QR 截图、login-status.txt 等（gitignore）
├── analysis/               # ← bili-up-analyst 的分析产物根目录（gitignore，按需生成）
├── output/                 # ← 视频内容整理库，按**视频标题**归档（gitignore，体积大）
│   ├── README.md           #   总索引：目录 ↔ 标题 ↔ 来源 BV ↔ 交付物
│   ├── Matt-Pocock直播实战-从零搭建一个项目/
│   ├── Mac-Studio只跑大模型-史诗级浪费/
│   ├── RTX-Spark性能分析-笔吧评测室/
│   ├── Chris-Creamer-订单流交易/           #   专题：B 站解读 + YouTube 原片 + 综述
│   └── 李录-演讲访谈合集/                  #   专题：10 场演讲/访谈，每场一目录
├── _local/                 # ← 纯本地杂物（gitignore）：临时脚本、抓来的杂项资料、cookies
├── SKILL.md                # ★ 上游：bilibili-cli 自身作为 Agent Skill 的清单
├── README.md / SCHEMA.md / CHANGELOG.md / LICENSE / pyproject.toml / uv.lock
└── .venv/ .asr-venv/       # 本地虚拟环境（gitignore）
```

★ = 上游内容，尽量不动；← = 本机新增，可自由整理。

## 各目录的"属于谁"

| 目录 | 提交到 git？ | 说明 |
| --- | --- | --- |
| `bili_cli/` `tests/` | 是 | 改了就按上游风格提 PR/保持 diff 干净 |
| `skills/` | 是（vendored） | 上游更新用 `skills/README.md` 里的同步脚本覆盖，不在副本里直接改 |
| `docs/` | 是 | 实测记录与布局说明 |
| `tools/*.py` | 是 | 本地工具，脚本自己找仓库根（无需设置 PYTHONPATH） |
| `tools/artifacts/` | 否 | 运行时产物，随时可删 |
| `analysis/` | 否 | bili-up-analyst 输出（`<昵称>_<UID>/index.json`、`raw/`、`notes/`、`report.md`…） |
| `output/` | 否 | 视频内容整理库（按标题归档，含音视频中间文件，单次可达 GB 级）；索引见 `output/README.md` |
| `_local/` | 否 | 杂物区：`.b64` 编码笔记、试验性脚本 |
| `.venv/` `.asr-venv/` | 否 | 主环境 / 带 faster-whisper 的 ASR 环境 |

## 常用入口

```powershell
# CLI（走项目 venv，源码即时生效）
.\.venv\Scripts\python.exe -m bili_cli.cli status --yaml
.\.venv\Scripts\python.exe -m bili_cli.cli user-videos 946974 --max 3 --yaml

# 扫码登录（自刷新页面；QR 与状态写在 tools\artifacts\）
.\.venv\Scripts\python.exe tools\bili_login_server.py --port 8765

# 凭证剩余有效期
.\.venv\Scripts\python.exe tools\bili_auth_status.py

# 测试 / 静态检查
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check bili_cli tests tools
```

## 清理建议

按体积从大到小（全是 gitignore 的东西，删掉不影响代码）：

```powershell
# 1) 音视频中间文件最大头（当前约 1.7 GB：.wav 1.1 GB / .m4s 450 MB / .mp4 149 MB；
#    删后重跑各目录 tools/fetch_audio.py + transcribe.py 即可再生）
Remove-Item -Recurse -Force "output\Matt-Pocock直播实战-从零搭建一个项目\audio.m4s",
                             "output\Matt-Pocock直播实战-从零搭建一个项目\audio16k.wav"
# 2) ASR 环境（约 2.2 GB，需要本地转写时再建）
Remove-Item -Recurse -Force .asr-venv
# 3) 工具产物与杂物
Remove-Item -Recurse -Force tools\artifacts\auth-legacy\*, _local\scratch -ErrorAction SilentlyContinue
# 4) 缓存
Remove-Item -Recurse -Force .mypy_cache, .pytest_cache, .ruff_cache
```

`output/**/*.docx|*.md|*.pdf` 是可交付成果，删音频后仍可用；各目录 README 里标了音频文件用途，
删了就是"已清理"状态，需要时重跑该目录 `tools/` 下的 `fetch_audio.py` / `transcribe.py`。
