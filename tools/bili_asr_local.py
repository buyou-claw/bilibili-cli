#!/usr/bin/env python3
"""Local ASR for arbitrary bvids (GPU faster-whisper), writing skill-format raw files.

Usage:
  python bili_asr_local.py --up-dir analysis/x_123 --bvid BV...:en --bvid BV...:zh

Writes raw/<date>_<title>.json + .md (same schema as fetch_content.py).
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PROJ = Path(__file__).resolve().parents[1]
SKILL_SCRIPTS = PROJ / "skills" / "bili-up-analyst" / "scripts"
sys.path.insert(0, str(SKILL_SCRIPTS))

from _common import load_index, video_paths  # noqa: E402

import urllib.parse  # noqa: E402
import urllib.request  # noqa: E402

UA = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36",
    "Referer": "https://www.bilibili.com",
}


def fmt_ts(t: float) -> str:
    s = int(t)
    return f"{s // 60:02d}:{s % 60:02d}"


def _get_json(url: str, params: dict) -> dict:
    q = urllib.parse.urlencode(params)
    req = urllib.request.Request(f"{url}?{q}", headers=UA)
    with urllib.request.urlopen(req, timeout=25) as resp:
        return json.loads(resp.read().decode("utf-8"))


def video_meta(bvid: str) -> dict:
    r = _get_json("https://api.bilibili.com/x/web-interface/view", {"bvid": bvid})
    d = r.get("data") or {}
    pages = d.get("pages") or []
    return {"cid": pages[0]["cid"] if pages else None, "title": d.get("title", ""), "raw": d}


def audio_url(bvid: str, cid: int) -> str:
    r = _get_json(
        "https://api.bilibili.com/x/player/playurl",
        {"bvid": bvid, "cid": cid, "fnval": 16, "fourk": 1},
    )
    auds = ((r.get("data") or {}).get("dash") or {}).get("audio") or []
    if not auds:
        raise RuntimeError(f"no audio stream: {r.get('code')} {r.get('message')}")
    return sorted(auds, key=lambda x: -int(x.get("bandwidth") or 0))[0]["baseUrl"]


def download(url: str, dest: Path) -> int:
    req = urllib.request.Request(url, headers=UA)
    total = 0
    with urllib.request.urlopen(req, timeout=120) as resp, dest.open("wb") as fh:
        while True:
            chunk = resp.read(1 << 20)
            if not chunk:
                break
            fh.write(chunk)
            total += len(chunk)
    return total


def model_source() -> str:
    env = os.environ.get("BILI_ASR_MODEL", "")
    if env:
        return env
    cache = Path.home() / ".cache" / "bili-up-analyst" / "models"
    for pat in ("models--Systran--faster-whisper-large-v3", "models--*/snapshots/*"):
        hits = glob.glob(str(cache / pat))
        for h in hits:
            snaps = glob.glob(os.path.join(h, "snapshots", "*")) if "snapshots" not in h else [h]
            for s in snaps:
                if os.path.exists(os.path.join(s, "model.bin")):
                    return s
    return "small"


def _setup_cuda_dlls() -> None:
    """Expose pip-packaged nvidia cuBLAS/cuDNN DLLs (CT2 loads them lazily)."""
    import sysconfig

    base = sysconfig.get_paths()["purelib"]
    dirs = glob.glob(os.path.join(base, "nvidia", "*", "bin"))
    paths = []
    for d in dirs:
        try:
            os.add_dll_directory(d)
        except Exception:
            pass
        paths.append(d)
    if paths:
        os.environ["PATH"] = os.pathsep.join(paths + [os.environ.get("PATH", "")])


def transcribe(path: str, language: str, log=print):
    _setup_cuda_dlls()
    from faster_whisper import WhisperModel, BatchedInferencePipeline
    from _asr import _decode_16k

    src = model_source()
    device = os.environ.get("BILI_ASR_DEVICE", "cuda")
    ctype = os.environ.get("BILI_ASR_CTYPE", "float16")
    log(f"[asr] model={src} device={device} ctype={ctype} lang={language}")
    model = WhisperModel(src, device=device, compute_type=ctype)
    pipe = BatchedInferencePipeline(model=model)
    t0 = time.time()
    audio = _decode_16k(path)
    log(f"[asr] decoded {len(audio)/16000/60:.1f} min audio in {time.time()-t0:.0f}s")
    segments, info = pipe.transcribe(
        audio,
        language=language,
        batch_size=int(os.environ.get("BILI_ASR_BATCH", "8")),
        vad_filter=True,
        vad_parameters={"min_silence_duration_ms": 500},
        condition_on_previous_text=False,
        beam_size=1,
    )
    items = []
    started = time.time()
    last = 0.0
    for seg in segments:
        text = (seg.text or "").strip()
        if not text:
            continue
        items.append({"t": round(float(seg.start), 1), "text": text})
        if seg.end - last > 300:
            last = seg.end
            log(f"    asr {seg.end/60:.1f}/{info.duration/60:.1f} min ({time.time()-started:.0f}s)")
    return items


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--up-dir", required=True)
    ap.add_argument("--bvid", action="append", default=[], help="BVxxxx:lang (lang default zh)")
    args = ap.parse_args()

    up_dir = Path(args.up_dir).resolve()
    index = load_index(up_dir)
    rows = {r["bvid"]: r for r in index["videos"]}

    for spec in args.bvid:
        bvid, _, lang = spec.partition(":")
        lang = lang or "zh"
        row = rows.get(bvid)
        if row is None:
            print(f"SKIP {bvid} not in index", flush=True)
            continue
        paths = video_paths(up_dir, row)
        paths["raw_json"].parent.mkdir(parents=True, exist_ok=True)
        if paths["raw_json"].exists():
            cached = json.loads(paths["raw_json"].read_text(encoding="utf-8"))
            if cached.get("source") == "asr" and cached.get("chars", 0) > 1000:
                print(f"CACHED {bvid} chars={cached['chars']}", flush=True)
                continue
        meta = video_meta(bvid)
        url = audio_url(bvid, meta["cid"])
        tmp = Path(tempfile_path := str(PROJ / "output" / "_tmp2" / f"{bvid}.m4a"))
        tmp.parent.mkdir(parents=True, exist_ok=True)
        n = download(url, tmp)
        print(f"DL {bvid} {n/1e6:.1f} MB", flush=True)
        items = transcribe(str(tmp), lang, log=print)
        tmp.unlink(missing_ok=True)
        chars = sum(len(i["text"]) for i in items)
        data = {
            "bvid": bvid,
            "title": row.get("title", ""),
            "pubdate": row.get("pubdate", ""),
            "duration": row.get("duration", ""),
            "is_pay": bool(row.get("is_pay")),
            "source": "asr",
            "ai_summary": "",
            "items": items,
            "chars": chars,
        }
        paths["raw_json"].write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        md = [
            f"# {data['title']}",
            "",
            f"- bvid: {bvid} | 发布: {data['pubdate']} | 时长: {data['duration']}",
            f"- 来源: asr | 字数: {chars}",
            "",
        ]
        md += [f"[{fmt_ts(i['t'])}] {i['text']}" for i in items]
        paths["raw_md"].write_text("\n".join(md) + "\n", encoding="utf-8")
        print(f"DONE {bvid} chars={chars} -> {paths['raw_md'].name}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
