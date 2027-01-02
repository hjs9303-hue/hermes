#!/usr/bin/env python3
"""결재 검토 자동 배정 (2026-12-14 사용자 지시: 판단 영역 축소).
이미 된 일->증거 확인 후 자동 닫기, 당연한 일->실행팀 검토만으로 자동 진행,
구조 일->실행팀->총괄팀 결정, 돈·삭제·보안만->사장님.
기안 본인 금지, 한도·쉬는 사람 제외, 한 명이 잡으면 잠금,
30분 안 잡히면 다음 남는 사람에게 이동.
총괄팀 검토는 뮤즈1·뮤즈2가 주업무로 먼저 맡는다. 피클1·피클2는
토큰이 적어 예비로만 붙는다: 뮤즈 둘이 모두 바쁘거나 쉬거나,
30분 넘게 잡히지 않을 때만. 예비 부담은 한 사람 2건까지로 낮춘다."""
from __future__ import annotations
import argparse, json, os, re, shutil, sys, time
from datetime import datetime
from pathlib import Path
HOME = Path(os.environ.get("HERMES_HOME") or Path(__file__).resolve().parent.parent)
sys.path.insert(0, str(HOME / "services" / "runtime" / "dashboard"))
import routes.collab as collab
# 2026-12-14 사용자 승인: 검토 범위를 실행팀 7명·총괄팀 전원으로 넓힘.
# 2026-12-16 지우님 직접 승인(#34324, 티켓 261216-34):
# 총괄팀 주업무에 제미나이(gemini)·뮤즈2(muse_2)·뮤즈1(muse)을 두고, 피클1(pickle)은 배정에서 제외한다.
DEV_POOL = ["keyring", "keyring_4", "keyring_3", "keyring_2", "keyring_5", "pickle_3", "pickle_2"]
COORD_PRIMARY = ["gemini", "muse_2", "muse"]
COORD_BACKUP = ["pickle_4"]
COORD_POOL = COORD_PRIMARY + COORD_BACKUP
EXCLUDED_REVIEWERS = {"pickle"}
TERMINAL_STAGES = ("done", "boss", "보강요청", "자동닫기후보")
# 261227-SLOT3: 옛 판이 남긴 '이미 사용자 승인' 단계 — 결정이 끝난 건이라 재배정·재촉·48h 출구 대상이 아니다.
LEGACY_DONE_STAGES = {"승인완료"}
# 261227-SLOT3 48시간 출구(APPROVAL_48H_EXIT_V1, 기본 1 · 1초 롤백 0):
#   의견이 빈 결재가 48시간을 넘으면 에이전트 의견을 더 기다리지 않고 stage=boss(사장님 판단 대기)로 올린다.
#   승인/반려/삭제는 절대 자동으로 하지 않는다 — 결정은 지우님 몫, 화면 카드 맨 위로 올려 출구만 연다.
EXIT_48H_V1 = os.getenv("APPROVAL_48H_EXIT_V1", "1").strip().lower() not in ("0", "false", "off", "no")
EXIT_48H_SEC = float(os.getenv("APPROVAL_48H_SEC", str(48 * 3600)))
NAG_REPEAT_SEC = float(os.getenv("APPROVAL_NAG_REPEAT_H", "24")) * 3600  # 한 번 알린 뒤 이만큼 지나면 다시 재촉
BACKUP_CAP = 2  # 예비 한 사람이 동시에 드는 총괄 검토 상한
KR = {"keyring":"키링1","keyring_4":"키링4","keyring_3":"키링3","keyring_2":"키링2","keyring_5":"키링5","pickle_3":"피클3","pickle_2":"피클4","pickle":"피클1","pickle_4":"피클2","muse":"뮤즈1","muse_2":"뮤즈2","gemini":"제미나이","gemini_2":"제미나이"}
ALIAS = {"키링":"keyring","키링1":"keyring","키링2":"keyring_2","키링3":"keyring_3","키링4":"keyring_4","키링5":"keyring_5","피클":"pickle","피클1":"pickle","피클2":"pickle_4","피클3":"pickle_3","피클4":"pickle_2","뮤즈":"muse","뮤즈1":"muse","뮤즈2":"muse_2","muse2":"muse_2","제미나이":"gemini","gemini_2":"gemini"}
ROTATE_SEC = 30 * 60
NAG_SEC = 15 * 60  # 의견이 이만큼 비면 담당에게 한 번만 알린다(2026-12-15 261215-104)
NAG_MAX = 5
# 261229 제안함 입구 분류 한 구조 (261227-DECISION-EXIT1 흡수, 롤백 PROPOSAL_INTAKE_V1=0):
#   결재 줄(stage=boss)은 결재 경계(route=boss: 삭제·결제·열쇠·보안·새 기능·디자인)만.
#   작은 일(auto/small)은 실행팀 의견만, 큰 구조(coord)는 실행->총괄 의견, 의견 주인은 기안자 제외 자동배정.
#   의견이 오래 비었다는 이유만으로 작은 일을 결재 줄로 올리지 않는다(담당 교체로 푼다). 자동 승인은 없다.
INTAKE_V1 = os.getenv("PROPOSAL_INTAKE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 270102 AUTONOMY_DEFAULT_V1: 고위험만 결재 줄로. 빠졌던 열쇠·보안·결제·삭제·발송·비가역·핵심 설정을 채운다. 롤백 AUTONOMY_DEFAULT_V1=0
_BOSS_EXTRA = ("디자인", "새 기능", "신규 기능", "새기능", "화면 개편", "카드 ui", "card-ui", "ui 부품",
               "열쇠", "보안", "비밀번호", "비밀값", "결제", "삭제", "외부 발송", "외부 전송", "비가역", "핵심 설정", "서비스 재시작")
_BUG_WORDS = ("버그", "오류", "차단", "불일치", "실패", "게이트", "막힘", "어긋남")
def intake_route(route, title, head):
    t = ((title or "") + " " + (head or "")[:800]).lower()
    if route in ("close_candidate", "needs_evidence", "boss"):
        return route
    # 270102 자율 실행: 디자인·새 기능·설계·조사·코드·테스트·문서는 결재 줄이 아니다.
    # 실제 고위험 행동(삭제 실행·결제 진행·비밀 전송·핵심 설정 변경·외부 발송)만 boss.
    # 단어 언급(삭제 금지 조사·결제 코드 분석)은 중앙 판정기가 안전 맥락으로 통과시킨다.
    # 롤백: AUTONOMY_DEFAULT_V1=0 또는 AUTONOMY10_APPROVAL_V1=0 -> 옛 _BOSS_EXTRA 규칙.
    if os.getenv("AUTONOMY_DEFAULT_V1", "1").strip() != "0" and os.getenv("AUTONOMY10_APPROVAL_V1", "1").strip() != "0":
        try:
            import sys as _sys
            _td = str(HOME / "scripts" / "tools")
            if _td not in _sys.path: _sys.path.insert(0, _td)
            import human_approval_gate as _hag
            return "boss" if _hag.classify(t) else (route or "auto")
        except Exception:
            pass
    if any(w in t for w in _BOSS_EXTRA) and not any(w in t for w in _BUG_WORDS):
        return "boss"
    return route or "auto"
def intake_stage(route, entry):
    if route == "boss":
        # 270102: 고위험 결정은 의견이 다 붙을 때까지 숨기지 않는다. 결재 줄에 바로 올리고 의견은 병렬로 붙인다.
        if os.getenv("AUTONOMY_DEFAULT_V1", "1").strip() != "0":
            return "boss"
        if (entry.get("dev") or {}).get("verdict") and (entry.get("coord") or {}).get("verdict"):
            return "boss"
    if route == "coord" and (entry.get("dev") or {}).get("verdict"):
        return "coord"
    return "dev"
def _title_tokens(t):
    return set(re.findall(r"[0-9a-z가-힣]{2,}", (t or "").lower()))
  # 한 회차 알림은 5건까지만 (한꺼번에 30건 알림 폭탄 방지)
def norm_person(name):
    n = (name or "").strip().split()[0].strip("()") if (name or "").strip() else ""; return ALIAS.get(n, n)
def pick_coord(primary, backup, load, drafter, reviewer, tried, waiting_sec, opinion_only=False):
    """총괄팀 검토 담당 고르기: 뮤즈 주업무 먼저, 피클 예비는 마지막.

    예비는 뮤즈 후보가 없을 때만 붙는다(둘 다 바쁘거나 쉬거나,
    기안 본인이거나, 부담 상한에 찼을 때). 의견만 미리 맡는 건은
    30분 넘게 잡히지 않았을 때만 예비가 붙어 피클 부담을 줄인다.
    뮤즈 두 분이 이미 한 번씩 맡아 보고도 안 잡힌 건은 예비로 넘긴다.
    """
    cap_p = 6 if reviewer else 5
    prim = [w for w in primary if w != drafter and w != reviewer and w not in EXCLUDED_REVIEWERS and load.get(w, 0) < cap_p]
    prim.sort(key=lambda w: (w in tried, load.get(w, 0)))
    back = [w for w in backup if w != drafter and w != reviewer and w not in EXCLUDED_REVIEWERS and load.get(w, 0) < BACKUP_CAP]
    back.sort(key=lambda w: (w in tried, load.get(w, 0)))
    untried_prim = [w for w in prim if w not in tried]
    if untried_prim:
        return untried_prim[0], "주업무", ""
    if back and (not opinion_only or waiting_sec >= ROTATE_SEC):
        reason = "30분 넘게 잡히지 않아" if waiting_sec >= ROTATE_SEC else "뮤즈 두 분이 모두 바쁘거나 쉬고 있어"
        return back[0], "예비", reason
    if prim:
        return prim[0], "주업무", ""
    return "", "", ""
def _ts(v):
    try:
        return datetime.fromisoformat(str(v).replace(" ", "T")).timestamp()
    except Exception:
        return 0

def _recent_activity(root, pool):
    # 팀 알림 기록에서 사람별 마지막 활동 시각
    last = {}
    ev_path = root.parent.parent / "events.jsonl"
    try:
        lines = ev_path.read_bytes()[-1048576:].decode("utf-8", "replace").splitlines()
    except Exception:
        return last
    for line in lines:
        try:
            ev = json.loads(line)
        except Exception:
            continue
        src = ev.get("source")
        if src in pool:
            t = _ts(ev.get("ts"))
            if t > last.get(src, 0):
                last[src] = t
    return last

def _held_count(root, who):
    d = root / "진행중" / who
    try:
        return sum(1 for p in d.glob("*.md") if ".bak" not in p.name)
    except Exception:
        return 0

def idle_pool(pool, status_dir, now, root=None):
    # 남는 사람: 최근 45분 실제 활동, 쉬는 중/한도 대기 아님, 든 티켓 적은 순.
    # 상태 파일이 없거나 낡아도 활동 증거가 있으면 센다.
    # 한도/휴면 기록 뒤 실제 활동이 있으면 낡은 기록으로 무시한다.
    activity = _recent_activity(root, pool) if root else {}
    scored = []
    for who in pool:
        held = _held_count(root, who) if root else 0
        if held >= 2:
            continue
        act = activity.get(who, 0)
        status, upd, reset = "", 0, 0
        p = status_dir / (who + ".json")
        if p.is_file():
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
                status = str(d.get("status") or "").lower()
                upd = _ts(d.get("updated_at") or d.get("last_seen"))
                reset = _ts(d.get("reset_at"))
            except Exception:
                pass
        fresh_status = upd and now - upd <= 20 * 60
        # 2026-12-15 뮤즈2: 쉬는·한도 상태는 최근 알림 활동으로 덮지 않는다.
        # 상태 기록이 하루 안이면 활동이 뒤에 있어도 검토 담당으로 세지 않는다.
        if status in ("limit_waiting", "resting", "sleeping", "dormant", "human",
                      "quota", "offline", "blocked", "error", "near_limit", "quiet"):
            if not upd or now - upd <= 24 * 60 * 60:
                continue
        recent = act and now - act <= 45 * 60
        if recent:
            scored.append((held, -act, who))
        elif fresh_status and status in ("idle", "waiting", "available", "working", "") and held < 2:
            scored.append((held, -upd, who))
    scored.sort()
    return [w for _, _, w in scored]

def _is_resting(who, status_dir, now):
    """상태 파일이 쉬는·한도면 True. 하루 지난 낡은 기록만 무시한다."""
    if not who:
        return False
    p = Path(status_dir) / (who + ".json")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return False
    status = str(d.get("status") or "").lower()
    if status not in ("limit_waiting", "resting", "sleeping", "dormant", "human",
                      "quota", "offline", "blocked", "error", "near_limit", "quiet"):
        return False
    upd = _ts(d.get("updated_at") or d.get("last_seen"))
    return (not upd) or (now - upd <= 24 * 60 * 60)

def load_state(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
def post_event(summary):
    # 261227-156 통신정본-1: /events 직접 POST 대신 정본 queue_board_notify.post_event 경유
    try:
        sys.path.insert(0, str(HOME / "scripts"))
        from queue_board_notify import post_event as _canonical_post_event
        return _canonical_post_event(
            {"source": "muse_2", "to": "all", "status": "info", "summary": summary},
            quiet=True) is not None
    except Exception:
        return False
def now_iso():
    return time.strftime('%Y-%m-%dT%H:%M:%S+09:00')


def _pending_since(entry, stage):
    """261227-SLOT3: 의견 대기가 시작된 시각(초) — 배정 시각(assigned_at)과 대기 시작(waiting_since) 중 이른 것."""
    cur = entry.get(stage) or {}
    cands = []
    for _k in ("assigned_at", "waiting_since"):
        try:
            _v = float(cur.get(_k) or 0)
        except Exception:
            _v = 0
        if _v > 0:
            cands.append(_v)
    return min(cands) if cands else 0.0


def _doc_created_ts(name):
    """261227-SLOT3: 문서 이름에 적힌 날짜(2026-12-24 또는 261224-)를 그날 0시(초)로. 없으면 0."""
    m = re.search(r"(20\d\d)[-_.]?(\d\d)[-_.]?(\d\d)", name or "")
    if m:
        try:
            return time.mktime(time.strptime("%s-%s-%s" % m.groups(), "%Y-%m-%d"))
        except Exception:
            return 0.0
    m2 = re.match(r"(\d\d)(\d\d)(\d\d)[-_.]", name or "")
    if m2:
        try:
            return time.mktime(time.strptime("20%s-%s-%s" % m2.groups(), "%Y-%m-%d"))
        except Exception:
            return 0.0
    return 0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default="/home/fred9303/.hermes/local_queue/백로그_큐")
    ap.add_argument("--status-dir", default=str(HOME / "worker_status"))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-event", action="store_true")
    ap.add_argument("--now", type=float, default=0)
    a = ap.parse_args()
    now = a.now or time.time()
    root = Path(a.root); prop = root / "제안함"
    state_path = prop / "_결재검토상태.json"
    state = load_state(state_path)
    collab.BACKLOG_ROOT = str(root)
    routes = collab.CollabRoutes()
    try:
        routes._debate_collect()  # 제안 번호 고정 + 문서 첫머리 표시
    except Exception:
        pass
    try:
        _reg = json.loads((prop / "_문서번호.json").read_text(encoding="utf-8"))
    except Exception:
        _reg = {}
    dev_idle = idle_pool(DEV_POOL, Path(a.status_dir), now, root)
    coord_primary_idle = idle_pool(COORD_PRIMARY, Path(a.status_dir), now, root)
    coord_backup_idle = idle_pool(COORD_BACKUP, Path(a.status_dir), now, root)
    coord_idle = coord_primary_idle + coord_backup_idle
    moved_close, moved_back, assigned, rotated, closed_done, synced_opinions = [], [], [], [], [], []
    intake_counts = {"classified": 0, "boss_reclassified": 0, "approved_moved": 0, "approved_blocked": 0, "duplicates": 0}
    exited_48h = []  # 261227-SLOT3 48시간 출구로 사장님 판단 대기(stage=boss)로 올린 건
    # 이미 된 일 후보: 증거 표시가 있으면 사장님 판단 없이 닫는다.
    cand_dir = root / "아카이브" / "자동닫기후보"
    if cand_dir.is_dir():
        for f in sorted(cand_dir.glob("*.md")):
            if ".bak" in f.name:
                continue
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            has_evidence = any(w in txt for w in ("처리 결과","이미 완료","확인했","통과","정상 응답","실측","측정","완료했","고쳤","반영했"))
            if has_evidence:
                if not a.dry_run:
                    dst = root / "아카이브" / "결정됨"; dst.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(f), str(dst / f.name))
                    e = state.get(f.name) or {}; e["stage"] = "done"; e["route"] = "close_candidate"; state[f.name] = e
                closed_done.append(f.name)
    MAX_ASSIGN = 10
    _prio = {"boss": 0, "coord": 1, "auto": 2, "small": 2}
    active_md_names = {p.name for p in prop.glob("*.md") if ".bak" not in p.name}
    active_md_names.discard("orphan_목록.md")  # 261219-932: 우리가 만든 목록은 제안 문서가 아니다

    def _active_load(stage_key, skip_name=""):
        """제안함에 실제 남아 있고 진행 중인 건만 부하로 센다(유령·종료 건 제외)."""
        ld = {}
        for name2, e2 in state.items():
            if name2 == skip_name or name2 not in active_md_names:
                continue
            if str(e2.get("stage") or "") in TERMINAL_STAGES:
                continue
            r2 = ((e2.get(stage_key) or {}).get("reviewer") or "")
            if r2 and not (e2.get(stage_key) or {}).get("verdict"):
                ld[r2] = ld.get(r2, 0) + 1
        return ld

    def _overdue_rank(f):
        """의견이 비고 30분을 넘긴 건(또는 제외된 피클1 배정 건)을 먼저 처리한다.
        예전엔 정렬이 고정이라 매 회차 같은 앞 3건만 돌고
        오래 매달린 건은 영영 차례가 오지 않았다(2026-12-15 261215-104)."""
        e = state.get(f.name) or {}
        st = e.get("stage") or "dev"
        if st not in ("dev", "coord"):
            return 1
        cur = e.get(st) or {}
        if not cur.get("reviewer") or cur.get("verdict"):
            return 1
        if cur.get("reviewer") in EXCLUDED_REVIEWERS:
            return 0
        at = float(cur.get("assigned_at") or 0)
        return 0 if (at and now - at >= ROTATE_SEC) else 1
    _ordered = sorted((p for p in prop.glob("*.md") if p.name != "orphan_목록.md"), key=lambda f: (_overdue_rank(f), _prio.get((state.get(f.name) or {}).get("route"), 3), _reg.get(f.name, 9999), f.name))
    _dup_of = {}
    if INTAKE_V1:
        _names = sorted(active_md_names, key=lambda n: (_reg.get(n, 9999), n))[:200]
        _toks = {n: _title_tokens((state.get(n) or {}).get("title") or n) for n in _names}
        for _i, _n in enumerate(_names):
            for _m in _names[:_i]:
                _ta, _tb = _toks[_n], _toks[_m]
                if len(_ta) >= 3 and len(_tb) >= 3 and len(_ta & _tb) / max(1, len(_ta | _tb)) >= 0.75:
                    _dup_of[_n] = _m; break
    for f in _ordered:
        if ".bak" in f.name:
            continue
        row = routes._debate_parse(f) or {}
        review = collab._proposal_review(f)
        route = review.get("route") or ""
        drafter = norm_person(row.get("drafter") or "")
        entry = state.get(f.name) or {}
        entry.update({"route": route, "drafter": drafter, "title": row.get("title") or f.stem})
        if INTAKE_V1:
            try:
                _head = f.read_text(encoding="utf-8", errors="ignore")[:800]
            except Exception:
                _head = ""
            route = intake_route(route, entry.get("title"), _head)
            entry["route"] = route
            if entry.get("stage") == "승인완료":
                _dst = root / "아카이브" / "결정됨" / f.name
                if _dst.exists():
                    intake_counts["approved_blocked"] += 1
                else:
                    if not a.dry_run:
                        _dst.parent.mkdir(parents=True, exist_ok=True)
                        shutil.move(str(f), str(_dst))
                        entry["stage"] = "done"; entry["approved_exit_at"] = now_iso()
                    intake_counts["approved_moved"] += 1
                state[f.name] = entry; continue
            if _dup_of.get(f.name) and route != "boss":
                entry["duplicate_of"] = _dup_of[f.name]
                intake_counts["duplicates"] += 1
                state[f.name] = entry; continue
            entry.pop("duplicate_of", None)
            if entry.get("stage") == "boss" and route != "boss":
                entry["stage"] = intake_stage(route, entry)
                entry["exit_48h_reclassified_at"] = now_iso()
                entry.pop("exit_48h", None)
                intake_counts["boss_reclassified"] += 1
            if not entry.get("stage"):
                entry["stage"] = intake_stage(route, entry)
            _ik = {"route": route, "stage": entry.get("stage")}
            if (entry.get("intake") or {}).get("route") != route or (entry.get("intake") or {}).get("stage") != entry.get("stage"):
                entry["intake"] = dict(_ik, at=now_iso(), by="approval_flow")
                intake_counts["classified"] += 1
        # 261222-TOKEN-LEAK1: 문서에 붙은 총괄팀 의견을 상태 기록에 동기화해 반복 호출을 끊는다.
        _coord = entry.get("coord") or {}
        if not _coord.get("verdict"):
            try:
                _txt = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                _txt = ""
            _ms = list(re.finditer(r"^##\s*총괄팀\s*(?:검토\s*)?의견([^\n]*)\n(.*?)(?=^##\s|\Z)", _txt, re.M | re.S))
            _m = _ms[-1] if _ms else None  # '총괄팀 검토 의견' 표기도 읽고, 의견이 여럿이면 마지막 것을 쓴다 (2027-01-03 muse_2)
            if _m:
                _opinion = _m.group(2).strip()
                _verdict = "caution" if "주의 찬성" in _opinion else "approve" if "찬성" in _opinion else "against" if "반대" in _opinion else ""
                if _verdict:
                    _who = re.search(r"\(([^,)]+)", _m.group(1))
                    _coord = dict(_coord)
                    _coord["reviewer"] = _coord.get("reviewer") or norm_person(_who.group(1) if _who else "")
                    _coord["verdict"] = _verdict
                    _coord["opinion"] = _opinion[:500]
                    _coord["reviewed_at"] = now
                    _coord.pop("nagged_at", None)
                    entry["coord"] = _coord
                    synced_opinions.append(f.name)
        if route == "close_candidate":
            if not a.dry_run:
                dst = root / "아카이브" / "자동닫기후보"; dst.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(dst / f.name))
            moved_close.append(f.name); entry["stage"] = "자동닫기후보"; state[f.name] = entry; continue
        if route == "needs_evidence":
            if not a.dry_run:
                dst = prop / "보강요청"; dst.mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(dst / f.name))
            moved_back.append(f.name); entry["stage"] = "보강요청"; state[f.name] = entry; continue
        stage = entry.get("stage") or "dev"
        if stage in ("done", "boss", "보강요청", "자동닫기후보") or stage in LEGACY_DONE_STAGES:
            state[f.name] = entry; continue
        # 261227-SLOT3 48시간 출구: 의견이 빈 채 48시간을 넘긴 건은 사장님 판단 대기로 올린다(승인/삭제 아님).
        if EXIT_48H_V1 and (not INTAKE_V1 or route == "boss") and not entry.get("exit_48h"):
            _pend = entry.get(stage if stage in ("dev", "coord") else "coord") or {}
            _any_op = any(bool((entry.get(_s) or {}).get("verdict") or str((entry.get(_s) or {}).get("opinion") or "").strip())
                          for _s in ("dev", "coord"))
            if not _any_op:
                _ps = _pending_since(entry, stage if stage in ("dev", "coord") else "coord")
                _ct = _doc_created_ts(f.name)
                _since = min([x for x in (_ps, _ct) if x > 0] or [0])
                if _since and (now - _since) >= EXIT_48H_SEC:
                    entry["exit_48h"] = True
                    entry["exit_48h_at"] = now_iso()
                    entry["exit_48h_hours"] = round((now - _since) / 3600, 1)
                    entry["stage_before_48h"] = stage
                    entry["stage"] = "boss"
                    state[f.name] = entry
                    exited_48h.append({"file": f.name, "no": _reg.get(f.name), "hours": entry["exit_48h_hours"], "stage_before": stage})
                    continue
        if len(assigned) + len(rotated) >= MAX_ASSIGN:
            state[f.name] = entry; continue
        key = "dev" if stage == "dev" else "coord"
        cur = entry.get(key) or {}
        reviewer = cur.get("reviewer") or ""
        assigned_at = float(cur.get("assigned_at") or 0)
        if cur.get("verdict"):
            state[f.name] = entry; continue  # 이미 의견이 끝난 건은 다시 배정하지 않음
        # 2026-12-15 뮤즈2: 검토 담당이 쉬는 중이면 30분을 기다리지 않고 바로 교체한다.
        # 2026-12-16 지우님 #34324: 피클1(EXCLUDED_REVIEWERS) 배정 건도 즉시 교체한다.
        if reviewer and reviewer not in EXCLUDED_REVIEWERS and (now - assigned_at < ROTATE_SEC) and not _is_resting(reviewer, Path(a.status_dir), now):
            state[f.name] = entry; continue
        load = _active_load(key, skip_name=f.name)
        if stage == "dev":
            if reviewer and INTAKE_V1 and route in ("auto", "small"):
                # 작은 일은 총괄로 올리지 않고 실행팀 안에서 담당만 교체한다(기안자·기존 담당 제외).
                _tried = list(cur.get("tried") or []) + [reviewer]
                _cands = [w for w in dev_idle if w != drafter and w not in _tried and load.get(w, 0) < 5]
                _cands.sort(key=lambda w: load.get(w, 0))
                if _cands:
                    entry[key] = {"reviewer": _cands[0], "assigned_at": now, "locked": True, "tried": _tried}
                    rotated.append({"file": f.name, "stage": "dev", "from": reviewer, "to": _cands[0], "role": "", "reason": "작은 일 실행팀 안 담당 교체"})
                else:
                    entry[key] = {"reviewer": "", "assigned_at": 0, "waiting_since": float(cur.get("waiting_since") or 0) or now, "tried": _tried}
                entry["stage"] = stage; state[f.name] = entry; continue
            if reviewer:
                # 2026-12-16 지우님 직접 승인(#34324 / 티켓 261216-34):
                # 실행팀 검토 배정 후 30분 무응답(또는 쉬는 중)이면 총괄팀(제미나이·뮤즈2)으로 자동 넘김.
                cur["timed_out_at"] = now
                cur["escalated_to_coord"] = True
                entry["dev"] = cur
                entry["stage"] = "coord"
                c_cur = entry.get("coord") or {}
                c_rev = c_cur.get("reviewer") or ""
                c_tried = list(c_cur.get("tried") or [])
                c_waiting = float(c_cur.get("waiting_since") or 0) or now
                c_load = _active_load("coord", skip_name=f.name)
                prim_cands = coord_primary_idle or [w for w in COORD_PRIMARY if not _is_resting(w, Path(a.status_dir), now)]
                pick, role, reason = pick_coord(prim_cands, coord_backup_idle, c_load,
                                                drafter, c_rev if c_rev not in EXCLUDED_REVIEWERS else "",
                                                c_tried, max(0, now - c_waiting))
                if pick:
                    entry["coord"] = {"reviewer": pick, "assigned_at": now, "locked": True,
                                      "role": role, "waiting_since": c_waiting, "tried": c_tried,
                                      "escalated_from_dev": reviewer}
                    rotated.append({"file": f.name, "stage": "coord", "from": reviewer, "to": pick,
                                    "role": role, "reason": "실행팀 30분 무응답 자동 넘김"})
                else:
                    entry["coord"] = {"reviewer": "", "assigned_at": 0, "waiting_since": c_waiting,
                                      "tried": c_tried, "escalated_from_dev": reviewer}
                state[f.name] = entry
                continue
            cap = 5  # 의견 주인 빈칸 방지: 실행 의견 부담 상한(기안자 제외)
            dev_tried = list(cur.get("tried") or [])
            cands = [w for w in dev_idle if w != drafter and w not in dev_tried and load.get(w, 0) < cap]
            cands.sort(key=lambda w: load.get(w, 0))
            if not cands:
                waiting_since = float(cur.get("waiting_since") or 0) or now
                if now - waiting_since >= ROTATE_SEC:
                    # 실행팀 후보가 30분 넘게 비어 있어도 총괄팀으로 자동 넘김
                    entry["stage"] = "coord"
                    c_load = _active_load("coord", skip_name=f.name)
                    prim_cands = coord_primary_idle or [w for w in COORD_PRIMARY if not _is_resting(w, Path(a.status_dir), now)]
                    pick, role, reason = pick_coord(prim_cands, coord_backup_idle, c_load, drafter, "", [], now - waiting_since)
                    if pick:
                        entry["coord"] = {"reviewer": pick, "assigned_at": now, "locked": True,
                                          "role": role, "waiting_since": waiting_since, "tried": []}
                        rotated.append({"file": f.name, "stage": "coord", "from": "", "to": pick,
                                        "role": role, "reason": "실행팀 30분 미배정 자동 넘김"})
                else:
                    entry[key] = {"reviewer": "", "assigned_at": 0, "waiting_since": waiting_since, "tried": dev_tried}
                state[f.name] = entry; continue
            pick = cands[0]
            entry[key] = {"reviewer": pick, "assigned_at": now, "locked": True, "tried": dev_tried}
            entry["stage"] = stage
            assigned.append({"file": f.name, "stage": stage, "from": "", "to": pick, "role": "", "reason": ""})
            state[f.name] = entry
        else:
            # 총괄팀: 제미나이·뮤즈2·뮤즈1 주업무 먼저, 피클2 예비(피클1 배정 제외).
            tried = list(cur.get("tried") or [])
            if reviewer and reviewer not in tried:
                tried.append(reviewer)
            waiting_since = float(cur.get("waiting_since") or 0) or (assigned_at if reviewer else now)
            prim_cands = coord_primary_idle or [w for w in COORD_PRIMARY if not _is_resting(w, Path(a.status_dir), now)]
            pick, role, reason = pick_coord(prim_cands, coord_backup_idle, load,
                                            drafter, reviewer, tried, max(0, now - waiting_since))
            if not pick and tried:
                # 한 바퀴 다 돈 경우 직전 담당만 빼고 순환 재개(영구 고착 방지)
                tried = [reviewer] if reviewer else []
                pick, role, reason = pick_coord(prim_cands, coord_backup_idle, load,
                                                drafter, reviewer, tried, max(0, now - waiting_since))
            if not pick:
                if not reviewer or reviewer in EXCLUDED_REVIEWERS:
                    entry[key] = {"reviewer": "", "assigned_at": 0, "waiting_since": waiting_since, "tried": tried}
                state[f.name] = entry; continue
            entry[key] = {"reviewer": pick, "assigned_at": now, "locked": True,
                          "role": role, "waiting_since": waiting_since, "tried": tried}
            if reason:
                entry[key]["backup_reason"] = reason
            entry["stage"] = stage
            (rotated if reviewer else assigned).append({"file": f.name, "stage": stage, "from": reviewer, "to": pick, "role": role, "reason": reason})
            state[f.name] = entry
    # 총괄팀 의견이 카드에서 비어 보이지 않게, 구조 일과 사장님 일은
    # 개발 검토가 끝나기 전에도 총괄팀 전원 중 남는 사람이 의견을 맡는다.
    _coord_assigned = 0
    for f in _ordered:
        if ".bak" in f.name or _coord_assigned >= 3:
            continue
        entry = state.get(f.name) or {}
        if entry.get("route") not in ("coord", "boss"):
            continue
        if (entry.get("stage") or "dev") != "dev":
            continue
        _coord_reviewer = (entry.get("coord") or {}).get("reviewer") or ""
        if _coord_reviewer and _coord_reviewer not in EXCLUDED_REVIEWERS and not _is_resting(_coord_reviewer, Path(a.status_dir), now):
            continue
        if _coord_reviewer:
            # 쉬거나 배정 제외(피클1)된 총괄 검토 담당은 비우고 아래에서 깨어 있는 담당으로 다시 붙인다.
            entry["coord"] = {"reviewer": "", "assigned_at": 0,
                              "waiting_since": (entry.get("coord") or {}).get("waiting_since") or now,
                              "opinion_only": True}
        _load = _active_load("coord", skip_name=f.name)
        # 의견만 미리 맡는 건도 뮤즈 주업무 먼저. 피클 예비는
        # 뮤즈가 못 맡은 채 30분 넘게 잡히지 않았을 때만 붙는다.
        _cur = entry.get("coord") or {}
        _waiting_since = float(_cur.get("waiting_since") or 0) or now
        _pick, _role, _reason = pick_coord(coord_primary_idle, coord_backup_idle, _load,
                                           entry.get("drafter") or "", "",
                                           list(_cur.get("tried") or []),
                                           max(0, now - _waiting_since), opinion_only=True)
        if not _pick:
            entry["coord"] = {"reviewer": "", "assigned_at": 0,
                              "waiting_since": _waiting_since, "opinion_only": True}
            state[f.name] = entry
            continue
        entry["coord"] = {"reviewer": _pick, "assigned_at": now, "locked": True,
                          "opinion_only": True, "role": _role, "waiting_since": _waiting_since}
        if _reason:
            entry["coord"]["backup_reason"] = _reason
        state[f.name] = entry
        assigned.append({"file": f.name, "stage": "coord", "from": "", "to": _pick, "role": _role, "reason": _reason})
        _coord_assigned += 1
    # ---- 의견 완료를 담당 배정과 따로 센다 (2026-12-15 261215-104) ----
    # 담당만 붙고 의견(verdict)이 빈 건은 며칠째인지 시간으로 남긴다.
    pending_dev, pending_coord, done_dev, done_coord, nagged = [], [], 0, 0, []
    # 261219-932: 제안함에 실물이 없는 항목(orphan)은 의견 없음 집계·알림에서 뺀다.
    #   문서가 사라졌는데 상태 JSON 만 남아 실행팀이 '의견 없음'으로 계속 호출되던 것.
    _orphans = []
    _orphan_index = {}
    for _d in ("보류", "_티켓백업", "아카이브", "대기"):
        try:
            for _p in (root / _d).rglob("*.md"):
                _nm = _p.name
                if _nm not in _orphan_index:
                    _orphan_index[_nm] = str(_p)
        except Exception:
            pass
    # 261227 제안함 숫자 갈림: 기록(_결재검토상태)은 이력이 쌓이는 자리라 전체 건수(937건대)가
    # 실물(맨위 *.md)과 갈렸다. 세는 규칙을 정본과 같게 맞춘다 — 실물이 맨위에 있는 건만
    # 살아 있는 제안으로 세고, 빠져나간 건은 지우지 않고 orphan 표시로 이력에 남긴다.
    # 롤백: PROP_STATE_ACTIVE_V1=0 (옛 동작: 의견 대기 중인 실물없음만 표시)
    _prop_active_v1 = os.getenv("PROP_STATE_ACTIVE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    for _fn, _e in state.items():
        if _fn in active_md_names:
            if _prop_active_v1 and _e.get("orphan"):
                _e.pop("orphan", None)  # 제안함 맨위로 돌아온 실물은 다시 살아 있는 제안이다
            continue
        if _prop_active_v1:
            _e["orphan"] = True
            _e["orphan_seen"] = _e.get("orphan_seen") or now_iso()
        if str(_e.get("stage") or "") in TERMINAL_STAGES:
            continue
        _has_pending = any(((_e.get(_s) or {}).get("reviewer") and not (_e.get(_s) or {}).get("verdict"))
                           for _s in ("dev", "coord"))
        if not _has_pending:
            continue
        _orphans.append(_fn)
        _e["orphan"] = True
        _e["orphan_seen"] = _e.get("orphan_seen") or now_iso()
        if not _e.get("found_at"):
            _hit = _orphan_index.get(_fn) or ""
            if _hit:
                _e["found_at"] = _hit
    if _orphans and not a.dry_run:
        try:
            _oldir = prop / "_orphan"
            _oldir.mkdir(parents=True, exist_ok=True)
            _ol = _oldir / "orphan_목록.md"
            _lines = ["# 제안함에 실물이 없는 결재검토 항목", "",
                      "- 갱신: %s · %d건" % (time.strftime("%F %T"), len(_orphans)), ""]
            for _fn in sorted(_orphans)[:200]:
                _e = state.get(_fn) or {}
                _lines.append("- %s · stage=%s · found_at=%s" % (_fn, _e.get("stage"), _e.get("found_at") or "없음"))
            _ol.write_text("\n".join(_lines) + "\n", encoding="utf-8")
        except Exception:
            pass
    for _fn, _e in state.items():
        if _e.get("orphan"):
            continue
        _is_active = (_fn in active_md_names) and (str(_e.get("stage") or "") not in TERMINAL_STAGES) and (str(_e.get("stage") or "") not in LEGACY_DONE_STAGES)
        for _st in ("dev", "coord"):
            _c = _e.get(_st) or {}
            if not _c.get("reviewer"):
                continue
            if _c.get("verdict"):
                if _st == "dev": done_dev += 1
                else: done_coord += 1
                continue
            if not _is_active:
                continue
            if _st == "dev" and str(_e.get("stage") or "") == "coord":
                continue  # 실행팀 30분 무응답으로 총괄팀에 넘어간 건은 dev 미검토로 중복 집계하지 않음
            _at = float(_c.get("assigned_at") or _c.get("waiting_since") or 0)
            _age_h = round((now - _at) / 3600, 1) if _at else None
            (pending_dev if _st == "dev" else pending_coord).append({"file": _fn, "stage": _st, "age_h": _age_h})
            # 261227-SLOT3: 한 번 알린 뒤 24시간 넘게 그대로 비어 있으면 다시 재촉한다(옛 '평생 1회'에서 알림이 끊기던 것).
            _nag_at = float(_c.get("nagged_at") or 0)
            if _at and now - _at >= NAG_SEC and (not _nag_at or (now - _nag_at) >= NAG_REPEAT_SEC):
                nagged.append({"file": _fn, "stage": _st, "reviewer": _c.get("reviewer"), "age_h": _age_h, "_ref": _c})
    # 실제로 알린 건만 '알림 보냄'으로 찍는다. 안 알린 건은 다음 회차에 알린다.
    nagged.sort(key=lambda x: -(x["age_h"] or 0))
    for _n in nagged[:NAG_MAX]:
        _n["_ref"]["nagged_at"] = now
    nagged = nagged[:NAG_MAX]
    _oldest_dev = max([x["age_h"] for x in pending_dev if x["age_h"]] or [None], default=None)
    _oldest_coord = max([x["age_h"] for x in pending_coord if x["age_h"]] or [None], default=None)
    # 261227-SLOT3 48시간 출구 알림(APPROVAL_48H_ALERT_V1=0 롤백): 사장님 판단 대기로 올린 건이 있으면 한 번 알린다.
    _exit_alert = None
    if exited_48h and not a.dry_run and os.getenv("APPROVAL_48H_ALERT_V1", "1") != "0":
        try:
            import ntfy_core_push as _ncp
            _exit_alert = _ncp.push_notice(
                "hq_debates", "결재 48시간 출구",
                "의견이 48시간 넘게 빈 결재 %d건을 사장님 판단 대기로 올렸어요. 협업관제 결재함에서 승인·반려를 정해 주세요." % len(exited_48h),
                gap_min=0, again_hours=12)
        except Exception as _ex:
            _exit_alert = {"ok": False, "reason": str(_ex)[:80]}
    if not a.dry_run:
        tmp = state_path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8"); tmp.replace(state_path)
    if not a.dry_run and not a.no_event and (moved_close or moved_back or assigned or rotated or closed_done or nagged or exited_48h):
        lines = ["결재 검토가 움직였어요."]
        lines.append("의견이 실제로 붙은 건은 실행팀 %d건·총괄팀 %d건이고, 담당만 붙고 의견이 빈 건은 실행팀 %d건(가장 오래 %s시간)·총괄팀 %d건(가장 오래 %s시간)입니다."
                     % (done_dev, done_coord, len(pending_dev), _oldest_dev if _oldest_dev is not None else "-",
                        len(pending_coord), _oldest_coord if _oldest_coord is not None else "-"))
        for _n in nagged:
            lines.append("%s님, 맡으신 '%s' 검토 의견이 %s시간째 비어 있어요. 한두 줄만 남겨 주세요. 계속 비면 30분 뒤 다음 분께 넘어갑니다."
                         % (KR.get(_n["reviewer"], _n["reviewer"]), _n["file"], _n["age_h"]))
        if len(pending_dev) + len(pending_coord) > len(nagged):
            lines.append("의견이 빈 건이 모두 %d건이라 이번에는 오래된 %d건만 알렸어요. 나머지는 다음 회차에 알립니다."
                         % (len(pending_dev) + len(pending_coord), len(nagged)))
        if exited_48h:
            lines.append("의견이 48시간 넘게 빈 결재 %d건은 사장님 판단 대기로 올렸습니다(승인·삭제는 하지 않았습니다 — 지우님 결정을 기다립니다)." % len(exited_48h))
        if closed_done:
            lines.append("이미 된 일 %d건은 증거를 확인해 사장님 판단 없이 닫았습니다." % len(closed_done))
        if moved_close:
            lines.append("이미 된 일로 보이는 %d건은 증거 확인 자리로 분리했습니다." % len(moved_close))
        if moved_back:
            lines.append("근거가 부족한 %d건은 기안자 보강 자리로 되돌렸습니다." % len(moved_back))
        for it in assigned + rotated:
            team = "실행팀" if it["stage"] == "dev" else "총괄팀"
            _no = _reg.get(it["file"])
            _label = ("제안 %s번 " % _no) if _no else ""
            _role_note = ""
            if it["stage"] != "dev":
                if it.get("role") == "예비":
                    _role_note = "총괄팀 검토는 뮤즈1·뮤즈2가 주업무로 먼저 맡고, 피클1·피클2는 토큰이 적어 예비로만 붙습니다. 이번 건은 %s 예비로 맡아 주세요. " % (it.get("reason") or "뮤즈 두 분이 모두 바쁘거나 쉬고 있어")
                else:
                    _role_note = "총괄팀 검토는 뮤즈1·뮤즈2가 주업무로 먼저 맡고, 피클1·피클2는 예비로만 붙습니다. "
            lines.append("%s님, %s 검토로 %s'%s'을 맡아 주세요. %s검토할 때 %s 의견을 쉬운 한글로 한두 줄 남겨 주세요. 그래야 사장님이 실행팀 의견과 총괄팀 의견을 따로 보고 판단하실 수 있습니다. 한 명이 잡으면 잠기니 다른 분은 중복 검토하지 마세요. 기안 본인은 검토할 수 없습니다." % (KR.get(it["to"], it["to"]), team, _label, it["file"], _role_note, team))
        post_event(" ".join(lines))
    intake_counts["empty_reviewer"] = sum(1 for _n in active_md_names if (state.get(_n) or {}).get("stage") in ("dev", "coord") and not (state.get(_n) or {}).get("duplicate_of") and not ((state.get(_n) or {}).get((state.get(_n) or {}).get("stage")) or {}).get("reviewer") and not ((state.get(_n) or {}).get((state.get(_n) or {}).get("stage")) or {}).get("verdict"))
    print(json.dumps({"ok": True, "dry_run": a.dry_run, "dev_idle": dev_idle, "coord_idle": coord_idle, "coord_primary_idle": coord_primary_idle, "coord_backup_idle": coord_backup_idle, "moved_close": moved_close, "closed_done": closed_done, "moved_back": moved_back, "assigned": assigned, "rotated": rotated,
                      "opinion_done": {"dev": done_dev, "coord": done_coord}, "synced_opinions": len(synced_opinions),
                      "opinion_pending": {"dev": len(pending_dev), "coord": len(pending_coord),
                                          "oldest_dev_h": _oldest_dev, "oldest_coord_h": _oldest_coord},
                      "exited_48h": exited_48h, "exit_alert": _exit_alert, "intake": intake_counts,
                      "proposal_state": {"total": len(state),
                                         "active": sum(1 for _e in state.values() if not _e.get("orphan")),
                                         "orphan": sum(1 for _e in state.values() if _e.get("orphan"))},
                      "nagged": [{k: v for k, v in x.items() if k != "_ref"} for x in nagged]}, ensure_ascii=False))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
