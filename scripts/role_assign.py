#!/usr/bin/env python3
"""역할 기반 무토큰 자동 배정 (구조 개편 C갈래, 2026-12-22 muse_4).

왜: supervisor(factory_supervisor.fill_unassigned_owners)는 화면주인·구조문서
외에는 '남는 사람'(39/53건)으로 붙이고, auto_assign.py는 단일레인
(single_lane max_main=1) 때문에 2026-12-20 20:56 이후 168회 연속 hold,
배정 0건이다. muse_4(UI·디자인·조판·검수)·gemini_agent(코어)는 두
배정기 후보 명단에 아예 없다. 이 스크립트는 그 빈틈만 메운다.

신규 티켓 명명·연속 배정 (2026-12-22): 같은 프로젝트 다음 순번은
직전 완료자에게 먼저 연속 배정하고, 없을 때만 역할표로 간다.
규칙(한 줄): 대기 + owner any/빈값 + ready + 게이트 없음 티켓에,
제목·태그·대상파일이 역할표와 맞으면 그 역할 담당을 owner로 채운다.
역할이 안 맞으면 건드리지 않는다(남는사람 배정은 supervisor 몫).
담당별 상한(대기 자기몫+진행중 < 3)을 넘으면 다음 차례로 미룬다.
우선순위는 상(1)·중(2)·하(5) 접기 규칙(ticket_class_check와 동일) 순.

역할표 정본: ~/.hermes/registry/teams.json roles +
team_registry.json screen_owners_draft. 아래 키워드는 그 표의 번역이다.

사용:
  role_assign.py audit    # 읽기 전용: 분포+배정 시뮬레이션+증거 지표
  role_assign.py apply    # 실제 owner 채움 (수동 전용 — cron 은퇴 2026-12-22 ASSIGN-ROLE1, supervisor 통합)
  role_assign.py --selftest
"""
import collections
import datetime
import glob
import json
import os
import re
import sys
import time
from zr_modules.noreclaim_hybrid import block_decision, parse_no_reclaim

ROOT = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
LOG = os.path.expanduser("~/.hermes/role_assign.log")
CAP = 3          # 담당 1인당 대기 자기몫+진행중 상한
MIN_AGE_SEC = 300
COOLDOWN_MIN = 30

# (담당, 사유, 키워드) — 위에서부터 먼저 맞는 것. 구체적인 것부터.
ROLE_RULES = [
    ("muse_4", "역할:UI·디자인·조판·검수",
     ("공통UI", "공통 UI", "UI 검수", "디자인", "조판", "타이포", "테마 대비",
      "색상 대비", "배지 줄바꿈", "마크다운 누수", "이미지 404")),
    ("pickle_2", "역할:보안",
     ("보안", "인증 토큰", "계정 토큰", "세션 사전 점검", "비밀값", "자격증명")),
    ("muse_2", "역할:큐정돈",
     ("queue_board", "queue.db", "큐정돈", "원장 단일", "상태 전이", "백로그 큐")),
    ("gemini_agent", "역할:총괄 코어",
     ("양방향소통·코어", "코어 스레드", "제미나이 중재")),
    ("muse", "역할:앱QA",
     ("앱 QA", "E2E 스모크", "실사용 동선 QA", "최종 QA", "통합 격리")),
    # 화면 주인 (team_registry screen_owners_draft)
    ("keyring", "화면 주인:음악", ("music.html", "[음악앱]", "음악앱", "뮤직앱")),
    ("keyring_3", "화면 주인:투자", ("invest.html", "[투자앱]", "투자앱")),
    ("keyring_2", "화면 주인:협업관제", ("collab.html", "collab.js", "협업관제")),
    ("pickle_2", "화면 주인:학습", ("study.html", "[공부앱]", "공부앱")),
    # 구조·문서는 기존 supervisor 규칙 유지 (피클3·뮤즈2 교대)
    ("__struct__", "구조·문서", ("구조개선", "구조 개편", "문서화", "지침 정리")),
]
UNAVAILABLE = {"gemini_agent", "gemini_web"}  # 261223-CORE-036: 자문 전용 자동 배정 원천 금지 (gemini_auto·gemini_auto_2 정상 유지)


def fold_priority(raw):
    s = str(raw or "").strip().lower()
    if s in ("0", "p0", "1", "p1", "urgent", "critical", "high", "상"):
        return 1
    if s in ("4", "5", "7", "9", "50", "99", "normal", "low", "하"):
        return 5
    return 2


def parse_fm(txt):
    if not txt.lstrip("\r\n").startswith("---"):
        return {}
    end = txt.find("\n---", 3)
    if end < 0:
        return {}
    meta = {}
    for line in txt[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):[ \t]*(.*)$", line)
        if m:
            meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta


def _is_manual_only(who):
    try:
        import json
        from pathlib import Path
        p = Path.home() / ".hermes/worker_status" / f"{who}.json"
        if not p.exists():
            p = Path("/home/fred9303/.hermes/worker_status") / f"{who}.json"
        if p.exists():
            d = json.loads(p.read_text(encoding="utf-8"))
            mo = d.get("manual_only")
            return mo is True or str(mo or "").strip().lower() in ("true", "1", "yes")
    except Exception:
        pass
    return False


def role_of(meta, fname=""):
    hay = " ".join(str(meta.get(k, "")) for k in
                   ("title", "tags", "target_file", "files")) + " " + fname
    for owner, why, keys in ROLE_RULES:
        if any(k in hay for k in keys):
            if owner == "__struct__":
                if _is_manual_only("pickle_3"):
                    return "muse_2", why
                seq = int(time.time() // 3600) % 2
                return ("pickle_3", "muse_2")[seq], why
            if owner in UNAVAILABLE or _is_manual_only(owner):
                return "", ""
            return owner, why
    return "", ""


def _scoped_no_reclaim():
    return (os.getenv("C2_LEGACY_NORECLAIM_V1", "1") != "0"
                 and os.getenv("NO_RECLAIM_NAME_ONLY_V1", "1") != "0"
                 and os.getenv("NO_RECLAIM_SCOPE_V1", "1") != "0")


def gate_block(meta, now):
    no_reclaim = meta.get("no_reclaim")
    nr_mode = parse_no_reclaim(no_reclaim)["mode"] if _scoped_no_reclaim() else None
    nr_global = nr_mode in ("global", "ambiguous")
    _rv = str(meta.get("ready", "")).strip().lower()
    if _rv not in ("true", "1", "yes"):
        # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 차단 사유로 보지 않는다
        _legit = _rv not in ("false", "0", "no", "n")
        if _rv in ("false", "0", "no", "n"):
            _deps = str(meta.get("depends_on", "") or "").strip().strip('"')
            _other = any(str(meta.get(k, "") or "").strip().strip('"') not in ("", "[]", "none", "null")
                         for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by",
                                   "decision_owner", "resume_after", "fail_reason"))
            _legit = (bool(str(meta.get("not_ready_reason", "") or "").strip())
                      or _deps not in ("", "[]", "none", "null")
                      or str(meta.get("status", "") or "").strip().lower() == "split"
                      or _other
                      or str(meta.get("wait_human", "") or "").strip().lower() in ("1", "true", "yes", "y")
                      or (nr_global if nr_mode is not None else str(no_reclaim or "").strip().strip('"').lower() not in ("", "0", "false", "no", "n")))
        if _legit:
            return "ready 아님"
    if str(meta.get("status", "")).strip() in ("보류", "취소"):
        return "보류/취소 표시"
    for k in ("decision_owner", "blocked_by", "gate_reason",
              "blocked_reason", "hold_reason", "hq_hold"):
        v = str(meta.get(k, "")).strip()
        # 261230 pickle_4: '담당 불가: ...' gate_reason 도 만들 때의 스냅샷 — 담당 가능 여부는 지금 다시 잰다.
        # 롤백: DEP_STALE_OWNER_V1=0 → 담당 불가를 다시 차단 사유로 본다.
        if v and not (k == "gate_reason" and (
                v.startswith("부하 비정상")
                or (v.startswith("담당 불가") and os.environ.get("DEP_STALE_OWNER_V1", "1").strip() != "0"))):
            return k
    if str(meta.get("wait_human", "")).strip().lower() in ("1", "true", "yes"):
        return "wait_human"
    if str(meta.get("kind", "")).strip().lower() in ("parent", "coordinator", "총괄", "부모"):
        return "부모 총괄"
    nr = str(meta.get("no_reclaim", "")).strip().lower()
    if (nr_global if nr_mode is not None else nr in ("1", "true", "yes")):
        return "no_reclaim"
    for k in ("resume_after",):
        dt = _parse_dt(meta.get(k))
        if dt and dt > now:
            return k
    for k in ("returned_at", "released_at"):
        dt = _parse_dt(meta.get(k))
        if dt and (now - dt) < datetime.timedelta(minutes=COOLDOWN_MIN):
            return "반납 직후"
    return ""


def _parse_dt(raw):
    s = str(raw or "").strip().strip('"')
    if not s:
        return None
    s = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s)
    if re.match(r"^\d{4}-\d{2}-\d{2} \d", s):
        s = s.replace(" ", "T", 1)
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt


def load_wait(root=ROOT):
    out = []
    for p in sorted(glob.glob(os.path.join(root, "대기", "*.md"))):
        if ".bak" in os.path.basename(p):
            continue
        try:
            txt = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        out.append((p, txt, parse_fm(txt)))
    return out


def owner_load(root=ROOT):
    """담당별 현재 몫 = 대기 owner 지정 건수 + 진행중 claimed 건수."""
    load = collections.Counter()
    for _p, _t, m in load_wait(root):
        o = str(m.get("owner", "")).strip()
        if o and o.lower() not in ("any", "미정", "none", "null"):
            load[o] += 1
    for p in glob.glob(os.path.join(root, "진행중", "**", "*.md"), recursive=True):
        if ".bak" in os.path.basename(p):
            continue
        try:
            m = parse_fm(open(p, encoding="utf-8", errors="ignore").read(4000))
        except OSError:
            continue
        who = str(m.get("claimed_by", "")).strip() or os.path.basename(os.path.dirname(p))
        if who:
            load[who] += 1
    return load


# 270102-116 MP-B (항목 34, role_assign 몫): 공통 산출물 작성자 통합. 기본 OFF, MP_B_ROLE_COMMON_AUTHOR_V1=1 로 켜고 =0/미설정 롤백.
def _mp_b_common_author_enabled():
    return os.environ.get("MP_B_ROLE_COMMON_AUTHOR_V1", "0").strip() == "1"


def _common_artifact_keys(meta):
    """공통 산출물 키 정규화 목록(target_file·files·artifact 등)."""
    keys = []
    seen = set()
    skip_vals = {"", "-", "none", "null", "n/a", "미정", "any", "[]"}
    for field in ("common_artifact", "shared_artifact", "output_file",
                  "deliverable", "artifact", "target_file", "files"):
        raw = str(meta.get(field, "") or "").strip()
        if not raw or raw.lower() in skip_vals:
            continue
        cleaned = raw.strip("[]")
        for part in re.split(r"[,;\s]+", cleaned):
            tok = part.strip().strip('"').strip("'").strip("[]")
            if not tok or tok.lower() in skip_vals:
                continue
            norm = os.path.basename(tok.rstrip("/")).lower() if "/" in tok else tok.lower()
            if norm and norm not in skip_vals and norm not in seen:
                seen.add(norm)
                keys.append(norm)
    return keys


def _existing_artifact_owners(root=ROOT):
    """진행중·이미 배정된 대기 티켓에서 공통 산출물별 기존 작성자 수집."""
    owners = {}
    for p in sorted(glob.glob(os.path.join(root, "진행중", "**", "*.md"), recursive=True)):
        if ".bak" in os.path.basename(p):
            continue
        try:
            m = parse_fm(open(p, encoding="utf-8", errors="ignore").read(4000))
        except OSError:
            continue
        who = str(m.get("claimed_by", "")).strip() or os.path.basename(os.path.dirname(p))
        if not who or who in UNAVAILABLE or _is_manual_only(who):
            continue
        for k in _common_artifact_keys(m):
            owners.setdefault(k, who)
    for _p, _t, m in load_wait(root):
        who = str(m.get("owner", "")).strip()
        if not who or who.lower() in ("any", "미정", "none", "null"):
            continue
        if who in UNAVAILABLE or _is_manual_only(who):
            continue
        for k in _common_artifact_keys(m):
            owners.setdefault(k, who)
    return owners


def plan(root=ROOT, now=None):
    """배정 계획 [(path, id, owner, why, prio)] + 건너뛴 사유 집계."""
    now = now or datetime.datetime.now()
    load = owner_load(root)
    common_on = _mp_b_common_author_enabled()
    artifact_owner = _existing_artifact_owners(root) if common_on else {}
    cands, skipped = [], collections.Counter()
    _cont = {}
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ticket_naming as _tn
        _cont = _tn.completer_index(root)
    except Exception:
        _tn = None
    for p, txt, m in load_wait(root):
        owner = str(m.get("owner", "")).strip()
        if owner and owner.lower() not in ("any", "미정", "none", "null"):
            skipped["이미 담당 있음"] += 1
            continue
        if not m:
            skipped["frontmatter 없음"] += 1
            continue
        gb = gate_block(m, now)
        if gb:
            skipped["게이트:" + gb] += 1
            continue
        if time.time() - os.path.getmtime(p) < MIN_AGE_SEC:
            skipped["발행 5분 안"] += 1
            continue
        who, why = "", ""
        if _tn is not None:
            _pk = _tn.project_key(m, os.path.basename(p))
            _hit = _cont.get(_pk) if _pk else None
            if _hit and _hit[0] not in UNAVAILABLE:
                who, why = _hit[0], "프로젝트 연속:%s 직전 완료자" % _pk
        if not who:
            who, why = role_of(m, os.path.basename(p))
        if not who:
            skipped["역할 안 맞음(supervisor 몫)"] += 1
            continue
        no_reclaim = m.get("no_reclaim")
        if _scoped_no_reclaim() and parse_no_reclaim(no_reclaim)["mode"] == "actors" and block_decision(no_reclaim, who)[0]:
            skipped["게이트:담당자 재선점잠금"] += 1
            continue
        cands.append((fold_priority(m.get("priority", m.get("prio", ""))),
                      os.path.getmtime(p), p, m.get("id", "?"), who, why, m))
    cands.sort(key=lambda x: (x[0], x[1], x[2]))
    picked = []
    for prio, _mt, p, tid, who, why, m in cands:
        if common_on:
            keys = _common_artifact_keys(m)
            unified = next((artifact_owner[k] for k in keys if k in artifact_owner), "")
            if unified:
                if unified != who:
                    no_reclaim = m.get("no_reclaim")
                    if _scoped_no_reclaim() and parse_no_reclaim(no_reclaim)["mode"] == "actors" and block_decision(no_reclaim, unified)[0]:
                        skipped["게이트:담당자 재선점잠금"] += 1
                        continue
                    matched_k = next(k for k in keys if artifact_owner.get(k) == unified)
                    who = unified
                    why = f"공통 산출물 통합:{matched_k}"
            else:
                for k in keys:
                    artifact_owner.setdefault(k, who)
        if load[who] >= CAP:
            skipped[f"상한({who} {load[who]}/{CAP})"] += 1
            continue
        load[who] += 1
        picked.append((p, tid, who, why, prio))
    return picked, skipped, load


def fm_set(txt, key, value):
    line = f'{key}: "{value}"'
    if re.search(rf"(?m)^{key}:.*$", txt):
        return re.sub(rf"(?m)^{key}:.*$", line, txt, count=1)
    return txt.replace("---\n", "---\n" + line + "\n", 1)


def apply(root=ROOT):
    picked, skipped, _load = plan(root)
    done = []
    now_iso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    for p, tid, who, why, prio in picked:
        try:
            before = open(p, encoding="utf-8", errors="ignore").read()
            m = parse_fm(before)
            owner = str(m.get("owner", "")).strip()
            if owner and owner.lower() not in ("any", "미정", "none", "null"):
                continue  # 그 사이 supervisor가 먼저 채움 — 양보
            txt = fm_set(before, "owner", who)
            txt = fm_set(txt, "assigned_by", "role_assign")
            txt = fm_set(txt, "assigned_at", now_iso)
            txt = fm_set(txt, "assign_reason", why)
            tmp = p + ".tmp_role_assign"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(txt)
            os.replace(tmp, p)
            __import__("queue_transition").mirror_path(p)  # 270 관문
            done.append((tid, who, why, prio))
        except OSError as e:
            skipped[f"쓰기 실패:{e.__class__.__name__}"] += 1
    msg = (f"{now_iso} assigned={len(done)} "
           + " ".join(f"{t}->{w}({y})" for t, w, y, _ in done)
           + f" skipped={dict(skipped)}")
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except OSError as _e:
        print(f"[role_assign] log write failed: {_e}", file=sys.stderr)
    print(msg)
    return 0


def audit(root=ROOT):
    picked, skipped, load = plan(root)
    wait = load_wait(root)
    prio = collections.Counter()
    owners = collections.Counter()
    for _p, _t, m in wait:
        prio[{1: "상", 2: "중", 5: "하"}[fold_priority(m.get("priority", ""))]] += 1
        owners[str(m.get("owner", "")).strip() or "<빈값>"] += 1
    print(f"대기 {len(wait)}건 · 우선순위 접기 뒤 {dict(prio)} · owner {owners.most_common(6)}")
    print(f"역할 배정 가능 {len(picked)}건:")
    for _p, tid, who, why, pr in picked:
        print(f"  {tid} -> {who} ({why}, 우선순위 {pr})")
    print(f"건너뜀 {dict(skipped)}")
    print(f"담당 몫(대기+진행중) {load.most_common(10)}")
    # ASSIGN-ROLE1 합격 지표: 대기+진행중 assign_reason 분포와 남는사람 비율
    reasons = collections.Counter()
    for _p2, _t2, _m2 in wait:
        _r = str(_m2.get("assign_reason", "")).strip()
        if _r:
            reasons[_r] += 1
    for _p2 in glob.glob(os.path.join(root, "진행중", "**", "*.md"), recursive=True):
        if ".bak" in os.path.basename(_p2):
            continue
        try:
            _m2 = parse_fm(open(_p2, encoding="utf-8", errors="ignore").read(4000))
        except OSError:
            continue
        _r = str(_m2.get("assign_reason", "")).strip()
        if _r:
            reasons[_r] += 1
    _tot = sum(reasons.values())
    _left = reasons.get("남는 사람", 0)
    print(f"배정 사유(대기+진행중 {_tot}건) {reasons.most_common(8)} · 남는사람 비율 {_left}/{_tot}={100.0*_left/_tot:.1f}%" if _tot else "배정 사유 없음")
    # 완료 증거 지표: 최근 완료(completed_at 2026-12-21 이후) 중 증거 흔적
    ev = collections.Counter()
    n = 0
    for p in glob.glob(os.path.join(root, "완료", "**", "*.md"), recursive=True):
        if ".bak" in os.path.basename(p):
            continue
        try:
            s = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        m = re.search(r'^completed_at:[ \t]*"?([0-9T:\-+]+)', s[:4000], re.M)
        if not m or m.group(1) < "2026-12-21":
            continue
        n += 1
        if "evidence_missing" in s[:4000]:
            ev["evidence_missing"] += 1
        if "five_autofilled" in s[:4000]:
            ev["five_autofilled"] += 1
        if "no-gate" in s:
            ev["no_gate흔적"] += 1
    _ratio = (100.0 * ev["five_autofilled"] / n) if n else 0.0
    print(f"완료 증거 지표(12-21 이후 {n}건): {dict(ev)} · 자동채움 비율 {_ratio:.1f}%")
    # 261222-EVID-GATE1 (4/4): 완료/ 직접 이동으로 게이트를 건너뛴 '증거 없는 완료'는 목록으로 보고한다.
    try:
        import queue_board_verify as _qbv
        _noev = _qbv.scan_completed_without_evidence(root, since="2026-12-22")
        print(f"증거 없는 완료(직접 이동 의심, 12-22 이후) {len(_noev)}건"
              + (": " + ", ".join(str(t) for _p, t in _noev[:8]) if _noev else ""))
    except Exception as _e:
        print(f"증거 없는 완료 감지 실패: {_e}")
    return 0


def selftest():
    assert fold_priority("P0") == 1 and fold_priority("0") == 1
    assert fold_priority("") == 2 and fold_priority("3") == 2
    assert fold_priority("9") == 5 and fold_priority("5") == 5
    assert role_of({"title": "공통UI 검수 패턴"})[0] == "muse_4"
    assert role_of({"title": "계정 토큰 감지기"})[0] == "pickle_2"
    assert role_of({"title": "queue_board 상태 전이"})[0] == "muse_2"
    assert role_of({"title": "[투자앱] ICT"})[0] == "keyring_3"
    assert role_of({"title": "[음악앱] 가사 싱크"})[0] == "keyring"
    assert role_of({"title": "교번 메모 저장"})[0] == ""
    now = datetime.datetime.now()
    assert gate_block({"ready": "false", "not_ready_reason": "선행 대기"}, now)
    assert not gate_block({"ready": "false"}, now)  # 261225: 사유 없는 고아 ready:false는 차단으로 보지 않는다
    assert gate_block({"ready": "true", "decision_owner": "총괄팀"}, now)
    assert not gate_block({"ready": "true"}, now)
    txt = fm_set('---\nowner: "any"\n---\n본문', "owner", "muse_4")
    assert 'owner: "muse_4"' in txt
    # 연속 배정 합성: 역할(muse_4)보다 직전 완료자(keyring)가 먼저
    import tempfile
    with tempfile.TemporaryDirectory() as _root:
        for _d in ("대기", "완료", "진행중"):
            os.makedirs(os.path.join(_root, _d))
        with open(os.path.join(_root, "완료", "음악앱-2.md"), "w", encoding="utf-8") as _f:
            _f.write('---\nid: "음악앱-2"\nproject: "음악앱"\nclaimed_by: "keyring"\n'
                     'completed_at: "2026-12-22T07:00:00+09:00"\nstatus: "최종완료"\n---\n본문\n')
        _wait = os.path.join(_root, "대기", "음악앱-3.md")
        with open(_wait, "w", encoding="utf-8") as _f:
            _f.write('---\nid: "음악앱-3"\nproject: "음악앱"\ntitle: "공통UI 검수"\n'
                     'owner: "any"\nready: "true"\npriority: 2\n---\n본문\n')
        _old = time.time() - 3600
        os.utime(_wait, (_old, _old))
        _picked, _sk, _ld = plan(_root)
        assert _picked and _picked[0][2] == "keyring" and "연속" in _picked[0][3], _picked
    # 공통 산출물 작성자 통합 합성(항목 34: 복수 분야 재생 2->1명, 기본 OFF/켜기 ON)
    with tempfile.TemporaryDirectory() as _root2:
        for _d in ("대기", "완료", "진행중"):
            os.makedirs(os.path.join(_root2, _d))
        _w1 = os.path.join(_root2, "대기", "음악앱-10.md")
        _w2 = os.path.join(_root2, "대기", "투자앱-10.md")
        with open(_w1, "w", encoding="utf-8") as _f:
            _f.write('---\nid: "음악앱-10"\nproject: "음악앱"\ntitle: "[음악앱] 공통 토큰 적용"\n'
                     'target_file: "design_tokens.css"\nowner: "any"\nready: "true"\npriority: 1\n---\n본문\n')
        with open(_w2, "w", encoding="utf-8") as _f:
            _f.write('---\nid: "투자앱-10"\nproject: "투자앱"\ntitle: "[투자앱] 공통 토큰 적용"\n'
                     'target_file: "design_tokens.css"\nowner: "any"\nready: "true"\npriority: 2\n---\n본문\n')
        _old = time.time() - 3600
        os.utime(_w1, (_old, _old))
        os.utime(_w2, (_old, _old))
        _prev = os.environ.get("MP_B_ROLE_COMMON_AUTHOR_V1")
        try:
            os.environ["MP_B_ROLE_COMMON_AUTHOR_V1"] = "0"
            _p_off, _, _ = plan(_root2)
            assert len({x[2] for x in _p_off}) == 2, _p_off
            os.environ["MP_B_ROLE_COMMON_AUTHOR_V1"] = "1"
            _p_on, _, _ = plan(_root2)
            assert len(_p_on) == 2 and {x[2] for x in _p_on} == {"keyring"}, _p_on
            assert "공통 산출물 통합" in _p_on[1][3], _p_on
            # 진행중 기존 작성자(muse_4)가 있으면 복수 분야 모두 기존 작성자로 통합
            os.makedirs(os.path.join(_root2, "진행중", "muse_4"))
            with open(os.path.join(_root2, "진행중", "muse_4", "공통-1.md"), "w", encoding="utf-8") as _f:
                _f.write('---\nid: "공통-1"\nclaimed_by: "muse_4"\ncommon_artifact: "design_tokens.css"\n---\n본문\n')
            _p_inprog, _, _ = plan(_root2)
            assert len(_p_inprog) == 2 and {x[2] for x in _p_inprog} == {"muse_4"}, _p_inprog
        finally:
            if _prev is None:
                os.environ.pop("MP_B_ROLE_COMMON_AUTHOR_V1", None)
            else:
                os.environ["MP_B_ROLE_COMMON_AUTHOR_V1"] = _prev
    print("selftest PASS 13건+연속배정+공통산출물통합3건")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "audit"
    if arg == "--selftest":
        sys.exit(selftest())
    if arg == "apply":
        sys.exit(apply())
    sys.exit(audit())
