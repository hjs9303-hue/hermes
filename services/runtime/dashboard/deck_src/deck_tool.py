#!/usr/bin/env python3
"""발표자료 CLI — 만들고, 영역만 고치고, 증명을 남긴다.

  python3 deck_src/deck_tool.py list
  python3 deck_src/deck_tool.py render --deck study-plan-12w
  python3 deck_src/deck_tool.py apply  --deck study-plan-12w --request req.json --who pickle_2 --note "제목 줄임"
  python3 deck_src/deck_tool.py history --deck study-plan-12w
  python3 deck_src/deck_tool.py pdf-ready --deck study-plan-12w --report out/verify.json

apply 는 요청한 영역 하나만 바꾼다. 바뀐 영역 집합이 요청과 다르면 아무것도 저장하지 않고 실패한다.
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
import deck_core as core  # noqa: E402

DASH = Path.home() / ".hermes/services/runtime/dashboard"
SRC_DATA = DASH / "deck_src/data"
LIVE = DASH / "deck"
NOW = lambda: datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")  # noqa: E731


def spec_path(deck_id: str) -> Path:
    return SRC_DATA / "decks" / f"{deck_id}.json"


def load_deck(deck_id: str) -> dict:
    p = spec_path(deck_id)
    if not p.exists():
        raise SystemExit(f"덱이 없다: {deck_id}")
    return core.load_json(p)


def save_deck(deck: dict) -> None:
    p = spec_path(deck["id"])
    shutil.copy2(p, p.with_suffix(".json.prev")) if p.exists() else None
    p.write_text(json.dumps(deck, ensure_ascii=False, indent=1), encoding="utf-8")


def catalog() -> dict:
    return core.load_json(SRC_DATA / "style_catalog.json")


def sync_index() -> None:
    """편집기 화면이 읽는 목록(decks.json)과 카탈로그 사본을 라이브 자리에 맞춘다."""
    (LIVE / "data").mkdir(parents=True, exist_ok=True)
    (LIVE / "data" / "decks").mkdir(parents=True, exist_ok=True)
    for sp in (SRC_DATA / "decks").glob("*.json"):
        if sp.name.endswith(".prev"):
            continue
        shutil.copy2(sp, LIVE / "data" / "decks" / sp.name)
    cat = catalog()
    (LIVE / "data/style_catalog.json").write_text(json.dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
    items = []
    for p in sorted((SRC_DATA / "decks").glob("*.json")):
        if p.name.endswith(".prev"):
            continue
        d = core.load_json(p)
        items.append({
            "id": d["id"], "title": d.get("title", ""), "style": d.get("style", ""),
            "style_name": core.resolve_style(cat, d.get("style", "")).get("name", ""),
            "mode": d.get("mode", "slide"), "slides": len(d.get("slides", [])),
            "version": int(d.get("version", 0)), "pdf_ready": bool(d.get("pdf_ready")),
            "updated_at": d.get("updated_at", ""),
        })
    (LIVE / "data/decks.json").write_text(json.dumps({"decks": items}, ensure_ascii=False, indent=1), encoding="utf-8")


def out_dir(deck_id: str) -> Path:
    return LIVE / "out" / deck_id


def render_deck(deck: dict, mode: str | None = None) -> Path:
    """스펙을 HTML로 그린다. mode='card' 면 1:1 카드뉴스 판을 따로 만든다."""
    cat = catalog()
    style = core.resolve_style(cat, deck.get("style", ""))
    version = int(deck.get("version", 0))
    mode = mode or deck.get("mode", "slide")
    drawn = dict(deck)
    drawn["mode"] = mode
    html_text = core.render(drawn, style, {"version": version})
    d = out_dir(deck["id"])
    (d / f"v{version}").mkdir(parents=True, exist_ok=True)
    if mode == "card":
        (d / f"v{version}" / "card.html").write_text(html_text, encoding="utf-8")
        (d / "card").mkdir(parents=True, exist_ok=True)
        (d / "card" / "index.html").write_text(html_text, encoding="utf-8")
        target = d / f"v{version}" / "card.html"
    else:
        (d / f"v{version}" / "index.html").write_text(html_text, encoding="utf-8")
        (d / "index.html").write_text(html_text, encoding="utf-8")
        target = d / f"v{version}" / "index.html"
    (d / "spec.json").write_text(json.dumps(deck, ensure_ascii=False, indent=1), encoding="utf-8")
    (d / "style.json").write_text(json.dumps(style, ensure_ascii=False, indent=1), encoding="utf-8")
    hp = d / "history.json"
    if not hp.exists():
        hp.write_text(json.dumps({"deck": deck["id"], "versions": []}, ensure_ascii=False, indent=1), encoding="utf-8")
    return target


def history_path(deck_id: str) -> Path:
    return out_dir(deck_id) / "history.json"


def append_history(deck: dict, record: dict) -> None:
    hp = history_path(deck["id"])
    hist = core.load_json(hp) if hp.exists() else {"deck": deck["id"], "versions": []}
    hist["versions"].append(record)
    hp.parent.mkdir(parents=True, exist_ok=True)
    hp.write_text(json.dumps(hist, ensure_ascii=False, indent=1), encoding="utf-8")


def cmd_list(_):
    sync_index()
    for item in core.load_json(LIVE / "data/decks.json")["decks"]:
        print(f"{item['id']:24s} v{item['version']:<3d} {item['slides']}장 {item['mode']:5s} "
              f"스타일={item['style']}({item['style_name']}) PDF={'열림' if item['pdf_ready'] else '잠김'}")


def cmd_render(args):
    deck = load_deck(args.deck)
    path = render_deck(deck)
    sync_index()
    print(f"그림 완료: {path}")


def cmd_apply(args):
    deck = load_deck(args.deck)
    req = core.load_json(args.request) if args.request else json.loads(args.json_request or "{}")
    before_version = int(deck.get("version", 0))
    new_deck, record = core.apply_patch(deck, req)
    new_deck["version"] = before_version + 1
    new_deck["updated_at"] = NOW()
    if req.get("op") == "set_style":
        new_deck["style"] = req.get("value", req.get("style"))
    save_deck(new_deck)
    path = render_deck(new_deck)
    record.update({
        "version": new_deck["version"], "from_version": before_version,
        "deck": new_deck["id"], "request": req, "who": args.who, "note": args.note or "",
        "at": new_deck["updated_at"], "rendered": str(path),
        "ok": True,
    })
    append_history(new_deck, record)
    proof_dir = out_dir(new_deck["id"]) / "proof"
    proof_dir.mkdir(parents=True, exist_ok=True)
    (proof_dir / f"v{new_deck['version']}.json").write_text(json.dumps(record, ensure_ascii=False, indent=1), encoding="utf-8")
    sync_index()
    target = record["target"] or f"덱 전체(스타일 {record['deck_level']['style'][1]})"
    print(f"적용 v{record['version']}: {record['op']} → {target} · 바뀐 영역 {record['changed_regions']} "
          f"· 그대로 {record['unchanged_regions']}개 · {path}")


def cmd_history(args):
    hp = history_path(args.deck)
    if not hp.exists():
        print("이력 없음")
        return
    hist = core.load_json(hp)
    for v in hist["versions"]:
        tgt = v["target"] or f"style:{v['deck_level']['style'][1]}"
        print(f"v{v['version']:<3d} {v['at']} {v['op']:10s} {tgt:22s} 바뀜={v['changed_regions']} "
              f"그대로={v['unchanged_regions']} · {v.get('note','')}")


def cmd_pdf_ready(args):
    """검증 보고서가 ok 일 때만 PDF 인쇄를 연다."""
    rep = core.load_json(args.report)
    if not rep.get("ok"):
        raise SystemExit("검증이 통과하지 않았다 — PDF 인쇄를 열지 않는다")
    deck = load_deck(args.deck)
    deck["pdf_ready"] = True
    deck["pdf_ready_at"] = NOW()
    deck["pdf_ready_report"] = str(args.report)
    save_deck(deck)
    path = render_deck(deck)
    sync_index()
    print(f"PDF 인쇄 열림(검증 통과): {path}")


def main():
    ap = argparse.ArgumentParser(description="발표자료 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list").set_defaults(fn=cmd_list)
    r = sub.add_parser("render")
    r.add_argument("--deck", required=True)
    r.set_defaults(fn=cmd_render)
    a = sub.add_parser("apply")
    a.add_argument("--deck", required=True)
    a.add_argument("--request")
    a.add_argument("--json-request")
    a.add_argument("--who", default="pickle_2")
    a.add_argument("--note", default="")
    a.set_defaults(fn=cmd_apply)
    h = sub.add_parser("history")
    h.add_argument("--deck", required=True)
    h.set_defaults(fn=cmd_history)
    p = sub.add_parser("pdf-ready")
    p.add_argument("--deck", required=True)
    p.add_argument("--report", required=True)
    p.set_defaults(fn=cmd_pdf_ready)
    args = ap.parse_args()
    try:
        args.fn(args)
    except core.PatchError as exc:
        print(f"거절: {exc}", file=sys.stderr)
        raise SystemExit(2)


if __name__ == "__main__":
    main()
