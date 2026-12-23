#!/usr/bin/env python3
"""발표자료 앱 합본 만들기 + 자료 배포.

  python3 deck_src/build.py            # deck.html 조립 + 자료 배포 + 모든 덱 다시 그리기
  python3 deck_src/build.py --catalog  # 스타일 카탈로그도 다시 뽑기

정본은 이 폴더의 조각들(01~06)이다. 라이브 deck.html 은 여기서만 만든다.
"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
DASH = HERE.parent
LIVE_DATA = DASH / "deck" / "data"
PARTS = ["01_head_open.html", "02_styles.css", "03_head_close.html", "04_body.html", "05_app.js", "06_tail.html"]

sys.path.insert(0, str(HERE))
import catalog_build  # noqa: E402
import deck_core as core  # noqa: E402
import deck_tool  # noqa: E402


def assemble() -> Path:
    head = (HERE / "01_head_open.html").read_text(encoding="utf-8")
    css = (HERE / "02_styles.css").read_text(encoding="utf-8")
    mid = (HERE / "03_head_close.html").read_text(encoding="utf-8")
    body = (HERE / "04_body.html").read_text(encoding="utf-8")
    js = (HERE / "05_app.js").read_text(encoding="utf-8")
    tail = (HERE / "06_tail.html").read_text(encoding="utf-8")
    html_text = head + "<style>\n" + css + mid + body + "\n<script>\n" + js + "\n" + tail
    out = DASH / "deck.html"
    if out.exists():
        shutil.copy2(out, out.with_name("deck.html.bak_pk2_261217_95"))
    out.write_text(html_text, encoding="utf-8")
    out.chmod(0o644)
    return out


def publish_data() -> None:
    (LIVE_DATA / "decks").mkdir(parents=True, exist_ok=True)
    for p in (HERE / "data" / "decks").glob("*.json"):
        if p.name.endswith(".prev"):
            continue
        shutil.copy2(p, LIVE_DATA / "decks" / p.name)
    deck_tool.sync_index()


def main() -> int:
    if "--catalog" in sys.argv or not (HERE / "data" / "style_catalog.json").exists():
        cat = catalog_build.build()
        (HERE / "data" / "style_catalog.json").write_text(
            __import__("json").dumps(cat, ensure_ascii=False, indent=1), encoding="utf-8")
        (DASH / "style_catalog.html").write_text(catalog_build.html_page(cat), encoding="utf-8")
        (HERE / "style_catalog.md").write_text(catalog_build.md_summary(cat), encoding="utf-8")
        print(f"카탈로그: 보이는 {cat['counts']['visible']} · 숨긴 별칭 {cat['counts']['hidden_alias']}")

    out = assemble()
    print(f"조립: {out} ({out.stat().st_size:,} bytes)")
    publish_data()

    for sp in sorted((HERE / "data" / "decks").glob("*.json")):
        if sp.name.endswith(".prev"):
            continue
        deck = core.load_json(sp)
        deck_tool.render_deck(deck)
        deck_tool.render_deck(deck, mode="card")
        deck_tool.sync_index()
        print(f"그림: {deck['id']} v{deck.get('version')} (슬라이드+카드)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
