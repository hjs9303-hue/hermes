#!/usr/bin/env python3
"""외부 보조도구(Anara·SciSpace·ChatPDF·Recall) 결과를 조사지도에 핵심 사실로 적재.

원칙: NAS 원본은 밖으로 올리지 않는다. 공개 자료·승인한 파일의 결과 핵심 사실만
공유/조사지도/보조도구_자동적재_YYYY-MM-DD.md 에 3줄로 쌓고 색인을 동기화한다.
키 값은 받지 않는다.
사용: survey_tool_ingest.py --tool Anara --ticket 261217-DB19 --title "주제" --fact "사실1" --fact "사실2" --source "출처"
"""
import argparse, datetime, pathlib, sys
sys.path.insert(0, str(pathlib.Path.home() / ".hermes/scripts"))
try:
    import research_db as _r
    _clean = _r._clean
except Exception:
    _r = None
    _clean = lambda s: s
SHARE = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
TOOLS = {"Anara", "SciSpace", "ChatPDF", "Recall", "엔비디아팀", "오픈라우터팀"}

def ingest(tool, ticket, title, facts, source=""):
    if tool not in TOOLS:
        return f"error: tool must be one of {sorted(TOOLS)}"
    d = SHARE / "조사지도"; d.mkdir(parents=True, exist_ok=True)
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    out = d / f"보조도구_자동적재_{now:%Y-%m-%d}.md"
    existing = out.read_text(encoding="utf-8", errors="ignore") if out.exists() else ""
    marker = f"### [{ticket}] {tool} · {title}"
    if marker in existing:
        return f"dup {out}"
    clean_facts = [_clean(f.strip()) for f in facts if f.strip()][:3] or ["결과 없음"]
    block = (f"{marker}\n"
             f"- 결론: {' / '.join(clean_facts)[:300]}\n"
             f"- 대상·증거: {_clean(source or title)[:200]} · 티켓 {ticket}\n"
             f"- 확인: {now:%Y-%m-%d %H:%M} · 도구 {tool} · NAS 원본 외부 업로드 없음\n\n")
    with out.open("a", encoding="utf-8") as fh:
        if not existing:
            fh.write(f"# 보조도구 핵심 사실 자동 적재 ({now:%Y-%m-%d})\n\n")
        fh.write(block)
    if _r is not None:
        try:
            con = _r.connect()
            try:
                _r.record_survey_ingest(
                    con, tool, ticket, title, clean_facts,
                    source=source, evidence_path=str(out),
                )
            finally:
                con.close()
        except Exception:
            pass
        try: _r.sync_survey_index()
        except Exception: pass
    return f"saved {out} {out.stat().st_size}B"

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser()
    ap.add_argument("--tool", required=True); ap.add_argument("--ticket", required=True)
    ap.add_argument("--title", required=True); ap.add_argument("--fact", action="append", default=[])
    ap.add_argument("--source", default="")
    a = ap.parse_args()
    print(ingest(a.tool, a.ticket, a.title, a.fact, a.source))
