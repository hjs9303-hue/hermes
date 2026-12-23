#!/usr/bin/env python3
"""영역 지정 수정 증명 — 실제 렌더된 HTML 두 판(vN, vN+1)의 모든 영역을 브라우저에서 읽어
'요청한 영역만 바뀌었는지'를 확인한다. 글자·강조·크기·숨김과 계산된 색/글자크기까지 본다.

  python3 deck_src/prove_edit.py --deck study-plan-12w
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

DASH = Path.home() / ".hermes/services/runtime/dashboard"
HERE = DASH / "deck_src"

# 요청 3건(+스타일 1건). 각 건은 서로 다른 조작을 쓴다.
EDITS = [
    {"op": "set_text", "region": "s1:title", "value": "12주 안에 필기 한 번에 끝내기",
     "note": "표지 제목을 실제 계획서 말투로 바꿈"},
    {"op": "set_item", "region": "s2:bullets", "index": 3, "value": "매주 일요일 오답 50제만 다시 풀기",
     "note": "복습 분량을 100제에서 50제로 줄임"},
    {"op": "tone", "region": "s3:note", "value": "accent",
     "note": "새벽 블록 설명을 포인트색으로 올림"},
    {"op": "set_style", "value": "shift-night",
     "note": "카탈로그에서 근무표 밤 스타일 고름"},
]

JS = """() => {
  const out = {};
  document.querySelectorAll('[data-region]').forEach(el => {
    const cs = getComputedStyle(el);
    out[el.dataset.region] = {
      text: el.textContent.replace(/\\s+/g, ' ').trim(),
      tone: el.dataset.tone, size: el.dataset.size,
      hidden: el.hasAttribute('hidden'),
      color: cs.color, fontSize: cs.fontSize, fontWeight: cs.fontWeight,
      rootBg: getComputedStyle(document.documentElement).getPropertyValue('--bg').trim()
    };
  });
  return out;
}"""

CONTENT_KEYS = ("text", "tone", "size", "hidden")


def snapshot(page, path: Path) -> dict:
    page.goto(f"file://{path}")
    page.wait_for_selector("[data-region]")
    return page.evaluate(JS)


def apply(deck_id: str, req: dict, note: str) -> int:
    tmp = Path("/tmp/deck_req.json")
    tmp.write_text(json.dumps({**req, "deck": deck_id}, ensure_ascii=False), encoding="utf-8")
    out = subprocess.run(
        [sys.executable, str(HERE / "deck_tool.py"), "apply", "--deck", deck_id,
         "--request", str(tmp), "--who", "pickle_2", "--note", note],
        capture_output=True, text=True, timeout=60)
    print(out.stdout.strip() or out.stderr.strip())
    if out.returncode != 0:
        raise SystemExit(f"적용 실패: {out.stderr}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--deck", default="study-plan-12w")
    args = ap.parse_args()
    deck_path = HERE / "data" / "decks" / f"{args.deck}.json"
    deck = json.loads(deck_path.read_text(encoding="utf-8"))
    out_dir = DASH / "deck/out" / args.deck
    report = {"deck": args.deck, "edits": [], "ok": True}

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800})
        errors = []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(str(e)))

        for edit in EDITS:
            before_v = int(deck["version"])
            req = {k: v for k, v in edit.items() if k != "note"}
            apply(args.deck, req, edit["note"])
            deck = json.loads(deck_path.read_text(encoding="utf-8"))
            after_v = int(deck["version"])
            if after_v != before_v + 1:
                report["ok"] = False
                report["edits"].append({"request": req, "error": f"버전이 {before_v}에서 {after_v}로"})
                continue

            before = snapshot(page, out_dir / f"v{before_v}" / "index.html")
            after = snapshot(page, out_dir / f"v{after_v}" / "index.html")

            if req["op"] == "set_style":
                content_changed = [k for k in before if any(before[k][f] != after[k][f] for f in CONTENT_KEYS)]
                color_changed = [k for k in before if before[k]["color"] != after[k]["color"]]
                ok = not content_changed and len(color_changed) > 0
                item = {"request": req, "note": edit["note"], "version": after_v,
                        "target": "", "content_changed": content_changed,
                        "color_changed_regions": len(color_changed),
                        "root_bg_before": next(iter(before.values()))["rootBg"],
                        "root_bg_after": next(iter(after.values()))["rootBg"],
                        "ok": ok}
            else:
                changed = [k for k in before if any(before[k][f] != after[k][f] for f in CONTENT_KEYS)]
                style_changed = [k for k in before if (before[k]["color"], before[k]["fontSize"], before[k]["fontWeight"])
                                 != (after[k]["color"], after[k]["fontSize"], after[k]["fontWeight"])]
                ok = changed == [req["region"]] and set(style_changed) <= {req["region"]}
                item = {"request": req, "note": edit["note"], "version": after_v,
                        "target": req["region"], "changed_regions": changed,
                        "style_changed_regions": style_changed,
                        "unchanged_regions": len(before) - len(changed),
                        "before_text": before.get(req["region"], {}).get("text", ""),
                        "after_text": after.get(req["region"], {}).get("text", ""),
                        "ok": ok}
            report["ok"] = report["ok"] and item["ok"]
            report["edits"].append(item)
            print(f"  v{after_v} {req['op']:10s} → {item.get('target') or req.get('value')} "
                  f"바뀐 영역={item.get('changed_regions', item.get('content_changed'))} ok={item['ok']}")
        browser.close()

    report["console_errors"] = errors
    if errors:
        report["ok"] = False
    (out_dir / "proof").mkdir(parents=True, exist_ok=True)
    (out_dir / "proof" / "dom_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("deck", "ok", "console_errors")}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
