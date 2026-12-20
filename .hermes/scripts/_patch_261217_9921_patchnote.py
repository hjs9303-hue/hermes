#!/usr/bin/env python3
"""261217-9921 — structure_patchnote.py 확장 패치(닫은 프로젝트 패치노트 타임라인).

하는 일(정확히 한 번):
  1) 완료 티켓을 프로젝트별로 묶어 '패치노트 타임라인' 데이터를 만드는 함수 추가
  2) 대시보드 patchnote_timeline.json 자동 생성(main 에서 매일 03:45 집계 때 함께)
  3) patchnote.html 에 타임라인 구역과 CSS 추가

되돌리기: 같은 폴더에 만든 .bak 파일을 원래 이름으로 되돌리면 된다.
이미 패치돼 있으면 아무것도 하지 않는다(여러 번 돌려도 안전).
"""
import os
import py_compile
import shutil
import sys
from datetime import datetime

KST_TS = datetime.now().strftime("%Y%m%d_%H%M%S")
SP = os.path.expanduser("~/.hermes/scripts/structure_patchnote.py")

FUNCS = '''
# ---------------------------------------------------------------- 261217-9921
# 닫은 프로젝트 패치노트 타임라인 — 완료 티켓을 프로젝트별로 묶어 '앱 업데이트 기록'처럼 보여준다.
# 기존 structure_patchnote_history.json(일별 점수)과 before_after_stats.py(전후 실측)를 그대로 읽어
# 새로 재지 않고 이어 붙인다. LLM 토큰 0.
LINK_MAP = {
    "bottleneck.html": "8082 병목 대시보드 화면(30초마다 데이터 다시 읽음)",
    "bottleneck_board.html": "8082 병목 숫자판 화면",
    "bottleneck_board.py": "/api/bottleneck-board — 화면이 읽는 숫자 단일 출처(8초 캐시)",
    "bottleneck_data.py": "hq-checks 5분 점검이 5분마다 자동 재생성 → 병목 화면이 바로 최신",
    "structure_patchnote.py": "매일 03:45 zero_token_ops 가 자동 집계 → patchnote.html",
    "before_after_stats.py": "전후 실측 통계 생성기 → before_after_data.json",
    "queue_board.py": "백로그 큐 선점·완료 규칙 전체",
    "collab.py": "8082 협업관제 라우터(/api/backlog 등)",
    "server.py": "8082 대시보드 본체",
    "self_check_snapshot.py": "무토큰 3초 자가검문(261216-50)",
    "nightly_3line_score.py": "밤 성적표 3줄(#1185)",
}


def _ba_numbers(day):
    """그 날의 전후 실측값. 없으면 지어내지 않고 null 로 둔다."""
    try:
        import pathlib as _pl
        h = _pl.Path(os.path.expanduser("~/.hermes/state/before_after_history.json"))
        if not h.exists():
            return None
        days = (json.loads(h.read_text(encoding="utf-8")) or {}).get("days") or {}
        d = days.get(day) or {}
        if not d:
            return None
        return {"claim_wait": d.get("claim_wait"), "files": d.get("files"),
                "token_rate": d.get("token_rate"), "rework_rate": d.get("rework_rate"),
                "ms": d.get("ms")}
    except Exception:
        return None


def _one_line(text):
    """완료 기록 꼬리에서 결과 한 줄을 뽑는다. 없으면 빈 문자열."""
    for ln in (text or "").splitlines():
        s = ln.strip().lstrip("-*•> ")
        if not s or s.startswith("#") or s.startswith("|"):
            continue
        if len(s) < 8:
            continue
        return s[:120]
    return ""


def build_project_timeline(rows, days=45, max_items=24):
    today = datetime.datetime.now(KST).date()
    since = today - datetime.timedelta(days=days)
    groups, seen = {}, set()
    for lane, name, head, tail, mt in rows:
        if lane != "완료":
            continue
        tid = fm(head, "id") or name
        if tid in seen:
            continue
        seen.add(tid)
        ca = fm(head, "completed_at")
        try:
            cdt = datetime.datetime.fromisoformat(ca) if ca else datetime.datetime.fromtimestamp(mt, KST)
        except Exception:
            cdt = datetime.datetime.fromtimestamp(mt, KST)
        if cdt.date() < since:
            continue
        proj = (fm(head, "project") or fm(head, "parent_project") or "").strip()
        if not proj or proj == "기타":
            proj = ""
        files = [f.strip() for f in (fm(head, "files") or "").replace(";", ",").split(",") if f.strip()]
        title = fm(head, "title") or name.replace(".md", "")
        title = re.sub(r'^auto_[a-z0-9_\\-]*?_(?=[가-힣\\[])', '', title)
        title = re.sub(r'^\\d{6}-\\d+[_ ]', '', title)[:80]
        key = proj if proj else ("ticket:" + tid)
        groups.setdefault(key, []).append({
            "id": tid, "title": title, "project": proj or title,
            "kind": "project" if proj else "ticket",
            "completed_at": cdt.isoformat(timespec="seconds"),
            "files": files[:6], "result": _one_line(tail),
        })
    out = []
    for proj, items in groups.items():
        items.sort(key=lambda x: x["completed_at"])
        last = items[-1]
        day = last["completed_at"][:10]
        files = sorted({f for it in items for f in it["files"]})
        links = []
        for f in files:
            base = os.path.basename(f)
            desc = LINK_MAP.get(base)
            if desc and desc not in links:
                links.append(desc)
        out.append({
            "project": items[-1]["project"],
            "kind": items[-1].get("kind", "project"),
            "version": "v" + day.replace("-", "."),
            "date": day,
            "last_at": last["completed_at"],
            "count": len(items),
            "tickets": list(reversed(items))[:6],
            "fixed": [it["title"] for it in reversed(items)][:4],
            "files": files[:8],
            "links": links[:3],
            "numbers": _ba_numbers(day),
        })
    out.sort(key=lambda e: e["last_at"], reverse=True)
    return out[:max_items]


def render_timeline(entries):
    if not entries:
        return '<div class="card"><div class="tl-when">아직 닫은 프로젝트 기록이 없습니다.</div></div>'
    rows_html = []
    for e in entries:
        fixed = "".join(f"<li>{html.escape(t)}</li>" for t in e["fixed"]) or "<li>기록 없음</li>"
        links = "".join(f"<li>{html.escape(x)}</li>" for x in e["links"]) or "<li>연계 설정 기록 없음</li>"
        n = e.get("numbers") or {}
        if n:
            num = []
            if n.get("claim_wait") is not None:
                num.append(f"선점까지 {n['claim_wait']}분(개선 전 기준 107.5분)")
            if n.get("files") is not None:
                num.append(f"파일 {n['files']}개")
            if n.get("token_rate") is not None:
                num.append(f"토큰 캐시 적중 {n['token_rate']}%")
            if n.get("ms") is not None:
                num.append(f"화면 응답 {n['ms']}ms")
            num_line = " · ".join(num)
        else:
            num_line = "전후 실측 기록 없음(그 날 통계가 아직 없습니다)"
        rows_html.append(
            '<div class="tl-item"><span class="tl-dot"></span>'
            f'<div class="tl-when">{html.escape(e["date"])} · 완료 {e["count"]}건 · {html.escape(e["version"])}</div>'
            f'<div class="tl-proj">{html.escape(str(e["project"]))}</div>'
            f'<ul>{fixed}</ul>'
            f'<div class="tl-num">나비효과 연계: </div><ul class="tl-link">{links}</ul>'
            f'<div class="tl-num">전후 실측: {html.escape(num_line)}</div>'
            '</div>')
    return ('<div class="card"><div class="ver">닫은 프로젝트 패치노트 타임라인'
            '<span class="score">최근 %d개</span></div>'
            '<div class="sub" style="margin-bottom:8px">완료 티켓을 프로젝트별로 묶어, 무엇을 고쳤고 무엇에 이어졌고 숫자가 어떻게 움직였는지 시간순으로 봅니다.</div>'
            '<div class="tl">%s</div></div>') % (len(entries), "".join(rows_html))


'''

CSS = """.tl{{position:relative;margin:6px 0 0;padding-left:16px}}
.tl:before{{content:"";position:absolute;left:5px;top:6px;bottom:6px;width:2px;background:var(--line)}}
.tl-item{{position:relative;margin:0 0 12px}}
.tl-dot{{position:absolute;left:-15px;top:7px;width:10px;height:10px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 3px var(--card)}}
.tl-when{{font-size:12px;color:var(--muted)}}
.tl-proj{{font-weight:700;font-size:15px;overflow-wrap:anywhere}}
.tl ul{{margin:4px 0;padding-left:16px;font-size:13.5px}}
.tl-num{{font-size:13px;color:var(--muted);overflow-wrap:anywhere;margin-top:2px}}
ul.tl-link{{font-size:12.5px;color:var(--muted)}}
"""

A_SIG = "def render(entries, latest, improvement, yesterday_bottleneck_line):"
A_DATA = '    data = json.dumps({"entries": entries, "improvement": improvement}, ensure_ascii=False)'
A_STYLE = "</style></head><body><main>"
A_ROWS = "{rows_html}\n"
A_IMP = '    latest["improvement"] = improvement\n    if not args.dry_run:'
A_PAGE = "        PAGE.write_text(render(entries, latest, improvement, line), encoding=\"utf-8\")"


def main():
    src = open(SP, encoding="utf-8").read()
    if "build_project_timeline" in src:
        print("ALREADY_PATCHED")
        return 0
    for a in (A_SIG, A_DATA, A_STYLE, A_ROWS, A_IMP, A_PAGE):
        if a not in src:
            print("ANCHOR_MISSING: " + a[:60])
            return 2

    bak = SP + ".bak_261217_9921_" + KST_TS
    shutil.copy2(SP, bak)

    out = src
    NEW_SIG = "def render(entries, latest, improvement, yesterday_bottleneck_line, timeline=None):"
    out = out.replace(A_SIG, FUNCS + NEW_SIG, 1)
    out = out.replace(A_DATA, A_DATA + "\n    timeline_html = render_timeline(timeline or [])", 1)
    out = out.replace(A_STYLE, CSS + A_STYLE, 1)
    out = out.replace(A_ROWS, "{rows_html}\n{timeline_html}\n", 1)
    out = out.replace(
        A_IMP,
        '    latest["improvement"] = improvement\n'
        '    timeline = build_project_timeline(rows)\n'
        '    latest["timeline_n"] = len(timeline)\n'
        '    if not args.dry_run:\n'
        '        _tl = DASH / "patchnote_timeline.json"\n'
        '        _tmp = _tl.with_suffix(".tmp")\n'
        '        _tmp.write_text(json.dumps({"updated_at": datetime.datetime.now(KST).isoformat(timespec="seconds"),\n'
        '                                    "source": "structure_patchnote.py 완료 티켓 집계",\n'
        '                                    "entries": timeline}, ensure_ascii=False, indent=1), encoding="utf-8")\n'
        '        os.replace(_tmp, _tl)', 1)
    out = out.replace(A_PAGE,
                      "        PAGE.write_text(render(entries, latest, improvement, line, timeline), encoding=\"utf-8\")", 1)

    tmp = SP + ".new"
    open(tmp, "w", encoding="utf-8").write(out)
    try:
        py_compile.compile(tmp, doraise=True)
    except Exception as e:
        os.unlink(tmp)
        print("COMPILE_FAIL: %s" % e)
        return 3
    shutil.copy2(tmp, SP)
    os.unlink(tmp)
    print("PATCHED bak=%s" % bak)
    return 0


if __name__ == "__main__":
    sys.exit(main())
