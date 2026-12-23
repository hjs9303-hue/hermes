#!/usr/bin/env python3
"""0-token public institution free event/contest collector."""
import datetime, html, json, os, re, urllib.request

OUT_DIR = os.path.expanduser("~/.hermes/data/public_events")
NAS_DIR = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/공공이벤트"
os.makedirs(OUT_DIR, exist_ok=True)
os.makedirs(NAS_DIR, exist_ok=True)

SOURCES = [
    ("한푼줍줍_공공", "https://hanpun.xyz/h/public.html"),
    ("응모_공공", "https://hshsnoh-sketch.github.io/good---price---map/entries/"),
]

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=12) as r:
        return r.read().decode("utf-8", "ignore")

def strip_tags(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", s))).strip()

def collect():
    items = []
    for src, url in SOURCES:
        try:
            body = fetch(url)
        except Exception:
            continue
        for m in re.finditer(r"<li[^>]*>(.*?)</li>", body, re.S | re.I):
            raw = m.group(1)
            hm = re.search(r"""href=["'](https?://[^"']+)["']""", raw)
            link = hm.group(1) if hm else url
            txt = strip_tags(raw)
            if 12 <= len(txt) <= 220 and any(k in txt for k in ("마감", "퀴즈", "설문", "공모", "기프티콘", "커피", "상품권", "네이버페이", "만족도")):
                items.append({"source": src, "text": txt, "url": link})
        for m in re.finditer(r"""<a[^>]*href=["'](https?://[^"']+)["'][^>]*>(.*?)</a>""", body, re.S | re.I):
            link, raw = m.group(1), m.group(2)
            txt = strip_tags(raw)
            if 12 <= len(txt) <= 220 and any(k in txt for k in ("마감", "퀴즈", "설문", "공모", "기프티콘", "커피", "상품권", "네이버페이", "만족도")):
                items.append({"source": src, "text": txt, "url": link})
    seen, uniq = set(), []
    for it in items:
        k = it["text"][:40]
        if k not in seen:
            seen.add(k)
            uniq.append(it)
    today = datetime.date.today().isoformat()
    out = {"date": today, "count": len(uniq), "items": uniq[:40]}
    for d in (OUT_DIR, NAS_DIR):
        with open(os.path.join(d, "latest.json"), "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
    lines = [f"# 공공기관 무료 이벤트·공모전 ({today}, 0토큰 자동수집 {len(uniq)}건)\n"]
    for i, it in enumerate(uniq[:25], 1):
        lines.append(f"{i}. [{it['source']}] {it['text']} — {it['url']}")
    md = "\n".join(lines) + "\n"
    for d in (OUT_DIR, NAS_DIR):
        with open(os.path.join(d, "latest.md"), "w", encoding="utf-8") as f:
            f.write(md)
    print(f"PUBLIC_EVENT_OK date={today} count={len(uniq)}")
    return out

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    collect()
