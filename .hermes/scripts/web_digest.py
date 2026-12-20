#!/usr/bin/env python3
import argparse, json, pathlib, re, subprocess, sys, urllib.request
from bs4 import BeautifulSoup
def main():
    ap = argparse.ArgumentParser(description="Fetch URL text and summarize via Hermes")
    ap.add_argument("url")
    ap.add_argument("--raw-only", action="store_true")
    args = ap.parse_args()
    req = urllib.request.Request(args.url, headers={"User-Agent": "Mozilla/5.0"})
    html = urllib.request.urlopen(req, timeout=20).read().decode("utf-8", errors="ignore")
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script","style","nav","footer","header"]): t.decompose()
    title = soup.title.string.strip() if soup.title and soup.title.string else args.url
    text = re.sub(r"\s+", " ", soup.get_text(" ")).strip()
    if args.raw_only:
        print(json.dumps({"ok": True, "title": title, "chars": len(text), "text": text[:15000]}, ensure_ascii=False))
        return 0
    hb = str(pathlib.Path.home() / ".local/bin/hermes")
    p = f"다음 웹페이지 본문을 한국어로 핵심 5줄 요약해 줘.\n제목: {title}\n본문:\n{text[:80000]}"
    r = subprocess.run([hb, "-m", "upstage/solar-mini-4-5:free", "-z", p], capture_output=True, text=True, timeout=120)
    print(json.dumps({"ok": r.returncode==0, "title": title, "chars": len(text), "summary": r.stdout.strip()}, ensure_ascii=False))
    return 0 if r.returncode==0 else 1
if __name__ == "__main__": sys.exit(main())
