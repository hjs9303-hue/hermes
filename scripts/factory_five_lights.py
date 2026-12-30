#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""기가팩토리 건강 신호등 5개 (FACTORY_5LIGHTS_V1, 261229-281)

0토큰 집계: 파일시스템과 기존 state JSON 만 읽는다. LLM·네트워크·DB 쓰기 없음.
- 신호등 5개: 유효완료(24h) · WIP · 대기 · 재선점율 · 안전이상
- 가짜 종합점수 없음(composite 필드는 항상 null)
- 측정 오래됨/없음은 gray(미확인)로 표시하고 값을 지어내지 않는다
- env FACTORY_5LIGHTS_V1=0 이면 아무것도 쓰지 않고 안전 정지(롤백)

출력: ~/.hermes/state/factory_five_lights.json
"""
import os, sys, json, glob, time, re, datetime

Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
STATE = "/home/fred9303/.hermes/state"
OUT = os.path.join(STATE, "factory_five_lights.json")
ALERTS = os.path.join(STATE, "scan_meta_alerts.json")

TTL_QUEUE = 1800      # 큐 계열 측정 신선도 30분
TTL_ALERTS = 7200     # 경보 스캔 신선도 2시간
DONE_WINDOW = 86400   # 유효완료 창 24h

def iso(ts):
    return datetime.datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")

def now_iso():
    return iso(time.time())

# ── 261230 AE-GAP2: 배정 전 4질문 경고 집계(소비부) ─────────────────────────
#   supervisor_core.ctrl4q_probe 가 남긴 state/ctrl4q_advisory.jsonl 을 읽어 최근 24h 분포만 센다.
#   0토큰 · 읽기 전용 · 파일이 없거나 비면 None(지어내지 않음). CTRL4Q_ADVISORY_V1=0 이면 None.
def ctrl4q_summary(log_path=None, window_sec=86400):
    if os.environ.get("CTRL4Q_ADVISORY_V1", "1").strip() == "0":
        return None
    p = log_path or os.environ.get("CTRL4Q_LOG") or os.path.join(STATE, "ctrl4q_advisory.jsonl")
    try:
        if not os.path.exists(p):
            return None
        now = time.time()
        n = gaps_tot = q2_key = 0
        by = {"q1": {}, "q3": {}, "q4": {}}
        newest = None
        with open(p, encoding="utf-8", errors="ignore") as fh:
            for ln in fh.readlines()[-4000:]:
                ln = ln.strip()
                if not ln:
                    continue
                try:
                    r = json.loads(ln)
                except Exception:
                    continue
                ts = r.get("ts") or ""
                if ts:
                    try:
                        t = datetime.datetime.fromisoformat(ts).timestamp()
                    except Exception:
                        t = None
                    if t and now - t > window_sec:
                        continue
                    if t:
                        newest = max(newest or t, t)
                n += 1
                gaps_tot += int(r.get("gaps") or 0)
                for k in ("q1", "q3", "q4"):
                    v = str(r.get(k) or "?")
                    by[k][v] = by[k].get(v, 0) + 1
                if str(r.get("q2") or "").startswith("KEY:"):
                    q2_key += 1
        if n == 0:
            return None
        return {
            "source": "state/ctrl4q_advisory.jsonl",
            "window_hours": int(window_sec // 3600),
            "records": n,
            "avg_missing_grounds": round(gaps_tot / float(n), 2),
            "q1_purpose": by["q1"],
            "q2_has_dup_key": q2_key,
            "q3_executable": by["q3"],
            "q4_net_gain": by["q4"],
            "newest": iso(newest) if newest else None,
            "note": "경고 전용 — 배정을 막지 않는다. UNKNOWN 은 '판단 근거 없음'이다.",
        }
    except Exception:
        return None


def light(value, status, source, measured_at, age_sec, threshold, note=""):
    stale = (age_sec is None) or (age_sec > (TTL_QUEUE if source.startswith("queue") else TTL_ALERTS))
    if stale:
        status = "gray"
        note = (note + " / " if note else "") + "측정 오래됨 또는 없음 — 미확인"
    return {
        "value": value, "status": status, "source": source,
        "measured_at": measured_at, "age_sec": age_sec,
        "stale": bool(stale), "threshold": threshold, "note": note,
    }

def count_md(pat, maxage=None, now=None):
    n = 0
    for p in glob.glob(pat, recursive=True):
        if maxage is not None and (now - os.path.getmtime(p)) > maxage:
            continue
        n += 1
    return n

def newest_mtime(pats):
    m = 0.0
    for pat in pats:
        for p in glob.glob(pat, recursive=True):
            try:
                m = max(m, os.path.getmtime(p))
            except OSError:
                pass
    return m or None

# ---------- 261229 FIVE_LIGHTS_CANON_VIEW_V1: WIP·대기 도 상황판·read_counts 와 같은 정본 카운트 ----------
# 롤백(1초): FIVE_LIGHTS_CANON_VIEW_V1=0 → 옛 glob(raw) 계산과 100% 동일.
# 유효완료 4칸(VALID_DONE_CANON_V1 · VALID_DONE_STRICT_V1)은 이 함수가 건드리지 않는다 — 그대로 보존.
def _canon_queue_counts():
    """queue_ssot_view.canonical_queue_view().counts — 대기·진행중 정본 수. 실패 시 None(옛 glob)."""
    if os.environ.get("FIVE_LIGHTS_CANON_VIEW_V1", "1").strip() == "0":
        return None
    try:
        _zr = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules")
        if _zr not in sys.path:
            sys.path.insert(0, _zr)
        import queue_ssot_view as _qsv
        _cv = _qsv.canonical_queue_view(with_valid_done=False)   # counts 만 — 유효완료는 위에서 따로 1회 셈
        if not isinstance(_cv, dict) or _cv.get("error") or _cv.get("missing"):
            return None   # 결측·오류 결과는 정본으로 쓰지 않는다 → 옛 glob 경로
        _c = (_cv or {}).get("counts") if isinstance(_cv, dict) else None
        if isinstance(_c, dict):
            _ok = all(isinstance(_c.get(_k), int) and not isinstance(_c.get(_k), bool)
                      for _k in ("진행중", "대기"))
            if _ok:
                return _c
    except Exception:
        pass
    return None

def valid_done_24h(now):
    """완료 폴더에서 24h 안에 닫힌 티켓 중 완료기록에 검증 근거가 있는 것만 센다."""
    total = 0
    valid = 0
    for p in glob.glob(Q + "/완료/**/*.md", recursive=True):
        if (now - os.path.getmtime(p)) > DONE_WINDOW:
            continue
        total += 1
        try:
            t = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        if re.search(r"^-?\s*검증\s*[:(]", t, re.M) or "검증(방법" in t or "- 검증:" in t:
            valid += 1
    return valid, total


# ---------- 261229-P2B VALID_DONE_CANON_V1: 유효완료 4칸 단일 정본 집계 ----------
# 기본 ON. VALID_DONE_CANON_V1=0 이면 예전 valid_done_24h(mtime+검증 정규식) 로 그대로 복귀한다.
# 코호트: 완료 폴더(하위 _아카이브 제외) 중 완료시각(머리말 completed_at→verified_at)이 최근 24h 안인 티켓.
#   파일 mtime 은 쓰지 않는다 — 일괄 이동으로 mtime 이 갱신된 옛 완료를 24h 완료로 세던 오류를 막는다.
# 4칸(우선순위 순):
#   실패      = 검증 기록이 통과가 아님 (verify_result 가 '통과' 아님 또는 rc/verify_rc 가 0이 아님)
#   검토 보관 = 검증은 통과했지만 라이브 변경 없이 검토·보관으로 끝난 완료
#   재사용    = 새 설치 없이 기존 기능·부품이 이미 라이브임을 확인한 완료
#   설치 완료 = 위 셋이 아닌 검증 통과 완료 (실제 설치·적용·수리)
# 유효완료 = 설치 완료 + 재사용.  신호등과 상황판(n100_diag_snapshot)이 함께 읽는 유일한 정본 함수.
# 261229-S3 VALID_DONE_STRICT_V1(기본 1 · =0 롤백): verify_cmd 가 py_compile 단독·--selftest 단독·true·빈 값뿐인
#   완료는 '설치 완료' 후보에서 빼서 '검토 보관'으로 센다(_canon_weak_verify). =0 이면 종전 계산과 100% 동일.
CANON_ENV = "VALID_DONE_CANON_V1"
DONE_ROOT = Q + "/완료"
CANON_BUCKETS = ("설치 완료", "재사용", "검토 보관", "실패")
_RE_CANON_REVIEW = re.compile(
    r"검수\s*[·\s]\s*보관|검토\s*보관|원문\s*보관|보관\s*완료|코드\s*변경\s*0|코드\s*수정\s*0"
    r"|변경\s*0\s*건|(?<!재)설치\s*0|REVIEW_ONLY_HOLD|REVIEW_ARCHIVED|제안서를\s*제안함|설계\s*제안"
)
_RE_CANON_REUSE = re.compile(
    r"재사용|재설치\s*0|이미\s*적용|이미\s*흡수|기반영|ALREADY_LIVE|already\s*live|기존\s*부품"
    r"|이미\s*있|이미\s*구현|이미\s*배선|이미\s*연결|이미\s*반영|이미\s*해결|이미\s*실연결|중복\s*확인|중복이라"
)


def _canon_fm(head, key):
    m = re.search(r"^%s:\s*\"?([^\"\n]+)\"?" % re.escape(key), head, re.M)
    return m.group(1).strip() if m else ""


def _canon_completion_summary(txt):
    """완료 한 줄(본문의 '완료 — …' 마지막 줄). 없으면 빈 문자열."""
    lines = [ln.strip() for ln in txt.splitlines() if re.search(r"완료\s*[—:-]\s*", ln)]
    return lines[-1] if lines else ""


# ---------- 261229-S3 VALID_DONE_STRICT_V1: 반쪽 검사 완료는 '검토 보관'으로 ----------
# 왜: verify_cmd 가 py_compile 단독 · --selftest 단독 · true · 빈 값이면 '검사했다'는 근거가 아니라 반쪽 완료다.
# 규칙: '설치 완료' 로 갈 후보에게만 적용(실패·검토 보관·재사용 분류는 그대로). 세그먼트(&& · || · ; · |)마다
#   queue_board_verify._VERIFY_TEXT_RE 와 같은 글자·문법 검사 규칙(+ L0 true/echo/exit 0, --selftest, L1 test -s)을
#   모두 만족할 때만 weak 로 본다. 실제 실행·행동 검사(pytest·스크립트 실행·curl 등)가 하나라도 섞이면 weak 아님.
# 롤백: VALID_DONE_STRICT_V1=0 → 이 블록의 분기·필드를 전부 건너뛰어 종전 계산과 100% 동일.
STRICT_ENV = "VALID_DONE_STRICT_V1"
_WEAK_TEXT_HEADS = ("grep", "egrep", "fgrep", "rg", "cat", "head", "tail", "wc", "diff", "ls", "stat")
_WEAK_NOOP_HEADS = ("true", ":", "echo", "printf", "cd", "export", "set")


def _strict_on():
    """VALID_DONE_STRICT_V1 기본 1. =0 이면 종전 계산(반쪽 검사도 설치 완료)."""
    return os.environ.get(STRICT_ENV, "1").strip() != "0"


def _canon_verify_cmd(head):
    """머리말 verify_cmd 원문 한 줄(안쪽 따옴표에서 안 잘리게 _canon_fm 과 따로 읽는다). 없으면 ''."""
    m = re.search(r"^verify_cmd:[ \t]*(.*)$", head, re.M)
    if not m:
        return ""
    v = m.group(1).strip()
    if len(v) >= 2 and v[0] == v[-1] and v[0] in ("'", '"'):
        v = v[1:-1]
    return v


def _canon_split_segments(cmd):
    """셸 명령을 && · || · ; · | · 개행 경계로 나눈다(따옴표 안은 자르지 않는다)."""
    parts, buf, quote, i = [], [], None, 0
    while i < len(cmd):
        ch = cmd[i]
        if quote:
            buf.append(ch)
            if ch == quote:
                quote = None
            i += 1
            continue
        if ch in ("'", '"'):
            quote = ch
            buf.append(ch)
            i += 1
            continue
        if cmd.startswith("&&", i) or cmd.startswith("||", i):
            parts.append("".join(buf)); buf = []; i += 2; continue
        if ch in ";|\n":
            parts.append("".join(buf)); buf = []; i += 1; continue
        buf.append(ch)
        i += 1
    parts.append("".join(buf))
    return parts


def _canon_seg_is_weak(seg):
    """세그먼트 하나가 '행동시험 아님'인가 — queue_board_verify._VERIFY_TEXT_RE 와 같은 글자·문법 검사 규칙
    (+ L0 true/echo, --selftest, L1 test -s, 빈 값)을 그대로 따른다."""
    s = seg.strip()
    if not s:
        return True
    s = re.sub(r"\d?>&\d", " ", s)                       # 2>&1 (fd 복제)
    s = re.sub(r"\d?>\s*\S+", " ", s)                    # > /dev/null · > 파일
    s = re.sub(r"\d?<\s*\S+", " ", s)                    # < 파일
    s = re.sub(r"^(?:[A-Za-z_][A-Za-z0-9_]*=\S+\s+)+", "", s.strip())   # VAR=VAL 접두
    s = s.strip()
    if not s:
        return True
    head = s.split()[0]
    if head in _WEAK_NOOP_HEADS:                          # L0
        return True
    if re.match(r"^exit\s+0\b", s):
        return True
    if re.search(r"(?:^|\s)-m\s+py_compile(?:\s|$)", s):  # py_compile 단독
        return True
    if re.search(r"(?:^|\s)--selftest(?:\s|$)", s):       # --selftest 단독
        return True
    if head in _WEAK_TEXT_HEADS:                          # 글자만 보는 검사
        return True
    if re.match(r"^(?:bash|sh)\s+(?:-[A-Za-z]+\s+)*-n(?:\s|$)", s):
        return True
    if re.match(r"^node\s+--check(?:\s|$)", s):
        return True
    if re.match(r"^(?:test|\[)\s+-[efsdLrwx]", s):        # L1 존재만
        return True
    return False


def _canon_weak_verify(head):
    """verify_cmd 가 비었거나 모든 세그먼트가 반쪽 검사뿐인가(반쪽 완료 → 검토 보관)."""
    cmd = _canon_verify_cmd(head)
    if not cmd.strip():
        return True
    segs = [x for x in _canon_split_segments(cmd) if x.strip()]
    if not segs:
        return True
    return all(_canon_seg_is_weak(x) for x in segs)


# ---------- 261229 계약3 RECEIPT_BIND_V1: 완료 영수증 4결속 검증(작업 ID · 코드/빌드 SHA · 대상 앱 · 실행 시험 결과) ----------
# 완료 티켓 머리말 receipt_v1 이 있으면 결속 digest·작업 ID·시험 결과·파일 SHA를 다시 계산해 검증한다.
# 없으면 건드리지 않는다(옛 완료 수천 건 보존 — 기존 성공 증거는 덮지 않는다).
# 롤백(1초): RECEIPT_BIND_V1=0 → receipt 블록을 내지 않고 종전과 100% 동일.
RECEIPT_BIND_ENV = "RECEIPT_BIND_V1"


def _receipt_bind_on():
    return os.environ.get(RECEIPT_BIND_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _rb_sha256(p):
    import hashlib as _hl
    h = _hl.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _rb_digest_ok(r):
    """저장된 4요소(작업 ID·파일 SHA·대상 앱·시험 결과)로 결속 digest 재계산."""
    import hashlib as _hl, json as _json
    try:
        lvl = int(r.get("receipt_test_level") or "0")
    except Exception:
        lvl = 0
    rc_s = str(r.get("receipt_test_rc") or "")
    payload = {"id": r.get("receipt_id") or "", "files_sha": r.get("receipt_files_sha") or "",
               "apps": sorted([x for x in str(r.get("receipt_apps") or "").split(",") if x]),
               "rule_sha": r.get("receipt_rule_sha") or "", "level": lvl,
               "rc": 0 if rc_s == "0" else rc_s, "out_sha": r.get("receipt_test_out_sha") or ""}
    canon = _json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return _hl.sha256(canon.encode("utf-8")).hexdigest() == str(r.get("receipt_digest") or "")


def _receipt_check_head(head, tid, check_disk=True):
    """(status, why) — missing(영수증 없음·옛 완료) / valid / invalid(사유)."""
    r = {k: _canon_fm(head, k) for k in (
        "receipt_v1", "receipt_id", "receipt_apps", "receipt_files", "receipt_files_sha",
        "receipt_rule_sha", "receipt_test_level", "receipt_test_rc", "receipt_test_out_sha", "receipt_digest")}
    if r.get("receipt_v1") != "true":
        return "missing", ""
    if not tid or r.get("receipt_id") != tid:
        return "invalid", "작업 ID 불일치"
    try:
        lvl = int(r.get("receipt_test_level") or "0")
    except Exception:
        lvl = 0
    import hashlib as _hl
    if lvl < 2 or r.get("receipt_test_rc") != "0":
        return "invalid", "미실행 시험(level=%s rc=%s)" % (lvl, r.get("receipt_test_rc"))
    if r.get("receipt_test_out_sha") == _hl.sha256(b"").hexdigest():
        # 261230 PROP1006: rc=0·2단 이상 실행 검사가 조용히 통과한 무출력 영수증은 정상 인정
        #   (test -s ... && node --check ... 처럼 성공해도 출력이 없는 검사가 실제로 있다).
        #   롤백: RECEIPT_SILENT_RC0_V1=0 → 예전처럼 invalid.
        if os.environ.get("RECEIPT_SILENT_RC0_V1", "1").strip().lower() in ("0", "false", "off", "no"):
            return "invalid", "미실행 시험(빈 출력)"
    if not _rb_digest_ok(r):
        return "invalid", "영수증 위변조(digest 불일치)"
    if check_disk and r.get("receipt_files"):
        stale = missing = 0
        for item in r["receipt_files"].split(";"):
            if "=" not in item:
                continue
            path, want = item.rsplit("=", 1)
            if not os.path.isfile(path):
                missing += 1
                continue
            try:
                if _rb_sha256(path)[:16] != want:
                    stale += 1
            except Exception:
                pass
        if stale:
            # 261230 SLOT1-5IMPROVE: 완료 뒤 파일이 바뀐 것은 위변조·실패가 아니라
            #   후속 작업으로 코드 버전이 넘어간 것(비대상) — valid/stale/gone/invalid 로 분리한다.
            return "stale", "이후 변경(바뀐 파일 %d개)" % stale
        if missing:
            return "gone", "옛 경로(사라진 파일 %d개)" % missing
    return "valid", ""


# ---------- 261230 P0 RECHECK_SNR_CLASSIFY_V1: 재검사 실패 5상태 분류(SNR) ----------
# 뿌리: 하루 뒤 재검사 실패(verify_l4_result=실패) 121건에 기능 퇴행 11건(9.1%)과
#   경로 변경·외부 장애·영수증 낡음 110건이 섞여 모두 같은 경고로 보였다.
#   실패 1건을 5상태로 가려 고우선(REGRESSION)만 승격하고, 미분류는 UNKNOWN 그대로 남긴다(자동 삭제 0).
#   우선순위: REGRESSION(항상 최우선) → TARGET_CHANGED → DEPENDENCY_DOWN → STALE_EVIDENCE → UNKNOWN.
# 롤백(1초): RECHECK_SNR_CLASSIFY_V1=0 → snr 블록을 내지 않고 종전과 100% 동일.
RECHECK_SNR_ENV = "RECHECK_SNR_CLASSIFY_V1"
RECHECK_SNR_STATES = ("REGRESSION", "TARGET_CHANGED", "DEPENDENCY_DOWN", "STALE_EVIDENCE", "UNKNOWN")
RECHECK_SNR_TIMEOUT_RCS = (124, 125, 126, 127)
RECHECK_SNR_EVIDENCE = os.path.join(STATE, "recheck_snr_evidence.json")


def recheck_snr_on():
    return os.environ.get(RECHECK_SNR_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def classify_recheck_snr(rec):
    """재검사 실패 1건의 근거(rec)를 5상태 하나로 분류한다(읽기 전용 · 부수효과 0).

    - REGRESSION      : 확정 기능 퇴행. 다른 소음 사유가 함께 있어도 항상 최우선.
    - TARGET_CHANGED  : 기준선 파일 바뀜/사라짐, 검사 대상 경로 소멸·이동.
    - DEPENDENCY_DOWN : 타임아웃(rc 124~127)·외부/공용 장애로 검사 자체가 못 돎.
    - STALE_EVIDENCE  : 코드 변경으로 영수증·옛 문구/수치가 낡음.
    - UNKNOWN         : 근거 부족(미분류). 자동 삭제/제외하지 않고 목록에 남긴다.
    """
    rec = rec if isinstance(rec, dict) else {}
    if rec.get("regression_confirmed") is True or rec.get("regression") is True:
        return "REGRESSION"
    try:
        _drift = int(str(rec.get("baseline_drift") or 0) or 0)
    except Exception:
        _drift = 0
    try:
        _missing = int(str(rec.get("baseline_missing") or 0) or 0)
    except Exception:
        _missing = 0
    if rec.get("target_changed") is True or _drift > 0 or _missing > 0:
        return "TARGET_CHANGED"
    try:
        _rc = int(rec.get("rc"))
    except Exception:
        _rc = None
    if rec.get("dependency_down") is True or (_rc in RECHECK_SNR_TIMEOUT_RCS):
        return "DEPENDENCY_DOWN"
    if rec.get("stale_evidence") is True:
        return "STALE_EVIDENCE"
    return "UNKNOWN"


def _recheck_snr_evidence_load():
    """감사 근거(선택) — {티켓id: {근거flag: true}} JSON. 없거나 깨지면 빈 dict(→ 전부 UNKNOWN 유지)."""
    try:
        with open(RECHECK_SNR_EVIDENCE, encoding="utf-8") as f:
            d = json.load(f)
        t = d.get("tickets") if isinstance(d, dict) else d
        return t if isinstance(t, dict) else {}
    except Exception:
        return {}


def _recheck_snr_ticket_record(path):
    """티켓 머리말·재검사 로그에서 기계적으로 읽히는 근거만 뽑는다(읽기 전용)."""
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            txt = fh.read(65536)
    except OSError:
        return {}
    rec = {}
    head = txt[:12000]
    if head.startswith("---") and re.search(r"\n---\s*(\n|$)", head[3:]):
        _d = _canon_fm(head, "verify_l4_baseline_drift")
        _m = _canon_fm(head, "verify_l4_baseline_missing")
        if _d:
            rec["baseline_drift"] = _d
        if _m:
            rec["baseline_missing"] = _m
    _ms = re.findall(r"하루 뒤 다시 보기 (?:실패|비대상|미확인)\([^\n]*?rc=(-?\d+)", txt)
    if _ms:
        rec["rc"] = _ms[-1]
    return rec


def recheck_snr_summary(fail_ids, records=None):
    """실패 티켓 id 목록 → 5상태 건수·목록. UNKNOWN 은 버리지 않고 그대로 남긴다(auto_delete 0)."""
    recs = records if isinstance(records, dict) else {}
    states = {s: 0 for s in RECHECK_SNR_STATES}
    ids = {s: [] for s in RECHECK_SNR_STATES}
    for tid in (fail_ids or []):
        st = classify_recheck_snr(recs.get(tid))
        states[st] += 1
        if len(ids[st]) < 200:
            ids[st].append(tid)
    return {"states": states, "ids": ids, "auto_delete": 0,
            "고우선": "REGRESSION", "고우선_ids": ids["REGRESSION"],
            "미분류": "UNKNOWN", "미분류_ids": ids["UNKNOWN"],
            "미분류_유지": True, "우선순위": list(RECHECK_SNR_STATES), "env": RECHECK_SNR_ENV}


def recheck_snr_selftest():
    """거짓 PASS 차단 시험: ① 확정 퇴행 + 다른 소음 사유 → 반드시 REGRESSION ② 미분류 → UNKNOWN 유지."""
    r = {}
    r["regression_beats_noise"] = classify_recheck_snr(
        {"regression_confirmed": True, "target_changed": True, "dependency_down": True,
         "stale_evidence": True, "baseline_drift": "3", "baseline_missing": "1", "rc": 124}) == "REGRESSION"
    r["unknown_kept"] = classify_recheck_snr({}) == "UNKNOWN"
    _u = recheck_snr_summary(["t_unknown"], {"t_unknown": {}})
    r["unknown_not_dropped"] = (_u["states"]["UNKNOWN"] == 1 and _u["states"]["REGRESSION"] == 0
                                and _u["ids"]["UNKNOWN"] == ["t_unknown"] and _u["auto_delete"] == 0
                                and _u["미분류_유지"] is True)
    r["priority_chain"] = (
        classify_recheck_snr({"target_changed": True, "dependency_down": True, "stale_evidence": True}) == "TARGET_CHANGED"
        and classify_recheck_snr({"dependency_down": True, "stale_evidence": True}) == "DEPENDENCY_DOWN"
        and classify_recheck_snr({"stale_evidence": True}) == "STALE_EVIDENCE"
        and classify_recheck_snr({"rc": "124"}) == "DEPENDENCY_DOWN"
        and classify_recheck_snr({"baseline_drift": "2"}) == "TARGET_CHANGED"
        and classify_recheck_snr({"regression": True, "rc": 127, "baseline_drift": "5"}) == "REGRESSION"
    )
    r["ok"] = all(v is True for v in r.values())
    return r


def canonical_done_4buckets(now=None):
    """단일 정본 유효완료 집계(24h). now 에 24h 전 시각을 주면 직전 24h 창을 같은 규칙으로 센다."""
    now_ts = time.time() if now is None else float(now)
    d0 = now_ts - DONE_WINDOW
    buckets = {k: 0 for k in CANON_BUCKETS}
    seen = {}
    stale_mtime = 0
    no_completed_at = 0
    newest_ts = 0.0
    # 261229 마스터44 슬롯1 #5: 하루 뒤 재검사(verify_l4) 결과도 같은 스캔에서 센다 — 추가 비용 0.
    #   완료 티켓 머리말 verify_l4_result(통과/실패/미확인/재검사 불가) 또는 recheck_after 만 있고 결과 전(대기).
    #   같은 id 사본은 1건으로 센다. 롤백(1초): RECHECK_DISPLAY_V1=0 → 이 키가 아예 없음(종전과 100% 동일).
    _l4_seen = {}
    _l4_paths = {}
    root = DONE_ROOT
    # 261230 mega_s1 #1: 완료 티켓 증분 스캔 — (mtime_ns,size) 서명이 그대로면 머리말 파생값을 캐시에서 쓴다.
    #   안 바뀐 3,300여 장을 매 주기 다시 읽지 않는다. 완료 폴더에 든 파일은 안 지우고, 24h 창 안 티켓은 늘 새로 읽는다.
    #   롤백(1초): FFL_DONE_SCAN_CACHE_V1=0 (또는 SCAN_MEMO_V1=0) → 예전처럼 매번 전문(머리말)을 다시 읽는다.
    _memo = None
    try:
        if os.environ.get("FFL_DONE_SCAN_CACHE_V1", "1").strip() != "0":
            _zr = os.path.join(os.path.dirname(os.path.abspath(__file__)), "zr_modules")
            if _zr not in sys.path:
                sys.path.insert(0, _zr)
            import scan_memo as _sm
            _memo = _sm.done_scan()
            _MISS = _sm.MISS
    except Exception:
        _memo = None
    for p in glob.glob(root + "/**/*.md", recursive=True):
        rel = os.path.relpath(p, root)
        if rel.startswith("_아카이브" + os.sep):
            continue
        try:
            _stt = os.stat(p)
            mt = _stt.st_mtime
            _sig = [int(_stt.st_mtime_ns), int(_stt.st_size)]
        except OSError:
            continue
        _rec = None
        if _memo is not None:
            try:
                _rec = _memo.get("ffl_done|" + p, _sig)
                if _rec is _MISS:
                    _rec = None
            except Exception:
                _rec = None
        head = None
        if _rec is not None:
            _l4, _tid0, _has_rc, _has_l4at, ts = _rec[0], _rec[1], _rec[2], _rec[3], _rec[4]
        else:
            try:
                with open(p, encoding="utf-8", errors="ignore") as fh:
                    head = fh.read(12000)
            except OSError:
                continue
            if not (head.startswith("---") and re.search(r"\n---\s*(\n|$)", head[3:])):
                try:   # 머리말이 12KB 를 넘는 긴 티켓만 전체를 읽는다
                    with open(p, encoding="utf-8", errors="ignore") as fh:
                        head = fh.read()
                except OSError:
                    continue
            _l4 = _canon_fm(head, "verify_l4_result")
            _tid0 = _canon_fm(head, "id") or os.path.basename(p)[:-3]
            _has_rc = bool(_canon_fm(head, "recheck_after"))
            _has_l4at = bool(_canon_fm(head, "verify_l4_at"))
            ca = _canon_fm(head, "completed_at") or _canon_fm(head, "verified_at")
            ts = None
            if ca:
                try:
                    ts = datetime.datetime.fromisoformat(ca).timestamp()
                except Exception:
                    ts = None
            if _memo is not None:
                try:
                    _memo.put("ffl_done|" + p, _sig, [_l4, _tid0, _has_rc, _has_l4at, ts])
                except Exception:
                    pass
        if _l4:
            if _l4_seen.get(_tid0) in (None, "대기"):
                _l4_seen[_tid0] = _l4
                _l4_paths[_tid0] = rel
        elif _has_rc and not _has_l4at:
            _l4_seen.setdefault(_tid0, "대기")
            _l4_paths.setdefault(_tid0, rel)
        in_win = ts is not None and d0 <= ts <= now_ts + 300
        if not in_win:
            if (now_ts - mt) <= DONE_WINDOW:
                if ts is None:
                    no_completed_at += 1
                else:
                    stale_mtime += 1
            continue
        try:           # 창 안 티켓만 완료 한 줄까지 전체를 읽는다
            with open(p, encoding="utf-8", errors="ignore") as fh:
                txt = fh.read()
        except OSError:
            if head is None:     # 캐시에만 있던 파일이 사라짐 — 옛 경로의 open 실패와 같이 건너뛴다
                continue
            txt = head
        if head is None:         # 캐시 적중분은 창 안일 때만 머리말을 새로 쓴다
            head = txt[:12000]
            if not (head.startswith("---") and re.search(r"\n---\s*(\n|$)", head[3:])):
                head = txt
        tid = _canon_fm(head, "id") or os.path.basename(p)[:-3]
        prev = seen.get(tid)
        if prev is None or ts > prev[0]:
            seen[tid] = (ts, p, txt, head)
        if ts > newest_ts:
            newest_ts = ts
    if _memo is not None:
        try:
            _memo.save()
        except Exception:
            pass
    strict = _strict_on()
    weak_to_review = 0
    _receipt_on = _receipt_bind_on()
    _receipt_stat = {"checked": 0, "valid": 0, "invalid": 0, "missing": 0, "invalid_examples": [],
                     "stale": 0, "gone": 0, "stale_examples": [],
                     "note": "valid=통과 · invalid=실패 · stale=이후 변경(비대상) · gone=옛 경로(비대상) · missing=영수증 없음(옛 완료·비대상)"}
    for tid, (_ts, _p, txt, head) in seen.items():
        vr = _canon_fm(head, "verify_result")
        vrc = _canon_fm(head, "verify_rc")
        rc = _canon_fm(head, "rc")
        imm = _canon_fm(head, "immunity_exempt")
        summary = _canon_completion_summary(txt)
        if (vr and vr != "통과") or (vrc not in ("", "0")) or (rc not in ("", "0")):
            b = "실패"
        elif _RE_CANON_REVIEW.search(summary) or re.search(r"코드\s*수정\s*0|검증\s*전용", imm):
            b = "검토 보관"
        elif _RE_CANON_REUSE.search(summary):
            b = "재사용"
        elif strict and _canon_weak_verify(head):
            b = "검토 보관"
            weak_to_review += 1
        else:
            b = "설치 완료"
        buckets[b] += 1
        if _receipt_on:   # 계약3: 완료 영수증 4결속 검증(있을 때만 · 옛 완료는 missing 으로만 셈)
            _rst, _rwhy = _receipt_check_head(head, tid)
            if _rst != "missing":
                _receipt_stat["checked"] += 1
                if _rst == "valid":
                    _receipt_stat["valid"] += 1
                elif _rst == "stale":
                    _receipt_stat["stale"] += 1
                    if len(_receipt_stat["stale_examples"]) < 5:
                        _receipt_stat["stale_examples"].append("%s:%s" % (tid, _rwhy))
                elif _rst == "gone":
                    _receipt_stat["gone"] += 1
                else:
                    _receipt_stat["invalid"] += 1
                    if len(_receipt_stat["invalid_examples"]) < 5:
                        _receipt_stat["invalid_examples"].append("%s:%s" % (tid, _rwhy))
    total = sum(buckets.values())
    valid = buckets["설치 완료"] + buckets["재사용"]
    res = {
        "ok": True, "env": CANON_ENV, "generated_at": now_iso(), "window_sec": DONE_WINDOW,
        "measured_at": iso(newest_ts) if newest_ts else None,
        "measured_epoch": newest_ts or None,
        "bucket_order": list(CANON_BUCKETS), "buckets": buckets,
        "valid_done": valid, "total_24h": total,
        "skipped_stale_mtime": stale_mtime, "no_completed_at": no_completed_at,
        "source": "완료폴더(하위 _아카이브 제외) 머리말 completed_at 24h · 파일 mtime 미사용",
    }
    if strict:            # =0 롤백이면 키 자체를 안 내어 종전 출력과 100% 동일
        res["strict_env"] = STRICT_ENV
        res["weak_verify_to_review"] = weak_to_review
    if _receipt_on:
        res["receipt"] = dict(_receipt_stat, env=RECEIPT_BIND_ENV)
    if os.environ.get("RECHECK_DISPLAY_V1", "1").strip() != "0":
        _l4_counts = {"통과": 0, "실패": 0, "미확인": 0, "재검사 불가": 0, "비대상": 0, "대기": 0}
        _l4_fail = []
        _l4_links = []
        for _tid, _v in _l4_seen.items():
            if _v in _l4_counts:
                _l4_counts[_v] += 1
            if _v == "실패":
                if len(_l4_fail) < 5:
                    _l4_fail.append(_tid)
                if len(_l4_links) < 200:
                    _l4_links.append({"id": _tid, "ticket": _l4_paths.get(_tid, "")})
        res["recheck"] = {
            "실패": _l4_counts["실패"], "미확인": _l4_counts["미확인"], "재검사 불가": _l4_counts["재검사 불가"],
            "비대상": _l4_counts["비대상"], "대기": _l4_counts["대기"], "통과": _l4_counts["통과"],
            "실패_예시": _l4_fail,
            # 계약3: 재검사 실패는 새 티켓을 만들지 않고 원래 티켓(head)에 결속한다 — 실패_연결 = 원래 티켓 id·경로
            "실패_연결": _l4_links,
            "원본티켓_연결": True, "새_티켓_생성": 0,
            "실패_후속": "261226-P1-ERROR-TO-GATE-LOOP",
            "재점검": "python3 ~/.hermes/scripts/queue_board.py recheck (queue_auto_verify 5분 회차가 자동 호출)",
        }
        if recheck_snr_on():
            # 261230 P0 RECHECK_SNR_CLASSIFY_V1: 실패를 5상태로 가른다(고우선 REGRESSION · UNKNOWN 유지).
            _snr_fail = [t for t, v in _l4_seen.items() if v == "실패"]
            _snr_ev = _recheck_snr_evidence_load()
            _snr_recs = {}
            for _t in _snr_fail:
                _rec = dict(_snr_ev.get(_t)) if isinstance(_snr_ev.get(_t), dict) else {}
                _rel = _l4_paths.get(_t, "")
                if _rel:
                    try:
                        _rec = dict(_recheck_snr_ticket_record(os.path.join(DONE_ROOT, _rel)), **_rec)
                    except Exception:
                        pass
                _snr_recs[_t] = _rec
            res["recheck"]["snr"] = recheck_snr_summary(_snr_fail, _snr_recs)
    return res


def main():
    if os.environ.get("FACTORY_5LIGHTS_V1", "1").strip() == "0":
        print("FACTORY_5LIGHTS_V1=0 — 집계 건너뜀(롤백)")
        return 0

    now = time.time()
    lights = {}

    # 1) 유효완료 24h — 261229-P2B VALID_DONE_CANON_V1 (기본 1 · =0 이면 예전 식으로 즉시 복귀)
    done_buckets = None
    if os.environ.get(CANON_ENV, "1").strip() == "0":
        vd, vd_total = valid_done_24h(now)
        src_m = newest_mtime([Q + "/완료/*/*.md"])
        age = int(now - src_m) if src_m else None
        st = "green" if vd >= 20 else ("yellow" if vd >= 5 else "red")
        lights["valid_done_24h"] = light(
            vd, st, "queue.완료(24h, 검증근거 있는 완료기록)", iso(src_m) if src_m else None, age,
            "green>=20 / yellow 5~19 / red<5",
            "24h 완료 %d건 중 검증 근거 있는 것 %d건" % (vd_total, vd),
        )
    else:
        done_buckets = canonical_done_4buckets(now)
        vd = done_buckets["valid_done"]
        src_m = done_buckets.get("measured_epoch")
        age = int(now - src_m) if src_m else None
        st = "green" if vd >= 20 else ("yellow" if vd >= 5 else "red")
        _b = done_buckets["buckets"]
        lights["valid_done_24h"] = light(
            vd, st, "queue.완료(24h, 정본 4칸)",
            done_buckets.get("measured_at"), age,
            "green>=20 / yellow 5~19 / red<5",
            "설치 완료 %d · 재사용 %d · 검토 보관 %d · 실패 %d · 24h 완료 %d건" % (
                _b["설치 완료"], _b["재사용"], _b["검토 보관"], _b["실패"], done_buckets["total_24h"]),
        )
        lights["valid_done_24h"]["buckets"] = dict(_b)
        lights["valid_done_24h"]["total_24h"] = done_buckets["total_24h"]

    # 261229 FIVE_LIGHTS_CANON_VIEW_V1: 상황판·read_counts 와 같은 정본 counts(실패 시 None → 옛 glob)
    _cc = _canon_queue_counts()
    _cc_note = "정본 canonical_queue_view" if _cc is not None else ""

    # 2) WIP
    if _cc is not None:
        wip = _cc["진행중"]
    else:
        wip = count_md(Q + "/진행중/*.md") + count_md(Q + "/진행중/*/*.md")
    src_m = newest_mtime([Q + "/진행중/*.md", Q + "/진행중/*/*.md"])
    age = int(now - src_m) if src_m else None
    st = "green" if 1 <= wip <= 25 else ("yellow" if 26 <= wip <= 40 else "red")
    lights["wip"] = light(wip, st, "queue.진행중", iso(src_m) if src_m else None, age,
                          "green 1~25 / yellow 26~40 / red 0 또는 >40", _cc_note)

    # 3) 대기
    if _cc is not None:
        wait = _cc["대기"]
    else:
        wait = count_md(Q + "/대기/**/*.md")
    src_m = newest_mtime([Q + "/대기/*.md", Q + "/대기/*/*.md"])
    age = int(now - src_m) if src_m else None
    st = "green" if wait <= 80 else ("yellow" if wait <= 150 else "red")
    lights["waiting"] = light(wait, st, "queue.대기", iso(src_m) if src_m else None, age,
                              "green<=80 / yellow 81~150 / red>150", _cc_note)

    # 4) 재선점율 (진행중 티켓 중 lease_epoch>=2 비율)
    ep, tot = 0, 0
    for p in glob.glob(Q + "/진행중/*.md") + glob.glob(Q + "/진행중/*/*.md"):
        tot += 1
        try:
            head = open(p, encoding="utf-8", errors="ignore").read(2000)
        except OSError:
            continue
        m = re.search(r"^lease_epoch:\s*(\d+)", head, re.M)
        if m and int(m.group(1)) >= 2:
            ep += 1
    rate = round(ep / tot, 3) if tot else None
    src_m = newest_mtime([Q + "/진행중/*.md", Q + "/진행중/*/*.md"])
    age = int(now - src_m) if src_m else None
    if rate is None:
        st = "gray"
    else:
        st = "green" if rate <= 0.15 else ("yellow" if rate <= 0.30 else "red")
    lights["reclaim_rate"] = light(
        rate, st, "queue.진행중 lease_epoch", iso(src_m) if src_m else None, age,
        "green<=0.15 / yellow<=0.30 / red>0.30",
        "진행중 %d건 중 재선점(epoch>=2) %d건" % (tot, ep),
    )

    # 5) 안전이상 (기존 scan_meta_alerts.json 경보 수)
    if os.path.exists(ALERTS):
        try:
            aj = json.load(open(ALERTS, encoding="utf-8"))
            cnt = int(aj.get("count", len(aj.get("alerts", [])) or 0))
            ts = aj.get("ts")
            a_iso = iso(float(ts)) if ts else iso(os.path.getmtime(ALERTS))
            age = int(now - (float(ts) if ts else os.path.getmtime(ALERTS)))
            st = "green" if cnt == 0 else ("yellow" if cnt <= 2 else "red")
            kinds = [a.get("kind") for a in aj.get("alerts", [])][:8]
            lights["safety_anomalies"] = light(
                cnt, st, "state/scan_meta_alerts.json", a_iso, age,
                "green 0 / yellow 1~2 / red>=3", "경보: " + ", ".join(str(k) for k in kinds),
            )
        except Exception as e:
            lights["safety_anomalies"] = light(None, "gray", "state/scan_meta_alerts.json", None, None,
                                               "green 0 / yellow 1~2 / red>=3", "읽기 실패: %s" % e)
    else:
        lights["safety_anomalies"] = light(None, "gray", "state/scan_meta_alerts.json", None, None,
                                           "green 0 / yellow 1~2 / red>=3", "경보 파일 없음")

    try:
        _c4s = ctrl4q_summary()
    except Exception:
        _c4s = None
    out = {
        "version": 1,
        "ticket": "261229-281",
        "generated_at": now_iso(),
        "env": "FACTORY_5LIGHTS_V1",
        "composite": None,
        "composite_note": "가짜 종합점수 없음 — 신호등 5개를 그대로 본다",
        "lights": lights,
        "done_buckets": done_buckets,
        "ctrl4q": _c4s,
        "dashboard": {
            "json_path": OUT,
            "ready": True,
            "hint": "대시보드가 이 JSON 경로를 그대로 읽으면 된다(5개 신호등 + stale 표시).",
        },
    }
    os.makedirs(STATE, exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(out, f, ensure_ascii=False, indent=2)
    os.replace(tmp, OUT)

    if "--print" in sys.argv:
        print("FIVE_LIGHTS", " ".join("%s=%s(%s)" % (k, v["value"], v["status"]) for k, v in lights.items()))
        if done_buckets:
            _bb = done_buckets["buckets"]
            print("DONE_BUCKETS 설치 완료=%d 재사용=%d 검토 보관=%d 실패=%d valid_done=%d total_24h=%d" % (
                _bb["설치 완료"], _bb["재사용"], _bb["검토 보관"], _bb["실패"],
                done_buckets["valid_done"], done_buckets["total_24h"]))
        if done_buckets and isinstance(done_buckets.get("recheck"), dict):
            _rcp = done_buckets["recheck"]
            print("RECHECK 실패=%d 미확인=%d 재검사불가=%d 대기=%d 통과=%d 원본연결=%s 새티켓=%d" % (
                _rcp.get("실패", 0), _rcp.get("미확인", 0), _rcp.get("재검사 불가", 0),
                _rcp.get("대기", 0), _rcp.get("통과", 0),
                _rcp.get("원본티켓_연결"), _rcp.get("새_티켓_생성", 0)))
        if done_buckets and isinstance(done_buckets.get("recheck"), dict) and isinstance(done_buckets["recheck"].get("snr"), dict):
            _snr = done_buckets["recheck"]["snr"]
            _sn = _snr.get("states") or {}
            print("RECHECK_SNR " + " ".join("%s=%d" % (k, _sn.get(k, 0)) for k in RECHECK_SNR_STATES)
                  + " 고우선=REGRESSION 미분류유지=%s 자동삭제=%d" % (
                      _snr.get("미분류_유지"), _snr.get("auto_delete", 0)))
        if done_buckets and isinstance(done_buckets.get("receipt"), dict):
            _rct = done_buckets["receipt"]
            print("RECEIPT 검사=%d 정상=%d 잘못=%d %s" % (
                _rct.get("checked", 0), _rct.get("valid", 0), _rct.get("invalid", 0),
                (", ".join(_rct.get("invalid_examples") or []))[:160]))
        print("WRITTEN", OUT, os.path.getsize(OUT))
    return 0

if __name__ == "__main__":
    sys.exit(main())
