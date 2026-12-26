#!/usr/bin/env python3
"""0원·1초 전수 속패턴 X-ray 감사기 (WARN-only rc=0).
대시보드와 scripts 전체의 구조·비대화·하드코딩·금지문구·묵은 데이터를 한 방에 수백~수천 건 단위로 탐지.
롤백: XRAY_DEEP_V1=0
"""
import os, pathlib, re, time, json

if os.environ.get("XRAY_DEEP_V1", "1") == "0":
    raise SystemExit(0)

dash = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")
scripts = pathlib.Path("/home/fred9303/.hermes/scripts")
now = time.time()

gods, hex_hits, alert_hits, clog_hits, inline_big, stale_jsons, big_py = [], [], [], [], [], [], []
for p in dash.glob("*"):
    if p.is_file() and p.suffix in (".html", ".js", ".css") and ".bak" not in p.name and p.stat().st_size >= 100_000:
        gods.append((p.stat().st_size // 1024, p.name))
for p in (dash / "static" / "shared").glob("*") if (dash / "static" / "shared").exists() else []:
    if p.is_file() and p.suffix in (".js", ".css") and ".bak" not in p.name and p.stat().st_size >= 100_000:
        gods.append((p.stat().st_size // 1024, f"shared/{p.name}"))
gods.sort(reverse=True)

baks_dash = [p for p in dash.rglob("*") if p.is_file() and (".bak" in p.name or ".orig" in p.name or ".tmp" in p.name)]
baks_scr = [p for p in scripts.rglob("*") if p.is_file() and (".bak" in p.name or ".orig" in p.name or ".tmp" in p.name)]
bak_mb = round((sum(p.stat().st_size for p in baks_dash) + sum(p.stat().st_size for p in baks_scr)) / 1048576, 1)

for p in sorted(dash.glob("*.html")):
    if ".bak" in p.name:
        continue
    t = p.read_text(encoding="utf-8", errors="ignore")
    n_hex = len(re.findall(r"#[0-9a-fA-F]{6}\b", t))
    if n_hex >= 10:
        hex_hits.append((n_hex, p.name))
    n_al = len(re.findall(r"\b(?:alert|confirm|prompt)\s*\(", t))
    if n_al:
        alert_hits.append((n_al, p.name))
    n_cl = len(re.findall(r"console\.log\s*\(", t))
    if n_cl:
        clog_hits.append((n_cl, p.name))
    for tag in ("style", "script"):
        for m in re.finditer(rf"<{tag}\b[^>]*>(.*?)</{tag}>", t, re.S | re.I):
            lns = m.group(1).count("\n")
            if lns >= 150:
                inline_big.append((lns, f"{p.name} <{tag}>"))
hex_hits.sort(reverse=True); alert_hits.sort(reverse=True); clog_hits.sort(reverse=True); inline_big.sort(reverse=True)

for p in dash.rglob("*.json"):
    if ".bak" in p.name or any(s in str(p) for s in ("node_modules", "/vendor/", "/audio/", "/fonts/", "/icons/", "design_packs")):
        continue
    age_h = (now - p.stat().st_mtime) / 3600.0
    if age_h >= 72:
        stale_jsons.append((int(age_h), str(p.relative_to(dash))))
stale_jsons.sort(reverse=True)

for p in scripts.glob("*.py"):
    if ".bak" in p.name:
        continue
    try:
        lns = sum(1 for _ in p.open("r", encoding="utf-8", errors="ignore"))
        if lns >= 500:
            big_py.append((lns, p.name))
    except Exception:
        pass
big_py.sort(reverse=True)

total = len(gods) + len(baks_dash) + len(baks_scr) + sum(x[0] for x in hex_hits) + sum(x[0] for x in alert_hits) + sum(x[0] for x in clog_hits) + len(inline_big) + len(stale_jsons) + len(big_py)
print(f"XRAY_DEEP_TOTAL={total}건 (WARN-only rc=0)")
print(f"  GOD_FILES(>=100KB)={len(gods)} TOP={gods[:5]}")
print(f"  BAK_BLOAT={len(baks_dash)+len(baks_scr)}개({bak_mb}MB)")
print(f"  HARDCODED_HEX={sum(x[0] for x in hex_hits)}건 TOP={hex_hits[:5]}")
print(f"  RAW_ALERT_CONFIRM={sum(x[0] for x in alert_hits)}건 {alert_hits[:5]}")
print(f"  CONSOLE_LOG={sum(x[0] for x in clog_hits)}건 {clog_hits[:5]}")
print(f"  BIG_INLINE(>=150L)={len(inline_big)}개 TOP={inline_big[:5]}")
print(f"  STALE_JSON(>=72h)={len(stale_jsons)}개 TOP={stale_jsons[:5]}")
print(f"  BIG_PY(>=500L)={len(big_py)}개 TOP={big_py[:5]}")
