"""Self-refreshing Bilibili QR login page.

Problem it solves: a QR code dies after 180 s, and a static image the user
opens later is already dead. This serves a tiny local page that always shows
the CURRENT code:

    http://127.0.0.1:8765/

The page polls /qr.png every 2 s (cache-busted), so when a code expires the
next one appears automatically — the user can scan whenever they are ready.

Poll semantics are explicit (bilibili-api's own mapping reports the success
payload code=0 as TIMEOUT):
    86101 waiting for scan / 86090 scanned wait confirm / 0 success / 86038 expired

On success the credential is saved via bili_cli.auth.save_credential and the
page switches to a success screen.

Usage: python bili_login_server.py [--port 8765]
"""
from __future__ import annotations

import argparse
import asyncio
import io
import json
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _find_repo_root(start: Path) -> Path:
    """Locate the bilibili-cli checkout (works wherever this file lives)."""
    for parent in [start, *start.parents]:
        if (parent / "bili_cli").is_dir() and (parent / "pyproject.toml").exists():
            return parent
    return start.parent


REPO = _find_repo_root(HERE)
# QR snapshots and state files stay out of the source tree.
ARTIFACTS = HERE / "artifacts"
ARTIFACTS.mkdir(parents=True, exist_ok=True)

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

sys.path.insert(0, str(REPO))

import qrcode  # noqa: E402
from bilibili_api.login_v2 import QrCodeLogin  # noqa: E402
from bilibili_api.utils.network import Api, Credential  # noqa: E402

from bili_cli import auth as A  # noqa: E402

POLL_URL = "https://passport.bilibili.com/x/passport-login/web/qrcode/poll"
LABELS = {86101: "等待扫码", 86090: "已扫码，请在手机上点「确认登录」",
          86038: "本轮码已过期，正在刷新…", 0: "登录成功"}

STATE = {
    "png": b"",
    "code": 86101,
    "label": "启动中…",
    "expire_in": 0,
    "generation": 0,
    "done": False,
    "uid": "",
    "error": "",
}
LOCK = threading.Lock()


def get_state() -> dict:
    with LOCK:
        return dict(STATE)


def set_state(**kw) -> None:
    with LOCK:
        STATE.update(kw)


PAGE = """<!DOCTYPE html>
<html lang="zh-CN"><head><meta charset="utf-8">
<title>B 站扫码登录</title>
<style>
 body{margin:0;font-family:-apple-system,"Segoe UI","Microsoft YaHei",sans-serif;
      background:#f5f6f8;color:#1a1a1a;display:flex;min-height:100vh;
      align-items:center;justify-content:center}
 .card{background:#fff;border-radius:16px;padding:28px 34px;box-shadow:0 8px 30px rgba(0,0,0,.08);
       text-align:center;max-width:420px}
 h1{font-size:18px;margin:0 0 4px;color:#12294a}
 .sub{font-size:12px;color:#6b7280;margin-bottom:18px}
 img{width:280px;height:280px;image-rendering:pixelated;border:1px solid #eef0f3;border-radius:8px}
 #status{margin-top:16px;font-size:14px;font-weight:600;color:#12294a;min-height:22px}
 #meta{margin-top:6px;font-size:12px;color:#9aa3af}
 .ok{color:#0a7f3f !important}
 .warn{color:#b45309 !important}
 ol{text-align:left;font-size:13px;color:#374151;line-height:1.7;margin:16px 0 0;padding-left:20px}
</style></head><body>
<div class="card">
  <h1>B 站扫码登录</h1>
  <div class="sub">二维码会自动刷新，随时扫当前这张都有效</div>
  <img id="qr" src="/qr.png" alt="QR">
  <div id="status">加载中…</div>
  <div id="meta"></div>
  <ol>
    <li>手机打开 <b>哔哩哔哩 App</b> → 右上角扫一扫</li>
    <li>扫码后，手机上点绿色的 <b>「确认登录」</b></li>
    <li>本页变绿即完成，回到对话即可</li>
  </ol>
</div>
<script>
async function tick(){
  const img = document.getElementById('qr');
  img.src = '/qr.png?t=' + Date.now();
  try{
    const r = await fetch('/status?t=' + Date.now());
    const s = await r.json();
    const el = document.getElementById('status');
    el.textContent = s.label;
    el.className = s.done ? 'ok' : (s.code === 86090 ? 'warn' : '');
    document.getElementById('meta').textContent =
      s.done ? ('已登录 UID ' + s.uid) : ('第 ' + s.generation + ' 张码 · 剩余 ' + s.expire_in + ' 秒');
    if (s.done) { clearInterval(timer); img.style.display='none'; }
  }catch(e){}
}
tick();
const timer = setInterval(tick, 2000);
</script></body></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):  # silence per-request noise
        pass

    def _send(self, code: int, body: bytes, ctype: str) -> None:
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/":
            self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        elif path == "/qr.png":
            s = get_state()
            if s["png"]:
                self._send(200, s["png"], "image/png")
            else:
                self._send(404, b"no qr yet", "text/plain")
        elif path == "/status":
            s = get_state()
            payload = {k: s[k] for k in ("code", "label", "expire_in",
                                         "generation", "done", "uid")}
            self._send(200, json.dumps(payload, ensure_ascii=False).encode("utf-8"),
                       "application/json; charset=utf-8")
        else:
            self._send(404, b"not found", "text/plain")


def png_bytes(link: str) -> bytes:
    qr = qrcode.QRCode(box_size=9, border=3,
                       error_correction=qrcode.constants.ERROR_CORRECT_M)
    qr.add_data(link)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


async def poll(qr_key: str) -> dict:
    res = await Api(url=POLL_URL, method="GET", verify=False,
                    credential=Credential()).update_params(
        qrcode_key=qr_key, source="main-fe-header").result
    return res if isinstance(res, dict) else {}


async def login_loop() -> None:
    generation = 0
    while True:
        generation += 1
        login = QrCodeLogin()
        await login.generate_qrcode()
        key = login._QrCodeLogin__qr_key  # type: ignore[attr-defined]
        link = login._QrCodeLogin__qr_link  # type: ignore[attr-defined]
        png = png_bytes(link)
        started = time.time()
        set_state(png=png, code=86101, label="等待扫码", generation=generation,
                  expire_in=175, done=False, error="")
        # spill a copy to disk too, so the code is greppable from tooling
        qr_path = ARTIFACTS / f"bili-login-qr-{time.strftime('%H%M%S')}.png"
        qr_path.write_bytes(png)
        (ARTIFACTS / "current-qr.txt").write_text(str(qr_path) + "\n", encoding="utf-8")
        print(f"[qr] generation {generation} -> {qr_path.name}", flush=True)

        last_code = -1
        while time.time() - started < 174:
            try:
                data = await poll(key)
            except Exception as exc:  # noqa: BLE001
                print(f"[poll] {type(exc).__name__}: {exc}", flush=True)
                await asyncio.sleep(2)
                continue
            code = data.get("code")
            if code != last_code:
                last_code = code
                label = LABELS.get(code, f"未知状态 {code}")
                set_state(code=code if code is not None else -1, label=label)
                print(f"[poll] {code} {label}", flush=True)

            if code == 0:
                url = str(data.get("url") or "")
                refresh = str(data.get("refresh_token") or "")
                cred = await A._credential_from_cross_domain(url, refresh)
                if cred is None or not cred.sessdata:
                    set_state(label="拿到 ticket 但换不到 cookie，正在重试…",
                              error="ticket exchange failed")
                    break
                A.save_credential(cred)
                set_state(done=True, uid=str(cred.dedeuserid),
                          label="登录成功", code=0, expire_in=0)
                (ARTIFACTS / "login-status.txt").write_text("DONE\n", encoding="utf-8")
                print(f"LOGIN OK uid={cred.dedeuserid}", flush=True)
                return

            set_state(expire_in=max(0, int(174 - (time.time() - started))))
            await asyncio.sleep(2)

        print("[qr] refreshing", flush=True)


async def amain(port: int) -> int:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(f"SERVING http://127.0.0.1:{port}/", flush=True)
    (ARTIFACTS / "login-server-url.txt").write_text(
        f"http://127.0.0.1:{port}/\n", encoding="utf-8")
    await login_loop()
    await asyncio.sleep(3600)
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    args = ap.parse_args()
    port = args.port
    for _attempt in range(6):
        try:
            return asyncio.run(amain(port))
        except OSError as exc:
            print(f"port {port} unavailable ({exc}); trying {port + 1}", flush=True)
            port += 1
    return 1


if __name__ == "__main__":
    sys.exit(main())
