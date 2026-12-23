#!/usr/bin/env python3
"""스타일 카탈로그 만들기 — 우리 앱 5종 화면에서 실제로 쓰는 색·여백 값을 뽑아
발표자료에 쓸 만한 것만 남기고, 사실상 같은 것은 별칭(alias)으로 숨긴다.

- 값의 출처는 언제나 앱 정본 CSS 파일이다(지어낸 색 없음).
- 같은 값(또는 눈으로 구분이 안 되는 값)은 하나만 보이고 나머지는 alias_of 로 숨긴다.
- 결과: data/style_catalog.json (코드용) + style_catalog.html (한 장 카드) + style_catalog.md
"""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
OUT_DIR = DASH / "deck_src" / "data"

VAR = re.compile(r"(--[a-z0-9-]+)\s*:\s*([^;}]+)")

# (id, 이름, 앱, 파일, 선택자, 몇 번째, 한 줄 설명)
SOURCES = [
    ("study-paper", "공부 종이", "공부앱", "static/study_modules/css/base.css", ":root", 0,
     "크림 종이 바탕에 테라코타 포인트. 오래 읽는 자료에 맞는 기본값."),
    ("life-paper", "생활 종이", "생활앱", "life_src/template.html", ":root", 0,
     "한 톤 더 노란 종이. 표·체크리스트가 많은 장에 어울린다."),
    ("life-night", "생활 밤", "생활앱", "life_src/template.html", ":root:not([data-design])", 0,
     "따뜻한 검정 바탕. 밤에 보는 장에 쓴다."),
    ("shift-sand", "근무표 모래", "근무표앱", "shift_src/template.html", ":root", 0,
     "모래색 바탕에 녹슨 붉은 포인트. 표와 근무 구분색이 살아 있다."),
    ("shift-night", "근무표 밤", "근무표앱", "shift_src/template.html", 'html[data-theme="dark"]', 0,
     "갈색 기운이 남은 어두운 바탕. 근무표 야간 화면과 같은 값."),
    ("music-stage", "음악 무대", "음악앱", "music_src/template.html", ":root", 0,
     "거의 검정 바탕에 강한 빨강. 제목 한 장에 쓰는 무대형."),
    ("music-claude", "음악 크림", "음악앱", "music_src/template.html", 'body[data-design="claude"]', 0,
     "음악앱 디자인 5종 중 크림형. 공부 종이와 같은 계열."),
    ("music-light", "음악 하늘", "음악앱", "music_src/template.html", 'body[data-design="light"]', 0,
     "푸른 기운의 밝은 화면. 기본 파랑 포인트."),
    ("music-dark", "음악 어둠", "음악앱", "music_src/template.html", 'body[data-design="dark"]', 0,
     "중성 회색 어둠. 색 자극이 적다."),
    ("music-glass", "음악 유리", "음악앱", "music_src/template.html", 'body[data-design="glass"]', 0,
     "반투명 카드형. 배경 그라데이션이 깔린다."),
    ("music-minimal", "음악 담백", "음악앱", "music_src/template.html", 'body[data-design="minimal"]', 0,
     "흰 바탕 검정 글자만. 인쇄했을 때 가장 안전하다."),
    # 나중에 덮어쓴 대비 보정값(같은 선택자)까지 반영해야 실제 화면과 같다.
    ("music-light@fix", "", "음악앱", "music_src/template.html", 'html body[data-design="light"]', 0, ""),
    ("music-glass@fix", "", "음악앱", "music_src/template.html", 'html body[data-design="glass"]', 0, ""),
]

KEYS = ["--bg", "--bg2", "--card", "--line", "--ink", "--muted", "--accent"]
FONT_DEFAULT = "Pretendard,'Apple SD Gothic Neo',system-ui,sans-serif"
RADIUS_DEFAULT = "14px"


def blocks_for(text: str, selector: str):
    """선택자에 해당하는 {…} 블록들을 문서 순서대로 돌려준다."""
    pat = re.compile(r"(?<![\w-])" + re.escape(selector) + r"\s*\{([^{}]*)\}")
    return [m.group(1) for m in pat.finditer(text)]


def norm_color(v: str) -> str:
    if not v:
        return ""
    v = v.strip().lower()
    m = re.fullmatch(r"#([0-9a-f]{3})", v)
    if m:
        return "#" + "".join(c * 2 for c in m.group(1))
    return v


def rgb(v: str):
    v = norm_color(v)
    if re.fullmatch(r"#[0-9a-f]{6}", v):
        return tuple(int(v[i:i + 2], 16) for i in (1, 3, 5))
    return None


def dist(a: str, b: str) -> int:
    ra, rb = rgb(a), rgb(b)
    if not ra or not rb:
        return 999 if a != b else 0
    return int(sum((x - y) ** 2 for x, y in zip(ra, rb)) ** 0.5)


def extract(entry) -> dict:
    sid, name, app, rel, sel, occ, note = entry
    p = DASH / rel
    text = p.read_text(encoding="utf-8", errors="replace")
    bl = blocks_for(text, sel)
    if len(bl) <= occ:
        raise SystemExit(f"블록 없음: {sid} ({rel} / {sel} / {occ})")
    tokens = dict(VAR.findall(bl[occ]))
    out = {"id": sid, "name": name, "app": app, "note": note,
           "source": {"file": rel, "selector": sel, "occurrence": occ},
           "tokens": {k.lstrip("-"): norm_color(tokens.get(k, "")) for k in KEYS},
           "raw_count": len(tokens)}
    out["radius"] = tokens.get("--radius", RADIUS_DEFAULT).strip() or RADIUS_DEFAULT
    out["font"] = FONT_DEFAULT
    return out


def signature(e) -> tuple:
    t = e["tokens"]
    return (t["bg"], t["card"] or t["bg2"], t["ink"], t["accent"])


def mode_of(e) -> str:
    r = rgb(e["tokens"]["bg"])
    return "dark" if r and sum(r) / 3 < 110 else "light"


def build():
    raw = {}
    for entry in SOURCES:
        e = extract(entry)
        key = e["id"].split("@")[0]
        if "@" in e["id"]:
            # 덮어쓰기 값은 원본에 합친다(실제 화면과 같게)
            base = raw[key]
            base["tokens"].update({k: v for k, v in e["tokens"].items() if v})
            continue
        raw[key] = e

    order = ["study-paper", "life-paper", "life-night", "shift-sand", "shift-night",
             "music-stage", "music-claude", "music-light", "music-dark", "music-glass", "music-minimal"]
    cand = [raw[k] for k in order if k in raw]

    # 중복 판정 기준(눈으로 구분되는 정도)
    #   바탕 dE<=14 · 글자 dE<=16 · 포인트 dE<=35 이고, 카드가 둘 다 불투명(또는 둘 다 반투명)이면
    #   같은 스타일로 보고 뒤에 나온 쪽을 별칭으로 숨긴다. 반투명(유리형)은 구조가 달라 따로 둔다.
    BG_D, INK_D, ACC_D = 14, 16, 35

    def translucent(v: str) -> bool:
        return str(v or "").startswith("rgba") or str(v or "").startswith("hsla")

    kept, aliases = [], []
    for e in cand:
        e["mode"] = mode_of(e)
        t = e["tokens"]
        dup = None
        for k in kept:
            kt = k["tokens"]
            if translucent(t["card"]) != translucent(kt["card"]):
                continue
            db, di, da = dist(t["bg"], kt["bg"]), dist(t["ink"], kt["ink"]), dist(t["accent"], kt["accent"])
            if db <= BG_D and di <= INK_D and da <= ACC_D:
                dup = (k, f"바탕·글자가 사실상 같고 포인트색 차이 dE {da} (바탕 {db}, 글자 {di})",
                       {"bg": db, "ink": di, "accent": da})
                break
        if dup:
            e["alias_of"] = dup[0]["id"]
            e["alias_reason"] = dup[1]
            e["alias_measure"] = dup[2]
            aliases.append(e)
        else:
            kept.append(e)

    now = datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")
    catalog = {
        "version": 1,
        "built_at": now,
        "generated_by": "deck_src/catalog_build.py (pickle_2)",
        "policy": "앱 정본 CSS에서 뽑은 값만 쓴다. 같은/구분 안 되는 값은 alias_of 로 숨긴다.",
        "counts": {"candidates": len(cand), "visible": len(kept), "hidden_alias": len(aliases)},
        "styles": kept,
        "aliases": [{k: a[k] for k in ("id", "name", "app", "alias_of", "alias_reason", "source")} for a in aliases],
    }
    return catalog


def swatch(t):
    return (t.get("bg"), t.get("ink"), t.get("accent"))


def html_page(catalog) -> str:
    rows = []
    for s in catalog["styles"]:
        t = s["tokens"]
        rows.append(f"""    <article class="st" data-style="{s['id']}" style="--s-bg:{t['bg']};--s-ink:{t['ink']};--s-acc:{t['accent']};--s-card:{t['card'] or t['bg2']}">
      <div class="demo"><span class="k">{s['app']}</span><b>표본 제목</b><i>본문 글자 · 포인트</i></div>
      <div class="meta"><code>{s['id']}</code><span>{s['name']}</span><em>{s['mode']}</em></div>
      <p>{s['note']}</p>
      <p class="src">{s['source']['file']} · {s['source']['selector']}</p>
    </article>""")
    ali = []
    for a in catalog["aliases"]:
        ali.append(f"<li><code>{a['id']}</code> → <code>{a['alias_of']}</code> <span>{a['name']}({a['app']}) — {a['alias_reason']}</span></li>")
    c = catalog["counts"]
    return f"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>스타일 카탈로그 · 발표자료</title>
<style>
:root{{--bg:#faf9f5;--card:#fff;--ink:#1b1a17;--muted:#6f6a61;--line:#e7e1d5;--acc:#d97757}}
@media (prefers-color-scheme:dark){{:root{{--bg:#14130f;--card:#1d1c17;--ink:#f2eee3;--muted:#b3ada0;--line:#332f27;--acc:#e08a63}}}}
*{{box-sizing:border-box}}
body{{margin:0;background:var(--bg);color:var(--ink);font-family:Pretendard,'Apple SD Gothic Neo',system-ui,sans-serif;line-height:1.55}}
main{{max-width:1080px;margin:0 auto;padding:28px 18px 60px}}
h1{{font-size:22px;margin:0 0 6px}}
.lead{{color:var(--muted);font-size:13px;margin:0 0 18px}}
.cnt{{display:flex;gap:10px;flex-wrap:wrap;margin:0 0 22px;padding:0;list-style:none}}
.cnt li{{border:1px solid var(--line);background:var(--card);border-radius:999px;padding:5px 12px;font-size:12px}}
.grid{{display:grid;gap:14px;grid-template-columns:repeat(auto-fill,minmax(230px,1fr))}}
.st{{border:1px solid var(--line);border-radius:14px;background:var(--card);padding:12px;overflow:hidden}}
.demo{{background:var(--s-bg);color:var(--s-ink);border-radius:10px;padding:14px 12px;display:flex;flex-direction:column;gap:4px;min-height:92px;border:1px solid rgba(0,0,0,.06)}}
.demo .k{{font-size:10px;letter-spacing:.08em;color:var(--s-acc);font-weight:700}}
.demo b{{font-size:17px;line-height:1.25}}
.demo i{{font-style:normal;font-size:12px;opacity:.8}}
.meta{{display:flex;align-items:center;gap:6px;margin:9px 0 2px;font-size:12px;flex-wrap:wrap}}
.meta code{{font-size:11px;background:var(--bg);border:1px solid var(--line);border-radius:6px;padding:1px 5px}}
.meta em{{margin-left:auto;color:var(--muted);font-style:normal;font-size:11px}}
.st p{{margin:4px 0 0;font-size:12px;color:var(--muted)}}
.st .src{{font-size:10.5px;opacity:.75;word-break:break-all}}
h2{{font-size:15px;margin:30px 0 8px}}
ul.ali{{margin:0;padding-left:18px;font-size:12px;color:var(--muted)}}
ul.ali li{{margin:4px 0}}
ul.ali code{{color:var(--ink)}}
</style></head><body><main>
<h1>스타일 카탈로그</h1>
<p class="lead">우리 앱 화면에서 실제로 쓰는 값만 골랐습니다. 같은 값은 별칭으로 숨겨 목록에 한 번만 보입니다. 만든 날 {catalog['built_at']}</p>
<ul class="cnt">
  <li>후보 {c['candidates']}개</li>
  <li>보이는 스타일 {c['visible']}개</li>
  <li>별칭으로 숨김 {c['hidden_alias']}개</li>
</ul>
<div class="grid">
{chr(10).join(rows)}
</div>
<h2>별칭으로 숨긴 것 {c['hidden_alias']}개</h2>
<ul class="ali">
{chr(10).join(ali) if ali else '<li>없음</li>'}
</ul>
</main></body></html>
"""


def md_summary(catalog) -> str:
    c = catalog["counts"]
    lines = [f"# 스타일 카탈로그 (자동 생성 {catalog['built_at']})", "",
             f"- 후보 {c['candidates']}개 → 보이는 스타일 **{c['visible']}개** · 별칭으로 숨김 **{c['hidden_alias']}개**", "",
             "| id | 이름 | 앱 | 모드 | 바탕 | 글자 | 포인트 | 출처 |", "|---|---|---|---|---|---|---|---|"]
    for s in catalog["styles"]:
        t = s["tokens"]
        lines.append(f"| `{s['id']}` | {s['name']} | {s['app']} | {s['mode']} | `{t['bg']}` | `{t['ink']}` | `{t['accent']}` | {s['source']['file']} |")
    lines.append("")
    lines.append("## 별칭으로 숨긴 것")
    for a in catalog["aliases"]:
        lines.append(f"- `{a['id']}` → `{a['alias_of']}` — {a['name']}({a['app']}): {a['alias_reason']}")
    return "\n".join(lines) + "\n"


def main():
    catalog = build()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    (OUT_DIR / "style_catalog.json").write_text(json.dumps(catalog, ensure_ascii=False, indent=1), encoding="utf-8")
    (DASH / "style_catalog.html").write_text(html_page(catalog), encoding="utf-8")
    (DASH / "deck_src" / "style_catalog.md").write_text(md_summary(catalog), encoding="utf-8")
    print(json.dumps(catalog["counts"], ensure_ascii=False))
    for s in catalog["styles"]:
        t = s["tokens"]
        print(f"  보임  {s['id']:14s} {s['mode']:5s} bg={t['bg']:8s} ink={t['ink']:8s} acc={t['accent']}")
    for a in catalog["aliases"]:
        print(f"  별칭  {a['id']:14s} -> {a['alias_of']}  ({a['alias_reason']})")


if __name__ == "__main__":
    main()
