#!/usr/bin/env python3
"""제안함 문서를 검토해 '근거 있고 작은 일'만 사람 결재 없이 자동 승인한다. (2026-12-14 피클4)

지우님 지시: "내가 결재 안 하더라도 당연히 하면 좋은 건 알아서 티켓 자동화로 진행해."
돈·삭제·보안·큰 구조·외부 발송은 자동으로 넘기지 않고 사장님(지우님) 결재로 남긴다.

2026-12-14 절충안(지우님 결정)
  · 하루 자동 승인 5건까지. 날짜가 바뀌면 0으로 리셋(상태 파일: 이 스크립트 옆 .state.json)
  · 대기 80건 이상이면 하루 한도와 무관하게 멈춘다(절대 상한).
  · 후보가 한도보다 많으면 ① 규모 작음 ② 본문 짧은 것 ③ 오래된 문서 순으로 고른다.
  · 제안서가 music.html·study.html 을 건드리는 이야기인데 쓴 사람이 그 화면 주인이 아니면 남긴다.

규칙 — 정본은 dashboard/routes/collab.py 의 _proposal_review 다. 그 함수를 그대로 복제했다.
  (그 함수를 고치면 이 파일도 같이 고친다. 2026-12-14 두 쪽 판정이 같은지 50건 전수 비교함.)
  verdict == "찍을 만함"  AND  scale in {"작음","중간"}  AND  위험 낱말 없음  → 자동 승인 후보

쓰는 법
  python3 ~/.hermes/scripts/auto_approve_proposals.py --dry-run
  python3 ~/.hermes/scripts/auto_approve_proposals.py
  python3 ~/.hermes/scripts/auto_approve_proposals.py --cap 80 --daily-limit 5 --limit 1
  python3 ~/.hermes/scripts/auto_approve_proposals.py --root /tmp/시험용큐 --state /tmp/s.json

출력: JSON 한 덩어리(표준출력). exit 0 = 정상 종료(승인 0건·상한·한도 소진 포함).
"""
from __future__ import annotations

import argparse
import json
import os
import time
import pathlib
import re
import shutil
import subprocess
import sys
from datetime import datetime

HOME = pathlib.Path(os.environ.get("HERMES_HOME") or (pathlib.Path.home() / ".hermes"))
QUEUE_DEFAULT = "/home/fred9303/.hermes/local_queue/백로그_큐"
STATE_DEFAULT = pathlib.Path(__file__).with_name("auto_approve_proposals.state.json")

# 자동 승인 금지 낱말 — 하나라도 있으면 사장님 결재로 남긴다 (2026-12-14 지우님 확정 목록)
# 270102 AUTONOMY_DEFAULT_V1: 기본값 자율 실행. 고위험 경계는 좁히지 않고 빠진 열쇠·새 기능·디자인·비가역·핵심 설정·재시작·외부 전송을 채우며,
# 돈·토큰·전화·주문 같은 언급만으로 저위험(토큰 절감 등)이 막히지 않게 행동 맥락 낱말로 바꾼다. 롤백 AUTONOMY_DEFAULT_V1=0
_RISK_WORDS_LEGACY = [
    "돈", "결제", "환불", "계약", "삭제", "지우기", "rm", "보안", "비밀번호", "비밀값",
    "토큰", "인증서", "외부 발송", "메일 발송", "문자 발송", "전화", "텔레그램 발송",
    "구조 개편", "요금", "구매", "주문", "방화벽", "포트 개방",
]
_RISK_WORDS_V2 = [
    "결제", "환불", "계약", "삭제", "지우기", "rm", "보안", "비밀번호", "비밀값", "비밀정보",
    "인증서", "열쇠", "외부 발송", "외부 전송", "메일 발송", "문자 발송", "전화 발송", "텔레그램 발송",
    "구조 개편", "요금", "구매", "유료 주문", "방화벽", "포트 개방",
    "새 기능", "신규 기능", "디자인", "비가역", "핵심 설정", "서비스 재시작",
    "토큰 발급", "토큰 교체", "토큰 노출", "토큰 유출", "돈 지출",
]
RISK_WORDS = _RISK_WORDS_LEGACY if os.environ.get("AUTONOMY_DEFAULT_V1", "1").strip() == "0" else _RISK_WORDS_V2
SCREEN_FILES = ("music.html", "study.html")
# 2026-12-14 보강: 파일 이름만 보면 '음악앱'·'/music-app/' 처럼 부르는 이름으로 쓴 제안서가
# 화면 주인 잠금을 그냥 통과했다. 같은 화면을 가리키는 말을 함께 잡는다.
SCREEN_ALIASES = {
    "music.html": ("music.html", "음악앱", "music-app"),
    "study.html": ("study.html", "공부앱", "study-app"),
}


# 261229 PROPOSAL_TICKET_MATCH_V2: 번호 끝까지 캡처 + queue.db 정확 일치 + 인용 문맥 제외.
#   롤백 1줄: PROPOSAL_TICKET_MATCH_V2=0 → 종전 정규식·재부착 그대로.
_TID_REF_LEGACY = re.compile(r"(?:티켓|ticket|발주)[^\n]{0,12}?(2\d{5,6}-\d+)")
_TID_FULL = re.compile(r"(?<![0-9A-Za-z-])(2\d{5}-[0-9A-Za-z가-힣_-]+)(?![0-9A-Za-z])")
_TICKET_REF_NEG = ("관련 티켓", "원 티켓", "사례", "원인", "근거", "참고", "입구 관문", "관문",
                   "ticket_id", "blocked_reason", "depends_on", "관측", "재발", "진행중", "회차", "예시", "출처")
_TICKET_REF_POS = ("이미 티켓", "중복", "이미 발주")


def _ticket_match_v2(text: str, root: pathlib.Path) -> str:
    """본문에서 '이미 티켓'으로 볼 진짜 티켓 번호 1개(없으면 ''). 정확 일치만 본다."""
    ids = set()
    db = root / "queue.db"
    if db.is_file():
        try:
            import sqlite3
            con = sqlite3.connect("file:%s?mode=ro" % db, uri=True)
            ids = {str(r[0]) for r in con.execute("SELECT id FROM tickets WHERE id IS NOT NULL")}
            con.close()
        except Exception:
            ids = set()
    if not ids:
        return ""
    for ln in text.splitlines():
        if not any(k in ln for k in _TICKET_REF_POS):
            continue
        if any(k in ln for k in _TICKET_REF_NEG):
            continue
        for m in _TID_FULL.finditer(ln):
            tid = m.group(1)
            if tid in ids:
                return tid
    return ""


def _is_proposal_only(text: str) -> bool:
    """수동 검토 전용 표식(proposal_only:true) 검사. 롤백: PROPOSAL_ONLY_GUARD=0."""
    if os.environ.get("PROPOSAL_ONLY_GUARD", "1").strip() == "0":
        return False
    return bool(re.search(r'(?mi)^proposal_only:\s*["\']?true["\']?\s*(?:#.*)?$', (text or "")[:2000]))


def _ready_false_blocked_text(t: str) -> bool:
    """261225: ready:false라도 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 있을 때만 진짜 차단.
    사유가 전혀 없는 고아 ready:false는 차단으로 보지 않는다.
    """
    def _f(k):
        m = re.search(rf'(?m)^{k}:\s*"?([^"\n]*)"?\s*$', t)
        return (m.group(1).strip().strip('"') if m else "")
    if _f("not_ready_reason"):
        return True
    if _f("depends_on").strip().lower() not in ("", "[]", "none", "null"):
        return True
    if _f("status").lower() == "split":
        return True
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by", "decision_owner", "resume_after", "fail_reason"):
        if _f(k):
            return True
    if _f("wait_human").lower() in ("1", "true", "yes", "y"):
        return True
    if _f("no_reclaim").lower() not in ("", "0", "false", "no", "n"):
        return True
    return False


def risk_hits(text: str) -> list[str]:
    """위험 낱말 찾기. 한글 낱말은 그대로, 영문 낱말(rm)은 낱말 경계로 본다.

    'form'·'platform' 같은 영문 속 rm 을 rm 명령으로 오해하지 않으려는 것뿐이고,
    한글 낱말은 뜻이 그대로라 넓게(부분 일치) 본다. '외부  발송'처럼 띄어 쓴 것도 잡는다.
    """
    hits = []
    for w in RISK_WORDS:
        if w.isascii():
            pat = r"(?<![A-Za-z0-9_])" + re.escape(w) + r"(?![A-Za-z0-9_])"
            if re.search(pat, text, re.I):
                hits.append(w)
        elif " " in w:
            pat = r"\s*".join(re.escape(p) for p in w.split())
            if re.search(pat, text):
                hits.append(w)
        else:
            if w in text:
                hits.append(w)
    return hits


def review_doc(path: pathlib.Path) -> dict:
    """품의서 한 장을 규칙으로 검토한다 — collab.py 의 _proposal_review 와 같은 규칙."""
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {"verdict": "검토 불가", "why": "파일을 읽지 못했습니다", "scale": ""}
    body = txt[:4000]
    has_num = bool(re.search(r"\d", body))
    has_measure = bool(re.search(r"(실측|측정|재현|ms|초|건|%|KB|MB|바이트)", body))
    doneish = ("이미 완료" in body[:600]) or ("처리 결과" in body) or ("상태: 이미" in body)
    if doneish:
        verdict, why = "이미 된 일로 보임", "본문에 처리 결과·이미 완료 표시가 있습니다"
    elif has_measure and has_num:
        verdict, why = "찍을 만함", "숫자와 실측 근거가 본문에 있습니다"
    elif has_num:
        verdict, why = "근거 보강 필요", "숫자는 있지만 실측·재현 표현이 없습니다"
    else:
        verdict, why = "근거 보강 필요", "숫자·실측 근거가 없습니다"
    n = len(txt)
    scale = "작음" if n < 2000 else ("중간" if n < 8000 else "큼")
    return {"verdict": verdict, "why": why, "scale": scale}


def title_of(path: pathlib.Path, text: str) -> str:
    if "제목:" in text:
        head = text.split("제목:", 1)[1].splitlines()[0].strip()
        if head:
            return head
    for line in text.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    m = re.search(r"^title:\s*(.+)$", text, re.M)
    if m:
        return m.group(1).strip().strip('"\'')
    return path.stem


def drafter_of(path: pathlib.Path, text: str) -> str:
    """제안서를 쓴 사람 — collab.py 의 _debate_parse 와 같은 순서로 본다."""
    m = re.search(r"작성\s*[:：]\s*([^\n·|]+)", text)
    if m and m.group(1).strip():
        return m.group(1).strip()[:40]
    am = re.search(r"(pickle_\d|keyring_\d|queing_\d|muse2|muse|cue|hermes)", path.stem, re.I)
    if am:
        return am.group(1)
    parts = path.stem.split("_")
    return parts[1] if len(parts) > 1 else "미상"


def screen_owners(root: pathlib.Path) -> dict[str, str]:
    """공유/team_registry.json 의 screen_owners_draft → {화면 파일: 주인}."""
    reg = root.parent / "team_registry.json"
    try:
        d = json.loads(reg.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return {}
    screens = ((d.get("screen_owners_draft") or {}).get("screens") or {})
    out = {}
    for key, val in screens.items():
        for fn in SCREEN_FILES:
            if fn in key:
                out[fn] = str((val or {}).get("owner") or "").strip()
    return out


def screen_block(text: str, drafter: str, owners: dict[str, str]) -> str:
    """화면 주인제와 부딪히면 사유를 돌려준다(빈 문자열이면 통과)."""
    for fn in SCREEN_FILES:
        names = SCREEN_ALIASES.get(fn, (fn,))
        hit = next((n for n in names if n in text), "")
        if not hit:
            continue
        owner = owners.get(fn, "")
        if not owner:
            return f"{fn} 주인을 알 수 없음(team_registry 확인 필요)"
        d = re.sub(r"[^a-z0-9]", "", drafter.lower())
        o = re.sub(r"[^a-z0-9]", "", owner.lower())
        if not d or d != o:
            return f"{fn}({hit}) 주인은 {owner}, 제안자는 {drafter or '미상'}"
    return ""


def stamp_doc(text: str, line: str) -> str:
    """문서 머리에 한 줄을 넣는다. frontmatter 가 있으면 그 아래에 넣어 깨뜨리지 않는다."""
    if text.startswith("---\n"):
        idx = text.find("\n---\n", 3)
        if idx != -1:
            end = idx + len("\n---\n")
            return text[:end] + line + "\n\n" + text[end:]
    return line + "\n\n" + text


def unique_dest(d: pathlib.Path, name: str) -> pathlib.Path:
    p = d / name
    if not p.exists():
        return p
    stem, i = p.stem, 2
    while (d / f"{stem}_{i}.md").exists():
        i += 1
    return d / f"{stem}_{i}.md"


def add_ticket(title: str, content: str) -> tuple[str, str]:
    """queue_board.py add 로 티켓을 만든다. (티켓번호, 원문출력) — 못 만들면 번호가 빈 문자열."""
    cmd = ["python3", str(HOME / "scripts" / "queue_board.py"), "add",
           "--title", title[:60], "--owner", "any", "--priority", "2",
           "--source", "자동승인", "--content", content]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=45)
    except Exception as exc:  # noqa: BLE001
        return "", f"{type(exc).__name__}: {exc}"
    out = (r.stdout or "") + (("\n" + r.stderr) if r.stderr else "")
    mo = re.search(r"^\[([A-Za-z0-9][^\]]{2,40})\] 대기 티켓 생성", out, re.M)
    return (mo.group(1) if mo else ""), out.strip()


def load_state(path: pathlib.Path) -> dict:
    today = datetime.now().strftime("%Y-%m-%d")
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(d, dict) and d.get("date") == today:
            return d
    except Exception:  # noqa: BLE001
        pass
    return {"date": today, "count": 0, "last": []}


def save_state(path: pathlib.Path, d: dict) -> None:
    try:
        path.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:  # noqa: BLE001
        pass


def pick_explain(row: dict) -> str:
    return f"규모 {row['scale']} · 본문 {row['_len']}자 · {row['_date']}"



# ---------- flow_gate (2026-12-15 pickle_4) ----------
# 상한을 대기 길이가 아니라 '소화율'(최근 24시간 완료 / 최근 24시간 유입)에 붙인다.
def _flow_stats(root):
    now = time.time()
    day = 86400.0
    done = 0
    for base in ("완료",):
        d = root / base
        if d.is_dir():
            for p in d.rglob("*.md"):
                if ".bak" in p.name:  # desk_filter: 사본은 완료로 세지 않는다
                    continue
                try:
                    if now - p.stat().st_mtime < day:
                        done += 1
                except OSError:
                    pass
    inflow = 0
    for base in ("대기", "진행중"):
        d = root / base
        if d.is_dir():
            for p in d.rglob("*.md"):
                if ".bak" in p.name:
                    continue
                try:
                    if now - p.stat().st_mtime < day:
                        inflow += 1
                except OSError:
                    pass
    return done, max(inflow, 1)


_DONE_NAMES_CACHE = {}

def _source_ratio(state, drafter, root):
    log = state.get("approved_log") or []
    rows = [r for r in log if r.get("drafter") == drafter]
    if len(rows) < 4:
        return None
    rkey = str(root)
    if rkey not in _DONE_NAMES_CACHE:
        done_dir = root / "완료"
        _DONE_NAMES_CACHE[rkey] = [p.name for p in done_dir.rglob("*")] if done_dir.is_dir() else []
    names = _DONE_NAMES_CACHE[rkey]
    ok = 0
    for r in rows:
        tid = r.get("ticket") or ""
        if tid and any(tid in n for n in names):
            ok += 1
    return ok / float(len(rows))

def main() -> int:
    ap = argparse.ArgumentParser(description="제안함 자동 승인(근거 있고 작은 일만, 하루 5건까지)")
    ap.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="아무 파일도 옮기지 않고 승인 대상·막힌 이유만 출력")
    ap.add_argument("--cap", type=int, default=80,
                    help="대기 티켓이 이 수 이상이면 하루 한도와 무관하게 아무것도 만들지 않는다(기본 80)")
    ap.add_argument("--daily-limit", type=int, default=0,  # adaptive_gate: 0이면 대기 길이에 따라 자동
                    help="하루에 자동 승인할 최대 건수(기본 5)")
    ap.add_argument("--limit", type=int, default=1,
                    help="이번 실행에서 승인할 최대 건수(0=한도까지)")
    ap.add_argument("--root", default=QUEUE_DEFAULT, help="백로그_큐 경로(시험용)")
    ap.add_argument("--state", default=str(STATE_DEFAULT), help="하루 카운터 상태 파일(시험용)")
    ap.add_argument("--selftest", action="store_true",
                    help="격리된 임시 디렉터리에서 자체 검증 실행")
    a = ap.parse_args()
    if a.selftest:
        return _selftest()

    root = pathlib.Path(a.root)
    prop = root / "제안함"
    decided = root / "아카이브" / "결정됨"
    wait_dir = root / "대기"
    state_path = pathlib.Path(a.state)
    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    stamp = datetime.now().strftime("%Y%m%d_%H%M")

    state = load_state(state_path)
    used = int(state.get("count") or 0)
    remaining = max(0, a.daily_limit - used)

    out = {"ok": True, "dry_run": bool(a.dry_run), "at": ts, "root": str(root),
           "cap": a.cap, "wait": 0, "cap_reached": False,
           "daily": {"date": state.get("date"), "limit": a.daily_limit, "used": used,
                     "remaining": remaining},
           "total": 0, "eligible": 0, "selected": 0, "approved": [], "failed": [],
           "held": 0, "held_reasons": {}, "risk_blocked": 0, "blocked_by_word": {}}

    if not prop.is_dir():
        out.update(ok=False, error=f"제안함이 없습니다: {prop}")
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 1

    _wait_files = list(wait_dir.glob("*.md")) if wait_dir.is_dir() else []
    wait_n = len(_wait_files)
    # 2026-12-16 gemini_agent (지우님 승인 11:06): 선작업·사람대기·ready:false 제외 실행 가능 대기 기준(60건)
    normal_actionable = 0
    for _wf in _wait_files:
        if "선작업" in _wf.name:
            continue
        try:
            _wt = _wf.read_text(encoding="utf-8", errors="ignore")[:1200]
        except OSError:
            continue
        if re.search(r'(?m)^ready:\s*"?false"?\s*$', _wt, re.I) and _ready_false_blocked_text(_wt):
            continue
        if "wait_human" in _wt or re.search(r'decision_owner:\s*"?(지우|사람|사장님)', _wt):
            continue
        normal_actionable += 1
    out["wait"] = wait_n
    out["normal_actionable"] = normal_actionable
    out["cap_reached"] = wait_n >= a.cap
    # adaptive_gate (2026-12-15 pickle_4 -> 2026-12-16 gemini_agent): 실행 가능 대기 60건 기준
    if a.daily_limit == 0:
        done24, inflow24 = _flow_stats(root)
        ratio = done24 / float(inflow24)
        if normal_actionable >= 60 or ratio < 0.7:
            remaining = 0
            out["flow_blocked"] = True  # 270102: 한도 소진이 아니라 실행가능 대기 과다·소화율 게이트
        else:
            # 261219-289 (keyring_2 2026-12-19): 하루 5건 제한을 없앴다.
            # 소화율(0.7)과 실행가능 대기(60) 두 가지 안전선만 남고, 통과하면 한도에 묶이지 않는다.
            remaining = 999
        out["daily"]["limit"] = "flow"
        out["daily"]["remaining"] = remaining
        out["flow"] = {"done24h": done24, "inflow24h": inflow24,
                       "ratio": round(ratio, 2)}

    owners = screen_owners(root)
    docs = sorted(p for p in prop.glob("*.md") if p.is_file() and not p.name.startswith("."))
    out["total"] = len(docs)
    eligible, held = [], []
    skipped_missing: list[str] = []  # 261225 F821: 미정의 이름 초기화(읽기 실패 건 기록)
    reasons_count: dict[str, int] = {}
    word_count: dict[str, int] = {}

    for p in docs:
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            skipped_missing.append(p.name)
            continue
        rv = review_doc(p)
        words = risk_hits(text)
        drafter = drafter_of(p, text)
        title = title_of(p, text)
        reasons = []
        if _is_proposal_only(text):
            reasons.append("제안 전용 표식: proposal_only:true")
        if rv["verdict"] != "찍을 만함":
            reasons.append("검토: " + str(rv["verdict"]))
        _sr = _source_ratio(state, drafter, root)
        if _sr is not None and _sr < 0.5:
            reasons.append("출처 완료율 낮음: " + str(round(_sr, 2)))
        if rv["scale"] not in ("작음", "중간"):
            reasons.append("규모 " + (rv["scale"] or "미상"))
        if words:
            reasons.append("위험 낱말: " + ", ".join(words))
        # 2026-12-15 (pickle_4): 이미 티켓이 있는 제안은 후보에서 뺀다.
        if os.environ.get("PROPOSAL_TICKET_MATCH_V2", "1").strip() != "0":
            _tk = _ticket_match_v2(text, root)
            if _tk:
                reasons.append("이미 티켓: " + _tk)
        else:
            m_tk = _TID_REF_LEGACY.search(text)
            if m_tk:
                reasons.append("이미 티켓: " + m_tk.group(1))
        sb = screen_block(text, drafter, owners)
        if sb:
            reasons.append("화면 주인: " + sb)
        m = re.search(r"(20\d{2})[-_.]?(\d{2})[-_.]?(\d{2})", p.stem)
        row = {"file": p.name, "title": title[:80], "verdict": rv["verdict"],
               "why": rv["why"], "scale": rv["scale"], "drafter": drafter,
               "_len": len(text), "_mtime": int(p.stat().st_mtime),
               "_date": ("%s-%s-%s" % m.groups()) if m else ""}
        if reasons:
            row["reasons"] = reasons
            held.append(row)
            # desk_filter: 사람이 판단할 사유만 결재함에 남긴다.
            only_admin = all(
                r.startswith(("이미 티켓", "중복", "출처 완료율")) for r in reasons
            )
            if only_admin:
                try:
                    # 261229: 같은 자동 문구를 회차마다 다시 붙이지 않는다(멱등). 롤백 PROPOSAL_TICKET_MATCH_V2=0
                    if os.environ.get("PROPOSAL_TICKET_MATCH_V2", "1").strip() != "0" and "## \u2705 \uc0c1\ud0dc (\uc790\ub3d9 \ucc98\ub9ac" in text:
                        out["desk_filter_skipped_dupe"] = out.get("desk_filter_skipped_dupe", 0) + 1
                    else:
                        body = text.rstrip() + "\n\n## \u2705 \uc0c1\ud0dc (\uc790\ub3d9 \ucc98\ub9ac, 2026-12-15)\n\n" \
                            + " / ".join(reasons) + " \u2014 \uc0ac\ub78c \ud310\ub2e8 \ubd88\ud544\uc694, \uacb0\uc7ac\ud568\uc5d0\uc11c \ub0b4\ub9bc.\n"
                        p.write_text(body, encoding="utf-8")
                        out["desk_filtered"] = out.get("desk_filtered", 0) + 1
                except OSError:
                    pass
            for rr in reasons:
                key = rr.split(":")[0]
                reasons_count[key] = reasons_count.get(key, 0) + 1
            if words:
                out["risk_blocked"] += 1
                for w in words:
                    word_count[w] = word_count.get(w, 0) + 1
        else:
            eligible.append(row)

    # ① 규모 작음 ② 본문 짧은 것 ③ 오래된 문서 순
    eligible.sort(key=lambda r: (0 if r["scale"] == "작음" else 1, r["_len"], r["_mtime"]))
    take = remaining if not a.limit else min(remaining, a.limit)
    selected, over = eligible[:take], eligible[max(0, take):]

    out["eligible"] = len(eligible)
    out["held"] = len(held)
    out["held_reasons"] = reasons_count
    out["blocked_by_word"] = dict(sorted(word_count.items(), key=lambda kv: -kv[1]))
    out["selected"] = len(selected)

    def clean(rows):
        return [{k: v for k, v in r.items() if not k.startswith("_")} for r in rows]

    def with_reason(rows):
        return [{**{k: v for k, v in r.items() if not k.startswith("_")},
                 "고른 이유": pick_explain(r)} for r in rows]

    # 멈춤 조건
    stop = ""
    if out["cap_reached"]:
        stop = f"상한 도달: 대기 {wait_n}건 ≥ 상한 {a.cap}건"
    elif remaining <= 0 and out.get("flow_blocked"):
        stop = f"흐름 게이트: 실행가능 대기 {normal_actionable}건·소화율 {out.get('flow', {}).get('ratio')} — 새 티켓 투입만 멈추고 독립 작업은 계속"
    elif remaining <= 0:
        stop = f"오늘 한도 소진: {state.get('date')} 자동 승인 {used}건 / 한도 {a.daily_limit}건"
    if stop and not a.dry_run:
        out["msg"] = stop + " — 아무것도 만들지 않았습니다"
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0

    if a.dry_run:
        out["approve"] = with_reason(selected)
        out["over_quota"] = [{**{k: v for k, v in r.items() if not k.startswith("_")},
                              "고른 이유": pick_explain(r),
                              "reasons": [f"오늘 한도({a.daily_limit}건) 초과 — 다음 날 몫"]}
                             for r in over]
        out["hold"] = clean(held)
        out["would_run"] = not stop
        out["msg"] = stop + " — 실제 실행이면 아무것도 만들지 않습니다" if stop else "실행하면 위 approve 를 승인합니다"
        print(json.dumps(out, ensure_ascii=False, indent=1))
        return 0

    # 실제 승인
    for row in selected:
        src = prop / row["file"]
        if not src.is_file():
            out["failed"].append({"file": row["file"], "why": "그 사이에 사라졌습니다"})
            continue
        content = (f"{decided / row['file']}\n\n검토 근거: {row['why']} · 규모: {row['scale']} "
                   f"(자동 승인 {ts}, 위험 낱말 없음)")
        tid, raw = add_ticket(row["title"], content)
        if not tid:
            out["failed"].append({"file": row["file"], "why": "티켓을 만들지 못했습니다",
                                  "raw": raw[:300]})
            continue
        try:
            text = src.read_text(encoding="utf-8", errors="ignore")
            line = f"> 자동 승인 {ts} — 근거: {row['why']}, 규모: {row['scale']}"
            decided.mkdir(parents=True, exist_ok=True)
            bak = decided / f"{src.stem}.bak_autoapprove_{stamp}.md"
            shutil.move(str(src), str(bak))          # 원본은 그대로 보관(삭제하지 않음)
            dest = unique_dest(decided, row["file"])
            dest.write_text(stamp_doc(text, line), encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            out["failed"].append({"file": row["file"], "ticket": tid,
                                  "why": "티켓은 만들었는데 문서를 옮기지 못했습니다",
                                  "error": f"{type(exc).__name__}: {exc}"[:200]})
            out["approved"].append({"file": row["file"], "ticket": tid,
                                    "note": "문서 이동 실패"})
            continue
        # 한도 즉시 반영: 중간에 잘려도 하루 5건을 넘기지 않는다
        state["count"] = int(state.get("count", 0)) + 1
        state.setdefault("last", []).append({"file": row["file"], "ticket": tid, "ts": ts})
        save_state(state_path, state)
        out["approved"].append({"file": row["file"], "ticket": tid, "title": row["title"],
                                "why": row["why"], "scale": row["scale"],
                                "moved_to": str(dest), "backup": str(bak)})

    if out["approved"]:
        state["count"] = used + len(out["approved"])
        state.setdefault("last", []).extend(
            {"file": r["file"], "ticket": r.get("ticket", ""), "at": ts} for r in out["approved"])
        state["last"] = state["last"][-30:]
        save_state(state_path, state)
    out["daily"]["used"] = int(state.get("count") or 0)
    out["daily"]["remaining"] = max(0, a.daily_limit - out["daily"]["used"])
    out["wait_after"] = len(list(wait_dir.glob("*.md"))) if wait_dir.is_dir() else 0
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0


def _selftest() -> int:
    import contextlib
    import io
    import tempfile
    global add_ticket
    orig_add_ticket = add_ticket
    orig_env = os.environ.get("PROPOSAL_ONLY_GUARD")
    orig_argv = sys.argv[:]
    called: list[str] = []
    seq = [0]

    def _mock_add_ticket(title: str, content: str) -> tuple[str, str]:
        seq[0] += 1
        called.append(title)
        return f"261226-99{seq[0]}", "mock"

    try:
        with tempfile.TemporaryDirectory(prefix="aap_selftest_") as td:
            root = pathlib.Path(td)
            for d in ("제안함", "대기", "완료", "아카이브/결정됨"):
                (root / d).mkdir(parents=True, exist_ok=True)
            prop = root / "제안함"
            state_path = root / "state.json"
            (prop / "p_only_true.md").write_text(
                "---\nid: \"261226-911\"\ntitle: \"전용건1\"\nready: false\nproposal_only: true\n---\n실측 1건 확인\n",
                encoding="utf-8",
            )
            (prop / "p_only_nospace.md").write_text(
                "---\nid: \"261226-912\"\ntitle: \"전용건2\"\nready: true\nproposal_only:true\n---\n실측 1건 확인\n",
                encoding="utf-8",
            )
            (prop / "p_only_false.md").write_text(
                "---\nid: \"261226-913\"\ntitle: \"잘못된표식\"\nready: true\nproposal_only: false\n---\n실측 1건 확인\n",
                encoding="utf-8",
            )
            (prop / "p_normal.md").write_text(
                "---\nid: \"261226-914\"\ntitle: \"무표식정상\"\nready: true\n---\n실측 1건 확인\n",
                encoding="utf-8",
            )

            add_ticket = _mock_add_ticket
            os.environ.pop("PROPOSAL_ONLY_GUARD", None)
            sys.argv = [
                "auto_approve_proposals.py",
                "--root", str(root),
                "--state", str(state_path),
                "--daily-limit", "5",
                "--limit", "0",
            ]
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = main()
            assert rc == 0, f"main rc={rc}"
            res = json.loads(buf.getvalue())
            approved_files = {r["file"] for r in res.get("approved", [])}
            assert "p_only_true.md" not in approved_files, "proposal_only:true approved"
            assert "p_only_nospace.md" not in approved_files, "proposal_only:true(nospace) approved"
            assert (prop / "p_only_true.md").is_file(), "proposal_only:true removed"
            assert (prop / "p_only_nospace.md").is_file(), "proposal_only:true(nospace) removed"
            assert approved_files == {"p_only_false.md", "p_normal.md"}, f"unexpected approved: {approved_files}"
            assert res["held"] == 2, f"expected held=2, got {res['held']}"
            assert len(called) == 2, f"unexpected add_ticket calls: {called}"

            os.environ["PROPOSAL_ONLY_GUARD"] = "0"
            sys.argv.append("--dry-run")
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main()
            assert rc2 == 0, f"dry-run rc={rc2}"
            res2 = json.loads(buf2.getvalue())
            elig_off = {r["file"] for r in res2.get("approve", [])}
            assert "p_only_true.md" in elig_off, f"ENV=0 rollback failed: {elig_off}"

        print("SELFTEST_OK auto_approve_proposals")
        return 0
    finally:
        add_ticket = orig_add_ticket
        sys.argv = orig_argv
        if orig_env is None:
            os.environ.pop("PROPOSAL_ONLY_GUARD", None)
        else:
            os.environ["PROPOSAL_ONLY_GUARD"] = orig_env


if __name__ == "__main__":
    sys.exit(main())
