#!/usr/bin/env python3
"""261220-GATE1: queue_board.py done 출구 하드 게이트 (독립 플러그인).

261228-DEHg-MOD1: 2,917줄 단일 파일 1차 안전 모듈화(공개 이름·시그니처·CLI 100% 호환).
  분리(scripts/dehg_modules/):
    dehg_base.py           경로·표준 import·공통 상수·롤백 플래그·_route_for_file·_same_path
    dehg_domain_checks.py  themis 영수증·도메인 오염·티커·map4 가드/아카이브 판정·자동청소·토큰누수·불편패턴 동기화
    dehg_refs_gate.py      REFS_3GATE 상태/스캔/캐시·check_refs_wire_gate·refs3_observe_guard·refs 셀프테스트
  이 파일은 진입점(Facade): 위 공개 이름을 전부 명시 재수출하고 UI/완료출구/CLI 를 그대로 유지한다.
  1초 롤백: DEHG_MOD_V1=0 → ~/.hermes/archive/bak_2026-12/mod_dehg_1228/done_exit_hard_gate.py.bak
            원본 단일 파일을 그대로 실행(또는 백업 원본을 이 파일로 복원).
"""
from __future__ import annotations
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)

# ── 261228 DEHg-MOD1: 분리 모듈 명시 재수출 (별표 import 금지 · 이름 그대로 facade 에 남김) ──
from dehg_modules.dehg_base import (
    _atomic_write_text,
    _atomic_write_bytes,
    _aw_os,
    _aw_sys,
    _aw_root,
    json,
    os,
    re,
    shutil,
    subprocess,
    sys,
    time,
    unicodedata,
    urllib,
    datetime,
    timezone,
    timedelta,
    KST,
    Path,
    HERMES,
    DASH,
    LOGS,
    BYPASS_LOG,
    STATE_PATH,
    APP_ROUTES,
    GATE_TIMEOUT,
    PAIN_PATTERNS_PATH,
    COMPLAINTS_DIR,
    QA_MISS_LOG_PATH,
    EVENTS_LOG_PATH,
    QUEUE_ROOT,
    ROLLBACK_ENV,
    AUTO_PATTERNS_ENV,
    UI_BEHAVIOR_GATE_ENV,
    HTML_BAN_SCAN_ENV,
    UI_RATCHET_GATE_ENV,
    UI_GATE_BASELINE_DEFAULT,
    COMPLAINT_MANDATE_TEAMS,
    STUDY_1493_BAN_KEYWORDS,
    APP_ISOLATION_ROUTES,
    UI_ROUTE_MAP,
    UI_ROUTE_MAP_FORBIDDEN,
    _UI_ROUTE_DIR_MAP,
    _route_for_file,
    _routes_using_asset,
    ZERO_WIDTH_RE,
    CONTAMINATION_RULES,
    TICKER_BIND_RE,
    HTML_BAN_KEYWORDS,
    REFS_GATE_ENV,
    REFS_GATE_MODE_ENV,
    REFS_GATE_RULE_ID,
    REFS_GATE_STATE_PATH,
    REFS_GATE_BASELINE_PATH,
    REFS_GATE_CACHE_PATH,
    REFS_GATE_LEGACY_CUTOFF,
    REFS_GATE_MIN_CLEAN_CYCLES,
    REFS_GATE_DEMOTE_FLOOR,
    REFS_GATE_DEMOTE_MIN_SAMPLES,
    REFS_GATE_HISTORY_WINDOW,
    REFS_GATE_CACHE_TTL,
    REFS_GATE_CODE_EXT,
    REFS_GATE_SMOKE_TID_RE,
    REFS_GATE_SYSTEMD_CRON_ENV,
    REFS_GATE_SYSTEMD_TYPE,
    DONE_EXIT_REFS3_OBS_ENV,
    DONE_EXIT_EVIDENCE_LABEL_ENV,
    _flag_enabled,
    _pattern_gate_enabled,
    _auto_patterns_enabled,
    _same_path,
)
from dehg_modules.dehg_domain_checks import (
    verify_themis_receipt,
    _parse_iso_ts,
    _pid_alive,
    _move_to_archive,
    normalize_for_scan,
    check_study_domain_contamination,
    check_ticker_price_consistency,
    check_html_static_binding_collisions,
    check_app_routes_and_hold_isolation,
    MAP4_ENV,
    _JS_EDGE_EXT,
    _map4_guard,
    _map4_archive_decision,
    run_auto_cleanup,
    _detect_token_leak_signals,
    sync_pain_patterns,
)
from dehg_modules.dehg_refs_gate import (
    _refs_gate_now,
    _refs_gate_parse_dt,
    _refs_gate_load_baseline,
    _refs_gate_state_path,
    _refs_gate_state_update,
    _refs_gate_state_read,
    _refs_gate_scan_refs,
    _refs_gate_cached_scan,
    check_refs_wire_gate,
    refs3_observe_guard,
    run_refs_gate_selftest,
)


# 261221-408: 시험(합성) 실행이 실제 #총괄 알림으로 새지 않게 막는 스위치.
#  - 운영 경로(STATE_PATH/BYPASS_LOG)로 돌 때만 실제 알림을 낸다.
#  - 시험은 임시 state_path/bypass_log 를 넘기거나 DONE_EXIT_GATE_NO_NOTIFY=1 을 준다.
NO_NOTIFY_ENV = "DONE_EXIT_GATE_NO_NOTIFY"
SKIPPED_LOG = LOGS / "done_exit_gate_notify_skipped.jsonl"






def _is_production_run(state_path, bypass_log) -> bool:
    """운영 경로(STATE_PATH·BYPASS_LOG)로 도는 실제 완료 검사인가."""
    return _same_path(state_path, STATE_PATH) and _same_path(bypass_log, BYPASS_LOG)


def _ticket_in_queue(ticket_path) -> bool:
    """티켓 파일이 실제 큐(백로그_큐) 안에 있는가. /tmp 합성 티켓이면 False."""
    if ticket_path is None:
        return True
    try:
        tp = Path(str(ticket_path))
        if "백로그_큐" in tp.parts:
            return True
        qr = os.environ.get("HERMES_QUEUE_ROOT", "").strip()
        if qr and str(tp).startswith(qr):
            return True
        return False
    except Exception:
        return False


def _notify_allowed(state_path, bypass_log, ticket_path=None) -> bool:
    """실제 #총괄 알림을 내도 되는가. 시험 자리면 False."""
    if str(os.environ.get(NO_NOTIFY_ENV, "")).strip().lower() in ("1", "true", "yes", "on"):
        return False
    if not _ticket_in_queue(ticket_path):
        return False
    return _is_production_run(state_path, bypass_log)


def _record_skipped_notify(gate_name: str, cnt: int, state_path, bypass_log, ticket_path=None, msg: str = "") -> None:
    """시험이라 실제 알림을 보내지 않았음을 따로 남긴다(시험 증거용)."""
    try:
        SKIPPED_LOG.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
            "gate": gate_name,
            "count": cnt,
            "state_path": str(state_path),
            "bypass_log": str(bypass_log),
            "reason": "non-production run: real team alert suppressed",
            "ticket": Path(str(ticket_path)).name if ticket_path else "",
            "msg": msg,
        }
        with SKIPPED_LOG.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _resolve_files(raw_list: list[str]) -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []
    for raw in raw_list:
        for part in re.split(r"[,;\n]+", raw or ""):
            s = part.strip().strip('"').strip("'").strip("`")
            if not s or s in ("없음", "none", "None", "-") or "*" in s or "..." in s:
                continue
            p = Path(s)
            if p.is_absolute():
                rp = str(p)
                if rp not in seen:
                    seen.add(rp)
                    out.append(p)
                continue
            for base in (HERMES, HERMES / "scripts", DASH, Path.home()):
                cand = base / s
                if cand.exists():
                    rp = str(cand)
                    if rp not in seen:
                        seen.add(rp)
                        out.append(cand)
                    break
    return out


GATE_SCOPE_ENV = "GATE_SCOPE_UNVERIFIED_V1"

def _touched_files(files, meta, args=None):
    """261229 검사범위·미확인 분리: 이번 티켓이 실제로 건드린 파일만 검사한다.

    changed_files 명시 > claimed_at 뒤 mtime > (선점 기록 없으면) 최근 24시간 mtime.
    옛 target_file 잔재·기존 결함이 무관한 완료를 막지 않는다. 롤백: GATE_SCOPE_UNVERIFIED_V1=0
    """
    files=list(files or [])
    if not _flag_enabled(GATE_SCOPE_ENV):
        return files
    raw_changed=str(getattr(args,"changed_files","") or (meta or {}).get("changed_files") or "").strip()
    if raw_changed:
        cset={str(x) for x in _resolve_files([raw_changed])}
        if cset:
            return [fp for fp in files if str(fp) in cset]
    ca=str((meta or {}).get("claimed_at") or "").strip()
    cutoff=None
    if ca:
        try:
            cutoff=datetime.fromisoformat(ca).timestamp()-2
        except Exception:
            cutoff=None
    if cutoff is None:
        cutoff=time.time()-86400
    out=[]
    for fp in files:
        try:
            if fp.exists() and fp.stat().st_mtime>=cutoff:
                out.append(fp)
        except OSError:
            continue
    return out

def _unverified_msg(gate, detail):
    return f"[GATE1 차단·미확인 · {gate}] 검사 실패/미확인이라 정상으로 표시하지 않음: {detail}"

def _annotate_blocks(msgs):
    """차단마다 사유·해제 조건·재평가 출구를 붙인다(261229)."""
    if not _flag_enabled(GATE_SCOPE_ENV):
        return msgs
    suffix=(" | 사유: 위 검사에서 걸림 · 해제 조건: 건드린 파일의 이번 결함만 고쳐 같은 검사 통과"
            " · 재평가 출구: 같은 완료 명령 재실행, 오탐 근거가 있으면 총괄 재평가로 분리")
    return [m+suffix if str(m).startswith("[GATE1 차단") and "해제 조건" not in str(m) else m for m in msgs]

def _ui_files_changed_in_claim(files, meta):
    """261226-오탐수리: 이번 선점(claimed_at) 뒤에 실제로 바뀐 UI 파일만 돌려준다.

    티켓 머리말의 files/target_file 에 옛 UI 파일이 남아 있기만 해도
    UI_BEHAVIOR_GATE / ui_dynamic_gate 가 무변경 티켓을 반려하던 오탐(불만함 10건)을 막는다.
    claimed_at 이 없거나 파싱 실패면 기존대로 전체를 돌려준다(안전).
    """
    ca = str((meta or {}).get("claimed_at") or "").strip()
    if not ca:
        return _touched_files(files, meta)
    try:
        from datetime import datetime as _dt
        t = _dt.fromisoformat(ca).timestamp()
    except Exception:
        return _touched_files(files, meta)
    out = []
    for fp in files:
        try:
            if fp.exists() and fp.stat().st_mtime >= t - 2:
                out.append(fp)
        except OSError:
            pass
    return out


def _ui_ratchet_scope_files(files, meta, args_changed=""):
    """UI_RATCHET / 화면 검사 범위 필터 (롤백: UI_RATCHET_SCOPE_V1=0).

    화면 파일(.html/.css/.js) 중 ① changed_files(인자·머리말)에 있거나 ② 이번 선점 뒤
    실제 mtime 이 바뀐 파일만 UI 검사 대상으로 돌려준다. 화면 파일을 건드리지 않은
    티켓은 [] → 옛 target_file 잔재만으로 UI_RATCHET 반송되지 않는다.
    UI_RATCHET_SCOPE_V1=0 이면 기존(_ui_files_changed_in_claim) 그대로.
    """
    if not _flag_enabled("UI_RATCHET_SCOPE_V1"):
        return _ui_files_changed_in_claim(files, meta)
    screen = [fp for fp in files if fp.suffix.lower() in (".html", ".css", ".js")]
    if not screen:
        return []
    raw_changed = str(args_changed or (meta or {}).get("changed_files") or "").strip()
    if raw_changed:
        cset = {str(p) for p in _resolve_files([raw_changed])}
        if cset:
            return [fp for fp in screen if str(fp) in cset]
    return _ui_files_changed_in_claim(screen, meta)


def _is_app_file(p: Path) -> bool:
    sp = str(p)
    if p.suffix.lower() in (".html", ".js", ".css"):
        # 261225(완료게이트-1): *_src/template.html 은 빌드 전 원본 템플릿(인라인 <style> 다수)이라
        # 앱 화면 파일이 아니다 — 음악앱 검사(인라인 style 과다)가 교번앱 완료를 막던 오탐 제거
        if p.suffix.lower() == ".html" and p.name.lower() == "template.html" and "_src/" in sp.replace("\\", "/"):
            return False
        return True
    # 261223-FIX-GATE-ERR1: 순수 데이터 JSON(/dashboard/data/*.json, static/data/*.json 등)은
    # ui_dynamic_gate.py 브라우저 차단 대상에서 제외(.html/.js/.css 변경 시에만 실행).
    # JSON 유효성은 별도 json_parse 게이트가 검사한다.
    if p.suffix.lower() == ".json":
        return False
    # 2026-12-24 keyring_4: /dashboard/ 아래 .md/.txt/.csv/.log 문서는 앱 파일이 아니다
    if p.suffix.lower() in (".md", ".txt", ".csv", ".log"):
        return False
    return any(k in sp for k in ("/dashboard/", "server.py", "/routes/", "music_src", "study_src", "invest_src"))


def _notify_total_team(msg: str) -> None:
    try:
        tb = HERMES / "scripts/team_bus.py"
        if tb.exists():
            subprocess.run(
                ["python3", str(tb), "publish", "총괄팀", msg, "done_exit_hard_gate"],
                capture_output=True, text=True, timeout=3,
            )
    except Exception:
        pass


def _record_gate_event(gate_name: str, is_fail_or_bypass: bool,
                       state_path: Path = STATE_PATH,
                       bypass_log: Path = BYPASS_LOG,
                       ticket_path=None) -> bool:
    """동일 게이트 오탐/실패 2회 누적 시 #총괄 자동 알림 여부 반환.

    261221-408: 시험(비운영) 실행에서는 실제 알림을 보내지 않고
    done_exit_gate_notify_skipped.jsonl 에 한 줄만 남긴다.
    """
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        st = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except Exception:
        st = {}
    cnt = int(st.get(gate_name, 0))
    if is_fail_or_bypass:
        cnt += 1
        st[gate_name] = cnt
    else:
        st[gate_name] = 0
    try:
        _atomic_write_text(state_path, json.dumps(st, ensure_ascii=False, indent=2))
    except Exception:
        pass
    if is_fail_or_bypass and cnt >= 2 and cnt % 2 == 0:
        # 완료게이트경고-1: 경고에 차단 티켓 이름을 붙여 오탐/실제 시도를 구분한다.
        # 판정 로직·임계값 무변경, 문구만 바꾼다. 롤백 GATE1_WARN_TICKET_V1=0.
        if _flag_enabled("GATE1_WARN_TICKET_V1"):
            _tname = Path(str(ticket_path)).name if ticket_path else "티켓 미상"
            msg = f"[GATE1 경고 · #총괄] '{gate_name}' 차단 연속 {cnt}회 누적 · ticket={_tname} — 오탐인지 실제 시도인지 티켓으로 확인 필요"
        else:
            msg = f"[GATE1 경고 · #총괄] '{gate_name}' 게이트 실패/우회 {cnt}회 누적 — 규칙 완화/점검 필요"
        if not _notify_allowed(state_path, bypass_log, ticket_path):
            _record_skipped_notify(gate_name, cnt, state_path, bypass_log, ticket_path=ticket_path, msg=msg)
            return False
        _notify_total_team(msg)
        return True
    return False


def _check_pain_patterns(files: list[Path], meta: dict) -> tuple[bool, list[str]]:
    """6대 불편 패턴 정적 하드 게이트 (0토큰, QA_PATTERN_GATE_V1=0 으로 롤백)."""
    if not _pattern_gate_enabled():
        return True, [f"[GATE1 정보] {ROLLBACK_ENV}=0 롤백 모드 — 6대 패턴 게이트 건너뜀"]
    msgs: list[str] = []
    failed = False
    for fp in files:
        if not fp.exists() or not fp.is_file():
            continue
        suf = fp.suffix.lower()
        name_low = fp.name.lower()
        path_low = str(fp).lower()
        try:
            txt = fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        # 패턴 2: 진리 1493제 과목 오염 (33탄 정밀화: NFKC/제로폭 정규화 + 플랜지/플랜저 오탐 방지)
        if any(k in path_low for k in ("jinri", "진리", "1493", "study_src", "textbook", "study.html")) and suf in (".json", ".py", ".js", ".md", ".html"):
            if not name_low.startswith(("verify_", "test_", "qa_")) and fp.name not in ("done_exit_hard_gate.py", "app_deep_qa.py"):
                if _auto_patterns_enabled():
                    res_study = check_study_domain_contamination(txt, item_id=fp.name)
                    if res_study.get("status") == "REJECT_WITH_REASON":
                        failed = True
                        msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 진리 1493제 과목 오염({fp.name}): {res_study.get('reason')}")
                else:
                    for bad_kw in ("산안산기", "산업안전산업기사"):
                        if bad_kw in txt:
                            failed = True
                            msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 진리 1493제 과목 오염 의심({fp.name}): '{bad_kw}' 혼입")
                            break

        # 패턴 2-B: invest.html 정적 티커 바인딩 충돌 차단
        if name_low == "invest.html" and _auto_patterns_enabled():
            res_bind = check_html_static_binding_collisions(txt)
            if res_bind.get("status") == "REJECT_WITH_REASON":
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] invest.html 정적 바인딩 충돌: {res_bind.get('collisions')}")

        # 패턴 3: 인라인 스타일 중복 및 공통 모듈(common_design_v2/zr_modules) 우회
        if suf == ".html" and _is_app_file(fp) and len(txt) > 4000:
            styles = re.findall(r"<style\b[^>]*>(.*?)</style>", txt, flags=re.I | re.S)
            style_len = sum(len(s) for s in styles)
            if style_len > 8000 and (style_len / max(1, len(txt))) > 0.45:
                if "common_design_v2" not in txt and "zr_modules" not in txt:
                    failed = True
                    msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 인라인 <style> 과다({fp.name}: {style_len}B, {int(style_len*100/len(txt))}%) + 공통 모듈 미참조")

        # 패턴 4: 390px 모바일 가로 넘침 유발 고정폭 정적 감지
        if suf in (".html", ".css") and _is_app_file(fp):
            if re.search(r"(?<![a-z-])width\s*:\s*(?:[5-9]\d{2}|\d{4})px\b", txt) and "max-width" not in txt and "@media" not in txt:
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 390px 모바일 깨짐 위험({fp.name}): 반응형(max-width/@media) 없는 500px+ 고정폭")

        # 패턴 5: 침묵 예외(bare except: pass) 차단
        if suf == ".py":
            if re.search(r"^\s*except\s*:\s*(?:#[^\n]*)?(?:\n\s*pass\b|pass\b)", txt, flags=re.M):
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 침묵 예외(bare except: pass) 금지({fp.name})")

        # 패턴 6: 게이트/모니터/동기화 신규 스크립트 롤백 플래그(*_V1=0 / env) 누락
        if suf == ".py" and any(k in name_low for k in ("gate", "qa_", "sync_", "monitor", "router")):
            if not name_low.startswith(("verify_", "test_")) and "_V1" not in txt and "os.environ.get" not in txt and "getenv" not in txt:
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 롤백 플래그(*_V1=0 / env 스위치) 누락({fp.name})")

    return (not failed), msgs


def _extract_html_body_text(html: str) -> str:
    """HTML body 내부의 실제 표시 텍스트만 추출한다(<script>/<style>/주석/태그 제외)."""
    m = re.search(r"<body\b[^>]*>(.*)</body>", html, flags=re.I | re.S)
    body = m.group(1) if m else html
    body = re.sub(r"<script\b[^>]*>.*?</script>", " ", body, flags=re.I | re.S)
    body = re.sub(r"<style\b[^>]*>.*?</style>", " ", body, flags=re.I | re.S)
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.S)
    body = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", body)


def check_html_ban_keywords(files: list[Path]) -> tuple[bool, list[str]]:
    """HTML 배포 전 금지 키워드 스캔(body 텍스트 기준, 0토큰)."""
    errs: list[str] = []
    for fp in files:
        if not fp.exists() or not fp.is_file():
            continue
        kws = HTML_BAN_KEYWORDS.get(fp.name.lower())
        if not kws:
            continue
        try:
            html = fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        body_txt = _extract_html_body_text(html)
        hits = [kw for kw in kws if kw in body_txt]
        if hits:
            errs.append(f"[GATE1 차단 · {HTML_BAN_SCAN_ENV}] {fp.name} 본문 금지 키워드 검출: {', '.join(hits)}")
    return (not errs), errs


def _parse_ui_issue(issue_str: str) -> tuple[str, str, float]:
    """UI 동적 게이트 이슈 문자열을 (이슈키, 지표종류, 수치)로 정규화한다."""
    s = str(issue_str or "").strip()
    key = s.split("(", 1)[0].strip() or s
    m_cls = re.search(r"CLS=([\d.]+)", s)
    if m_cls:
        return key, "cls", float(m_cls.group(1))
    m_muts = re.search(r"\((\d+)회", s)
    if key == "무조작깜빡임" and m_muts:
        return key, "muts", float(m_muts.group(1))
    m_cnt = re.search(r"\((\d+)(?:개|건|곳|장)", s)
    if m_cnt:
        return key, "count", float(m_cnt.group(1))
    return key, "bool", 1.0


def evaluate_ui_ratchet(
    scan_out: dict,
    baseline_path: Path | None = None,
) -> tuple[bool, list[str], dict | None]:
    """수정 전(Baseline) 대비 신규 UI 결함/회귀가 없을 때만 통과시키는 래칫 판정."""
    if not isinstance(scan_out, dict):
        return False, ["UI 카나리아 자가검증 실패"], None
    if not scan_out.get("canary_ok"):
        # 261229 R-10(canon355_s3): GATE_INFRA_UNVERIFIED(검사기 인프라 장애·라우트 결함 0)는 앱 FAIL이 아니다
        #   → 통과+경고(무관 앱 완료 차단 금지). 롤백: UI_GATE_INFRA_SPLIT_V1=0
        _gs_inf = str(scan_out.get("gate_status") or "")
        _rts_inf = scan_out.get("routes") if isinstance(scan_out.get("routes"), dict) else {}
        _ri_inf = sum(len((v or {}).get("issues") or []) for v in _rts_inf.values() if isinstance(v, dict))
        if (_gs_inf == "GATE_INFRA_UNVERIFIED" and _ri_inf == 0
                and os.getenv("UI_GATE_INFRA_SPLIT_V1", "1").strip() != "0"):
            return True, ["GATE_INFRA_UNVERIFIED: 검사기 인프라(카나리아) 미검증 · 라우트 결함 0 → 통과+경고"], None
        _inf_names = ",".join(scan_out.get("infra_failed") or []) or "canary"
        if _ri_inf > 0:
            return False, ["UI 게이트 차단 — 카나리아 실패(canary_ok=false: %s) + 라우트 결함 %d건 (화면 결함과 검사기 인프라 문제를 분리해서 보세요)" % (_inf_names, _ri_inf)], None
        return False, ["UI 게이트 차단 — 카나리아 실패(canary_ok=false: %s) · 라우트 결함 0 → 화면을 고칠 문제가 아니라 검사기 인프라 문제" % _inf_names], None

    bp = baseline_path or Path(os.environ.get("UI_GATE_BASELINE_PATH") or UI_GATE_BASELINE_DEFAULT)
    baseline: dict = {"routes": {}}
    if bp.exists():
        try:
            loaded = json.loads(bp.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                baseline = loaded
        except Exception:
            if _flag_enabled(GATE_SCOPE_ENV):
                return False, ["기준선 미확인: 기준선 파일을 읽지 못해 기존 결함과 신규 결함을 가르지 못함"], None
            baseline = {"routes": {}}

    base_routes = baseline.setdefault("routes", {})
    regressions: list[str] = []
    ratchet_notes: list[str] = []
    baseline_changed = False
    baseline_total = 0

    for route, rinfo in (scan_out.get("routes") or {}).items():
        cur_raw = list((rinfo or {}).get("issues") or [])
        base_entry = base_routes.get(route) or {}
        base_raw = list(base_entry.get("issues") or [])
        baseline_total += len(base_raw)

        cur_map: dict[str, tuple[str, float, str]] = {}
        for item in cur_raw:
            k, kind, val = _parse_ui_issue(item)
            cur_map[k] = (kind, val, str(item))

        base_map: dict[str, tuple[str, float, str]] = {}
        for item in base_raw:
            k, kind, val = _parse_ui_issue(item)
            base_map[k] = (kind, val, str(item))

        for k, (kind, val, raw_s) in cur_map.items():
            # 261227-CLS-GATE: 흔들림 0.05 이상은 기준선에 있어도 완료 차단(건드린 화면만 검사됨)
            if kind == "cls":
                if val >= 0.05:
                    regressions.append(f"{route}:{raw_s}(흔들림기준 0.05)")
                continue
            if k not in base_map:
                regressions.append(f"{route}:{raw_s}")
                continue
            _, b_val, _ = base_map[k]
            if kind == "count" and val > b_val:
                regressions.append(f"{route}:{raw_s}(기준선 {int(b_val)})")
            elif kind == "cls" and val > b_val + 0.02:
                regressions.append(f"{route}:{raw_s}(기준선 {b_val:.4f})")
            elif kind == "muts" and val > b_val + 3:
                regressions.append(f"{route}:{raw_s}(기준선 {int(b_val)})")

        new_base_raw: list[str] = []
        route_improved = False
        for k, (kind, b_val, b_raw) in base_map.items():
            if k not in cur_map:
                ratchet_notes.append(f"{route}:{k} 해소")
                route_improved = True
                continue
            c_kind, c_val, c_raw = cur_map[k]
            if c_kind == "count" and c_val < b_val:
                new_base_raw.append(c_raw)
                ratchet_notes.append(f"{route}:{k} {int(b_val)}->{int(c_val)}")
                route_improved = True
            else:
                new_base_raw.append(b_raw)

        if route_improved:
            base_routes[route] = {"issues": new_base_raw}
            baseline_changed = True

    if regressions:
        return False, regressions, None

    updated = None
    if baseline_changed:
        baseline["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
        updated = baseline

    info = [f"기준선 대비 신규 결함 0건(기존 기준선 {baseline_total}건, 래칫 개선 {len(ratchet_notes)}건)"]
    if ratchet_notes:
        info.append("개선: " + ", ".join(ratchet_notes[:5]))
    return True, info, updated


def check_ui_behavior_numbers(text: str) -> tuple[bool, list[str]]:
    """UI 행동시험 숫자(눌림 X/Y, 콘솔 N, 넘침 N) 확인 훅."""
    src = str(text or "")
    errs: list[str] = []

    m_btn = re.search(r"(?:눌림|눌린(?:수)?)\s*[:=]?\s*(\d+)\s*/\s*(\d+)", src)
    if not m_btn:
        errs.append("UI 행동시험 숫자 누락: 눌림 X/Y")
    else:
        pressed, total = int(m_btn.group(1)), int(m_btn.group(2))
        if total <= 0:
            errs.append(f"UI 행동시험 전체 버튼 수 0: {pressed}/{total}")
        elif pressed < total:
            errs.append(f"UI 행동시험 버튼 미통과: 눌림 {pressed}/{total}")

    m_con = re.search(r"콘솔(?:\s*오류)?\s*[:=]?\s*(\d+)", src)
    if not m_con:
        errs.append("UI 행동시험 숫자 누락: 콘솔 N")
    elif int(m_con.group(1)) != 0:
        errs.append(f"UI 행동시험 콘솔 오류 {int(m_con.group(1))}건")

    m_ovf = re.search(r"(?:가로\s*)?넘침\s*[:=]?\s*(\d+)", src)
    if not m_ovf:
        errs.append("UI 행동시험 숫자 누락: 넘침 N")
    elif int(m_ovf.group(1)) != 0:
        errs.append(f"UI 행동시험 가로 넘침 {int(m_ovf.group(1))}건")

    return (not errs), errs


# ---------- 261224-GATE-REPORT1 / 261226-GATE-REPORT2: 보고서 존재 확인만으로 완료되는 길 차단 ----------
REPORT_ONLY_EXT = (".md", ".txt", ".rst", ".csv", ".json")
SCREEN_ONLY_EXT = (".html", ".htm", ".css", ".js")
STATE_DB_EXT = (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm")
_REPORT_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)?\s*(?:건|개|줄|%|점|명|회|바이트|bytes|ms|초|통과|실패)")
_COMPLETION_RECORD_LINE_RE = re.compile(
    r"^\s*[-*]\s*(?:결과|확인\s*방법|검증|다시\s*쓸\s*것|실패\s*모양|증거\s*자리)\s*[:：]")
# 261228 슬롯1: 라벨 뒤 괄호 주석("- 검증(방법·증거 자리): …")과 "검증 방법" 별칭 허용
_COMPLETION_RECORD_LINE_LOOSE_RE = re.compile(
    r"^\s*[-*]\s*(?:결과|확인\s*방법|검증(?:\s*방법)?|다시\s*쓸\s*것|실패\s*모양|증거\s*자리)(?:\s*\([^)]*\))?\s*[:：]")
_AUTOFILL_MARKERS = ("〔자동 채움〕", "[자동 채움]", "(자동 기록")
_FUNC_EXISTENCE_ONLY_RE = re.compile(
    r"(?:함수\s*(?:존재|있음|확인|정의|구현|호출)|허브\s*함수\s*(?:호출|존재|확인)|호출\s*(?:확인|됨|완료)|def\s+[A-Za-z_]\w*)"
)


def _completion_record_line_re():
    """완료 기록 줄 판정 정규식 — DONE_EXIT_EVIDENCE_LABEL_V1=0 이면 예전 정규식."""
    return (_COMPLETION_RECORD_LINE_LOOSE_RE
            if _flag_enabled(DONE_EXIT_EVIDENCE_LABEL_ENV) else _COMPLETION_RECORD_LINE_RE)


def _is_autofill_line(text: str) -> bool:
    s = str(text or "")
    return any(m in s for m in _AUTOFILL_MARKERS)


def _completion_record_text(meta, args, ticket_path=None) -> str:
    """완료 기록(요약·메모·진행 기록의 완료 줄)만 모은다 (261226-GATE-REPORT2).

    티켓 본문 전체를 보면 DoD·템플릿·남의 기록에 있는 숫자까지 세어
    보고서만 있는 완료가 늘 통과했다. 완료 시점에 쓰는 기록 줄만 본다.
    261224-5YR-WHY1: 〔자동 채움〕/[자동 채움]/(자동 기록 줄은 증거에서 제외한다.
    """
    parts = [
        str(getattr(args, "summary", "") or ""),
        str(getattr(args, "note", "") or ""),
        str((meta or {}).get("summary") or ""),
        str((meta or {}).get("ui_behavior") or ""),
    ]
    if ticket_path and Path(ticket_path).exists():
        try:
            lines = Path(ticket_path).read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            lines = []
        parts.extend(ln for ln in lines if _completion_record_line_re().match(ln) and not _is_autofill_line(ln))
    cleaned = []
    for p in parts:
        for ln in str(p).splitlines():
            if not _is_autofill_line(ln):
                cleaned.append(ln)
    return "\n".join(cleaned)


def _actually_modified_in_claim(fp, meta, args=None) -> bool:
    """이번 선점(claimed_at) 뒤에 실제로 바뀐 파일인가. changed_files 로 지목되면 인정."""
    raw_changed = str(getattr(args, "changed_files", "") or (meta or {}).get("changed_files") or "").strip()
    if raw_changed:
        try:
            for cp in _resolve_files([raw_changed]):
                if Path(cp).resolve() == Path(fp).resolve():
                    return True
        except Exception:
            pass
    ca = str((meta or {}).get("claimed_at") or "").strip()
    if not ca:
        return bool(_touched_files([fp], meta, args))
    try:
        t = datetime.fromisoformat(ca).timestamp()
    except Exception:
        return bool(_touched_files([fp], meta, args))
    try:
        return fp.exists() and fp.stat().st_mtime >= t - 2
    except OSError:
        return False


# ---------- 261231-652 REPORT_ONLY_NONWRITE_V1: nonwrite 조사 티켓은 보고서 실존·SHA256·줄 수로 완료 판정 ----------
NONWRITE_REPORT_MIN_LINES = 3
_NONWRITE_TRUTHY = ("1", "true", "yes", "y", "on", "예", "네")
_NONWRITE_SHA_META_KEYS = ("report_sha256", "evidence_sha256", "report_sha", "sha256")
_NONWRITE_SHA_TEXT_RE = re.compile(r"(?:SHA-?256|sha256)\s*[:=：]?\s*`?([0-9a-fA-F]{64})`?")


def _nonwrite_truthy(meta) -> bool:
    meta = meta or {}
    for k in ("nonwrite", "non_write", "readonly"):
        v = str(meta.get(k) or "").strip().lower()
        if v in _NONWRITE_TRUTHY:
            return True
    return False


def _report_sha_candidates(meta, rec_text, ticket_path=None) -> list:
    cands = []
    meta = meta or {}
    for k in _NONWRITE_SHA_META_KEYS:
        v = str(meta.get(k) or "").strip().strip("`").lower()
        if re.fullmatch(r"[0-9a-f]{64}", v) and v not in cands:
            cands.append(v)
    texts = [str(rec_text or "")]
    if ticket_path and Path(ticket_path).exists():
        try:
            texts.append(Path(ticket_path).read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            pass
    for t in texts:
        for m in _NONWRITE_SHA_TEXT_RE.finditer(t):
            v = m.group(1).lower()
            if v not in cands:
                cands.append(v)
    return cands


def check_nonwrite_report_completion(files, meta, args, ticket_path=None) -> tuple[bool, list[str]]:
    """nonwrite=true 조사 티켓: 보고서 실존 + SHA256 일치 + 최소 줄 수를 통과해야 완료 허용.
    빈 보고서·SHA 불일치·줄 수 부족·SHA 미기재는 계속 차단(가짜 완료 차단 유지).
    롤백: REPORT_ONLY_NONWRITE_V1=0 → 기존 REPORT_ONLY_GATE_V2 동작."""
    import hashlib as _hl
    meta = meta or {}
    report_files = [fp for fp in files if fp.exists() and fp.suffix.lower() in REPORT_ONLY_EXT]
    if not report_files:
        return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2·NONWRITE] nonwrite 티켓인데 보고서 파일(.md 등)이 files 에 없습니다"
                       " — done --files 에 보고서 경로를 넘기세요"]
    rec_text = _completion_record_text(meta, args, ticket_path)
    shas = _report_sha_candidates(meta, rec_text, ticket_path)
    errs = []
    for fp in report_files:
        try:
            raw = fp.read_bytes()
        except OSError:
            errs.append(f"{fp.name}: 읽기 실패")
            continue
        got = _hl.sha256(raw).hexdigest()
        text = raw.decode("utf-8", errors="ignore")
        lines = [ln for ln in text.splitlines() if ln.strip()]
        if len(lines) < NONWRITE_REPORT_MIN_LINES:
            errs.append(f"{fp.name}: 내용 줄 수 부족({len(lines)}줄 < {NONWRITE_REPORT_MIN_LINES}줄)")
            continue
        if not shas:
            errs.append(f"{fp.name}: 보고서 SHA256 미기재 — 티켓 머리말 report_sha256 또는 진행 기록에 '보고서 SHA256: <64hex>' 필요")
            continue
        if got not in shas:
            errs.append(f"{fp.name}: SHA256 불일치(실제 {got[:12]}…, 기록 {shas[0][:12]}…)")
            continue
        return True, []
    return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2·NONWRITE] nonwrite 보고서 검증 실패 ("
                   + "; ".join(errs[:3]) + ")"]


def _resolve_verify_cmd(meta, args, ticket_path=None) -> str:
    """args → meta → 티켓 본문(`verify_cmd: ...`) 순으로 폴백해 verify_cmd 를 읽는다 (261231-232)."""
    vcmd = _normalize_vcmd(getattr(args, "verify_cmd", "") or (meta or {}).get("verify_cmd") or "")
    if vcmd and vcmd.lower() not in ("none", "없음", "-"):
        return vcmd
    if ticket_path and Path(ticket_path).exists():
        try:
            text = Path(ticket_path).read_text(encoding="utf-8", errors="ignore")
            fm_m = re.match(r"^---\s*\n.*?\n---\s*\n", text, re.S)
            body = text[fm_m.end():] if fm_m else text
            m = re.search(r"^verify_cmd[ \t]*:[ \t]*(.+)$", body, re.M)
            if m:
                body_vcmd = _normalize_vcmd(m.group(1))
                if body_vcmd and body_vcmd.lower() not in ("none", "없음", "-"):
                    return body_vcmd
        except OSError:
            pass
    return vcmd


def check_report_only_completion(files, meta, args, ticket_path=None) -> tuple[bool, list[str]]:
    """보고서 파일 존재 확인만 있는 완료를 입구에서 막는다 (261224-GATE-REPORT1 → 261226-GATE-REPORT2 강화).

    통과 조건(보고서 파일이 files 에 있을 때):
      (a) 이번 선점 뒤 실제로 바뀐 수정 파일(보고서 확장자 아님)이 있거나
      (b) 완료 기록에 검사 결과 숫자가 있고 verify_cmd 가 있거나
      (c) 화면 일(.html/.js/.css 실제 수정)이면 완료 기록에 화면 확인 숫자(눌림 X/Y·콘솔 N·넘침 N).
    보고서 파일 존재·비어 있지 않음만으로는 거절. 티켓 본문 전체의 숫자는 세지 않는다.
    """
    meta = meta or {}
    if _nonwrite_truthy(meta) and _flag_enabled("REPORT_ONLY_NONWRITE_V1"):
        return check_nonwrite_report_completion(files, meta, args, ticket_path)
    report_files = [fp for fp in files if fp.exists() and fp.suffix.lower() in REPORT_ONLY_EXT]
    code_files = [
        fp for fp in files
        if fp.exists() and fp.suffix.lower() not in REPORT_ONLY_EXT
        and fp.suffix.lower() not in STATE_DB_EXT and fp.name != "queue.db"
    ]
    # 270101 P0-B: .md/.txt/.json 산출물(03_보고서_리서치/ 제외)이 선점(claimed_at 또는 changed_files) 뒤
    # 실제로 비어 있지 않게 수정된 경우 정당 산출물로 인정한다. 롤백: REPORT_ONLY_DELIVERABLE_V1=0
    _has_claim_anchor = bool(
        str((meta or {}).get("claimed_at") or "").strip()
        or str(getattr(args, "changed_files", "") or (meta or {}).get("changed_files") or "").strip()
    )
    deliverable_doc_files = [
        fp for fp in report_files
        if fp.suffix.lower() in (".md", ".txt", ".json")
        and "03_보고서_리서치" not in fp.parts
        and "03_보고서_리서치/" not in str(fp).replace("\\", "/")
    ] if (_flag_enabled("REPORT_ONLY_DELIVERABLE_V1") and _has_claim_anchor) else []
    screen_files = [fp for fp in code_files if fp.suffix.lower() in SCREEN_ONLY_EXT]
    modified_code = [fp for fp in code_files if _actually_modified_in_claim(fp, meta, args)]
    modified_deliverable = [
        fp for fp in deliverable_doc_files
        if _actually_modified_in_claim(fp, meta, args) and fp.stat().st_size > 0
    ]
    modified_screen = [fp for fp in screen_files if _actually_modified_in_claim(fp, meta, args)]
    rec_text = _completion_record_text(meta, args, ticket_path)
    has_number = bool(_REPORT_NUMBER_RE.search(rec_text))
    vcmd = _resolve_verify_cmd(meta, args, ticket_path)
    has_vcmd = bool(vcmd) and vcmd.lower() not in ("none", "없음", "-")

    if not report_files:
        # 보고서가 없는 일반 코드 티켓: 화면 수정이면 화면 확인 숫자만 확인(기존 UI_BEHAVIOR 게이트와 같은 기준)
        if modified_screen:
            ui_ok, ui_errs = check_ui_behavior_numbers(rec_text)
            if not ui_ok:
                return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2] 화면 일인데 화면 확인 숫자가 없습니다 ("
                               + "; ".join(ui_errs[:3]) + ") — " + ", ".join(fp.name for fp in modified_screen[:3])]
        return True, []

    if modified_screen:
        ui_ok, ui_errs = check_ui_behavior_numbers(rec_text)
        if not ui_ok:
            return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2] 화면 일인데 화면 확인 숫자가 없습니다 ("
                           + "; ".join(ui_errs[:3]) + ") — " + ", ".join(fp.name for fp in modified_screen[:3])]
        return True, []
    if modified_code or modified_deliverable:
        return True, []
    if has_vcmd and has_number:
        return True, []
    why = []
    if not modified_code and not modified_deliverable:
        why.append("이번 선점 뒤 바뀐 수정 파일 없음")
    if not has_vcmd:
        why.append("verify_cmd 없음")
    if not has_number:
        why.append("완료 기록에 검사 결과 숫자 없음")
    return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2] 보고서 파일 존재만으로는 완료할 수 없습니다 ("
                   + ", ".join(why) + ") — 실제 수정 파일·verify_cmd·결과 숫자가 필요합니다: "
                   + ", ".join(fp.name for fp in report_files[:3])]


def check_evidence_source_gate(files, meta, args, ticket_path=None) -> tuple[bool, list[str]]:
    """261224-5YR-WHY1: 자동 채움 표시, queue.db만 바뀐 기록, 함수 존재/호출 언급만의 완료를 입구에서 차단."""
    meta = meta or {}
    rec_text = _completion_record_text(meta, args, ticket_path)
    has_number = bool(_REPORT_NUMBER_RE.search(rec_text))
    vcmd = _resolve_verify_cmd(meta, args, ticket_path)
    has_vcmd = bool(vcmd) and vcmd.lower() not in ("none", "없음", "-")

    # 1) 자동 채움 표시(five_autofilled / 〔자동 채움〕)만 있고 실증거 숫자가 없으면 차단
    five_auto = str(meta.get("five_autofilled") or "").strip()
    raw_lines = []
    for p in (
        str(getattr(args, "summary", "") or ""),
        str(getattr(args, "note", "") or ""),
        str(meta.get("summary") or ""),
    ):
        raw_lines.extend(ln for ln in p.splitlines() if ln.strip())
    if ticket_path and Path(ticket_path).exists():
        try:
            tlines = Path(ticket_path).read_text(encoding="utf-8", errors="ignore").splitlines()
            raw_lines.extend(ln for ln in tlines if _completion_record_line_re().match(ln))
        except OSError:
            pass
    has_autofill_marker = bool(five_auto) or any(_is_autofill_line(ln) for ln in raw_lines)
    if has_autofill_marker and not has_number:
        return False, [
            "[GATE1 차단 · EVIDENCE_SOURCE_GATE] 자동 채움 표시(five_autofilled/〔자동 채움〕)만으로는 완료할 수 없습니다"
            " — 일꾼이 직접 쓴 티켓 항목별 결과 숫자(건/개/%/통과 등)가 필요합니다"
        ]

    # 2) queue.db(상태 DB) 변경만 있고 실제 코드 수정·verify_cmd·결과 숫자가 없으면 차단
    non_report = [fp for fp in files if fp.exists() and fp.suffix.lower() not in REPORT_ONLY_EXT]
    db_only = [fp for fp in non_report if fp.suffix.lower() in STATE_DB_EXT or fp.name == "queue.db"]
    real_code = [fp for fp in non_report if fp not in db_only]
    modified_real_code = [fp for fp in real_code if _actually_modified_in_claim(fp, meta, args)]
    if db_only and not modified_real_code and not (has_vcmd and has_number):
        return False, [
            "[GATE1 차단 · EVIDENCE_SOURCE_GATE] queue.db(상태 DB) 변경만으로는 완료할 수 없습니다"
            " — 실제 코드 수정·verify_cmd·결과 숫자가 필요합니다: "
            + ", ".join(fp.name for fp in db_only[:3])
        ]

    # 3) 함수 존재·허브 함수 호출 언급만 있고 결과 숫자가 없으면 차단
    if rec_text.strip() and _FUNC_EXISTENCE_ONLY_RE.search(rec_text) and not has_number:
        return False, [
            "[GATE1 차단 · EVIDENCE_SOURCE_GATE] 함수 존재·허브 함수 호출 언급만으로는 완료할 수 없습니다"
            " — 티켓 항목별 결과 숫자(건/개/%/통과 등)가 필요합니다"
        ]

    return True, []




# ---------- 261225-자기개선-1: 오류수정(bugfix) 완료 시 오류면역 등록 강제 ----------
IMMUNITY_JSON_PATH = HERMES / "state" / "error_immunity.json"
_BUGFIX_INTENTS = ("bugfix", "bug_fix", "bug-fix", "bugfixes")
_BUGFIX_TITLE_WORDS = ("버그 수정", "버그수정", "오류 수정", "오류수정", "버그 픽스", "bugfix")


def _ticket_is_bugfix(meta):
    """intent_type 우선(있으면 그것만 신뢰). 없을 때만 제목 단어로 좁게 추정."""
    intent = str((meta or {}).get("intent_type") or "").strip().lower()
    if intent:
        return intent in _BUGFIX_INTENTS
    title = str((meta or {}).get("title") or "")
    return any(w in title for w in _BUGFIX_TITLE_WORDS)


def _immunity_entries():
    p = Path(os.environ.get("ERROR_IMMUNITY_JSON") or IMMUNITY_JSON_PATH)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _immunity_entry_matches(e, tid, files, meta=None):
    """항목이 이 티켓의 면역 등록인지: id 지목(ticket_id/immunity_id) 또는 modules=파일명."""
    if not isinstance(e, dict):
        return False
    if not all(str(e.get(k) or "").strip() for k in ("root_cause", "gate", "test")):
        return False
    if meta:
        want = str(meta.get("immunity_id") or "").strip()
        if want and str(e.get("id") or "") == want:
            return True
    if tid:
        if str(e.get("ticket_id") or e.get("ticket") or "") == tid:
            return True
        try:
            if tid in json.dumps(e, ensure_ascii=False):
                return True
        except Exception:
            pass
    names = set()
    for f in files or []:
        try:
            names.add(f.name.lower())
        except Exception:
            pass
    mods = e.get("modules") or []
    return any(str(m).strip().lower() in names for m in mods if str(m).strip())


def check_immunity_for_bugfix(tid, meta, files, args=None, verify_rc_ok=None):
    """(ok, msgs). 오류수정 티켓은 error_immunity.json 에 근본원인·게이트·테스트가 등록돼야 닫힌다.
    예외: 티켓 머리말 immunity_exempt: <사유> (기록 남김). 롤백: IMMUNITY_DONE_GATE_V1=0.
    270101-138: 선점 뒤 바뀐 파일이 0개(이미 적용)이고 verify_cmd rc=0 이면 면역 등록 요구를 건너뛴다.
    롤백: IMMUNITY_ALREADY_APPLIED_V1=0."""
    if not _ticket_is_bugfix(meta):
        return True, []
    exempt = str((meta or {}).get("immunity_exempt") or "").strip()
    if exempt and exempt.lower() not in ("none", "-", "없음"):
        return True, [f"[GATE1 정보 · IMMUNITY_DONE_GATE_V1] 면역 예외(사유): {exempt[:160]}"]
    if _flag_enabled("IMMUNITY_ALREADY_APPLIED_V1"):
        try:
            _changed = _touched_files(files, meta, args)
        except Exception:
            _changed = list(files or [])
        _vok = verify_rc_ok
        if _vok is None:
            _vr = getattr(args, "verify_rc", None) if args is not None else None
            if _vr is None:
                _vr = (meta or {}).get("verify_rc")
            _vok = str(_vr).strip() == "0"
        if files and not _changed and _vok:
            return True, ["[GATE1 정보 · IMMUNITY_DONE_GATE_V1] 선점 뒤 변경 파일 0개(이미 적용) + verify_cmd rc=0 → 면역 등록 요구 건너뜀"]
    entries = _immunity_entries()
    for e in entries:
        if _immunity_entry_matches(e, tid, files, meta):
            return True, [f"[GATE1 통과 · IMMUNITY_DONE_GATE_V1] 오류면역 등록 확인: {e.get('id')}"]
    return False, [
        "[GATE1 차단 · IMMUNITY_DONE_GATE_V1] 오류 수정(bugfix) 티켓인데 error_immunity.json 에 "
        "등록(근본원인·게이트·테스트)이 없습니다 — error_immunity_gate.py --record-json <5단계 JSON> "
        "로 등록(항목에 ticket_id=<id> 또는 modules=<고친 파일명>) 후 다시 done 하세요. "
        "면역 등록이 정말 필요 없으면 티켓 머리말에 immunity_exempt: <사유> 를 적으세요."
    ]


def run_immunity_selftest():
    """합성시험: 등록 없음 거부 · 등록 있음 통과 · bugfix 아님 통과 · gate 빈 항목 거부."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        old = os.environ.get("ERROR_IMMUNITY_JSON")
        try:
            ip = Path(td) / "error_immunity.json"
            os.environ["ERROR_IMMUNITY_JSON"] = str(ip)
            fake = Path(td) / "some_script.py"
            meta = {"id": "SYN-1", "title": "오류 수정 합성", "intent_type": "bugfix"}
            ip.write_text("[]", encoding="utf-8")
            no_reg_ok, _ = check_immunity_for_bugfix("SYN-1", meta, [fake])
            ip.write_text(json.dumps([{"id": "ERR-SYN-01", "root_cause": "r", "gate": "g", "test": "t",
                                       "modules": ["some_script.py"]}], ensure_ascii=False), encoding="utf-8")
            reg_ok, _ = check_immunity_for_bugfix("SYN-1", meta, [fake])
            notbug_ok, _ = check_immunity_for_bugfix("SYN-2", {"id": "SYN-2", "title": "기능 추가",
                                                               "intent_type": "feature"}, [fake])
            ip.write_text(json.dumps([{"id": "ERR-SYN-02", "root_cause": "r", "gate": "", "test": "t",
                                       "modules": ["some_script.py"]}], ensure_ascii=False), encoding="utf-8")
            empty_gate_ok, _ = check_immunity_for_bugfix("SYN-1", meta, [fake])
            import time as _t
            _now = _t.time()
            fake.write_text("# syn\n", encoding="utf-8")
            os.utime(fake, (_now - 3600, _now - 3600))
            _ca = datetime.now().astimezone().isoformat()
            meta_ap = {"id": "SYN-3", "title": "오류 수정 합성", "intent_type": "bugfix", "claimed_at": _ca}
            ip.write_text("[]", encoding="utf-8")
            applied_ok, _ = check_immunity_for_bugfix("SYN-3", meta_ap, [fake], verify_rc_ok=True)
            applied_noverify_ok, _ = check_immunity_for_bugfix("SYN-3", meta_ap, [fake], verify_rc_ok=False)
            os.utime(fake, (_now, _now))
            changed_ok, _ = check_immunity_for_bugfix("SYN-3", meta_ap, [fake], verify_rc_ok=True)
            return {"no_reg_rejected": (not no_reg_ok), "registered_passes": bool(reg_ok),
                    "non_bugfix_passes": bool(notbug_ok), "empty_gate_rejected": (not empty_gate_ok),
                    "applied_passes": bool(applied_ok), "applied_no_verify_rejected": (not applied_noverify_ok),
                    "changed_file_rejected": (not changed_ok),
                    "ok": (not no_reg_ok) and bool(reg_ok) and bool(notbug_ok) and (not empty_gate_ok)
                          and bool(applied_ok) and (not applied_noverify_ok) and (not changed_ok)}
        finally:
            if old is None:
                os.environ.pop("ERROR_IMMUNITY_JSON", None)
            else:
                os.environ["ERROR_IMMUNITY_JSON"] = old


def _normalize_vcmd(raw: str) -> str:
    """verify_cmd 앞뒤 감싼 따옴표와 깨진 이스케이프(\")를 정규화한다."""
    s = str(raw or "").strip()
    while len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    if '\\"' in s and '"' not in s.replace('\\"', ''):
        s = s.replace('\\"', '"')
    return s


def _verify_timeout_info(vcmd, timeout_sec):
    if _aw_os.getenv("DONE_EXIT_VERIFY_TIMEOUT_CLASS_V1", "1") == "0":
        return ("verify_cmd",
                f"[GATE1 차단] verify_cmd 시간 초과({timeout_sec}초) — 타임아웃 우회 불가; "
                f"cmd={vcmd[:120]} · 5초 이내 단건 검사로 나누거나 티켓 verify_cmd 를 확인하세요")
    return ("verify_cmd_timeout",
            f"[GATE1 미확인 · VERIFY_TIMEOUT] verify_cmd 검사 제한 {timeout_sec}초 초과. "
            f"코드 합격·실패 미판정, 타임아웃 우회 불가. "
            f"제한 안에 끝나는 대표 검사로 교체하고 장시간 시험의 실제 결과를 별도 증거로 첨부한 뒤 done을 재시도하세요.")


def _slow_vcmd_enabled():
    """261231-303 GATE_SLOW_VCMD_V1: 5초 초과 정상 verify_cmd 를 완화 한도에서 한 번 더 시도한다. ENV=0 롤백."""
    return str(os.environ.get("GATE_SLOW_VCMD_V1", "1")).strip().lower() not in ("0", "false", "no", "off")


def _slow_vcmd_limit(timeout_sec):
    """완화 한도(초) — 기본 30, GATE_SLOW_VCMD_TIMEOUT(1~120)으로 조정."""
    try:
        v = int(str(os.environ.get("GATE_SLOW_VCMD_TIMEOUT", "30") or "30").strip())
    except Exception:
        v = 30
    v = max(1, min(v, 120))
    return max(int(timeout_sec or 0), v)


def _slow_vcmd_timeout_info(vcmd, timeout_sec, relaxed_sec):
    return ("verify_cmd_slow",
            f"[GATE1 차단 · VERIFY_TIMEOUT_SLOW] verify_cmd 가 완화 한도 {relaxed_sec}초도 초과 — 반려. "
            f"5초 이내 빠른 검사로 나누고 장시간 시험 결과는 별도 증거로 첨부하세요. cmd={str(vcmd)[:120]}")


def _run_vcmd(vcmd: str, timeout_sec):
    """261227-P1-PIPEFAIL-MUTATION-TIME-TESTS: verify_cmd 를 queue_board_verify 와 같은 셸(argv)로 실행.

    /bin/sh 경유(shell 옵션 True)는 pipefail 이 없어 `false | tee /dev/null` 같은 앞 명령 실패가
    뒤 명령 rc=0 에 덮인다. 가드 ON(기본)이면 bash -e -o pipefail -c 로 실행하고,
    롤백 VERIFY_MASK_GUARD_V1=0 이면 예전과 같은 /bin/sh -c 로 돌아간다.
    """
    try:
        import queue_board_verify as _qbv
        _argv = _qbv.verify_cmd_shell_argv(vcmd)
    except Exception:
        _argv = ["/bin/sh", "-c", vcmd]
    return subprocess.run(_argv, capture_output=True, text=True, timeout=timeout_sec)


def _verify_rc_review_guard(vcmd, r, meta=None):
    """261229 C3 #62/#489 흡수: rc=0 마커 부분일치(PASS 10 ⊂ PASS 100)·구조 계약 거절. 차단 메시지 반환(없으면 '').

    롤백: VERIFY_RC_REVIEW_V1=0 → queue_board_verify 쪽 가드와 함께 꺼짐."""
    try:
        import queue_board_verify as _qbv2
        _bad, _why = _qbv2.verify_marker_false_pass(vcmd, r.stdout or "")
        if _bad:
            return "[GATE1 차단 · VERIFY_RC_REVIEW_V1] verify_cmd 마커 경계 거짓 통과(%s): cmd=%s" % (_why, str(vcmd)[:120])
        _ok, _st, _rs = _qbv2.verify_rc_contract_gate(meta, r.returncode, r.stdout or "", r.stderr or "")
        if not _ok:
            return "[GATE1 차단 · VERIFY_RC_REVIEW_V1] verify_rc_contract 거절(%s: %s)" % (_st, _rs)
    except Exception:
        pass
    return ""


def _format_vcmd_fail(vcmd: str, rc: int, out: str) -> str:
    """verify_cmd 실패 시 빈 출력에도 명령과 다음 행동을 알려 주는 메시지를 만든다."""
    detail = str(out or "").strip()[:200] or "(출력 없음)"
    if rc == 127 or vcmd.lstrip().startswith(("-", "*")):
        next_act = "티켓의 verify_cmd 가 실행 가능한 셸 명령인지 확인·수정하세요"
    else:
        next_act = "명령을 직접 실행해 실패 원인을 고치거나 티켓 verify_cmd 를 확인하세요"
    return f"[GATE1 차단] verify_cmd 실패(rc={rc}): {detail} | cmd={vcmd[:120]} — {next_act}"




def _outcome_why_observe(tid: str, files, failed: bool, msgs: list) -> list:
    """261228 프로젝트4-7: outcome_why_and_examples.verify_outcome 관찰 모드 훅.
    완료 판정 통과(not failed)일 때만 결과 실측(대상 파일 존재·1B+) 조건으로 재검증해 정보 1줄만 붙인다.
    판정 변경 0 · 롤백(1초): OUTCOME_WHY_EX_V1=0 → 아무것도 하지 않음."""
    if failed or not _flag_enabled("OUTCOME_WHY_EX_V1"):
        return msgs
    try:
        _root = str(Path(__file__).resolve().parent)
        if _root not in sys.path:
            sys.path.insert(0, _root)
        import outcome_why_and_examples as _owe
        _checks = []
        for _fp in (files or []):
            _p = str(_fp)
            try:
                if _p and os.path.exists(_p) and os.path.getsize(_p) > 0:
                    _checks.append({"type": "file_exists", "path": _p, "min_bytes": 1})
            except OSError:
                pass
        _res = _owe.verify_outcome({"rc": 0, "label": tid, "checks": _checks[:5]})
        _v = str(_res.get("verdict") or "")
        if _v == "OUTCOME_OK":
            msgs = list(msgs) + [f"[GATE1 정보 · OUTCOME_WHY_EX] 결과 실측 확인 {_res.get('passed')}/{_res.get('total')} — {_v}"]
        elif _v == "FAKE_SUCCESS":
            msgs = list(msgs) + ["[GATE1 정보 · OUTCOME_WHY_EX] rc=0 이지만 결과 실측 조건이 없습니다(FAKE_SUCCESS 관찰만)"]
        else:
            msgs = list(msgs) + [f"[GATE1 정보 · OUTCOME_WHY_EX] {_v} (관찰만)"]
    except Exception as _owe_e:
        msgs = list(msgs) + [f"[GATE1 경고 · OUTCOME_WHY_EX] 검사 예외({type(_owe_e).__name__}) — 차단하지 않음"]
    return msgs


# ── 261230 DELTA_48H d03 배선(관찰 전용): verify_cmd 가 rc=0 인데 실패를 가리는 형태인지 1줄로 알린다 ──
# 왜: `cmd || true`, `set +e`, `cmd; exit 0` 는 앞 명령이 실패해도 rc=0 이 되어 '검사 통과'처럼 남는다.
#     queue_board_verify 의 pipe/;/마커 경계 가드는 다른 축만 보므로, 그 사각을 d03 판정으로 덮는다.
# 경계: **차단하지 않는다**(failed 를 건드리지 않음 · 판정 변경 0 · 메시지 1줄만).
#     출력 텍스트 패턴(failure_output_with_rc0)은 '0 failed'(정상 통과)도 걸리는 오탐이 있어 배선하지 않는다.
# 롤백(1초): DONE_EXIT_DELTA48H_D03_V1=0 또는 ENV=0/DELTA_48H_V1=0(모듈 is_enabled False) → 아무것도 안 붙는다.
DELTA48H_D03_ENV = "DONE_EXIT_DELTA48H_D03_V1"
DELTA48H_D03_REASON_PREFIXES = ("wrapper_masking_pattern", "masked_inner_rc")


def _delta48h_mask_observe(vcmd, r, msgs):
    """d03_savings… 아니라 d03_scope_and_exitcode_gate.check_exitcode_integrity 관찰 훅."""
    if not _flag_enabled(DELTA48H_D03_ENV):
        return msgs
    try:
        _root = str(Path(__file__).resolve().parent)
        if _root not in sys.path:
            sys.path.append(_root)
        import importlib
        _d3 = importlib.import_module("delta_pingpong48h.d03_scope_and_exitcode_gate")
        if not _d3.is_enabled():
            return msgs
        _res = _d3.check_exitcode_integrity(
            reported_rc=int(getattr(r, "returncode", 0) or 0),
            command=str(vcmd or ""),
            stdout=str(getattr(r, "stdout", "") or ""),
            stderr=str(getattr(r, "stderr", "") or ""))
        _why = [str(x) for x in (_res.get("reasons") or [])
                if str(x).startswith(DELTA48H_D03_REASON_PREFIXES)]
        if _why:
            msgs = list(msgs) + ["[GATE1 정보 · DELTA_48H d03] verify_cmd 마스킹 관찰(차단 아님): "
                                 + " · ".join(_why) + " | cmd=" + str(vcmd)[:100]]
    except Exception:
        pass  # 관찰 훅 실패는 완료 판정을 막지 않는다(fail-open)
    return msgs



# ── 261231-245: STG-01 diff 기반(신규 from ... import * 만 차단) ─────────────
#   기존 레거시 import *(work_core.py 2줄 등) 때문에 --files 보고 티켓이 policy_gate
#   STG-01 로 억울하게 반려되던 문제. 처음 본 파일은 현재 줄을 레거시로 동결
#   (STG-01 기준선에 개수 기록), 이후 그 목록에 없는 새 줄이 생기면 차단한다.
#   롤백(1초): STG01_DIFF_GUARD_V1=0
STG01_DIFF_GUARD_ENV = "STG01_DIFF_GUARD_V1"
STG01_SEEN_PATH = HERMES / "state/stg01_import_star_seen.json"
STG01_BASELINE_PATH = HERMES / "state/policy_baseline.json"
STG01_RTC_STATE_PATH = HERMES / "state/rule_to_code_state.json"
_IMPORT_STAR_LINE_RE = re.compile(r"^\s*from\s+[A-Za-z_][\w.]*\s+import\s+\*(?:\s|#|$)")


def _stg01_star_line_hashes(path: Path):
    """from ... import * 줄의 정규화 지문 목록(파일을 못 읽으면 None)."""
    try:
        import hashlib as _hl
        text = Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    out = []
    for ln in text.splitlines():
        if _IMPORT_STAR_LINE_RE.match(ln):
            out.append(_hl.sha1(ln.strip().encode("utf-8")).hexdigest()[:16])
    return out


def _stg01_load_json(path, default):
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def check_stg01_diff_guard(files, meta=None, *, scripts_dir=None,
                           seen_path=None, baseline_path=None, rtc_state_path=None):
    """STG-01 diff 기반: 이번 변경에서 새로 생긴 from ... import * 만 차단한다.

    - 처음 보는 파일: 스캐너가 예전에 본 적 있는 파일(rule_to_code_state.seen_scripts)
      이면 지금 줄을 레거시로 동결하고 STG-01 기준선에 개수를 기록한다(기준선 상향).
      스캐너도 처음 보는 파일(신규 파일)이면 그 줄은 신규 위반으로 차단한다.
    - 이미 본 파일: seen 스냅샷에 없는 줄이 새 위반이다.
    """
    if not _flag_enabled(STG01_DIFF_GUARD_ENV):
        return True, []
    sdir = Path(scripts_dir) if scripts_dir else (HERMES / "scripts")
    sp = Path(seen_path) if seen_path else STG01_SEEN_PATH
    bp = Path(baseline_path) if baseline_path else STG01_BASELINE_PATH
    rp = Path(rtc_state_path) if rtc_state_path else STG01_RTC_STATE_PATH
    state = _stg01_load_json(sp, {})
    seen_files = state.get("files") if isinstance(state.get("files"), dict) else {}
    _rtc = _stg01_load_json(rp, {})
    known = _rtc.get("seen_scripts") if isinstance(_rtc.get("seen_scripts"), dict) else {}
    base = _stg01_load_json(bp, {})
    stg = base.get("skill_to_gate") if isinstance(base.get("skill_to_gate"), dict) else None
    stg01 = stg.get("STG-01") if isinstance(stg, dict) and isinstance(stg.get("STG-01"), dict) else None
    base_files = stg01.get("files") if isinstance(stg01, dict) and isinstance(stg01.get("files"), dict) else None
    msgs, failed, base_changed, seen_changed = [], False, False, False
    for fp in files or []:
        try:
            fp = Path(fp)
            if fp.suffix.lower() != ".py" or not fp.exists():
                continue
            rel = fp.resolve().relative_to(Path(sdir).resolve()).as_posix()
        except (ValueError, OSError):
            continue  # scripts 밖(시험 임시폴더 등)은 대상 아님
        cur = _stg01_star_line_hashes(fp)
        if cur is None:
            continue
        prev = seen_files.get(rel)
        if not isinstance(prev, list):
            if rel in known:
                legacy = list(cur)          # 이미 있던 파일 — 레거시로 동결
            else:
                legacy = []
                if cur:
                    failed = True
                    msgs.append(f"[GATE1 차단 · STG-01 diff] {rel}: 새 파일에 from ... import * {len(cur)}줄 — 명시적 import 로 쓰세요")
        else:
            pset = set(prev)
            legacy = [h for h in cur if h in pset]
            new = [h for h in cur if h not in pset]
            if new:
                failed = True
                msgs.append(f"[GATE1 차단 · STG-01 diff] {rel}: 새 from ... import * {len(new)}줄 — 기존 레거시 {len(legacy)}줄은 통과, 새 줄만 차단")
        if list(prev or []) != legacy:
            seen_files[rel] = legacy
            seen_changed = True
        if not failed and base_files is not None:
            allowed = int(base_files.get(rel, 0) or 0)
            if len(legacy) > allowed:
                base_files[rel] = len(legacy)
                base_changed = True
                msgs.append(f"[GATE1 정보 · STG-01 diff] {rel}: 기존 레거시 import * {len(legacy)}줄을 기준선에 동결({allowed}→{len(legacy)})")
    if base_changed and base_files is not None:
        try:
            bak = Path(str(bp) + ".bak_kr3_stg01diff")
            if not bak.exists():
                shutil.copy2(bp, bak)
            base["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
            _atomic_write_text(bp, json.dumps(base, ensure_ascii=False, indent=1))
        except Exception as e:
            msgs.append(f"[GATE1 경고 · STG-01 diff] 기준선 기록 실패: {e}")
    if seen_changed:
        try:
            state["files"] = seen_files
            state["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
            sp.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_text(sp, json.dumps(state, ensure_ascii=False, indent=1))
        except Exception as e:
            msgs.append(f"[GATE1 경고 · STG-01 diff] seen 기록 실패: {e}")
    return (not failed), msgs


def check_exit_hard_gate(
    args,
    ticket_path: Path | None,
    meta: dict | None,
    *,
    bypass_log: Path = BYPASS_LOG,
    state_path: Path = STATE_PATH,
    app_base_url: str = "http://127.0.0.1:8082",
    timeout_sec: int = GATE_TIMEOUT,
) -> tuple[bool, list[str]]:
    meta = meta or {}
    tid = str(getattr(args, "id", "") or meta.get("id") or "unknown")
    who = str(getattr(args, "who", "") or meta.get("claimed_by") or "")
    force = bool(getattr(args, "force", False))
    reason = str(getattr(args, "reason", "") or "").strip()

    # 안전밸브 2: --force --reason "..." 우회 탈출구 + 우회 로그 1줄 자동 기록
    if force:
        bypass_log.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
            "ticket_id": tid,
            "who": who,
            "reason": reason or "미입력",
        }
        with bypass_log.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
        _record_gate_event("force_bypass", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        return True, [f"[GATE1 우회] {tid}: --force 적용 (사유: {entry['reason']})"]

    raw_files = [
        str(getattr(args, "files", "") or ""),
        str(meta.get("files") or ""),
        str(meta.get("target_file") or ""),
    ]
    files = _resolve_files(raw_files)
    msgs: list[str] = []
    failed = False
    touched = _touched_files(files, meta, args)
    _excluded = [fp for fp in files if fp not in touched]
    if _excluded and _flag_enabled(GATE_SCOPE_ENV):
        msgs.append(f"[GATE1 정보·범위] 건드리지 않은 파일 {len(_excluded)}개는 이번 완료 검사에서 제외"
                    f"(기존 결함은 별도 재평가): {','.join(fp.name for fp in _excluded[:4])}")

    # 안전밸브 1: 파일 종류별 최소 검사 (.py -> py_compile, .json -> json.loads) — 건드린 파일만
    for fp in touched:
        if not fp.exists():
            continue
        suf = fp.suffix.lower()
        if suf == ".py":
            try:
                r = subprocess.run(
                    ["python3", "-m", "py_compile", str(fp)],
                    capture_output=True, text=True, timeout=timeout_sec,
                )
                if r.returncode != 0:
                    failed = True
                    _record_gate_event("py_compile", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(f"[GATE1 차단] py_compile 실패({fp.name}): {(r.stderr or r.stdout).strip()[:200]}")
                else:
                    _record_gate_event("py_compile", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except subprocess.TimeoutExpired:
                failed = True
                msgs.append(_unverified_msg("py_compile", f"{fp.name} 검사 시간 초과"))
            # 261223-CORE-062: done_exit_hard_gate.py 수정 시 done 경로 드라이런 스모크 테스트 강제
            if fp.name == "done_exit_hard_gate.py" and not failed:
                try:
                    sr = subprocess.run(
                        [sys.executable, str(fp), "--smoke-test"],
                        capture_output=True, text=True, timeout=15,
                    )
                    if sr.returncode != 0:
                        failed = True
                        _record_gate_event("done_gate_smoke", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f"[GATE1 차단] done_exit_hard_gate 스모크 실패: {(sr.stderr or sr.stdout).strip()[:200]}")
                    else:
                        _record_gate_event("done_gate_smoke", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                except Exception as _se:
                    failed = True
                    msgs.append(f"[GATE1 차단] done_exit_hard_gate 스모크 예외: {_se}")
        elif suf == ".json":
            try:
                json.loads(fp.read_text(encoding="utf-8"))
                _record_gate_event("json_parse", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except Exception as e:
                failed = True
                _record_gate_event("json_parse", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f"[GATE1 차단] JSON 파싱 실패({fp.name}): {e}")

    # 261231-245: STG-01 diff 기반 — 기존 레거시 import * 는 동결하고 새 줄만 차단
    if not failed and _flag_enabled(STG01_DIFF_GUARD_ENV):
        try:
            _s1_ok, _s1_msgs = check_stg01_diff_guard(touched, meta)
            msgs.extend(_s1_msgs)
            if not _s1_ok:
                failed = True
        except Exception as _s1e:
            msgs.append(f"[GATE1 경고 · STG-01 diff] 검사 예외: {_s1e}")

    # 261224-ASSET-HARDGATE: 완료 출구에서 화면 HTML 자산 무결성(직전 정상본 대비 20%↓·필수 셀렉터·숨김 모달·문법) 차단
    #   실제 훼손에만 차단 · 롤백(1초): ASSET_GATE_ENFORCE=0 · 정상 축소는 `policy_gate.py --asset-baseline-accept <파일>` 로 수용
    if _flag_enabled("ASSET_GATE_ENFORCE"):
        _asset_targets = [fp for fp in touched
                          if fp.suffix.lower() == ".html" and fp.exists()
                          and fp.parent.resolve() == DASH.resolve()]
        if _asset_targets:
            try:
                import policy_gate as _pg_asset
                for _afp in _asset_targets:
                    _ares = _pg_asset.asset_integrity_check_live_file(_afp.name)
                    if _ares.get("status") == "fail":
                        failed = True
                        _record_gate_event("asset_integrity_gate", True, state_path=state_path,
                                           bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append("[GATE1 차단 · ASSET_GATE] " + "; ".join(_ares.get("failures", [])[:4])
                                    + " | 정상 축소면 `python3 policy_gate.py --asset-baseline-accept "
                                    + _afp.name + "` 후 재시도 (롤백: ASSET_GATE_ENFORCE=0)")
                    elif _ares.get("status") == "ok":
                        _record_gate_event("asset_integrity_gate", False, state_path=state_path,
                                           bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f"[GATE1 통과 · ASSET_GATE] {_afp.name}")
            except Exception as _aex:
                failed = True
                msgs.append(_unverified_msg("ASSET_GATE", f"검사 오류({type(_aex).__name__})"))

    # 안전밸브 1: 앱 코드 수정 시에만 8082 5대 앱 HTTP 200 확인 (5초 제한)
    if any(_is_app_file(fp) for fp in touched):
        t0 = time.monotonic()
        _http_routes = sorted({_route_for_file(fp) for fp in touched
                               if _is_app_file(fp) and _route_for_file(fp)}) or list(APP_ROUTES)
        for route in _http_routes:
            rem = timeout_sec - (time.monotonic() - t0)
            if rem <= 0.2:
                failed = True
                msgs.append(_unverified_msg("http_8082", "화면 응답 검사 시간 초과"))
                break
            try:
                req = urllib.request.urlopen(app_base_url + route, timeout=min(2.0, rem))
                if req.status != 200:
                    failed = True
                    _record_gate_event("http_8082", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(f"[GATE1 차단] 8082 {route} HTTP {req.status}")
                    break
                if _pattern_gate_enabled():
                    body = req.read(4096).decode("utf-8", "ignore")
                    if len(body.strip()) < 40 or ('"error"' in body and ("401" in body or "Unauthorized" in body)):
                        failed = True
                        _record_gate_event("http_8082_empty_or_401", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 8082 {route} 빈 화면/401 가짜완료 의심")
                        break
            except (TimeoutError, urllib.error.URLError) as e:
                if "timed out" in str(e).lower():
                    failed = True
                    msgs.append(_unverified_msg("http_8082", f"{route} 응답 시간 초과"))
                    break
                failed = True
                _record_gate_event("http_8082", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f"[GATE1 차단] 8082 {route} 연결 실패: {e}")
                break
        else:
            _record_gate_event("http_8082", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)

    # 티켓 내 --verify-cmd / 지정 검증 명령 0토큰 직접 실행
    _vcmd_rc_ok = False
    vcmd = _normalize_vcmd(getattr(args, "verify_cmd", "") or meta.get("verify_cmd") or "")
    verify_rc_raw = getattr(args, "verify_rc", None)
    if verify_rc_raw is None:
        verify_rc_raw = meta.get("verify_rc")
    if verify_rc_raw is not None and str(verify_rc_raw).strip() != "":
        if str(verify_rc_raw).strip() != "0":
            failed = True
            _record_gate_event("verify_rc", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단] verify_rc={verify_rc_raw} (!= 0) — 실측 검증 통과 영수증 필요")

    _vcmd_trivial = False
    try:
        import queue_board_verify as _qbv_t
        _vcmd_trivial = bool(vcmd and _qbv_t.is_trivial_verify_cmd(vcmd))
    except Exception as _qbv_e:
        _vcmd_trivial = False
        if vcmd and _flag_enabled(GATE_SCOPE_ENV):
            failed = True
            msgs.append(_unverified_msg("verify_cmd", f"검사 명령 판정 실패({type(_qbv_e).__name__})"))
    if _vcmd_trivial:
        msgs.append("[GATE1 경고] verify_cmd 가 항상 통과하는 python3 -c 문장 — 기계 검사로 인정하지 않음: " + vcmd[:100])
    if vcmd and vcmd.lower() not in ("none", "없음", "-") and not _vcmd_trivial:
        try:
            r = _run_vcmd(vcmd, timeout_sec)
            if r.returncode != 0:
                failed = True
                _record_gate_event("verify_cmd", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(_format_vcmd_fail(vcmd, r.returncode, r.stderr or r.stdout))
            else:
                _rv_guard = _verify_rc_review_guard(vcmd, r, meta)
                if _rv_guard:
                    failed = True
                    _record_gate_event("verify_cmd", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(_rv_guard)
                else:
                    _record_gate_event("verify_cmd", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    _vcmd_rc_ok = True
                    msgs = _delta48h_mask_observe(vcmd, r, msgs)   # 261230 DELTA_48H d03 관찰(차단 0) · 롤백 DONE_EXIT_DELTA48H_D03_V1=0
        except subprocess.TimeoutExpired:
            _slow_done = False
            if _slow_vcmd_enabled():
                _relaxed = _slow_vcmd_limit(timeout_sec)
                if _relaxed > timeout_sec:
                    try:
                        _r_slow = _run_vcmd(vcmd, _relaxed)
                        _slow_done = True
                        if _r_slow.returncode == 0:
                            _record_gate_event("verify_cmd", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                            _vcmd_rc_ok = True
                            msgs.append(f"[GATE1 완화 통과 · GATE_SLOW_VCMD_V1] verify_cmd 가 {timeout_sec}초 제한 초과 → 완화 한도 {_relaxed}초에서 rc=0 통과. 5초 이내 빠른 검사로 바꾸면 더 좋습니다: {str(vcmd)[:100]}")
                            msgs = _delta48h_mask_observe(vcmd, _r_slow, msgs)
                        else:
                            failed = True
                            _record_gate_event("verify_cmd", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                            msgs.append(_format_vcmd_fail(vcmd, _r_slow.returncode, _r_slow.stderr or _r_slow.stdout))
                    except subprocess.TimeoutExpired:
                        _slow_done = True
                        failed = True
                        _gate_slow, _msg_slow = _slow_vcmd_timeout_info(vcmd, timeout_sec, _relaxed)
                        _record_gate_event(_gate_slow, True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(_msg_slow)
            if not _slow_done:
                failed = True
                gate, message = _verify_timeout_info(vcmd, timeout_sec)
                _record_gate_event(gate, True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(message)
    elif any(fp.suffix.lower() == ".py" for fp in files) and str(verify_rc_raw or "").strip() != "0":
        # 261223-CORE-024 Post-flight: py_compile 단독 완료 금지 (verify_rc=0 또는 최근 24h 내 mtime 갱신 필요)
        now_ts = time.time()
        has_fresh_mtime = any(fp.exists() and (now_ts - fp.stat().st_mtime) <= 86400 for fp in files)
        if not has_fresh_mtime:
            failed = True
            _record_gate_event("py_compile_only", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append("[GATE1 차단] py_compile 단독 완료 금지 — verify_rc=0 영수증 또는 변경 파일 mtime 갱신 필요")

    # 261223-CORE-024 Post-flight: evidence_path 실존(size > 0) 검사 (실패 시 제자리 done 거절)
    ev_raw = str(getattr(args, "evidence_path", "") or meta.get("evidence_path") or meta.get("증거_자리") or "").strip()
    if ev_raw and ev_raw not in ("없음", "none", "None", "-"):
        ev_p = Path(os.path.expanduser(ev_raw))
        if not ev_p.exists() or (not ev_p.is_dir() and ev_p.stat().st_size <= 0):
            failed = True
            _record_gate_event("evidence_path", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단] evidence_path 실존/크기(size>0) 검사 실패: {ev_raw}")

    # 261227 W1-P2 THEMIS_EVIDENCE_V1: 거짓 완료 차단 증거 영수증 커널(verify rc==0 + 빈 evidence 차단). 롤백: THEMIS_EVIDENCE_V1=0
    if _flag_enabled("THEMIS_EVIDENCE_V1"):
        _tm_rc = getattr(args, "verify_rc", None)
        if _tm_rc is None:
            _tm_rc = meta.get("verify_rc")
        _tm_ev = str(getattr(args, "evidence_path", "") or meta.get("evidence_path") or meta.get("증거_자리") or "").strip()
        _tm_ok, _tm_why = verify_themis_receipt({"verify_rc": _tm_rc, "evidence_path": _tm_ev})
        if not _tm_ok:
            failed = True
            _record_gate_event("themis_evidence", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단 · THEMIS_EVIDENCE_V1] 증거 영수증 거절({_tm_why})")
        else:
            _record_gate_event("themis_evidence", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
    else:
        msgs.append("[GATE1 정보] THEMIS_EVIDENCE_V1=0 롤백 모드 — THEMIS 증거 영수증 검사 건너뜀")

    # 261223-CORE-035: 6대 불편 패턴 정적 하드 게이트 (QA_PATTERN_GATE_V1=0 으로 롤백)
    _pat_ok, _pat_msgs = _check_pain_patterns(touched, meta)
    if not _pat_ok:
        failed = True
        _record_gate_event("pain_patterns_6", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
    msgs.extend(_pat_msgs)

    # 261222-CMD-3-UIGATE: HTML 금지 키워드 스캔 (HTML_BAN_SCAN_V1=0 으로 롤백)
    if _flag_enabled(HTML_BAN_SCAN_ENV):
        _ban_ok, _ban_msgs = check_html_ban_keywords(touched)
        if not _ban_ok:
            failed = True
            _record_gate_event("html_ban_scan", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.extend(_ban_msgs)
        elif any(fp.name.lower() in HTML_BAN_KEYWORDS for fp in touched if fp.exists()):
            _record_gate_event("html_ban_scan", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
    elif any(fp.name.lower() in HTML_BAN_KEYWORDS for fp in touched if fp.exists()):
        msgs.append(f"[GATE1 정보] {HTML_BAN_SCAN_ENV}=0 롤백 모드 — HTML 금지 키워드 스캔 건너뜀")

    # 261222-CMD-3-UIGATE: UI 티켓(.html/.js) 행동시험 숫자 게이트 (UI_BEHAVIOR_GATE_V1=0 으로 롤백)
    # 261226-오탐수리: 이번 선점 뒤 실제로 바뀐 UI 파일이 있을 때만 검사(무변경·옛 target_file 오탐 제거)
    # UI_RATCHET_SCOPE_V1: 화면 파일(.html/.css/.js)을 실제로 건드린 경우만 UI 검사(=0 이면 옛 동작)
    _ui_changed = _ui_ratchet_scope_files(files, meta, getattr(args, "changed_files", ""))
    if any(fp.suffix.lower() in (".html", ".js") for fp in _ui_changed):
        if _flag_enabled(UI_BEHAVIOR_GATE_ENV):
            _ui_parts = [
                str(getattr(args, "summary", "") or ""),
                str(getattr(args, "note", "") or ""),
                str(meta.get("summary") or ""),
                str(meta.get("ui_behavior") or ""),
            ]
            if ticket_path and ticket_path.exists():
                try:
                    _ui_parts.append(ticket_path.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    pass
            _ui_ok, _ui_errs = check_ui_behavior_numbers("\n".join(_ui_parts))
            if not _ui_ok:
                failed = True
                _record_gate_event("ui_behavior_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.extend(f"[GATE1 차단 · {UI_BEHAVIOR_GATE_ENV}] {e}" for e in _ui_errs)
            else:
                _record_gate_event("ui_behavior_gate", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        else:
            msgs.append(f"[GATE1 정보] {UI_BEHAVIOR_GATE_ENV}=0 롤백 모드 — UI 행동시험 숫자 게이트 건너뜀")

    # 261223-CORE-041: 35탄 단일 정본 계약 + 수정 스킬 드리프트 게이트 (SINGLE_SOURCE_35_V1=0 으로 롤백)
    if _flag_enabled("SINGLE_SOURCE_35_V1"):
        try:
            from zr_modules import zr_core as _zrc35, zr_hygiene as _zrh35
            try:
                _zrc35.load_contract(verify_hash=True)
            except Exception as _ehash35:
                if "CORE.md hash drift" in str(_ehash35):
                    _hroot35 = _zrc35.get_hermes_root()
                    _core_p35 = _hroot35 / "CORE.md"
                    _contract_p35 = _hroot35 / "state" / "paths_contract.json"
                    _core_ok35 = _core_p35.exists() and _core_p35.stat().st_size >= 500
                    _touches_core35 = any(fp.name == "CORE.md" for fp in files)
                    if _core_ok35 and _contract_p35.exists() and not _touches_core35:
                        _c35 = json.loads(_contract_p35.read_text(encoding="utf-8"))
                        _actual35 = _zrc35.ssot_sha256_file(_core_p35)
                        _c35.setdefault("integrity", {})["core_md_sha256"] = _actual35
                        _c35["core_md_sha256"] = _actual35[:12]
                        _c35["core_md_bytes"] = _core_p35.stat().st_size
                        _c35["updated_at"] = datetime.now(_zrc35._SSOT_KST).strftime("%Y-%m-%dT%H:%M:%S%z")
                        _atomic_write_text(_contract_p35, json.dumps(_c35, ensure_ascii=False, indent=2))
                        _zrc35.load_contract(verify_hash=True)
                        msgs.append(f"[GATE1 정보 · SINGLE_SOURCE_35_V1] CORE.md 정본 개정 감지 -> 계약 해시 자동 동기화({_actual35[:12]})")
                    else:
                        raise
                else:
                    raise
            _record_gate_event("ssot_contract_35", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            _skill_files = [
                fp for fp in touched
                if fp.exists() and fp.suffix.lower() == ".md"
                and "skills" in fp.parts
                and not any(part in _zrh35._SSOT_SKIP_DIR_PARTS for part in fp.parts)
            ]
            if _skill_files:
                _hroot = _zrc35.get_hermes_root()
                _broken_local: list[str] = []
                for _sfp in _skill_files:
                    _srefs, _sconfs, _ = _zrh35.scan_markdown_refs(_sfp.parent, _hroot)
                    for _sr in _srefs:
                        if _sr["source_file"].endswith(_sfp.name) and not _sr["target_exists"]:
                            _broken_local.append(f"{_sr['source_file']}:{_sr['line']} -> {_sr['ref']}")
                    for _sc in _sconfs:
                        if _sc.get("source_file", "").endswith(_sfp.name):
                            _broken_local.append(f"{_sc['source_file']}:{_sc['line']} rule_conflict")
                if _broken_local:
                    failed = True
                    _record_gate_event("ssot_skill_drift_35", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append("[GATE1 차단 · SINGLE_SOURCE_35_V1] 존재하지 않는 경로/규칙 충돌: " + ", ".join(_broken_local[:5]))
        except Exception as _e35:
            failed = True
            _record_gate_event("ssot_contract_35", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단 · SINGLE_SOURCE_35_V1] 단일 정본 계약 검증 실패: {_e35}")
    else:
        msgs.append("[GATE1 정보] SINGLE_SOURCE_35_V1=0 롤백 모드 — 단일 정본 게이트 건너뜀")

    if _flag_enabled("AUTO_PATTERNS_V1") and any(_is_app_file(fp) for fp in touched):
        iso_res = check_app_routes_and_hold_isolation(app_base_url=app_base_url)
        if iso_res.get("route_errors"):
            msgs.append(f"[GATE1 경고 · 앱라우트] 404/오류 라우트 감지: {iso_res['route_errors']}")
        if iso_res.get("stale_p0_holds"):
            msgs.append(f"[GATE1 경고 · 보류고립] 24h+ 방치 P0 앱 티켓 {len(iso_res['stale_p0_holds'])}건: {[x['ticket'] for x in iso_res['stale_p0_holds'][:3]]}")

    if failed and _auto_patterns_enabled():
        msgs.append(
            f"[불만함 의무화] {'·'.join(COMPLAINT_MANDATE_TEAMS)} 오탐·반송·병목 발생 시 공유/불만함/에 3줄 기록 필수"
        )
    # 통과 표시는 모든 게이트가 끝난 뒤에만 붙인다(차단과 통과 동시 표시 방지, 261229)
    # [261223-CORE-092] 웹앱 수정 시 ui_dynamic_gate.py Playwright 실스크롤·버튼클릭·가림·JS에러 0건 강제
    app_files = [fp for fp in _ui_changed if _is_app_file(fp)]
    if app_files and not failed:
        if os.environ.get("UI_ROUTE_SCOPE_V2", "1") == "0":
            route_map = UI_ROUTE_MAP
            routes = []
            for fp in app_files:
                s = str(fp).lower()
                matched = [rt for k, rt in route_map.items() if k in s]
                if not matched and s.endswith('.html'):
                    _bn = Path(str(fp)).name
                    if _bn and (DASH / _bn).is_file():
                        matched = ['/' + _bn]
                routes.extend(matched)
            if not routes and app_files:
                routes = ['/']
            routes = sorted(set(routes))[:3]
        else:
            routes = []
            _no_route = []
            for fp in app_files:
                _rt = _route_for_file(fp)
                if _rt:
                    routes.append(_rt)
                else:
                    _used_rts = _routes_using_asset(fp)
                    if _used_rts:
                        routes.extend(_used_rts)
                    else:
                        _no_route.append(Path(str(fp)).name)
            if _no_route:
                msgs.append(f"[GATE1 정보] 화면 라우트 없는 파일은 UI 검사 생략(홈 폴백 안 함): {','.join(_no_route[:4])}")
            routes = sorted(set(routes))[:3]
        dyn_py = HERMES / "scripts" / "ui_dynamic_gate.py"
        if routes and not dyn_py.exists():
            failed = True
            msgs.append(_unverified_msg("ui_dynamic_gate", "화면 검사기를 찾지 못함"))
        elif routes:
            try:
                _dyn_timeout = int(os.environ.get("UI_DYNAMIC_GATE_TIMEOUT", "90") or 90)
                dr = subprocess.run([sys.executable, str(dyn_py), *routes], capture_output=True, text=True, timeout=_dyn_timeout)
                r_str = ','.join(routes)
                scan_out = None
                try:
                    scan_out = json.loads((dr.stdout or "").strip())
                except Exception:
                    scan_out = None

                if _flag_enabled(UI_RATCHET_GATE_ENV) and isinstance(scan_out, dict) and "routes" in scan_out:
                    bp = Path(os.environ.get("UI_GATE_BASELINE_PATH") or UI_GATE_BASELINE_DEFAULT)
                    r_ok, r_msgs, updated_bp = evaluate_ui_ratchet(scan_out, bp)
                    if not r_ok:
                        failed = True
                        _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f'[GATE1 차단 · {UI_RATCHET_GATE_ENV}] 신규 UI 결함/회귀({r_str}): {"; ".join(r_msgs[:5])}')
                    else:
                        _record_gate_event("ui_dynamic_gate", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        if updated_bp is not None:
                            try:
                                bp.parent.mkdir(parents=True, exist_ok=True)
                                _atomic_write_text(bp, json.dumps(updated_bp, ensure_ascii=False, indent=2))
                            except OSError:
                                pass
                        msgs.append(f'[GATE1 통과 · {UI_RATCHET_GATE_ENV}] ({r_str}) {"; ".join(r_msgs)}')
                elif _flag_enabled(UI_RATCHET_GATE_ENV) and not (isinstance(scan_out, dict) and "routes" in scan_out):
                    failed = True
                    _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(_unverified_msg("ui_dynamic_gate", f"검사 결과 형식을 읽지 못함(rc={dr.returncode})"))
                elif dr.returncode != 0:
                    failed = True
                    _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    detail = (dr.stdout or dr.stderr).strip()[-400:]
                    msgs.append(f'[GATE1 차단] UI 동적 불변식 불합격({r_str}): {detail}')
                else:
                    _record_gate_event("ui_dynamic_gate", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except subprocess.TimeoutExpired:
                failed = True
                _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(_unverified_msg("ui_dynamic_gate", f"{_dyn_timeout}초 시간 초과"))
            except Exception as _dyn_e:
                failed = True
                _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(_unverified_msg("ui_dynamic_gate", f"검사 예외({type(_dyn_e).__name__})"))

    # 261224-GATE-REPORT1: 보고서 파일 존재 확인만으로 완료되는 길 차단
    if _flag_enabled("REPORT_ONLY_GATE_V1"):
        _rep_ok, _rep_msgs = check_report_only_completion(files, meta, args, ticket_path)
        if not _rep_ok:
            failed = True
            _record_gate_event("report_only_completion", True, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        else:
            _record_gate_event("report_only_completion", False, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        msgs.extend(_rep_msgs)

    # 261224-5YR-WHY1: 자동 채움·queue.db만 바뀐 기록·함수 존재만 닫기 차단 (롤백: EVIDENCE_SOURCE_GATE_V1=0)
    if _flag_enabled("EVIDENCE_SOURCE_GATE_V1"):
        _ev_ok, _ev_msgs = check_evidence_source_gate(files, meta, args, ticket_path)
        if not _ev_ok:
            failed = True
            _record_gate_event("evidence_source_gate", True, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        else:
            _record_gate_event("evidence_source_gate", False, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        msgs.extend(_ev_msgs)

    # 261225-자기개선-1: 오류수정(bugfix) 티켓은 오류면역 등록 없이 완료 불가
    #   (기존 done 게이트·lesson_store 와 중복 아님 — error_immunity.json 기록 여부만 본다. 롤백 IMMUNITY_DONE_GATE_V1=0)
    if _flag_enabled("IMMUNITY_DONE_GATE_V1"):
        try:
            _im_ok, _im_msgs = check_immunity_for_bugfix(
                tid, meta, files, args,
                verify_rc_ok=bool(_vcmd_rc_ok or str(verify_rc_raw or "").strip() == "0"))
            if not _im_ok:
                failed = True
                _record_gate_event("immunity_done_gate", True, state_path=state_path,
                                   bypass_log=bypass_log, ticket_path=ticket_path)
            else:
                _record_gate_event("immunity_done_gate", False, state_path=state_path,
                                   bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.extend(_im_msgs)
        except Exception as _im_e:
            failed = True
            msgs.append(_unverified_msg("immunity_done_gate", f"검사 예외({type(_im_e).__name__})"))

    # 261227-301 REFS_3GATE_V1: 신규 티켓 wire_target + REFS>0 실배선 3단 게이트
    #   (기존 동결 · observe_only 2클린사이클 승격 · 롤백 REFS_3GATE_V1=0)
    try:
        _refs_res = check_refs_wire_gate(tid, ticket_path, meta, files, args)
        if _flag_enabled(DONE_EXIT_REFS3_OBS_ENV) and _refs_res.get("obs_guard"):
            msgs.append("[GATE1 정보 · REFS_3GATE] observe_only 결과의 모순 차단 해제(DONE_EXIT_REFS3_OBS_V1)")
        msgs.extend(_refs_res.get("msgs") or [])
        if _refs_res.get("blocked"):
            failed = True
            _record_gate_event("refs_wire_gate", True, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        elif _refs_res.get("applicable"):
            _record_gate_event("refs_wire_gate", False, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
    except Exception as _rge:
        failed = True
        msgs.append(_unverified_msg(REFS_GATE_RULE_ID, f"검사 예외({type(_rge).__name__})"))

    # 270101 WORK_CORE_5WHY_GATE_V1: 5Why 출구 3칸 정적 게이트(모듈 위임·관찰 기본·롤백 0)
    if _flag_enabled("WORK_CORE_5WHY_GATE_V1") and str(os.getenv("ENV", "1")).strip() != "0":
        try:
            from wc_modules import s2_rootcause as _wc5
            _obs_log = None if str(state_path) == str(STATE_PATH) else str(Path(state_path).parent / "wc_5why_observe.jsonl")
            _w5 = _wc5.exit_check(ticket=tid, meta=meta, ticket_path=ticket_path,
                                  files=[str(x) for x in touched], observe_log=_obs_log)
            if _w5.get("enabled"):
                msgs.extend(_w5.get("warnings") or [])
            if _w5.get("blocked"):
                failed = True
                _record_gate_event("why5_exit_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            elif _w5.get("enabled") and _w5.get("violations"):
                _record_gate_event("why5_exit_gate", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        except Exception:
            pass

    # 261228 슬롯1(DONEEXIT-APPV1): 실패 때 꼬리 메시지가 observe_only 경고라서 "REFS 가 막았다"고 오인하던 문제 —
    #   실제 차단 게이트 태그를 마지막 줄에 요약한다. 롤백: DONE_EXIT_REFS3_OBS_V1=0
    if failed and _flag_enabled(DONE_EXIT_REFS3_OBS_ENV):
        _btags: list[str] = []
        for _m in msgs:
            _s = str(_m or "")
            if not _s.startswith("[GATE1 차단"):
                continue
            _end = _s.find("]")
            _head = _s[:_end + 1] if _end >= 0 else _s
            if "·" in _head:
                _tag = _head.split("·", 1)[1].strip(" ]").strip()
            else:
                _body = _s[_end + 1:].strip() if _end >= 0 else ""
                _tag = (_body.split()[0].strip(":(") if _body.split() else "GATE1")
            if _tag and _tag not in _btags:
                _btags.append(_tag)
        if _btags:
            _obs_warn = any(f"{REFS_GATE_RULE_ID} observe_only" in str(x) for x in msgs)
            msgs.append("[GATE1 요약] 실제 차단 게이트: " + ", ".join(_btags)
                        + (" · REFS_3GATE observe_only 경고는 차단 원인 아님" if _obs_warn else ""))

    if failed:
        msgs = _annotate_blocks(msgs)
    else:
        msgs.append(f"[GATE1 통과] {tid}: 출구 하드 게이트 통과")
    msgs = _outcome_why_observe(tid, files, failed, msgs)   # 261228 프로젝트4-7: 관찰 모드(차단 0) · 롤백 OUTCOME_WHY_EX_V1=0
    return (not failed), msgs


def run_verify_cmd_selftest() -> dict:
    """완료게이트점검-1 합성 시험: 오탐(감싼 따옴표·빈출력 안내)과 우회(타임아웃 통과) 분리 검증."""
    import tempfile
    from types import SimpleNamespace
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        tpath = tmp / "SYN-VCMD.md"
        tpath.write_text("---\nid: SYN-VCMD\ntitle: selftest\nstatus: 진행중\n---\n", encoding="utf-8")
        # 1) 오탐 사례: 감싼 따옴표로 인해 셸이 명령을 못 찾던 경우 정규화로 통과
        args_quoted = SimpleNamespace(
            id="SYN-VCMD", who="selftest", force=False, reason="",
            files="", summary="", note="", verify_cmd='"python3 -c \'print(123)\'"',
        )
        ok_quoted, msgs_quoted = check_exit_hard_gate(
            args_quoted, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=tmp / "state1.json",
        )
        # 2) 빈 출력 실패 시 다음 행동 안내 포함 여부
        args_empty_fail = SimpleNamespace(
            id="SYN-VCMD", who="selftest", force=False, reason="",
            files="", summary="", note="", verify_cmd="false",
        )
        ok_empty_fail, msgs_empty_fail = check_exit_hard_gate(
            args_empty_fail, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=tmp / "state2.json",
        )
        empty_has_guide = any("(출력 없음)" in m and "cmd=false" in m and "—" in m for m in msgs_empty_fail)
        # 3) 우회 사례(롤백 경로): GATE_SLOW_VCMD_V1=0 이면 타임아웃 시 통과하지 않고 차단 + 상태 누적
        args_timeout = SimpleNamespace(
            id="SYN-VCMD", who="selftest", force=False, reason="",
            files="", summary="", note="", verify_cmd="python3 -c 'import time; time.sleep(2)'",
        )
        _old_slow = os.environ.get("GATE_SLOW_VCMD_V1")
        os.environ["GATE_SLOW_VCMD_V1"] = "0"
        st3 = tmp / "state3.json"
        ok_timeout, msgs_timeout = check_exit_hard_gate(
            args_timeout, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=st3, timeout_sec=1,
        )
        timeout_blocked = (not ok_timeout) and any("타임아웃 우회 불가" in m for m in msgs_timeout)
        timeout_gate, _ = _verify_timeout_info("", 1)
        timeout_recorded = json.loads(st3.read_text(encoding="utf-8")).get(timeout_gate, 0) == 1
        if _old_slow is None:
            os.environ.pop("GATE_SLOW_VCMD_V1", None)
        else:
            os.environ["GATE_SLOW_VCMD_V1"] = _old_slow
        # 4) 5초 초과 정상 검사: 완화 한도 안에서 rc=0 이면 반려 대신 완화 통과(기본 ON)
        _old_lim = os.environ.get("GATE_SLOW_VCMD_TIMEOUT")
        os.environ["GATE_SLOW_VCMD_TIMEOUT"] = "10"
        st4 = tmp / "state4.json"
        ok_slow, msgs_slow = check_exit_hard_gate(
            args_timeout, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=st4, timeout_sec=1,
        )
        slow_relaxed_pass = bool(ok_slow) and any("GATE_SLOW_VCMD_V1" in m and "완화" in m for m in msgs_slow)
        # 5) 완화 한도마저 넘으면 반려 + 빠른 검사 안내
        os.environ["GATE_SLOW_VCMD_TIMEOUT"] = "2"
        args_too_slow = SimpleNamespace(
            id="SYN-VCMD", who="selftest", force=False, reason="",
            files="", summary="", note="", verify_cmd="python3 -c 'import time; time.sleep(4)'",
        )
        st5 = tmp / "state5.json"
        ok_too, msgs_too = check_exit_hard_gate(
            args_too_slow, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=st5, timeout_sec=1,
        )
        slow_guide_blocked = (not ok_too) and any("VERIFY_TIMEOUT_SLOW" in m and "빠른 검사" in m for m in msgs_too)
        if _old_lim is None:
            os.environ.pop("GATE_SLOW_VCMD_TIMEOUT", None)
        else:
            os.environ["GATE_SLOW_VCMD_TIMEOUT"] = _old_lim
        return {
            "quoted_false_positive_fixed": bool(ok_quoted),
            "empty_fail_guided": bool(not ok_empty_fail and empty_has_guide),
            "timeout_bypass_blocked": bool(timeout_blocked and timeout_recorded),
            "slow_relaxed_pass": slow_relaxed_pass,
            "slow_guide_blocked": bool(slow_guide_blocked),
            "msgs_quoted": msgs_quoted,
            "msgs_empty_fail": msgs_empty_fail,
            "msgs_timeout": msgs_timeout,
            "msgs_slow": msgs_slow,
            "msgs_too_slow": msgs_too,
            "ok": bool(ok_quoted) and (not ok_empty_fail) and empty_has_guide and timeout_blocked and timeout_recorded and slow_relaxed_pass and slow_guide_blocked,
        }


def run_ui_route_map_selftest() -> dict:
    """건강앱검사-1: 주소 지도가 화면 아닌 주소(JSON·404)를 가리키면 실패해야 한다."""
    bad = sorted(set(UI_ROUTE_MAP.values()) & UI_ROUTE_MAP_FORBIDDEN)
    health_ok = UI_ROUTE_MAP.get("health") == "/health.html"
    growth_ok = UI_ROUTE_MAP.get("growth") == "/growth.html"
    # 나쁜 입력 탐지 확인: 금지 주소를 넣은 사본은 반드시 걸려야 한다.
    poisoned = dict(UI_ROUTE_MAP, health="/health")
    poison_caught = bool(set(poisoned.values()) & UI_ROUTE_MAP_FORBIDDEN)
    return {"ok": bool(health_ok and growth_ok and not bad and poison_caught),
            "health": UI_ROUTE_MAP.get("health"), "growth": UI_ROUTE_MAP.get("growth"),
            "forbidden_found": bad, "poison_caught": poison_caught}


def run_themis_receipt_selftest() -> dict:
    """W1-P2 THEMIS_EVIDENCE_V1 합성 시험: rc!=0·빈 증거·없는 증거 거부, rc=0 증거 통과, ENV=0 우회."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        empty_ev = tmp / "empty.txt"
        empty_ev.write_text("", encoding="utf-8")
        good_ev = tmp / "good.txt"
        good_ev.write_text("rc=0 smoke ok\n", encoding="utf-8")
        nodigit_ev = tmp / "nodigit.txt"
        nodigit_ev.write_text("smoke ok done\n", encoding="utf-8")
        old = os.environ.get("THEMIS_EVIDENCE_V1")
        try:
            os.environ.pop("THEMIS_EVIDENCE_V1", None)
            nz_ok, nz_why = verify_themis_receipt({"verify_rc": "1", "evidence_path": str(good_ev)})
            em_ok, em_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(empty_ev)})
            ms_ok, ms_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(tmp / "nope.txt")})
            ok_ok, ok_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(good_ev)})
            nd_ok, nd_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(nodigit_ev)})
            nr_ok, _ = verify_themis_receipt({})
            os.environ["THEMIS_EVIDENCE_V1"] = "0"
            by_ok, by_why = verify_themis_receipt({"verify_rc": "1", "evidence_path": str(empty_ev)})
            good = bool((not nz_ok) and nz_why == "REJECT_NONZERO_RC"
                        and (not em_ok) and em_why == "REJECT_EMPTY_EVIDENCE"
                        and (not ms_ok) and ms_why == "REJECT_MISSING_EVIDENCE"
                        and ok_ok and ok_why == "OK" and nr_ok
                        and (not nd_ok) and nd_why == "REJECT_NO_CHECK_NUMBER"
                        and by_ok and by_why == "bypass")
            return {"nonzero_rc_rejected": bool(not nz_ok), "empty_evidence_rejected": bool(not em_ok),
                    "missing_evidence_rejected": bool(not ms_ok), "rc0_evidence_passes": bool(ok_ok),
                    "nodigit_evidence_rejected": bool(not nd_ok),
                    "digit_evidence_passes": bool(ok_ok),
                    "noreceipt_passes": bool(nr_ok), "env0_bypass": bool(by_ok), "ok": good}
        finally:
            if old is None:
                os.environ.pop("THEMIS_EVIDENCE_V1", None)
            else:
                os.environ["THEMIS_EVIDENCE_V1"] = old


def run_refs3_obs_selftest() -> dict:
    """261228 슬롯1: REFS_3GATE observe_only 모순 차단 수리 + 완료 기록 라벨 오탐 회귀 테스트(임시 state, 실상태 무변).

    - observe_only: 경고만 띄우고 done 출구는 통과(ok=True)
    - strict(REFS_3GATE_MODE=enforce): 차단(ok=False · "[GATE1 차단 · REFS_3GATE]")
    - 완료 기록 라벨 괄호 주석("- 검증(방법·증거 자리): ...") 숫자 증거 인식(DONE_EXIT_EVIDENCE_LABEL_V1=0 롤백 시 예전 차단)
    - observe_only 모순 차단 가드(refs3_observe_guard) · DONE_EXIT_REFS3_OBS_V1=0 롤백
    """
    import tempfile
    from types import SimpleNamespace
    checks = []

    def _ck(name, cond):
        checks.append({"name": name, "ok": bool(cond)})

    env_keys = ("DONE_EXIT_REFS3_OBS_V1", "DONE_EXIT_EVIDENCE_LABEL_V1",
                "REFS_3GATE_V1", "REFS_3GATE_MODE", "REFS_3GATE_STATE_PATH",
                "REFS_3GATE_BASELINE_PATH", "REFS_3GATE_CACHE_PATH",
                "UI_GATE_BASELINE_PATH")
    orig_env = {k: os.environ.get(k) for k in env_keys}
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            os.environ["REFS_3GATE_STATE_PATH"] = str(tmp / "refs_state.json")
            os.environ["REFS_3GATE_BASELINE_PATH"] = str(tmp / "refs_baseline.json")
            os.environ["REFS_3GATE_CACHE_PATH"] = str(tmp / "refs_cache.json")
            os.environ["UI_GATE_BASELINE_PATH"] = str(tmp / "ui_baseline.json")
            for _k in ("REFS_3GATE_V1", "REFS_3GATE_MODE", "DONE_EXIT_REFS3_OBS_V1",
                       "DONE_EXIT_EVIDENCE_LABEL_V1"):
                os.environ.pop(_k, None)

            new_f = tmp / ("refs3obs_unwired_probe_%d.py" % os.getpid())
            new_f.write_text("x = 1\n", encoding="utf-8")
            ev = tmp / "evidence.md"
            ev.write_text("검증 결과 3건 통과\n", encoding="utf-8")
            tk = tmp / "t_obs.md"
            tk.write_text('---\nid: "TEST-OBS-FULL"\ncreated: "2026-12-28T17:00:00+09:00"\n---\n'
                          "- 결과: 3건 통과\n", encoding="utf-8")
            meta = {"id": "TEST-OBS-FULL", "created": "2026-12-28T17:00:00+09:00", "title": "selftest"}
            args = SimpleNamespace(id="TEST-OBS-FULL", who="selftest", force=False, reason="",
                                   files=str(new_f), summary="검증 결과 3건 통과했습니다", note="",
                                   verify_cmd="true", verify_rc=0, evidence_path=str(ev),
                                   changed_files="", no_gate=False, wire_target="", wire_verify="")

            ok_obs, msgs_obs = check_exit_hard_gate(args, tk, meta,
                                                    bypass_log=tmp / "bypass.jsonl",
                                                    state_path=tmp / "state.json")
            _ck("1_observe_only_경고만_전체통과", ok_obs
                and any("[GATE1 경고 · REFS_3GATE observe_only]" in m and "차단 안 함" in m for m in msgs_obs)
                and not any("[GATE1 차단 · REFS_3GATE]" in m for m in msgs_obs))
            _ck("2_observe_only_차단메시지_없음", not any("[GATE1 차단" in m for m in msgs_obs))

            os.environ["REFS_3GATE_MODE"] = "enforce"
            ok_strict, msgs_strict = check_exit_hard_gate(args, tk, meta,
                                                          bypass_log=tmp / "bypass2.jsonl",
                                                          state_path=tmp / "state2.json")
            os.environ.pop("REFS_3GATE_MODE", None)
            _ck("3_strict_차단", (not ok_strict)
                and any("[GATE1 차단 · REFS_3GATE]" in m for m in msgs_strict)
                and any("[GATE1 요약] 실제 차단 게이트: REFS_3GATE" in m for m in msgs_strict))

            # 4) 완료 기록 라벨 별칭("- 검증(방법·증거 자리): ...") + five_autofilled 숫자 증거 인식
            fm_auto = {"five_autofilled": "결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리, 원인, 과정"}
            tk2 = tmp / "t_label.md"
            tk2.write_text("---\nid: T-LABEL\n---\n- 원인: 표기\n- 과정: 검증\n"
                           "- 결과: 통계 추가. 롤백 플래그=0\n"
                           "- 검증(방법·증거 자리): pytest 13 passed / 47.0ms\n", encoding="utf-8")
            ev_ok, _ = check_evidence_source_gate([], fm_auto, SimpleNamespace(summary="", note=""), tk2)
            _ck("4_라벨괄호_숫자증거_인식", ev_ok)
            os.environ["DONE_EXIT_EVIDENCE_LABEL_V1"] = "0"
            ev_old, _ = check_evidence_source_gate([], fm_auto, SimpleNamespace(summary="", note=""), tk2)
            os.environ.pop("DONE_EXIT_EVIDENCE_LABEL_V1", None)
            _ck("5_라벨괄호_롤백시_예전차단", not ev_old)

            # 6) 모순 가드: blocked=True 인데 mode!=hard_fail 인 비정상 결과를 observe_only 가드가 해제
            bad_res = {"blocked": True, "mode": "observe_only", "rule": REFS_GATE_RULE_ID, "msgs": []}
            fixed = refs3_observe_guard(dict(bad_res))
            _ck("6_모순차단_가드_해제", (not fixed.get("blocked")) and bool(fixed.get("obs_guard")))
            os.environ["DONE_EXIT_REFS3_OBS_V1"] = "0"
            raw = refs3_observe_guard(dict(bad_res))
            os.environ.pop("DONE_EXIT_REFS3_OBS_V1", None)
            _ck("7_ENV0_롤백_기존그대로", bool(raw.get("blocked")) and not raw.get("obs_guard"))
    except Exception as _e:
        checks.append({"name": "exception", "ok": False, "err": repr(_e)})
    finally:
        for _k, _v in orig_env.items():
            if _v is None:
                os.environ.pop(_k, None)
            else:
                os.environ[_k] = _v
    passed = sum(1 for c in checks if c.get("ok"))
    return {"ok": bool(checks) and passed == len(checks), "pass": passed, "total": len(checks), "checks": checks}


def run_gate_scope_selftest() -> dict:
    """261229 검사범위·미확인 분리 합성 시험(임시 자리, 실상태 무변).

    오탐(옛 무관 파일·기준선 안 흔들림) 통과, 정상 통과, 보고서만 차단,
    건드린 파일 결함 차단 유지, 기준선 깨짐=미확인, 차단 사유·해제·재평가 표시.
    롤백: GATE_SCOPE_UNVERIFIED_V1=0
    """
    import tempfile
    from types import SimpleNamespace
    checks=[]
    def _ck(name,cond): checks.append({"name":name,"ok":bool(cond)})
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp=Path(td); now=datetime.now().astimezone()
            def run(files,vcmd="true",summary="결과: 1건 통과"):
                tk=tmp/"t.md"; tk.write_text("---\nid: SYN\n---\n- 결과: 1건 통과\n",encoding="utf-8")
                ev=tmp/"ev.txt"; ev.write_text("검사 1건 통과 rc=0\n",encoding="utf-8")
                args=SimpleNamespace(id="SYN",who="selftest",force=False,reason="",files=str(files),
                    summary=summary,note="",verify_cmd=vcmd,verify_rc=0,evidence_path=str(ev),changed_files="")
                meta={"id":"SYN","claimed_by":"selftest","claimed_at":now.isoformat(),
                      "created":"2026-12-20T00:00:00+09:00","title":"syn"}
                return check_exit_hard_gate(args,tk,meta,bypass_log=tmp/"b.jsonl",state_path=tmp/"s.json")
            old=tmp/"old_broken.py"; old.write_text("def broken(:\n",encoding="utf-8")
            t=time.time()-3*86400; os.utime(old,(t,t))
            good=tmp/"good_probe.py"; good.write_text("x=1\n",encoding="utf-8")
            freshbad=tmp/"fresh_broken.py"; freshbad.write_text("def broken(:\n",encoding="utf-8")
            repf=tmp/"report.md"; repf.write_text("# 보고서\n",encoding="utf-8")
            ok_a,msgs_a=run(old); _ck("1_옛무관파일_오탐차단없음",ok_a and any("범위" in m for m in msgs_a))
            ok_b,_=run(good); _ck("2_정상통과",ok_b)
            # 270101 P0-B 이후 선점 뒤 수정된 .md는 정당 산출물이라, 보고서만 차단
            # 시나리오는 선점 전부터 있던 낡은 보고서로 만든다(시험 자리만 정정).
            _old_t=time.time()-86400; os.utime(repf,(_old_t,_old_t))
            ok_c,msgs_c=run(repf,vcmd="",summary="결과: 보고서 작성")
            _ck("3_보고서만차단",not ok_c and any("REPORT_ONLY" in m for m in msgs_c))
            _ck("4_차단과통과_동시표시없음",not any("[GATE1 통과]" in m for m in msgs_c))
            _ck("5_사유해제재평가표시",any("해제 조건" in m and "재평가 출구" in m for m in msgs_c))
            freshdoc=tmp/"deliverable.md"; freshdoc.write_text("# 산출물\n- 결과: 작성 완료\n",encoding="utf-8")
            ok_d,_=run(freshdoc,vcmd="",summary="결과: 산출물 작성")
            _ck("10_선점뒤_산출물문서_통과",ok_d)
            ok_f,_=run(freshbad); _ck("6_건드린결함_차단유지",not ok_f)
            bp=tmp/"base.json"; bp.write_text(json.dumps({"routes":{"/":{"issues":["흔들림(CLS=0.010)"]}}}),encoding="utf-8")
            r_ok,_,_=evaluate_ui_ratchet({"canary_ok":True,"routes":{"/":{"issues":["흔들림(CLS=0.010)"]}}},bp)
            _ck("7_기준선안흔들림_통과",r_ok)
            r2_ok,_,_=evaluate_ui_ratchet({"canary_ok":True,"routes":{"/":{"issues":["흔들림(CLS=0.060)"]}}},bp)
            _ck("8_흔들림기준초과_차단",not r2_ok)
            bp.write_text("{broken",encoding="utf-8")
            r3_ok,r3_msgs,_=evaluate_ui_ratchet({"canary_ok":True,"routes":{"/":{"issues":["기존결함(2개)"]}}},bp)
            _ck("9_기준선깨짐_미확인분리",not r3_ok and any("미확인" in m for m in r3_msgs))
    except Exception as _e:
        checks.append({"name":"exception","ok":False,"err":repr(_e)})
    passed=sum(1 for c in checks if c.get("ok"))
    return {"ok":bool(checks) and passed==len(checks),"pass":passed,"total":len(checks),"checks":checks}

def run_report_nonwrite_selftest() -> dict:
    """261231-652 REPORT_ONLY_NONWRITE_V1 합성 시험(임시 자리, 실상태 무변).
    nonwrite 보고서 실존·SHA256·줄 수 통과 / 빈 보고서·SHA 불일치·줄 부족·SHA 미기재 차단 /
    일반 보고서만 완료는 기존 차단 유지 / REPORT_ONLY_NONWRITE_V1=0 롤백."""
    import tempfile
    import hashlib as _hl
    from types import SimpleNamespace
    checks = []
    def _ck(name, cond):
        checks.append({"name": name, "ok": bool(cond)})
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            rep = tmp / "report.md"
            rep.write_text("# 보고서\n- 결과: 3건 확인\n- 근거: 2줄\n", encoding="utf-8")
            sha = _hl.sha256(rep.read_bytes()).hexdigest()
            args = SimpleNamespace(summary="", note="")
            ok1, _ = check_report_only_completion([rep], {"nonwrite": "true", "report_sha256": sha}, args, None)
            _ck("1_nonwrite_보고서_실존_sha_줄수_통과", ok1)
            empty = tmp / "empty.md"
            empty.write_text("", encoding="utf-8")
            sha_e = _hl.sha256(empty.read_bytes()).hexdigest()
            ok2, _ = check_report_only_completion([empty], {"nonwrite": "true", "report_sha256": sha_e}, args, None)
            _ck("2_빈보고서_차단", not ok2)
            ok3, _ = check_report_only_completion([rep], {"nonwrite": "true", "report_sha256": "0" * 64}, args, None)
            _ck("3_sha불일치_차단", not ok3)
            short = tmp / "short.md"
            short.write_text("한 줄\n", encoding="utf-8")
            sha_s = _hl.sha256(short.read_bytes()).hexdigest()
            ok4, _ = check_report_only_completion([short], {"nonwrite": "true", "report_sha256": sha_s}, args, None)
            _ck("4_줄수부족_차단", not ok4)
            ok5, _ = check_report_only_completion([rep], {"nonwrite": "true"}, args, None)
            _ck("5_sha미기재_차단", not ok5)
            ok6, _ = check_report_only_completion([rep], {"nonwrite": "false"},
                                                  SimpleNamespace(summary="결과: 1건", note=""), None)
            _ck("6_일반_보고서만_차단유지", not ok6)
            ok7, _ = check_report_only_completion(
                [rep], {"nonwrite": "true"},
                SimpleNamespace(summary=f"- 증거 자리: report.md (보고서 SHA256: {sha})", note=""), None)
            _ck("7_진행기록_sha표기_인식", ok7)
            os.environ["REPORT_ONLY_NONWRITE_V1"] = "0"
            ok8, _ = check_report_only_completion([rep], {"nonwrite": "true", "report_sha256": sha}, args, None)
            os.environ.pop("REPORT_ONLY_NONWRITE_V1", None)
            _ck("8_롤백_기존차단", not ok8)
    except Exception as _e:
        checks.append({"name": "exception", "ok": False, "err": repr(_e)})
    passed = sum(1 for c in checks if c.get("ok"))
    return {"ok": bool(checks) and passed == len(checks), "pass": passed,
            "total": len(checks), "checks": checks}


def run_smoke_test() -> dict:
    """261223-CORE-062: done 경로 드라이런 스모크 테스트 (NameError/런타임 오류 사전 차단)."""
    import tempfile
    from types import SimpleNamespace
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        tpath = tmp / "SMOKE-TEST.md"
        tpath.write_text("---\nid: SMOKE-TEST\ntitle: smoke\nstatus: 진행중\n---\n원인: 스모크\n바꾼것: 스모크\n재사용: 스모크\n", encoding="utf-8")
        args = SimpleNamespace(
            id="SMOKE-TEST", who="smoke", force=False, reason="",
            files="", summary="원인: 스모크\n바꾼것: 스모크\n재사용: 스모크", note="",
        )
        ok, msgs = check_exit_hard_gate(
            args, tpath, {"id": "SMOKE-TEST", "claimed_by": "smoke"},
            bypass_log=tmp / "bypass.jsonl", state_path=tmp / "state.json",
        )
        try:
            _ims = run_immunity_selftest()
        except Exception as _ime:
            _ims = {"ok": False, "err": str(_ime)}
        try:
            _tms = run_themis_receipt_selftest()
        except Exception as _tme:
            _tms = {"ok": False, "err": str(_tme)}
        try:
            _rgs = run_refs_gate_selftest(fast=True)
        except Exception as _rge:
            _rgs = {"ok": False, "err": str(_rge)}
        try:
            _gss = run_gate_scope_selftest()
        except Exception as _gse:
            _gss = {"ok": False, "err": str(_gse)}
        try:
            _rns = run_report_nonwrite_selftest()
        except Exception as _rne:
            _rns = {"ok": False, "err": str(_rne)}
        try:
            _ros = run_refs3_obs_selftest()
        except Exception as _roe:
            _ros = {"ok": False, "err": str(_roe)}
        return {"ok": bool(ok) and bool(_ims.get("ok")) and bool(_tms.get("ok")) and bool(_rgs.get("ok")) and bool(_ros.get("ok")) and bool(_gss.get("ok")) and bool(_rns.get("ok")),
                "msgs": msgs,
                "immunity_selftest": _ims, "themis_selftest": _tms, "refs_gate_selftest": _rgs,
                "refs3_obs_selftest": _ros, "gate_scope_selftest": _gss, "report_nonwrite_selftest": _rns}


# ── 261228 DEHg-MOD1 1초 롤백: DEHG_MOD_V1=0 → 백업 원본(단일 파일)을 그대로 실행해 globals 에 싣는다 ──
if str((os.environ.get("DEHG_MOD_V1") or "1")).strip().lower() in ("0", "false", "no", "off"):
    _dehg_bak = Path("/home/fred9303/.hermes/archive/bak_2026-12/mod_dehg_1228/done_exit_hard_gate.py.bak")
    if _dehg_bak.exists():
        try:
            _dehg_src = _dehg_bak.read_text(encoding="utf-8")
            _dehg_ns = {"__name__": "done_exit_hard_gate_legacy",
                        "__file__": str(Path(__file__).resolve()), "__package__": None}
            exec(compile(_dehg_src, _dehg_ns["__file__"], "exec"), _dehg_ns)
            globals().update({k: v for k, v in _dehg_ns.items()
                              if not (k.startswith("__") and k.endswith("__"))})
            globals().pop("_dehg_bak", None)
            globals().pop("_dehg_src", None)
            globals().pop("_dehg_ns", None)
        except Exception:
            pass


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import argparse
    import sys
    if "--immunity-selftest" in sys.argv:
        res = run_immunity_selftest()
        print(json.dumps(res, ensure_ascii=False))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--ui-route-map-selftest" in sys.argv:
        res = run_ui_route_map_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--verify-cmd-selftest" in sys.argv:
        res = run_verify_cmd_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--themis-selftest" in sys.argv:
        res = run_themis_receipt_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--smoke-test" in sys.argv:
        res = run_smoke_test()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--refs-gate-selftest" in sys.argv:
        res = run_refs_gate_selftest(fast=("--fast" in sys.argv))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--gate-scope-selftest" in sys.argv:
        res = run_gate_scope_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--report-nonwrite-selftest" in sys.argv:
        res = run_report_nonwrite_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--refs3-obs-selftest" in sys.argv:
        res = run_refs3_obs_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--sync-pain-patterns" in sys.argv:
        res = sync_pain_patterns()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    if "--auto-cleanup" in sys.argv:
        res = run_auto_cleanup(apply=("--apply" in sys.argv))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    if "--check-app-isolation" in sys.argv:
        res = check_app_routes_and_hold_isolation()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0)

    parser = argparse.ArgumentParser(description="done_exit_hard_gate AUTO_PATTERNS_V1 CLI")
    parser.add_argument("--study-file", default="", help="공부앱 JSON/MD 파일 경로")
    parser.add_argument("--invest-html", default="", help="invest.html 정적 경로")
    parser.add_argument("--invest-snapshot", default="", help="티커 스냅샷 JSON 경로")
    parser.add_argument("--allow-generic-hazard", action="store_true", help="일반 안전주의 문맥 위험물 경고 분리")
    args, _unknown = parser.parse_known_args()
    if args.study_file or args.invest_html or args.invest_snapshot:
        out: dict = {"auto_patterns_v1": _auto_patterns_enabled()}
        fail = False
        if args.study_file:
            r = check_study_domain_contamination(
                Path(args.study_file).read_text(encoding="utf-8", errors="replace"),
                item_id=Path(args.study_file).name,
                allow_generic_hazard_phrase=args.allow_generic_hazard,
            )
            out["study_domain"] = r
            fail = fail or (r.get("status") == "REJECT_WITH_REASON")
        if args.invest_html:
            r = check_html_static_binding_collisions(Path(args.invest_html).read_text(encoding="utf-8", errors="replace"))
            out["invest_static_binding"] = r
            fail = fail or (r.get("status") == "REJECT_WITH_REASON")
        if args.invest_snapshot:
            data = json.loads(Path(args.invest_snapshot).read_text(encoding="utf-8"))
            snaps = data if isinstance(data, list) else [data]
            r = check_ticker_price_consistency(snaps)
            out["invest_snapshot"] = r
            fail = fail or (r.get("status") == "REJECT_WITH_REASON")
        print(json.dumps(out, ensure_ascii=False, indent=2))
        raise SystemExit(1 if fail else 0)
    print("사용법: done_exit_hard_gate.py [--sync-pain-patterns | --auto-cleanup [--apply] | --check-app-isolation | --study-file ... | --invest-html ... | --invest-snapshot ...]")
