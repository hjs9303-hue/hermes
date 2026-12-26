#!/usr/bin/env python3
import argparse, json, os, pathlib, re, subprocess, sys, tempfile, urllib.request

def clean_vtt(text):
    lines = []
    seen = set()
    for line in text.splitlines():
        s = line.strip()
        if not s or s.startswith(("WEBVTT", "Kind:", "Language:")) or "-->" in s or s.isdigit():
            continue
        s = re.sub(r"<[^>]+>", "", s)
        if s and s not in seen:
            seen.add(s)
            lines.append(s)
    return " ".join(lines)

def main():
    ap = argparse.ArgumentParser(description="Extract YouTube metadata+subtitles and summarize via Hermes free model")
    ap.add_argument("url")
    ap.add_argument("--lang", default="ko,en")
    ap.add_argument("--raw-only", action="store_true")
    ap.add_argument("--model", default="upstage/solar-mini-4-5:free")
    ap.add_argument("--notify", action="store_true", help="Post summary event to /events")
    args = ap.parse_args()

    with tempfile.TemporaryDirectory() as td:
        meta_cmd = ["yt-dlp", "--dump-single-json", "--no-download", "--skip-download", "--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416", args.url]
        meta_p = subprocess.run(meta_cmd, capture_output=True, text=True, timeout=60)
        meta = json.loads(meta_p.stdout) if meta_p.returncode == 0 and meta_p.stdout.strip() else {}
        title = meta.get("title", "unknown")
        dur = meta.get("duration_string", str(meta.get("duration", "?")))
        channel = meta.get("channel", meta.get("uploader", "?"))

        sub_cmd = ["yt-dlp", "--skip-download", "--extractor-args", "youtubepot-bgutilhttp:base_url=http://127.0.0.1:4416", "--write-subs", "--write-auto-subs", "--sub-langs", args.lang, "--sub-format", "vtt", "-o", f"{td}/sub.%(ext)s", args.url]
        subprocess.run(sub_cmd, capture_output=True, text=True, timeout=90)
        vtts = sorted(pathlib.Path(td).glob("*.vtt"))
        transcript = clean_vtt(vtts[0].read_text(encoding="utf-8", errors="ignore")) if vtts else ""

    if not transcript:
        out = {"ok": False, "title": title, "channel": channel, "duration": dur, "error": "no_subtitles_found"}
        print(json.dumps(out, ensure_ascii=False))
        return 1

    if args.raw_only:
        print(json.dumps({"ok": True, "title": title, "channel": channel, "duration": dur, "chars": len(transcript), "transcript": transcript[:20000]}, ensure_ascii=False))
        return 0

    prompt = (
        f"아래 유튜브 영상 자막을 한국어로 핵심만 깔끔히 1차 요약해 줘.\n"
        f"제목: {title} | 채널: {channel} | 길이: {dur}\n"
        f"형식: 1) 한줄 결론 2) 핵심 포인트 3~5개(수치·근거 포함) 3) 타임라인/주제 흐름\n\n"
        f"자막:\n{transcript[:120000]}"
    )
    hermes_bin = str(pathlib.Path.home() / ".local/bin/hermes")
    res = subprocess.run([hermes_bin, "-m", args.model, "-z", prompt], capture_output=True, text=True, timeout=180)
    if res.returncode != 0:
        res = subprocess.run([hermes_bin, "-m", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning", "-z", prompt], capture_output=True, text=True, timeout=180)

    summary = res.stdout.strip()
    out = {"ok": res.returncode == 0, "title": title, "channel": channel, "duration": dur, "chars": len(transcript), "summary": summary}
    print(json.dumps(out, ensure_ascii=False))

    if args.notify:
        try:
            def _load_bridge_token():
                import os as _os
                _v = _os.environ.get('PICKLE_BRIDGE_TOKEN')
                if _v:
                    return _v
                try:
                    with open(_os.path.expanduser('~/.hermes/.env'), encoding='utf-8') as _f:
                        for _l in _f:
                            if _l.startswith('PICKLE_BRIDGE_TOKEN='):
                                return _l.split('=',1)[1].strip().strip(chr(34)).strip(chr(39))
                except OSError as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
                return ''
            tok = os.environ.get("PICKLE_BRIDGE_TOKEN", _load_bridge_token())
            req = urllib.request.Request("http://127.0.0.1:8090/events", data=json.dumps({"source":"hermes","task":f"유튜브 요약 완료: {title[:30]}","status":"done","summary":summary[:300]}).encode(), headers={"Authorization":f"Bearer {tok}","Content-Type":"application/json"})
            urllib.request.urlopen(req, timeout=10)
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return 0 if res.returncode == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
