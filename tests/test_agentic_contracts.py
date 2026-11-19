"""把 agent 契约变成会失败的测试——这是"纠正 → 规则"的最硬一层。

对应 Lauren Tan：宁可让错误在结构上不可能，也不要靠在 review 里记得。
"""
from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AG = ROOT / "agentic"

sys.path.insert(0, str(ROOT))

from bili_cli.cli import cli  # noqa: E402


def test_feature_map_matches_cli():
    """命令面变了却没重生成 map → 失败，逼 agent 先 map --write 再改行为。"""
    data = json.loads((AG / "feature_map.json").read_text(encoding="utf-8"))
    mapped = sorted(c["command"] for c in data["commands"])
    assert mapped == sorted(cli.commands), (
        "feature_map 与 CLI 漂移：先跑 `python agentic/verify.py map --write`\n"
        f"only_in_map={sorted(set(mapped) - set(cli.commands))} "
        f"only_in_cli={sorted(set(cli.commands) - set(mapped))}"
    )


def test_corrections_table_is_valid():
    """台账每行必须落在五层之一；converted 必须给 artifact。"""
    layers = {"codebase", "static-analysis", "rules", "skills", "style-guide"}
    text = (AG / "CORRECTIONS.md").read_text(encoding="utf-8")
    rows = []
    for line in text.splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or cells[0] in {"id", "---"} or set(cells[0]) <= {"-", ":"}:
            continue
        rows.append(cells)
    assert rows, "CORRECTIONS.md 里没有任何台账行"
    for c in rows:
        assert c[2] in layers, f"{c[0]} 的 layer={c[2]} 不在五层之内"
        assert c[3] in {"open", "converted"}, f"{c[0]} 的 status={c[3]} 非法"
        if c[3] == "converted":
            assert c[4] not in {"", "-", "—"}, f"{c[0]} 标 converted 却没有 artifact"


def test_agentic_docs_exist():
    """验证技能与铺路文档是环境的一部分：缺了就等于没有。"""
    for rel in ("AGENTS.md", "skills/verify-bili/SKILL.md", "FEATURE_MAP.md", "PLAYBOOK.md"):
        assert (AG / rel).exists(), f"缺少 agentic/{rel}"


def test_agentic_scripts_have_no_broad_except():
    """agentic 自身先做示范：不允许宽泛 except（错误必须显式上抛或显式分类处理）。"""
    for py in sorted(AG.rglob("*.py")):
        text = py.read_text(encoding="utf-8", errors="ignore")
        assert not re.search(r"except\s+Exception", text), f"{py.name} 出现宽泛 except"
        assert not re.search(r"except\s*:", text), f"{py.name} 出现裸 except"
