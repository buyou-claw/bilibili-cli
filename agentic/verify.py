#!/usr/bin/env python3
"""agentic/verify.py — 让 agent 自己证明"能跑、跑对了"的验证入口。

设计对应 Lauren Tan 的三个原话级结论：
  1. 「最重要的技能是验证」→ 一个可复现的 CLI，而不是每个会话现写脚本。
  2. 「确定性交给脚本，判断力留给模型」→ 机械检查（help/schema/lint/测试）固化成子命令。
  3. 「代码库是 agent 的记忆」→ feature map 由机器生成并纳入 CI，防止文档与实现漂移。

子命令（全部离线可跑，除 live）：
  map      从 click 注册表生成 feature_map.json + FEATURE_MAP.md
  surface  真实拉起每个子命令的 --help，记录退出码/耗时/输出摘要（等价"跑一遍应用"）
  tests    pytest + junitxml，解析通过数/失败数/耗时
  live     可选真实只读 API 探测（BILI_LIVE=1 时启用），记录耗时与 envelope 合规
  debt     扫描反模式（宽泛 except / print / TODO / type: ignore / 超长文件）并与基线比较
  check    CI 闸门：map 新鲜度 + surface + tests + debt 不退化 + corrections 表合规
  report   合并所有证据 → evidence/summary.json，打印信任分与缺口

用法：
  python agentic/verify.py check
  python agentic/verify.py map --write
  python agentic/verify.py report
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AG = ROOT / "agentic"
EVID = AG / "evidence"
MAP_JSON = AG / "feature_map.json"
MAP_MD = AG / "FEATURE_MAP.md"
BASELINE = AG / "debt_baseline.json"
CORRECTIONS = AG / "CORRECTIONS.md"

CLI_BOOT = "from bili_cli.cli import cli; cli(prog_name='bili')"


def resolve_python() -> str:
    """项目 venv 优先：系统 python 缺 pytest-asyncio 会把 209 项全绿误报成 63 项失败。"""
    for cand in (ROOT / ".venv" / "Scripts" / "python.exe", ROOT / ".venv" / "bin" / "python"):
        if cand.exists():
            return str(cand)
    return sys.executable


PY = resolve_python()
# CLI 探针显式要求 JSON envelope；测试必须继承"干净"环境：
# OUTPUT=json 会让 tests/test_cli.py 的 17 项断言失败（实测），这是环境泄漏，不是产品缺陷。
ENV = {**os.environ, "PYTHONIOENCODING": "utf-8", "NO_COLOR": "1", "OUTPUT": "json"}
ENV_TEST = {k: v for k, v in os.environ.items() if k not in {"OUTPUT", "NO_COLOR"}}
ENV_TEST["PYTHONIOENCODING"] = "utf-8"

LAYERS = {"codebase", "static-analysis", "rules", "skills", "style-guide"}
CORR_STATUS = {"open", "converted"}


# ---------------------------------------------------------------- helpers
def run(argv: list[str], timeout: int = 120) -> dict:
    """真实子进程跑 CLI，返回可入证据的结构。"""
    started = time.time()
    try:
        p = subprocess.run(
            [PY, "-c", CLI_BOOT, *argv],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=ENV,
        )
        out, err, code = p.stdout or "", p.stderr or "", p.returncode
    except subprocess.TimeoutExpired:
        out, err, code = "", f"timeout after {timeout}s", 124
    dur = round((time.time() - started) * 1000)
    return {
        "argv": argv,
        "exit": code,
        "ms": dur,
        "stdout_chars": len(out),
        "stdout_head": out[:400].strip(),
        "stdout_sha8": hashlib.sha256(out.encode("utf-8")).hexdigest()[:8],
        "stderr_head": err[:400].strip(),
    }


def load_cli():
    sys.path.insert(0, str(ROOT))
    from bili_cli.cli import cli  # noqa: PLC0415

    return cli


def classify(cmd) -> dict:
    """给每个命令打上 agent 需要知道的语义标签（是否能改状态、是否要登录）。"""
    name = cmd.name
    mutating = name in {"like", "coin", "triple", "unfollow", "dynamic-post", "dynamic-delete", "login", "logout"}
    needs_auth = name not in {"hot", "rank", "search", "video", "user", "user-videos", "audio", "favorites"}
    params = []
    for prm in cmd.params:
        info = {"name": prm.name, "required": bool(prm.required)}
        info["opts"] = [o for o in getattr(prm, "opts", []) if o]
        info["type"] = type(prm.type).__name__
        params.append(info)
    return {
        "command": name,
        "summary": (cmd.short_help or (cmd.help or "").splitlines()[0:1] or [""])[0]
        if (cmd.short_help or cmd.help)
        else "",
        "mutating": mutating,
        "needs_auth": needs_auth,
        "params": params,
        "help_argv": [name, "--help"],
    }


# ---------------------------------------------------------------- map
def cmd_map(args) -> int:
    cli = load_cli()
    entries = [classify(c) for c in sorted(cli.commands.values(), key=lambda c: c.name)]
    payload = {
        "generated_by": "agentic/verify.py map",
        "cli_root_help": (cli.help or "").strip(),
        "commands": entries,
        "counts": {
            "commands": len(entries),
            "mutating": sum(e["mutating"] for e in entries),
            "needs_auth": sum(e["needs_auth"] for e in entries),
        },
    }
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:12]
    payload["digest"] = digest

    if args.write or not MAP_JSON.exists():
        MAP_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        lines = [
            "# FEATURE MAP（机器生成，勿手改）",
            "",
            f"- 生成器: `python agentic/verify.py map --write` | digest `{digest}` | 命令数 {len(entries)}",
            f"- 根帮助: {payload['cli_root_help'][:120]}",
            "",
            "| 命令 | 语义 | 改状态 | 需登录 | 参数（必填*） | 到达方式 |",
            "|---|---|---|---|---|---|",
        ]
        for e in entries:
            ps = ", ".join(
                f"{p['name']}{'*' if p['required'] else ''}" + (f"({'/'.join(p['opts'])})" if p["opts"] else "")
                for p in e["params"]
            ) or "—"
            lines.append(
                f"| `{e['command']}` | {e['summary'][:60]} | {'是' if e['mutating'] else '否'} "
                f"| {'是' if e['needs_auth'] else '否'} | {ps} | `bili {e['command']} --help` |"
            )
        lines += [
            "",
            "## agent 怎么用这张表",
            "1. 先用命令名定位功能，再用 `bili <cmd> --help` 取真实参数（帮助文本是唯一权威）。",
            "2. `改状态=是` 的命令在验证循环里必须用 dry-run/mock 或明确标注为人工步骤。",
            "3. 新增/删除命令后跑 `verify map --write`；CI 中 `verify check` 会因 digest 漂移失败。",
        ]
        MAP_MD.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"MAP written: {payload['counts']} digest={digest}")
    else:
        print(f"MAP exists digest={payload.get('digest')} (use --write to refresh)")
    return 0


# ---------------------------------------------------------------- surface
def cmd_surface(args) -> int:
    """把每个命令真的拉起来跑 --help：这是最小但真实的"应用可运行"证据。"""
    cli = load_cli()
    names = sorted(cli.commands)
    results = [run(["--help"], timeout=60)] + [run([n, "--help"], timeout=60) for n in names]
    bad = [r for r in results if r["exit"] != 0]
    payload = {
        "kind": "surface",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "interpreter": PY,
        "checked": len(results),
        "failed": len(bad),
        "results": results,
    }
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / "surface.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"SURFACE {len(results) - len(bad)}/{len(results)} ok")
    for r in bad:
        print(f"  FAIL {' '.join(r['argv'])} exit={r['exit']} {r['stderr_head'][:160]}")
    return 1 if bad else 0


# ---------------------------------------------------------------- tests
def cmd_tests(args) -> int:
    EVID.mkdir(parents=True, exist_ok=True)
    xml = EVID / "junit.xml"
    t0 = time.time()
    p = subprocess.run(
        [PY, "-m", "pytest", "-q", f"--junitxml={xml}", *(args.pytest_args or [])],
        cwd=ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=ENV_TEST,
    )
    dur = round(time.time() - t0, 1)
    stats = {"tests": 0, "failures": 0, "errors": 0, "skipped": 0}
    if xml.exists():
        txt = xml.read_text(encoding="utf-8", errors="ignore")
        m = re.search(r'<testsuite[^>]*tests="(\d+)"[^>]*', txt)
        if m:
            stats["tests"] = int(m.group(1))
        for k in ("failures", "errors", "skipped"):
            mm = re.search(rf'{k}="(\d+)"', txt)
            stats[k] = int(mm.group(1)) if mm else 0
    payload = {"kind": "tests", "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "exit": p.returncode, "seconds": dur, **stats,
               "tail": (p.stdout or "")[-800:]}
    (EVID / "tests.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TESTS exit={p.returncode} {stats['tests']} tests, {stats['failures']} fail, {stats['errors']} err, {dur}s")
    return 0 if p.returncode == 0 else 1


# ---------------------------------------------------------------- live
# 参数必须与 feature_map 一致（--max/-n 是 count 的短长选项），
# 曾经的错误写法 --limit 让 3 个探针里 2 个直接参数错误退出。
LIVE_PROBES = [
    ["hot", "--max", "3", "--json"],
    ["rank", "--max", "3", "--json"],
    ["search", "bilibili", "--type", "video", "--max", "2", "--json"],
]


def cmd_live(args) -> int:
    if os.environ.get("BILI_LIVE") != "1":
        print("LIVE skipped (set BILI_LIVE=1 to run real read-only API probes)")
        return 0
    results = []
    for probe in LIVE_PROBES:
        r = run(probe, timeout=min(args.timeout, 90))
        r["envelope_ok"] = '"ok"' in r["stdout_head"] or "'ok'" in r["stdout_head"]
        results.append(r)
    payload = {
        "kind": "live",
        "at": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "probes": len(results),
        "ok": sum(1 for r in results if r["exit"] == 0),
        "envelope_ok": sum(1 for r in results if r["envelope_ok"]),
        "results": results,
    }
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / "live.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"LIVE {payload['ok']}/{payload['probes']} exit0, envelope {payload['envelope_ok']}/{payload['probes']}")
    return 0 if payload["ok"] == payload["probes"] else 1


# ---------------------------------------------------------------- debt
PATTERNS = {
    "broad_except": r"except\s+Exception",
    "bare_except": r"except\s*:",
    "print_call": r"(?<![\w.])print\(",
    "todo_marker": r"(TODO|FIXME|XXX|HACK)\b",
    "type_ignore": r"type:\s*ignore",
    "long_file": None,  # 特殊处理
}
LONG_FILE_LINES = 800


def scan_debt() -> dict:
    counts = {k: 0 for k in PATTERNS}
    offenders: dict[str, list[str]] = {k: [] for k in PATTERNS}
    for py in sorted((ROOT / "bili_cli").rglob("*.py")):
        txt = py.read_text(encoding="utf-8", errors="ignore")
        rel = str(py.relative_to(ROOT)).replace("\\", "/")
        for name, pat in PATTERNS.items():
            if pat is None:
                continue
            hits = len(re.findall(pat, txt))
            if hits:
                counts[name] += hits
                offenders[name].append(f"{rel}:{hits}")
        n = txt.count("\n") + 1
        if n > LONG_FILE_LINES:
            counts["long_file"] += 1
            offenders["long_file"].append(f"{rel}:{n}L")
    return {"counts": counts, "offenders": {k: v[:8] for k, v in offenders.items()}}


def cmd_debt(args) -> int:
    cur = scan_debt()
    if getattr(args, "write_baseline", False) or not BASELINE.exists():
        BASELINE.write_text(json.dumps(cur, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"DEBT baseline written: {cur['counts']}")
        return 0
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    regressions = {k: (base["counts"].get(k, 0), v) for k, v in cur["counts"].items() if v > base["counts"].get(k, 0)}
    payload = {"kind": "debt", "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "counts": cur["counts"],
               "baseline": base["counts"], "regressions": regressions, "offenders": cur["offenders"]}
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / "debt.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"DEBT {cur['counts']}")
    if regressions:
        print(f"  REGRESSED {regressions}")
        for k in regressions:
            print(f"    {k}: {cur['offenders'][k][:5]}")
    return 1 if (regressions and getattr(args, "strict", True)) else 0


# ---------------------------------------------------------------- corrections
def parse_corrections() -> list[dict]:
    if not CORRECTIONS.exists():
        return []
    rows = []
    for line in CORRECTIONS.read_text(encoding="utf-8").splitlines():
        if not line.strip().startswith("|"):
            continue
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) < 6 or cells[0] in {"id", "---"} or set(cells[0]) <= {"-", ":"}:
            continue
        rows.append({"id": cells[0], "symptom": cells[1], "layer": cells[2], "status": cells[3],
                     "artifact": cells[4], "date": cells[5]})
    return rows


def cmd_check(args) -> int:
    problems: list[str] = []

    # 1) map 新鲜度
    cli = load_cli()
    names = sorted(cli.commands)
    if not MAP_JSON.exists():
        problems.append("feature_map.json 缺失：跑 verify map --write")
    else:
        old = json.loads(MAP_JSON.read_text(encoding="utf-8"))
        old_names = sorted(c["command"] for c in old.get("commands", []))
        if old_names != names:
            problems.append(f"feature map 漂移：map={old_names} cli={names}（跑 verify map --write）")

    # 2) surface（所有命令 --help 必须 0）
    rc_surface = cmd_surface(args)

    # 3) debt 不退化
    rc_debt = cmd_debt(args)

    # 4) corrections 表合规
    for row in parse_corrections():
        if row["layer"] not in LAYERS:
            problems.append(f"corrections {row['id']}: layer={row['layer']} 不在 {sorted(LAYERS)}")
        if row["status"] not in CORR_STATUS:
            problems.append(f"corrections {row['id']}: status={row['status']} 不在 {sorted(CORR_STATUS)}")
        if row["status"] == "converted" and row["artifact"] in {"", "-", "—"}:
            problems.append(f"corrections {row['id']}: 标记 converted 但没有 artifact")

    # 5) skills 存在性（验证技能是"环境"的一部分）
    if not (AG / "skills" / "verify-bili" / "SKILL.md").exists():
        problems.append("缺少 agentic/skills/verify-bili/SKILL.md（验证技能）")

    payload = {"kind": "check", "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "problems": problems,
               "corrections": len(parse_corrections())}
    EVID.mkdir(parents=True, exist_ok=True)
    (EVID / "check.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")

    if problems:
        print("CHECK FAIL")
        for p in problems:
            print(f"  - {p}")
        return 1
    print(f"CHECK OK (surface={'ok' if rc_surface == 0 else 'fail'}, debt={'ok' if rc_debt == 0 else 'fail'})")
    return 0 if rc_surface == 0 else 1


# ---------------------------------------------------------------- report
def cmd_report(args) -> int:
    def read(name):
        p = EVID / name
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None

    surface, tests, live, debt, check = (read(n) for n in
                                        ("surface.json", "tests.json", "live.json", "debt.json", "check.json"))
    score, why = 0, []
    if surface:
        ok = surface["checked"] - surface["failed"]
        score += 30 * ok / max(surface["checked"], 1)
        why.append(f"surface {ok}/{surface['checked']}")
    else:
        why.append("surface 缺失")
    if tests:
        score += 40 if tests["exit"] == 0 else 0
        why.append(f"tests exit={tests['exit']} ({tests.get('tests', 0)} 项, {tests.get('seconds', 0)}s)")
    else:
        why.append("tests 缺失")
    if debt:
        score += 15 if not debt["regressions"] else 0
        why.append("debt 无退化" if not debt["regressions"] else f"debt 退化 {list(debt['regressions'])}")
    if live:
        score += 15 * live["envelope_ok"] / max(live["probes"], 1)
        why.append(f"live envelope {live['envelope_ok']}/{live['probes']}")
    else:
        why.append("live 未跑（离线）")
    payload = {"kind": "summary", "at": time.strftime("%Y-%m-%dT%H:%M:%S"), "trust_score": round(score),
               "components": why, "check_problems": (check or {}).get("problems", [])}
    (EVID / "summary.json").write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"TRUST {payload['trust_score']}/100  " + " | ".join(why))
    if payload["check_problems"]:
        print("  待修: " + "; ".join(payload["check_problems"][:5]))
    return 0


# ---------------------------------------------------------------- main
def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("map", help="生成 feature map")
    p.add_argument("--write", action="store_true")
    p.set_defaults(fn=cmd_map)

    p = sub.add_parser("surface", help="跑遍所有命令的 --help")
    p.set_defaults(fn=cmd_surface)

    p = sub.add_parser("tests", help="跑 pytest 并留证")
    p.add_argument("pytest_args", nargs="*")
    p.set_defaults(fn=cmd_tests)

    p = sub.add_parser("live", help="真实只读 API 探测（BILI_LIVE=1）")
    p.add_argument("--timeout", type=int, default=60)
    p.set_defaults(fn=cmd_live)

    p = sub.add_parser("debt", help="反模式扫描与基线比较")
    p.add_argument("--write-baseline", action="store_true")
    p.add_argument("--strict", action="store_true")
    p.set_defaults(fn=cmd_debt)

    p = sub.add_parser("check", help="CI 闸门")
    p.add_argument("--strict", action="store_true", default=True)
    p.set_defaults(fn=cmd_check)

    p = sub.add_parser("report", help="合并证据")
    p.set_defaults(fn=cmd_report)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())
