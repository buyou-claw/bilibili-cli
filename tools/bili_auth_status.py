"""Show how long the saved Bilibili login will last.

Reads ~/.bilibili-cli/credential.json, decodes the expiry timestamp embedded in
SESSDATA (`value,<expiry_ts>,<sig>*...`, URL-encoded), validates the session
against the API, and prints a one-screen report.

Exit codes: 0 = valid, 1 = needs re-login, 2 = no credential.

Usage: python tools/bili_auth_status.py [--json]
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
import urllib.parse
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent
sys.path.insert(0, str(REPO))

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

CRED = Path(os.path.expanduser("~/.bilibili-cli/credential.json"))
BACKUPS = [HERE.parent / "output" / "_auth" / "credential.backup.json",
           HERE.parent / "output" / "_auth" / "credential.backup2.json"]


def restore_if_missing() -> str | None:
    """If the primary credential is gone but a backup exists, put it back."""
    if CRED.exists():
        return None
    for b in BACKUPS:
        if b.exists():
            CRED.parent.mkdir(parents=True, exist_ok=True)
            CRED.write_bytes(b.read_bytes())
            try:
                CRED.chmod(0o600)
            except OSError:
                pass
            return str(b)
    return None


def fmt(ts: float) -> str:
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def sessdata_expiry(sessdata: str) -> int | None:
    raw = urllib.parse.unquote(sessdata or "")
    parts = raw.split(",")
    if len(parts) >= 2 and parts[1].isdigit():
        return int(parts[1])
    return None


async def api_check() -> tuple[bool | None, dict]:
    """Return (logged_in, profile). None = could not determine (network)."""
    try:
        from bili_cli import client as C
        from bili_cli.auth import get_credential
    except Exception as exc:  # noqa: BLE001
        return None, {"error": f"import failed: {exc}"}
    cred = get_credential("optional")
    if not cred or not cred.sessdata:
        return False, {}
    try:
        me = await C.get_self_info(cred)
        return True, me
    except Exception as exc:  # noqa: BLE001
        return None, {"error": f"{type(exc).__name__}: {exc}"}


async def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--restore", action="store_true",
                    help="restore from backup if the primary credential is missing")
    ap.add_argument("--backup", action="store_true",
                    help="refresh the backups from the current credential")
    args = ap.parse_args()

    if args.restore:
        src = restore_if_missing()
        print(f"restored from {src}" if src else "nothing to restore")

    if args.backup and CRED.exists():
        for b in BACKUPS:
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(CRED.read_bytes())
        print(f"backed up to {len(BACKUPS)} locations")

    if not CRED.exists():
        print("未登录：找不到", CRED)
        return 2

    d = json.loads(CRED.read_text(encoding="utf-8"))
    exp = sessdata_expiry(d.get("sessdata", ""))
    now = time.time()
    saved_at = d.get("saved_at") or 0
    days_left = round((exp - now) / 86400, 1) if exp else None

    ok, me = await api_check()
    report = {
        "credential_file": str(CRED),
        "uid": d.get("dedeuserid"),
        "name": me.get("name") if ok else None,
        "saved_at": fmt(saved_at) if saved_at else None,
        "sessdata_expires_at": fmt(exp) if exp else None,
        "days_left": days_left,
        "session_valid": ok,
        "has_refresh_token": bool(d.get("ac_time_value")),
        "api_note": me.get("error") if not ok else None,
    }

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if ok else 1

    print("=" * 46)
    print(" B 站登录状态")
    print("=" * 46)
    print(f" 账号        : {report['name'] or '（未能校验）'}  UID {report['uid']}")
    print(f" 凭证保存于  : {report['saved_at'] or '-'}")
    print(f" SESSDATA到期: {report['sessdata_expires_at'] or '无法解析'}")
    print(f" 剩余        : {days_left} 天" if days_left is not None else " 剩余        : 未知")
    print(f" 会话校验    : {'✅ 有效' if ok else ('❌ 失效/需重扫' if ok is False else '⚠️ 网络无法判定')}")
    print(f" 自动续期令牌: {'有' if report['has_refresh_token'] else '无（到期需重新扫码）'}")
    if report["api_note"]:
        print(f" 备注        : {report['api_note']}")
    print("-" * 46)
    if ok and days_left is not None:
        if days_left < 7:
            print(" 建议：7 天内重新扫码，避免整理任务中断。")
        else:
            print(" 结论：无需操作。到期前重扫一次即可（约 30 秒）。")
    print("=" * 46)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()))
