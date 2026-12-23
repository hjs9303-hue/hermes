#!/usr/bin/env python3
"""kr3_crosscheck.py — 신규 글 키워드 vs 텔레그램 39채널 + 02_소화_텍스트 교과서 0토큰 교차검증.

READ_ONLY. 네트워크 0건(Meilisearch·NAS 로컬만). 삭제 0건.

사용:
  python3 kr3_crosscheck.py "엔비디아"
  python3 kr3_crosscheck.py "HBM" --limit 5 --out /tmp/x.md
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

TEXT_ROOT = Path(os.environ.get(
    "CROSS_TEXT_ROOT", "/mnt/nas_10tb/hermes/02_투자_자산/투자자료/02_소화_텍스트"))
TG_TOOLS = Path(os.path.expanduser("~/.hermes/scripts/tg39_zero_tools.py"))
# 261221-TG2: NAS(SMB) 실측 rg 전수 스캔 28~63초. 20초는 항상 시간초과였다.
GREP_TIMEOUT = int(os.environ.get("CROSS_GREP_TIMEOUT", "120"))


def tg_hits(keyword: str, limit: int = 5):
    """텔레그램 39채널 검색(tg39_zero_tools.search39) 재사용."""
    sys.path.insert(0, str(TG_TOOLS.parent))
    import tg39_zero_tools as T  # noqa: E402
    r = T.search39(keyword, limit=limit)
    # 261221-TG2: search39 는 hits 를 리스트로 준다. 예전 build() 는 hits 를 건수로
    # 착각해 판정문에 리스트 전체를 찍었다(출력 폭발). 여기서 한 모양으로 정규화한다.
    hits = r.get("hits")
    if isinstance(hits, list):
        r["count"] = len(hits)
        r["items"] = [{"channel": h.get("channel", ""),
                       "date": h.get("date", ""),
                       "text": (h.get("snippet") or h.get("text") or "")}
                      for h in hits[:limit]]
    else:
        r["count"] = int(hits or 0)
        r["items"] = r.get("items") or []
    return r


def textbook_hits(keyword: str, limit: int = 5):
    """02_소화_텍스트(2853파일) 로컬 검색 — 0토큰.

    261221-TG2: SMB(NAS) 위 grep 은 일치 0건일 때 2,853파일 전체를 훑느라
    150초를 넘겨 프로세스가 D-state 로 매달렸다(합성시험 RC=124).
    ripgrep 이 있으면 rg 로 먼저 찾고(수 배 빠름), 없을 때만 grep 으로 떨어진다.
    """
    if not TEXT_ROOT.exists():
        return {"files": 0, "items": [], "error": "no_root"}
    t0 = time.time()
    rg = shutil.which("rg")
    roots = [str(TEXT_ROOT / sub) for sub in ("ocr_text", "non_pdf_text", "external_feeds")
             if (TEXT_ROOT / sub).is_dir()] or [str(TEXT_ROOT)]
    if rg:
        cmd = [rg, "-l", "-m1", "--no-messages", "-F", "-g", "*.md", "-g", "*.txt",
               "--", keyword] + roots
    else:
        cmd = ["grep", "-rl", "--include=*.md", "--include=*.txt", "-m1",
               "--", keyword] + roots
    try:
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=GREP_TIMEOUT)
        files = [l for l in out.stdout.splitlines() if l.strip()]
    except subprocess.TimeoutExpired:
        return {"files": -1, "items": [], "error": "timeout",
                "sec": round(time.time() - t0, 1)}
    items = []
    for f in files[:limit]:
        try:
            txt = Path(f).read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        idx = txt.find(keyword)
        snip = re.sub(r"\s+", " ", txt[max(0, idx - 90): idx + 130]).strip()
        items.append({"file": os.path.relpath(f, TEXT_ROOT), "snip": snip})
    return {"files": len(files), "items": items, "sec": round(time.time() - t0, 1)}


def build(keyword: str, limit: int) -> dict:
    tg = tg_hits(keyword, limit)
    tb = textbook_hits(keyword, limit)
    n_tg = int(tg.get("count") or 0)
    n_tb = tb.get("files", 0)
    tb_err = tb.get("error") or ""
    # 261221-TG2: 예전엔 시간초과(files=-1)도 '교과서 0건'으로 읽혀
    # "교과서 0 — 미검증" 이라고 단정했다. 실패와 0건을 반드시 갈라 쓴다.
    if tb_err == "timeout":
        verdict = (f"교과서 검색 시간초과({tb.get('sec')}s) — 근거 없음으로 단정 금지."
                   f" 확인된 것은 텔레그램 {n_tg}건뿐.")
    elif tb_err == "no_root":
        verdict = f"교과서 폴더 경로 없음 — 교과서 대조 불가(텔레그램 {n_tg}건만 확인)."
    elif n_tg == 0 and n_tb == 0:
        verdict = "양쪽 모두 0건 — 과거 근거 없음(새 이슈일 수 있음)."
    elif n_tg and n_tb > 0:
        verdict = f"양쪽에 근거 있음(텔레그램 {n_tg}건·교과서 {n_tb}파일) — 아래 인용으로 합의/충돌 판단."
    elif n_tg:
        verdict = f"텔레그램에만 {n_tg}건, 교과서 0 — 채널 의견만 존재(교과서 미검증)."
    else:
        verdict = f"교과서에만 {n_tb}파일, 텔레그램 0 — 이론 근거만 존재."
    return {"keyword": keyword, "tg_hits": n_tg, "tb_files": n_tb,
            "tb_error": tb_err,
            "verdict": verdict, "tg_items": (tg.get("items") or [])[:limit],
            "tb_items": tb.get("items", []), "tb_sec": tb.get("sec")}


def render(r: dict) -> str:
    tb_label = {True: "시간초과(검증 실패)", False: f"{r['tb_files']}파일"}[
        r.get("tb_error") == "timeout"]
    if r.get("tb_error") == "no_root":
        tb_label = "경로 없음(검증 불가)"
    L = [f"### 0토큰 교차검증 · `{r['keyword']}`",
         f"- 판정: {r['verdict']}",
         f"- 텔레그램 39채널: {r['tg_hits']}건 / 02_소화_텍스트: {tb_label}(grep {r['tb_sec']}s)"]
    for it in r["tg_items"][:3]:
        L.append(f"  · [TG·{it.get('channel','')}] {(it.get('text') or '')[:160]}")
    for it in r["tb_items"][:2]:
        L.append(f"  · [교과서·{it['file']}] {it['snip'][:160]}")
    return "\n".join(L)


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument("keyword")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--out", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    r = build(a.keyword, a.limit)
    text = json.dumps(r, ensure_ascii=False) if a.json else render(r)
    if a.out:
        Path(a.out).write_text(text + "\n", encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main(sys.argv[1:]))
