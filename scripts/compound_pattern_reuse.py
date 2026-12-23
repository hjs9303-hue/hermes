#!/usr/bin/env python3
"""261220-926: 유사 성공 패턴 0원 자동 첨부 + 단순 수정 light 자동 병목 분산 플러그인."""
from __future__ import annotations
import json
import re
from pathlib import Path

SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
WAIT_DIR = SHARE / "백로그_큐" / "대기"
DONE_DIR = SHARE / "백로그_큐" / "완료"
INDEX_MD = SHARE / "기존_티켓_1줄_색인.md"
WS_DIR = Path.home() / ".hermes" / "worker_status"

CORE_EXT_RE = re.compile(r"\.(py|sh)$", re.I)
SIMPLE_HINT_RE = re.compile(r"(문구|오타|텍스트|라벨|배지|색상|여백|폰트|CSS|css|간격|설정|툴팁|안내)")


def find_similar_success(target_file: str = "", project: str = "", title: str = "") -> str:
    tokens = []
    for raw in (target_file, project):
        for t in re.split(r"[,\s/]+", str(raw or "").strip()):
            t = t.strip("`\"'")
            if len(t) >= 3 and t not in ("scripts", "routes", "static", "공유"):
                tokens.append(t.lower())
    if not tokens and title:
        for t in re.findall(r"[가-힣a-zA-Z0-9_.-]{3,}", title):
            tokens.append(t.lower())
    if not tokens:
        return ""

    if INDEX_MD.is_file():
        try:
            lines = INDEX_MD.read_text(encoding="utf-8", errors="ignore").splitlines()
            for line in reversed(lines):
                low = line.lower()
                if ("완료" in line or "done" in low) and any(tok in low for tok in tokens):
                    return line.strip()[:160]
        except OSError:
            pass

    if DONE_DIR.is_dir():
        try:
            files = sorted(DONE_DIR.glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:120]
            for p in files:
                low = p.name.lower()
                if any(tok in low for tok in tokens):
                    return f"[{p.stem.split('_', 1)[0]}] {p.name[:110]}"
        except OSError:
            pass
    return ""


def _execution_team_saturated() -> bool:
    if not WS_DIR.is_dir():
        return False
    kr_files = sorted(WS_DIR.glob("keyring*.json"))
    if not kr_files:
        return False
    working = 0
    for f in kr_files:
        try:
            st = str(json.loads(f.read_text(encoding="utf-8")).get("status") or "").lower()
            if st == "working":
                working += 1
        except Exception:
            pass
    return working >= len(kr_files)


def is_simple_light_candidate(text: str) -> bool:
    m_size = re.search(r"^size:\s*[\"']?([^\"'\n]+)", text, re.M)
    if not m_size or "작음" not in m_size.group(1):
        return False
    m_tf = re.search(r"^(?:target_file|files):\s*[\"']?([^\"'\n]+)", text, re.M)
    tf = m_tf.group(1).strip() if m_tf else ""
    if tf and CORE_EXT_RE.search(tf):
        return False
    if ".py" in tf.lower() or "queue_board" in text or "zero_routines" in text:
        return False
    return bool(SIMPLE_HINT_RE.search(text[:1500]))


def route_simple_light(apply: bool = False) -> dict:
    saturated = _execution_team_saturated()
    candidates = []
    routed = []
    if WAIT_DIR.is_dir():
        for p in sorted(WAIT_DIR.glob("*.md"))[:150]:
            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if "tier: light" in txt or 'tier: "light"' in txt:
                continue
            if is_simple_light_candidate(txt):
                candidates.append(p.name)
                if apply and saturated and txt.startswith("---\n"):
                    rest = txt[4:]
                    p.write_text('---\ntier: "light"\nrole_type: "support"\n' + rest, encoding="utf-8")
                    routed.append(p.name)
    return {
        "saturated": saturated,
        "candidates": len(candidates),
        "routed": len(routed),
        "sample": candidates[:3],
    }


def _selftest() -> int:
    assert is_simple_light_candidate("---\nsize: 작음\ntarget_file: music.html\n---\n버튼 여백 CSS 수정") is True
    assert is_simple_light_candidate("---\nsize: 작음\ntarget_file: scripts/queue_board.py\n---\n버튼 여백 수정") is False
    sim = find_similar_success(target_file="music.html", project="뮤즈웨이브")
    assert isinstance(sim, str)
    res = route_simple_light(apply=False)
    assert "candidates" in res and "saturated" in res
    print(f"SELFTEST_926_OK: simple_light_guard=OK similar_len={len(sim)} candidates={res['candidates']}")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    print(json.dumps(route_simple_light(apply="--apply" in sys.argv), ensure_ascii=False))
