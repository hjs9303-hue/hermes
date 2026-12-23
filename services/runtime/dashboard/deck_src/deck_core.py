#!/usr/bin/env python3
"""발표자료 엔진 — 스펙(JSON)을 HTML로 그리고, 지정한 영역만 바꾸고, 바뀐 범위를 증명한다.

핵심 규칙
  · 모든 요소는 data-region="슬라이드:영역" 을 갖는다. 편집은 이 이름으로만 한다.
  · 패치는 요청한 영역 하나만 건드린다. 건드린 뒤 전체 영역 지문을 비교해
    '바뀐 영역 == 요청한 영역' 이 아니면 스스로 실패한다(조용히 번지지 않게).
  · set_style 만 덱 전체(색 토큰)를 바꾼다. 이때는 영역 지문이 하나도 안 바뀌어야 한다.

표준 라이브러리만 쓴다.
"""
from __future__ import annotations

import copy
import hashlib
import html
import json
import re
from pathlib import Path

TONES = {"plain", "accent", "muted", "strong"}
SIZES = {"sm", "md", "lg"}
LIST_ROLES = {"bullets", "steps"}
MAX_TEXT = 400
MAX_ITEMS = 12
ROLE_TAG = {
    "kicker": ("div", "kicker"),
    "title": ("h1", "title"),
    "subtitle": ("p", "subtitle"),
    "meta": ("p", "meta"),
    "bullets": ("ul", "bullets"),
    "steps": ("ol", "steps"),
    "note": ("p", "note"),
    "panel": ("div", "panel"),
    "quote": ("blockquote", "quote"),
}


class PatchError(ValueError):
    """요청이 규칙에 맞지 않을 때. 서버/CLI 모두 400 으로 다룬다."""


# ---------------------------------------------------------------- 읽기

def load_json(path) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def resolve_style(catalog: dict, style_id: str) -> dict:
    """보이는 스타일이면 그대로, 숨긴 별칭이면 원래 스타일로 바꿔 준다."""
    for s in catalog.get("styles", []):
        if s["id"] == style_id:
            return s
    for a in catalog.get("aliases", []):
        if a["id"] == style_id:
            for s in catalog.get("styles", []):
                if s["id"] == a["alias_of"]:
                    out = dict(s)
                    out["resolved_from"] = style_id
                    return out
    raise PatchError(f"카탈로그에 없는 스타일: {style_id}")


# ---------------------------------------------------------------- 지문

def _region_fp(region: dict) -> dict:
    return {
        "role": region.get("role", ""),
        "text": region.get("text", "") or "",
        "items": list(region.get("items") or []),
        "tone": region.get("tone", "plain"),
        "size": region.get("size", "md"),
        "hidden": bool(region.get("hidden")),
    }


def fingerprints(deck: dict) -> dict:
    out = {}
    for slide in deck.get("slides", []):
        for region in slide.get("regions", []):
            out[f"{slide['id']}:{region['id']}"] = _region_fp(region)
    return out


def region_index(deck: dict) -> dict:
    out = {}
    for slide in deck.get("slides", []):
        for region in slide.get("regions", []):
            out[f"{slide['id']}:{region['id']}"] = (slide, region)
    return out


def canon(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha(obj) -> str:
    return hashlib.sha256(canon(obj).encode()).hexdigest()[:16]


def diff_fingerprints(before: dict, after: dict) -> list:
    changed = []
    for key in sorted(set(before) | set(after)):
        if before.get(key) != after.get(key):
            changed.append(key)
    return changed


def change_detail(before: dict, after: dict, key: str) -> dict:
    b, a = before.get(key, {}), after.get(key, {})
    detail = {}
    for field in ("role", "text", "items", "tone", "size", "hidden"):
        if b.get(field) != a.get(field):
            detail[field] = [b.get(field), a.get(field)]
    return detail


# ---------------------------------------------------------------- 패치

def _clip(value, limit, label):
    if not isinstance(value, str):
        raise PatchError(f"{label} 는 글자여야 한다")
    value = value.strip()
    if not value:
        raise PatchError(f"{label} 가 비었다")
    if len(value) > limit:
        raise PatchError(f"{label} 가 너무 길다({len(value)}자 > {limit}자)")
    return value


def apply_patch(deck: dict, request: dict) -> tuple[dict, dict]:
    """요청 하나를 적용하고 (새 스펙, 증명기록) 을 돌려준다. 원본은 건드리지 않는다."""
    req = dict(request or {})
    op = str(req.get("op", "")).strip()
    target = str(req.get("region", "")).strip()
    if not op:
        raise PatchError("op 가 없다")

    new = copy.deepcopy(deck)
    before_fp = fingerprints(deck)
    deck_level = None

    if op == "set_style":
        style_id = _clip(req.get("value", req.get("style", "")), 60, "스타일 id")
        before_style = deck.get("style", "")
        new["style"] = style_id
        deck_level = {"style": [before_style, style_id]}
    else:
        if not target:
            raise PatchError("region 이 없다(영역을 지정해야 한다)")
        idx = region_index(new)
        if target not in idx:
            raise PatchError(f"없는 영역: {target}")
        slide, region = idx[target]

        if op == "set_text":
            if region.get("role") in LIST_ROLES:
                raise PatchError("목록 영역은 set_item/add_item/remove_item 을 쓴다")
            region["text"] = _clip(req.get("value", ""), MAX_TEXT, "글")
        elif op == "set_items":
            items = req.get("value")
            if not isinstance(items, list) or not items:
                raise PatchError("value 는 비어 있지 않은 목록이어야 한다")
            region["items"] = [_clip(x, MAX_TEXT, "항목") for x in items][:MAX_ITEMS]
        elif op == "set_item":
            i = req.get("index")
            if not isinstance(i, int) or i < 0 or i >= len(region.get("items") or []):
                raise PatchError(f"index 범위 밖: {i}")
            region["items"][i] = _clip(req.get("value", ""), MAX_TEXT, "항목")
        elif op == "add_item":
            items = region.setdefault("items", [])
            value = _clip(req.get("value", ""), MAX_TEXT, "항목")
            if len(items) >= MAX_ITEMS:
                raise PatchError(f"항목이 이미 {MAX_ITEMS}개다")
            items.append(value)
        elif op == "remove_item":
            i = req.get("index")
            items = region.get("items") or []
            if not isinstance(i, int) or i < 0 or i >= len(items):
                raise PatchError(f"index 범위 밖: {i}")
            if len(items) <= 1:
                raise PatchError("마지막 항목은 지우지 않는다")
            items.pop(i)
        elif op == "tone":
            tone = str(req.get("value", "")).strip()
            if tone not in TONES:
                raise PatchError(f"tone 은 {sorted(TONES)} 중 하나")
            region["tone"] = tone
        elif op == "size":
            size = str(req.get("value", "")).strip()
            if size not in SIZES:
                raise PatchError(f"size 는 {sorted(SIZES)} 중 하나")
            region["size"] = size
        elif op in ("hide", "show"):
            region["hidden"] = op == "hide"
        else:
            raise PatchError(f"모르는 op: {op}")

    after_fp = fingerprints(new)
    changed = diff_fingerprints(before_fp, after_fp)

    if op == "set_style":
        if changed:
            raise PatchError(f"스타일 변경인데 영역이 바뀌었다: {changed}")
    elif changed != [target]:
        raise PatchError(f"요청한 영역 밖이 바뀌었다: {changed} (요청 {target})")

    record = {
        "op": op,
        "target": target if op != "set_style" else "",
        "deck_level": deck_level,
        "changed_regions": changed,
        "unchanged_regions": len(after_fp) - len(changed),
        "region_changed_detail": change_detail(before_fp, after_fp, target) if target else {},
        "before_hash": sha(before_fp),
        "after_hash": sha(after_fp),
    }
    return new, record


# ---------------------------------------------------------------- 그리기

def _esc(value: str) -> str:
    return html.escape(str(value or ""), quote=True)


def _region_html(key: str, region: dict) -> str:
    role = region.get("role", "note")
    tag, cls = ROLE_TAG.get(role, ("div", "note"))
    attrs = [
        f'data-region="{_esc(key)}"',
        f'data-role="{_esc(role)}"',
        f'data-tone="{_esc(region.get("tone", "plain"))}"',
        f'data-size="{_esc(region.get("size", "md"))}"',
    ]
    if region.get("hidden"):
        attrs.append("hidden")
    if role in LIST_ROLES:
        items = region.get("items") or []
        body = "".join(f"<li>{_esc(x)}</li>" for x in items)
    else:
        body = _esc(region.get("text", ""))
    return f'<{tag} class="reg {cls}" {" ".join(attrs)}>{body}</{tag}>'


DECK_CSS = """
*{box-sizing:border-box}
html,body{margin:0;padding:0}
body{background:var(--page,#e9e5da);color:var(--ink);font-family:var(--font);-webkit-text-size-adjust:100%}
.deck{display:flex;flex-direction:column;align-items:center;gap:20px;padding:20px 14px 90px;max-width:100%}
.slide{position:relative;width:min(1120px,100%);aspect-ratio:16/9;background:var(--bg);color:var(--ink);
  border-radius:var(--radius);padding:clamp(18px,3.6vw,52px);display:flex;flex-direction:column;justify-content:center;
  gap:clamp(6px,1.2vw,14px);overflow:hidden;border:1px solid var(--line);box-shadow:0 1px 2px rgba(0,0,0,.05)}
.slide[data-layout="cover"]{justify-content:center;gap:clamp(8px,1.4vw,16px)}
.slide[data-layout="quote"]{justify-content:center;text-align:center;align-items:center}
.slide[data-layout="compare"] .cols{display:grid;grid-template-columns:1fr 1fr;gap:clamp(10px,2vw,26px)}
.deck[data-mode="card"] .slide{aspect-ratio:1/1;width:min(560px,100%);justify-content:flex-start}
.reg{margin:0}
.kicker{font-size:clamp(11px,1.1vw,13px);letter-spacing:.14em;font-weight:700;color:var(--accent);text-transform:uppercase}
.title{font-size:clamp(22px,3.4vw,42px);line-height:1.24;letter-spacing:-.01em;font-weight:800;color:var(--ink)}
.deck[data-mode="card"] .title{font-size:clamp(22px,6vw,34px)}
.subtitle{font-size:clamp(13px,1.5vw,18px);color:var(--muted);line-height:1.5}
.meta{font-size:clamp(11px,1.05vw,13px);color:var(--muted);letter-spacing:.02em}
.bullets,.steps{display:flex;flex-direction:column;gap:clamp(5px,.9vw,11px);padding-left:1.1em;font-size:clamp(13px,1.45vw,18px);line-height:1.5}
.steps{list-style:decimal}
.bullets li::marker{color:var(--accent)}
.steps li::marker{color:var(--accent);font-weight:700}
.note{font-size:clamp(12px,1.2vw,15px);color:var(--muted);border-left:3px solid var(--accent);padding-left:10px}
.panel{background:var(--card);border:1px solid var(--line);border-radius:calc(var(--radius) - 4px);padding:clamp(10px,1.6vw,18px);
  font-size:clamp(12px,1.3vw,16px);line-height:1.55}
.quote{font-size:clamp(17px,2.4vw,28px);font-weight:700;line-height:1.4;max-width:22ch}
.reg[data-tone="accent"]{color:var(--accent)}
.reg[data-tone="muted"]{color:var(--muted)}
.reg[data-tone="strong"]{font-weight:800;color:var(--ink)}
.reg[data-size="sm"]{font-size:clamp(11px,1.1vw,14px)}
.reg[data-size="lg"]{font-size:clamp(16px,2.1vw,26px);line-height:1.35}
.reg[hidden]{display:none!important}
.pg{position:fixed;right:12px;bottom:12px;display:flex;gap:6px;align-items:center;background:var(--card);
  border:1px solid var(--line);border-radius:999px;padding:6px 9px;font-size:11.5px;color:var(--muted);
  z-index:9;white-space:nowrap;max-width:calc(100% - 24px)}
.pg span{white-space:nowrap}
.pg button{font:inherit;font-weight:700;color:var(--ink);background:transparent;border:1px solid var(--line);border-radius:999px;
  width:28px;height:28px;cursor:pointer;flex:none;padding:0}
.pg button:disabled{opacity:.4;cursor:default}
.pg button.pdfbtn{width:auto;height:auto;min-height:28px;padding:6px 11px}
.pdfbtn{font:inherit;font-weight:700;border:1px solid var(--line);background:var(--accent);color:var(--on-accent,#fff);
  border-radius:999px;padding:6px 11px;cursor:pointer;white-space:nowrap;flex:none}
.pdfbtn[aria-disabled="true"]{background:transparent;color:var(--muted);cursor:not-allowed}
.deck.present .slide{display:none}
.deck.present .slide.on{display:flex}
@media print{
  :root{--page:#fff}
  @page{size:1120px 630px;margin:0}
  body{background:#fff}
  .deck{gap:0;padding:0}
  .deck.present .slide{display:flex!important}
  .slide{width:1120px;height:630px;aspect-ratio:auto;border:0;border-radius:0;box-shadow:none;break-after:page;page-break-after:always}
  .pg{display:none}
}
@media (max-width:680px){
  .slide{aspect-ratio:auto;min-height:62vh;padding:16px}
  .deck[data-mode="card"] .slide{aspect-ratio:1/1;min-height:0;padding:16px}
  .slide[data-layout="compare"] .cols{grid-template-columns:1fr}
}
"""


def render(deck: dict, style: dict, meta: dict | None = None) -> str:
    meta = meta or {}
    t = style["tokens"]
    on_accent = t.get("on_accent") or _on_accent(t.get("accent", "#000"))
    vars_css = "\n".join([
        f":root{{--bg:{t['bg']};--bg2:{t.get('bg2') or t['bg']};--card:{t.get('card') or t.get('bg2') or t['bg']};"
        f"--line:{t.get('line') or 'rgba(0,0,0,.12)'};--ink:{t['ink']};--muted:{t.get('muted') or t['ink']};"
        f"--accent:{t['accent']};--on-accent:{on_accent};--radius:{style.get('radius','14px')};"
        f"--font:{style.get('font','system-ui,sans-serif')};--page:{t.get('bg2') or t['bg']}}}",
    ])
    slides = []
    for slide in deck.get("slides", []):
        regs = "".join(_region_html(f"{slide['id']}:{r['id']}", r) for r in slide.get("regions", []))
        slides.append(
            f'<section class="slide" data-slide="{_esc(slide["id"])}" data-layout="{_esc(slide.get("layout","body"))}">{regs}</section>'
        )
    pdf_ready = bool(deck.get("pdf_ready"))
    pdf_label = "PDF 인쇄" if pdf_ready else "PDF 잠김"
    body = f"""<!DOCTYPE html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<title>{_esc(deck.get('title','발표자료'))}</title>
<style>{vars_css}
{DECK_CSS}</style>
</head>
<body data-pdf="{'ready' if pdf_ready else 'blocked'}" data-deck="{_esc(deck.get('id',''))}" data-version="{int(meta.get('version', 0))}">
<div class="deck" data-mode="{_esc(deck.get('mode','slide'))}" data-deck="{_esc(deck.get('id',''))}">
{chr(10).join(slides)}
</div>
<div class="pg">
  <button type="button" id="prev" aria-label="이전 장">‹</button>
  <span id="pos">1 / {len(slides)}</span>
  <button type="button" id="next" aria-label="다음 장">›</button>
  <button type="button" class="pdfbtn" id="pdf" aria-disabled="{'false' if pdf_ready else 'true'}" title="{'검증을 통과해 인쇄가 열렸습니다' if pdf_ready else '검증 전에는 PDF로 내보내지 않습니다'}">{pdf_label}</button>
</div>
<script>
(function(){{
  var deck=document.querySelector('.deck'),slides=[].slice.call(deck.querySelectorAll('.slide')),i=0,on=false;
  var pos=document.getElementById('pos'),prev=document.getElementById('prev'),next=document.getElementById('next');
  function paint(){{slides.forEach(function(s,n){{s.classList.toggle('on',n===i)}});pos.textContent=(i+1)+' / '+slides.length;}}
  function go(d){{i=Math.max(0,Math.min(slides.length-1,i+d));paint();}}
  prev.addEventListener('click',function(){{go(-1)}});
  next.addEventListener('click',function(){{go(1)}});
  document.addEventListener('keydown',function(e){{
    if(e.key==='ArrowRight'||e.key==='PageDown')go(1);
    if(e.key==='ArrowLeft'||e.key==='PageUp')go(-1);
    if(e.key==='f'||e.key==='F'){{on=!on;deck.classList.toggle('present',on);paint();}}
  }});
  var pdf=document.getElementById('pdf');
  pdf.addEventListener('click',function(){{if(pdf.getAttribute('aria-disabled')==='true')return;window.print();}});
  paint();
}})();
</script>
</body>
</html>
"""
    return body


def _on_accent(hexcolor: str) -> str:
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", str(hexcolor or ""))
    if not m:
        return "#fff"
    r, g, b = (int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4))
    lum = (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255
    return "#1a1a1a" if lum > 0.62 else "#ffffff"
