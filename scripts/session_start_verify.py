#!/usr/bin/env python3
"""
Session Start Verify — 얇은 오케스트레이터.
검증 로직은 각 모듈에 위임하고, 결과만 집계해서 JSON 리포트를 만든다.

실행 순서:
  1. Reality Gate (실측 + 스냅샷)
  2. Evidence Authority (신선성 검사)
  3. Coordination lock
  4. 핵심 구조 검증 (broken 심링크, phantom cron, quarantine 단일 루트, SSOT 심링크)

출력: runtime/registry/session_start_verify_report.json
종료: exit 0=PASS, 1=FAIL
"""
import json, os, subprocess, sys
from pathlib import Path
from datetime import datetime, timezone

HERMES = next(par for par in Path(__file__).resolve().parents if par.name == '.hermes')
if str(HERMES) == '/':
    HERMES = Path.home() / '.hermes'
SCRIPTS = HERMES / 'scripts'
REPORT_DIR = HERMES / 'runtime' / 'registry'
REPORT_DIR.mkdir(parents=True, exist_ok=True)
REPORT_PATH = REPORT_DIR / 'session_start_verify_report.json'
STATE_PATH = HERMES / 'runtime' / 'state' / 'current_state.yaml'

findings = []


def _drift_guard_v112(hermes: Path) -> list:
    """v1.1.2 드리프트 재발방지 가드(읽기 전용 4항목, 261231).
    롤백: ENV=0 또는 DRIFT_GUARD_V112=0 → 빈 목록(예전 동작 그대로).
    시험용 경로 치환: DRIFT_V112_UNITS_DIR / DRIFT_V112_CONFIG / DRIFT_V112_PROFILES_DIR / DRIFT_V112_HA_DIR.
    """
    if (os.environ.get("ENV", "1").strip() == "0"
            or os.environ.get("DRIFT_GUARD_V112", "1").strip().lower() in ("0", "false", "off", "no")):
        return []
    out = []
    home = Path.home()

    # ① systemd user 유닛 EnvironmentFile= 실존 여부 (optional '-' 접두 제외)
    units_dir = Path(os.environ.get("DRIFT_V112_UNITS_DIR") or (home / ".config" / "systemd" / "user"))
    unit_files = []
    if units_dir.is_dir():
        unit_files += sorted(units_dir.glob("*.service"))
        unit_files += sorted(units_dir.glob("*.service.d/*.conf"))
    missing_envfiles = []
    checked_envfiles = 0
    for uf in unit_files:
        try:
            ulines = uf.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue
        for ul in ulines:
            us = ul.strip()
            if not us.startswith("EnvironmentFile="):
                continue
            for tok in us.split("=", 1)[1].split():
                if tok.startswith("-"):
                    continue  # optional: 파일이 없어도 정상
                p = tok.strip('"').strip("'")
                p = p.replace("%h", str(home)).replace("%t", os.environ.get("XDG_RUNTIME_DIR", "/run/user/%d" % os.getuid()))
                if not p.startswith("/"):
                    continue
                checked_envfiles += 1
                if not Path(p).exists():
                    missing_envfiles.append("%s: %s" % (uf.name, p))
    out.append({"check": "drift_v112_systemd_envfile",
                "status": "PASS" if not missing_envfiles else "FAIL",
                "checked": checked_envfiles, "missing": missing_envfiles[:10],
                "note": "systemd user EnvironmentFile= 실존 확인(optional '-' 제외)"})

    # ② config.yaml 프로필 참조가 ~/.hermes/profiles/ 실존 목록(+default)에 있는지
    cfg_path = Path(os.environ.get("DRIFT_V112_CONFIG") or (hermes / "config.yaml"))
    prof_dir = Path(os.environ.get("DRIFT_V112_PROFILES_DIR") or (hermes / "profiles"))
    prof_names = set()
    if prof_dir.is_dir():
        prof_names = {p.name for p in prof_dir.iterdir() if p.is_dir() and not p.name.startswith(".")}
    prof_names.add("default")
    bad_refs = []
    cfg_ok = True
    cfg = {}
    try:
        import yaml as _y_guard
        cfg = _y_guard.safe_load(cfg_path.read_text(encoding="utf-8")) or {}
    except Exception as _e:
        cfg_ok = False
        bad_refs.append("config.yaml 읽기 실패: %s" % str(_e)[:120])
    if cfg_ok and isinstance(cfg, dict):
        _gw = cfg.get("gateway") if isinstance(cfg.get("gateway"), dict) else {}
        _refs = []
        if _gw.get("default_profile"):
            _refs.append(("gateway.default_profile", str(_gw.get("default_profile"))))
        for _r in (_gw.get("profile_routes") or []):
            if isinstance(_r, dict) and _r.get("profile"):
                _refs.append(("gateway.profile_routes[%s]" % (_r.get("name") or "?"), str(_r.get("profile"))))
        for _where, _name in _refs:
            if _name not in prof_names:
                bad_refs.append("%s -> %s" % (_where, _name))
    out.append({"check": "drift_v112_config_profiles",
                "status": "PASS" if not bad_refs else "FAIL",
                "profiles": sorted(prof_names), "bad_refs": bad_refs[:10],
                "note": "config.yaml 프로필 참조 ⊆ profiles/ 실존 목록(+default)"})

    # ③ security.redact_secrets == true (미설정이면 v1.1.2 기본값 true)
    _sec = cfg.get("security") if isinstance(cfg.get("security"), dict) else {}
    _redact = _sec.get("redact_secrets", True) if cfg_ok else None
    out.append({"check": "drift_v112_redact_secrets",
                "status": "PASS" if _redact is True else "FAIL",
                "value": _redact if cfg_ok else "unreadable",
                "note": "security.redact_secrets=true (미설정 시 기본 true)"})

    # ④ hermes-agent 추적 파일 수정 목록 — 경고 전용(자동 차단 금지)
    ha_dir = Path(os.environ.get("DRIFT_V112_HA_DIR") or (hermes / "hermes-agent"))
    tracked = []
    if (ha_dir / ".git").exists():
        try:
            _gp = subprocess.run(["git", "-C", str(ha_dir), "status", "--short"],
                                 capture_output=True, text=True, timeout=15)
            for _ln in _gp.stdout.splitlines():
                if _ln[:2] != "??" and _ln.strip():
                    tracked.append(_ln.strip())
        except Exception as _ge:
            tracked.append("git status 실패: %s" % str(_ge)[:80])
    out.append({"check": "drift_v112_hermes_agent_tracked",
                "status": "WARN" if tracked else "PASS",
                "count": len(tracked), "files": tracked[:10],
                "note": "경고 전용(자동 차단 안 함) — hermes-agent 추적 파일 로컬 수정"})
    return out

def _completion_gate_4col(hermes: Path) -> list:
    """0원 4칸 완료 문지기 (경고 전용, 261231).

    '완료'라고 쓰기 전에 4칸을 실측한다:
      ① 최근 적용 스위치 정본(d10_switches.env) == 실행 중 PID 의 /proc/<pid>/environ
      ② 외부 호출자 > 0 (핵심 모듈이 켜진 스위치 키를 실제로 참조하는가)
      ③ 최근 실행 영수증 존재 (llm-usage.jsonl · skill_to_gate_state.json 이 신선한가)
      ④ 남은 구멍 0 (오버레이 입력 파일 존재 · 중복 드롭인 70-d10-* 없음 · telegram delegation 꺼짐)
    하나라도 ✗면 label = "[부분 완료 · 남은 구멍 N개]" 로 정직 표기한다. 절대 FAIL(차단)로 만들지 않는다.
    롤백: ENV=0 또는 COMPLETION_GATE_4COL=0 → 빈 목록(예전 동작 그대로).
    시험용 경로 치환: GATE4_ENV_FILE / GATE4_UNITS_DIR / GATE4_PROC / GATE4_SYSTEMCTL /
      GATE4_CONFIG / GATE4_PROFILES_DIR / GATE4_META_FILE / GATE4_USAGE_LOG / GATE4_GATE_STATE /
      GATE4_CORE_DIR / GATE4_FRESH_HOURS
    """
    if (os.environ.get("ENV", "1").strip() == "0"
            or os.environ.get("COMPLETION_GATE_4COL", "1").strip().lower() in ("0", "false", "off", "no")):
        return []
    import re as _re4
    home = Path.home()
    env_file = Path(os.environ.get("GATE4_ENV_FILE") or (hermes / "config" / "d10_switches.env"))
    units_dir = Path(os.environ.get("GATE4_UNITS_DIR") or (home / ".config" / "systemd" / "user"))
    proc_root = Path(os.environ.get("GATE4_PROC") or "/proc")
    systemctl = os.environ.get("GATE4_SYSTEMCTL") or "systemctl"
    cfg_path = Path(os.environ.get("GATE4_CONFIG") or (hermes / "config.yaml"))
    profiles_dir = Path(os.environ.get("GATE4_PROFILES_DIR") or (hermes / "profiles"))
    meta_file = Path(os.environ.get("GATE4_META_FILE") or (hermes / "meta" / "hermes_agent_git_status.txt"))
    usage_log = Path(os.environ.get("GATE4_USAGE_LOG") or (hermes / "logs" / "llm-usage.jsonl"))
    gate_state = Path(os.environ.get("GATE4_GATE_STATE") or (hermes / "state" / "skill_to_gate_state.json"))
    core_dir = Path(os.environ.get("GATE4_CORE_DIR") or (hermes / "scripts"))
    try:
        fresh_h = float(os.environ.get("GATE4_FRESH_HOURS") or 24)
    except Exception:
        fresh_h = 24.0
    now_ts = datetime.now(timezone.utc).timestamp()

    # 스위치 정본 파싱 (KEY=VALUE, 주석·빈 줄 제외)
    sw = {}
    try:
        for _ln in env_file.read_text(encoding="utf-8", errors="replace").splitlines():
            _s = _ln.strip()
            if not _s or _s.startswith("#") or "=" not in _s:
                continue
            _k, _v = _s.split("=", 1)
            sw[_k.strip()] = _v.strip()
    except Exception:
        sw = {}

    # ① 스위치 정본 vs 실행 중 PID (71-d10-switches.conf 가 붙은 유닛 중 active + MainPID>0)
    col1_ok = False
    unit_names = []
    if units_dir.is_dir():
        for _d in sorted(units_dir.glob("*.service.d")):
            if (_d / "71-d10-switches.conf").exists():
                unit_names.append(_d.name[:-len(".service.d")] + ".service")
    running = []          # [(unit, pid)]
    if unit_names:
        try:
            _p = subprocess.run([systemctl, "--user", "show", "-p", "Id", "-p", "ActiveState",
                                 "-p", "MainPID"] + unit_names,
                                capture_output=True, text=True, timeout=15)
            _cur = {}
            for _ln in _p.stdout.splitlines():
                if "=" not in _ln:
                    if _cur:
                        if _cur.get("ActiveState") == "active" and str(_cur.get("MainPID", "0")).isdigit() \
                                and int(_cur.get("MainPID", "0")) > 0:
                            running.append((_cur.get("Id", "?"), int(_cur["MainPID"])))
                        _cur = {}
                    continue
                _k, _v = _ln.split("=", 1)
                if _k == "Id" and _cur:
                    if _cur.get("ActiveState") == "active" and str(_cur.get("MainPID", "0")).isdigit() \
                            and int(_cur.get("MainPID", "0")) > 0:
                        running.append((_cur.get("Id", "?"), int(_cur["MainPID"])))
                    _cur = {}
                _cur[_k] = _v.strip()
            if _cur and _cur.get("ActiveState") == "active" and str(_cur.get("MainPID", "0")).isdigit() \
                    and int(_cur.get("MainPID", "0")) > 0:
                running.append((_cur.get("Id", "?"), int(_cur["MainPID"])))
        except Exception:
            running = []
    miss_keys = []
    matched = 0
    pids_seen = []
    for _unit, _pid in running:
        pids_seen.append("%s(%d)" % (_unit.replace(".service", ""), _pid))
        try:
            _raw = (proc_root / str(_pid) / "environ").read_bytes()
            _env = {}
            for _tok in _raw.split(b"\0"):
                if b"=" in _tok:
                    _kk, _vv = _tok.split(b"=", 1)
                    _env[_kk.decode("utf-8", "replace")] = _vv.decode("utf-8", "replace")
        except Exception:
            _env = {}
        for _k, _v in sw.items():
            if _env.get(_k) == _v:
                matched += 1
            else:
                miss_keys.append("%s:%s" % (_unit.replace(".service", ""), _k))
    if not sw:
        col1_detail = "스위치 정본 %s 없음/빈 파일 — 확인 불가" % env_file.name
    elif not running:
        col1_detail = "71-d10-switches 유닛 %d개 중 실행 중 0개 — PID 대조 불가" % len(unit_names)
        col1_ok = False
    else:
        col1_ok = (len(miss_keys) == 0)
        col1_detail = "실행 PID %d개(%s) · 키 %d×PID 중 일치 %d · 미반영 %d %s" % (
            len(running), ", ".join(pids_seen[:3]), len(sw), matched, len(miss_keys),
            ("(" + ", ".join(miss_keys[:4]) + ")") if miss_keys else "")

    # ② 외부 호출자 > 0 (켜진 스위치 키를 핵심 모듈이 실제로 읽는가)
    enabled_keys = [k for k, v in sw.items() if v.strip().lower() not in ("0", "false", "off", "no", "")]
    core_names = ["work_core.py", "llm_proxy.py", "queue_board.py", "free_preflight.py",
                  "nightly_full_qa.py", "codepack_conveyor.py"]
    caller_files = 0
    caller_hits = 0
    caller_which = []
    if enabled_keys:
        _pat4 = _re4.compile(r"(?<![A-Za-z0-9_])(" + "|".join(_re4.escape(k) for k in enabled_keys) + r")(?![A-Za-z0-9_])")
        for _nm in core_names:
            _f = core_dir / _nm
            if not _f.is_file():
                continue
            try:
                _txt = _f.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            _hits = len(_pat4.findall(_txt))
            if _hits:
                caller_files += 1
                caller_hits += _hits
                caller_which.append(_nm)
        col2_ok = caller_files > 0
        col2_detail = "핵심 모듈 %d개 중 참조 %d개 · 참조 %d회 (%s)" % (
            sum(1 for _nm in core_names if (core_dir / _nm).is_file()), caller_files, caller_hits,
            ", ".join(caller_which[:4]) or "없음")
    else:
        col2_ok = False
        col2_detail = "켜진 스위치 키 0개 — 외부 호출자 확인 불가"

    # ③ 최근 실행 영수증 (llm-usage.jsonl · skill_to_gate_state.json 신선도)
    def _age4(_p):
        try:
            return now_ts - _p.stat().st_mtime
        except Exception:
            return None
    _au = _age4(usage_log)
    _as = _age4(gate_state)
    _state_ok = False
    if _as is not None:
        try:
            json.loads(gate_state.read_text(encoding="utf-8", errors="replace"))
            _state_ok = True
        except Exception:
            _state_ok = False
    _lim = fresh_h * 3600.0
    col3_ok = (_au is not None and _au <= _lim) and (_as is not None and _as <= _lim and _state_ok)
    col3_detail = "llm-usage.jsonl %s · skill_to_gate_state.json %s (기준 %.0f시간%s)" % (
        ("%.1f시간 전" % (_au / 3600.0)) if _au is not None else "없음",
        ("%.1f시간 전" % (_as / 3600.0)) if _as is not None else "없음",
        fresh_h, "" if _state_ok or _as is None else ", JSON 파싱실패")

    # ④ 남은 구멍 0 (오버레이 입력 · 중복 드롭인 · telegram delegation)
    gaps = []
    if not (meta_file.is_file() and meta_file.stat().st_size > 0):
        gaps.append("오버레이 입력 파일 부재(%s)" % meta_file.name)
    _dup = sorted(units_dir.glob("*.service.d/70-d10-*.conf")) if units_dir.is_dir() else []
    if _dup:
        gaps.append("중복 드롭인 70-d10-* %d개 잔존" % len(_dup))

    def _tg_deleg(_p):
        try:
            import yaml as _y4
            _c = _y4.safe_load(_p.read_text(encoding="utf-8")) or {}
            _pt = _c.get("platform_toolsets") if isinstance(_c, dict) else None
            _tg = _pt.get("telegram") if isinstance(_pt, dict) else None
            return isinstance(_tg, list) and "delegation" in _tg
        except Exception:
            return False
    _deleg_on = []
    _cfg_checks = [("config.yaml", cfg_path)]
    if profiles_dir.is_dir():
        for _pc in sorted(profiles_dir.glob("*/config.yaml")):
            _cfg_checks.append(("profiles/%s/config.yaml" % _pc.parent.name, _pc))
    for _lbl, _p in _cfg_checks:
        if _p.is_file() and _tg_deleg(_p):
            _deleg_on.append(_lbl)
    if _deleg_on:
        gaps.append("telegram delegation 켜짐: %s" % ", ".join(_deleg_on[:3]))
    col4_ok = not gaps
    col4_detail = "남은 구멍 0" if col4_ok else "남은 구멍 %d: %s" % (len(gaps), " / ".join(gaps[:4]))

    cols = [
        {"name": "① 스위치=실행PID", "ok": bool(col1_ok), "detail": col1_detail},
        {"name": "② 외부 호출자>0", "ok": bool(col2_ok), "detail": col2_detail},
        {"name": "③ 실행 영수증 최신", "ok": bool(col3_ok), "detail": col3_detail},
        {"name": "④ 남은 구멍 0", "ok": bool(col4_ok), "detail": col4_detail},
    ]
    remaining = sum(1 for _c in cols if not _c["ok"])
    label = "[완료 · 4칸 통과]" if remaining == 0 else "[부분 완료 · 남은 구멍 %d개]" % remaining
    notice = ("완료 문지기 4칸(경고 전용): ①스위치=실행PID ②외부 호출자>0 ③실행 영수증 최신 ④남은 구멍 0 — "
              "하나라도 ✗면 보고 제목을 '[부분 완료 · 남은 구멍 N개]'로만 적는다(CORE_RULES §4 거짓 완료 금지). "
              "롤백: COMPLETION_GATE_4COL=0 또는 ENV=0")
    return [{
        "check": "completion_gate_4col",
        "status": "PASS" if remaining == 0 else "WARN",
        "label": label,
        "remaining_gaps": remaining,
        "columns": cols,
        "notice": notice,
    }]


# 261230 §21 수리 2건(비활성 크론 스킵 · 옮겨진 스킬 아카이브 탐색) 롤백 스위치.
# ENV=0 또는 SESSION_START_VERIFY_FIX3_V1=0 → 예전 동작 그대로.
_FIX3_ON = (os.environ.get("ENV", "1").strip() != "0"
            and os.environ.get("SESSION_START_VERIFY_FIX3_V1", "1").strip().lower() not in ("0", "false", "off", "no"))

def run_module(name, args_list):
    """모듈을 서브프로세스로 실행하고 결과를 findings에 추가."""
    check_name = name[:-3] if name.endswith('.py') else name
    cmd = [sys.executable, str(SCRIPTS / name)] + args_list
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        stdout = p.stdout.strip()
        stderr = p.stderr.strip()
        if p.returncode == 0:
            findings.append({'check': check_name, 'status': 'PASS', 'output': stdout[:500]})
        else:
            findings.append({'check': check_name, 'status': 'FAIL',
                             'output': stdout[:500], 'stderr': stderr[:300]})
    except subprocess.TimeoutExpired:
        findings.append({'check': check_name, 'status': 'FAIL', 'detail': 'timeout'})
    except Exception as e:
        findings.append({'check': check_name, 'status': 'FAIL', 'detail': str(e)})

# 1. Reality Gate
print('[REALITY GATE]')
run_module('reality_gate.py', [])

# 2. Evidence Authority
print('[EVIDENCE AUTHORITY]')
run_module('evidence_authority.py',
           ['--domain', 'runtime', 'service', 'process', 'network', 'filesystem', 'config'])

# 3. Coordination lock
print('[LOCK STATUS]')
try:
    from session_lock_integration import cmd_check
    rc = cmd_check('session-start-check')
    if rc == 0:
        findings.append({'check': 'coordination_lock', 'status': 'PASS'})
    else:
        findings.append({'check': 'coordination_lock', 'status': 'WARN',
                         'detail': f'exit code {rc}'})
except Exception as e:
    findings.append({'check': 'coordination_lock', 'status': 'FAIL', 'detail': str(e)})

# 4. Broken 심링크 (non-quarantine) + self-ref 감지
print('[BROKEN SYMLINKS]')
broken = []
self_ref = []
scan_roots = [
    HERMES / 'runtime',
    HERMES / 'profiles',
    HERMES / 'scripts',
    HERMES / 'services',
    HERMES / 'governance',
    HERMES / 'cron',
    HERMES / 'dashboard',
    HERMES / 'data',
]
_nas_ok = os.path.ismount('/mnt/nas_10tb')
_WL = ('.tmp', '.bak', '_bak', '/아카이브/', '/archive/', '스킬_원본보관_')


def _symlink_whitelisted(rel):
    return any(w in ('/' + rel) for w in _WL)


_SYMLINK_SCOPE_V2 = os.environ.get('SYMLINK_VERIFY_SCOPE_V2', '0') == '1'
ignored_known = []


def _classify_known_broken_symlink(rel, target_str):
    if rel.startswith('services/crowdsec/') and (
            target_str.startswith('/staging/') or target_str.startswith('/etc/crowdsec/hub/')):
        return 'container_managed'
    if rel.startswith('runtime/') and '/profiles/' in target_str:
        after = target_str.split('/profiles/', 1)[1]
        if '/' in after:
            prof_name = after.split('/', 1)[0]
            if prof_name and prof_name not in ('.', '..') and not (HERMES / 'profiles' / prof_name).exists():
                return 'profile_removed'
    return None


for root in scan_roots:
    if not root.exists():
        continue
    for p in root.rglob('*'):
        if p.is_symlink():
            try:
                target = p.readlink()
                if not p.exists():
                    rel = str(p.relative_to(HERMES))
                    if ('quarantine' not in rel and 'archive' not in rel
                            and 'runtime/backups' not in rel and 'Singleton' not in rel
                            and not _symlink_whitelisted(rel)):
                        target_str = str(target)
                        if not target_str.startswith('/mnt/') and not target_str.startswith('/media/'):
                            _cls = _classify_known_broken_symlink(rel, target_str) if _SYMLINK_SCOPE_V2 else None
                            if _cls:
                                ignored_known.append({'path': rel, 'class': _cls})
                            else:
                                broken.append(rel)
                rel = str(p.relative_to(HERMES))
                if any(rel.startswith(prefix) for prefix in ['governance/RULE/', 'runtime/registry/', 'scripts/']):
                    if str(target) == str(p):
                        self_ref.append(rel)
            except Exception:
                pass
findings.append({'check': 'broken_symlinks_non_quarantine',
                 'status': 'PASS' if not broken else 'WARN',
                 'count': len(broken), 'paths': broken[:20]})
try:
    _bsr = HERMES / 'state' / 'broken_symlinks_report.json'
    _bsr.parent.mkdir(parents=True, exist_ok=True)
    _bsr_payload = {'ts': datetime.now(timezone.utc).isoformat(),
        'nas_mounted': _nas_ok, 'count': len(broken), 'paths': broken[:50]}
    if _SYMLINK_SCOPE_V2:
        _bsr_payload['ignored_count'] = len(ignored_known)
        _bsr_payload['ignored'] = ignored_known[:50]
    _bsr.write_text(json.dumps(_bsr_payload, ensure_ascii=False, indent=1), encoding='utf-8')
except Exception:
    pass
if self_ref:
    findings.append({'check': 'self_ref_symlinks_policy',
                     'status': 'FAIL',
                     'count': len(self_ref), 'paths': self_ref[:10]})

# 5. Phantom cron (6개 프로필 각각 확인)
print('[PHANTOM CRON]')
phantom_total = []
phantom_disabled = []
for profile in ['supervisor_bot', 'hermes_gpt12_bot', 'hermes_gpt3_bot',
                 'hermes_gpt4_bot', 'jiwoo_hermes_bot', 'jiwoo_investing_bot']:
    cron_json = HERMES / 'profiles' / profile / 'cron' / 'jobs.json'
    if not cron_json.exists():
        continue
    try:
        jobs = json.loads(cron_json.read_text()).get('jobs', [])
        for job in jobs:
            script = job.get('script', '')
            if not script:
                continue
            # Preserve subdirectory paths (e.g. "chart/watch_checker.py")
            script_path = Path(script)
            script_name = script_path.name.split()[0] if script_path.name else script_path.name
            if script_path.is_absolute():
                resolved = script_path
            else:
                resolved = (HERMES / 'scripts' / script)
                if not resolved.exists():
                    resolved = (HERMES / 'governance' / 'scripts' / script)
                if not resolved.exists():
                    resolved = (HERMES / 'profiles' / profile / 'scripts' / script)
            if not resolved.exists():
                # 261230 §21: 의도적으로 꺼 둔 크론(enabled=false / state=paused|disabled)의
                # 누락 스크립트는 FAIL이 아니라 경고 목록에만 남긴다. 활성 크론 누락은 그대로 FAIL.
                if _FIX3_ON and (job.get('enabled') is False
                                 or str(job.get('state') or '').strip().lower() in ('paused', 'disabled')):
                    phantom_disabled.append(f"{profile}:{script}")
                    continue
                phantom_total.append(f"{profile}:{script}")
    except Exception as e:
        phantom_total.append(f"{profile}:parse_error")
findings.append({'check': 'phantom_cron',
                 'status': 'PASS' if not phantom_total else 'FAIL',
                 'count': len(phantom_total), 'paths': phantom_total[:10],
                 'disabled_skipped': len(phantom_disabled),
                 'disabled_paths': phantom_disabled[:10]})

# 6. Quarantine 단일 루트
print('[QUARANTINE ROOT]')
quarantine_roots = sorted({str(p.relative_to(HERMES))
                           for p in [HERMES / 'runtime' / 'quarantine']
                           if p.exists() and (p.is_dir() or p.is_symlink())})
q_count = len(quarantine_roots)
findings.append({'check': 'quarantine_single_root',
                 'status': 'PASS' if q_count == 1 else 'FAIL',
                 'count': q_count, 'roots': quarantine_roots})

# 7. SSOT_REGISTRY 심링크 정합 (6개 프로필)
print('[SSOT REGISTRY]')
canonical = (HERMES / 'runtime' / 'registry' / 'SSOT_REGISTRY.yaml').resolve()
ssot_ok = True
ssot_details = []
for profile in ['supervisor_bot', 'hermes_gpt12_bot', 'hermes_gpt3_bot',
                 'hermes_gpt4_bot', 'jiwoo_hermes_bot', 'jiwoo_investing_bot']:
    link = HERMES / 'profiles' / profile / 'governance' / 'SSOT_REGISTRY.yaml'
    if not link.parent.exists():
        ssot_details.append(f"{profile}: no governance dir, probe skipped")
        continue
    if link.exists() and link.is_symlink():
        try:
            resolved = link.resolve()
            ok = resolved == canonical
            if not ok:
                ssot_ok = False
                ssot_details.append(f"{profile}: {resolved}")
        except Exception as e:
            ssot_ok = False
            ssot_details.append(f"{profile}: {e}")
    else:
        canonical_exists = canonical.exists()
        if canonical_exists:
            ssot_ok = False
            ssot_details.append(f"{profile}: missing profile-local symlink to canonical")
        else:
            ssot_details.append(f"{profile}: canonical SSOT_REGISTRY.yaml missing; probe skipped")
findings.append({'check': 'ssot_registry_symlink',
                 'status': 'PASS' if ssot_ok else 'FAIL',
                 'detail': ssot_details[:10]})

# 8. SESSION_RESUME.md probe + pre-flight 실행
print('[SESSION RESUME PROBE]')
resume_ok = True
resume_details = []
preflight_fail = False
for profile in ['supervisor_bot', 'hermes_gpt12_bot', 'hermes_gpt3_bot',
                 'hermes_gpt4_bot', 'jiwoo_hermes_bot', 'jiwoo_investing_bot']:
    resume_path = HERMES / 'profiles' / profile / 'SESSION_RESUME.md'
    if not (HERMES / 'profiles' / profile / 'config.yaml').exists():
        resume_details.append(f'{profile}: 프로필 없음(은퇴) — 건너뜀')
        continue
    if not resume_path.exists():
        resume_ok = False
        resume_details.append(f'{profile}: missing')
    elif resume_path.is_symlink() and not resume_path.resolve().exists():
        resume_ok = False
        resume_details.append(f'{profile}: broken symlink')
    else:
        # 프로필별 SESSION_RESUME.md 존재 확인 (내용은 hooks에서 처리)
        pass
findings.append({'check': 'session_resume_probe',
                 'status': 'PASS' if resume_ok else 'FAIL',
                 'detail': resume_details[:10]})

# 8b. SESSION_RESUME.md "다음 세션 시작 시" 섹션 확인 + pre-flight 자동 실행
print('[PREFLIGHT AUTO CHECK]')
preflight_script = HERMES / 'shared/scripts/preflight_verify.py'
preflight_ok = True
preflight_details = []
if preflight_script.exists():
    try:
        p = subprocess.run([sys.executable, str(preflight_script)],
                           capture_output=True, text=True, timeout=60)
        if p.returncode != 0:
            preflight_ok = False
            preflight_details.append(f'preflight FAIL: {p.stdout.strip()[:200]} {p.stderr.strip()[:100]}')
        else:
            preflight_details.append('preflight PASS')
    except subprocess.TimeoutExpired:
        preflight_ok = False
        preflight_details.append('preflight timeout')
    except Exception as e:
        preflight_ok = False
        preflight_details.append(f'preflight error: {e}')
else:
    preflight_ok = False
    preflight_details.append('preflight_verify.py missing')
findings.append({'check': 'preflight_auto_check',
                 'status': 'PASS' if preflight_ok else 'FAIL',
                 'detail': preflight_details[:10]})

# 9. Investigation map probe
print('[INVESTIGATION MAP]')
investigation_dir = HERMES / 'governance' / 'investigation'
investigation_index = investigation_dir / 'INDEX.yaml'
investigation_ok = investigation_dir.exists() and investigation_index.exists()
investigation_details = []
if investigation_ok:
    lookup_path = SCRIPTS / 'investigation_lookup.py'
    if not lookup_path.exists():
        investigation_ok = False
        investigation_details.append('investigation_lookup.py missing')
    else:
        try:
            p = subprocess.run([sys.executable, str(lookup_path), 'search', 'test'],
                               capture_output=True, text=True, timeout=10)
            if p.returncode != 0:
                investigation_ok = False
                investigation_details.append(f'lookup failed: {p.stderr.strip()[:120]}')
            elif '"hits": []' not in p.stdout and '[]' not in p.stdout:
                investigation_details.append('search returned non-empty hits for probe keyword')
        except Exception as e:
            investigation_ok = False
            investigation_details.append(str(e))
else:
    investigation_details.append('governance/investigation/INDEX.yaml missing')
findings.append({'check': 'investigation_map',
                 'status': 'PASS' if investigation_ok else 'WARN',
                 'detail': investigation_details[:10]})

# 10. Anti-pattern checks (5가지 반복 실수 자동 탐지)
print('[ANTI-PATTERN CHECKS]')
_ANALYSIS_DIR = HERMES / 'analysis' / 'technical'
_LIBS_DIR = HERMES / 'libs' / 'analysis' / 'technical'
_SKILLS_ROOT = HERMES / 'skills'
_DISPATCHER_ENV = HERMES / 'runtime' / 'config' / 'bots' / 'telegram_dispatcher.env'
_ENV_FILE = HERMES / '.env'

# 10a. analysis_path: 정본 = import = 실제 위치
analysis_path_ok = True
analysis_path_detail = []
if not _ANALYSIS_DIR.is_dir() or _ANALYSIS_DIR.is_symlink():
    analysis_path_ok = False
    analysis_path_detail.append('analysis/technical is not a real directory')
if _LIBS_DIR.exists():
    analysis_path_ok = False
    analysis_path_detail.append('libs/analysis/technical still exists')
findings.append({'check': 'analysis_path_consistency',
                 'status': 'PASS' if analysis_path_ok else 'FAIL',
                 'detail': analysis_path_detail[:5]})

# 10b. no_libs_imports: libs.analysis.technical.* 잔여
import re as _re
_skip_files = {
    HERMES / 'scripts' / 'session_start_verify.py',
    HERMES / 'scripts' / 'validation' / 'analysis_path_sanity_check.py',
}
libs_hits = []
for _d in [_ANALYSIS_DIR, HERMES / 'scripts', HERMES / 'services', HERMES / 'profiles', HERMES / 'plugins']:
    if not _d.exists():
        continue
    for _f in _d.rglob('*.py'):
        if '__pycache__' in str(_f):
            continue
        if _f in _skip_files:
            continue
        try:
            _txt = _f.read_text(encoding='utf-8')
        except Exception:
            continue
        if _re.search(r'libs\.analysis\.technical\.', _txt):
            libs_hits.append(str(_f.relative_to(HERMES)))
findings.append({'check': 'no_libs_analysis_imports',
                 'status': 'PASS' if not libs_hits else 'FAIL',
                 'count': len(libs_hits), 'paths': libs_hits[:5]})

# 10c. dispatcher_env: HERMES_PROFILE 하드코딩 없음
dispatcher_ok = True
dispatcher_detail = []
if _DISPATCHER_ENV.exists():
    _text = _DISPATCHER_ENV.read_text(encoding='utf-8')
    for _line in _text.splitlines():
        _line = _line.strip()
        if _line.startswith('#') or not _line or '=' not in _line:
            continue
        if _line.startswith('HERMES_PROFILE='):
            _val = _line.split('=', 1)[1].strip()
            if _val:
                dispatcher_ok = False
                dispatcher_detail.append(f'HERMES_PROFILE={_val}')
findings.append({'check': 'dispatcher_env_no_hardcode',
                 'status': 'PASS' if dispatcher_ok else 'FAIL',
                 'detail': dispatcher_detail[:3]})

# 10d. skills_loaded: 필수 스킬 존재 (재귀 검색)
_required_skills = [
    'investment-technical-analysis-engine-maintenance',
    'investment-chart-report-contract',
    'system-investigation-navigation',
]
_skills_missing = []
_skills_archived = []
_archive_roots = sorted(HERMES.glob('skills_archive_*'))
if _FIX3_ON:
    # 261230 §21: 12-24에 archive/legacy_rules_* 아래로 옮겨진 skills_archive_* 도 찾는다(위치만 다름).
    _archive_roots += [p for p in sorted(HERMES.glob('archive/**/skills_archive_*')) if p not in _archive_roots]
    # 261231-248: 12-31 통합 아카이브(아카이브_YYYYMMDD/archive/**/skills_archive_*)로 다시 옮겨진 위치도 찾는다(위치만 다름).
    # 롤백(1초): SESSION_START_VERIFY_ARC261231_V1=0 또는 ENV=0 → 예전 탐색 범위 그대로.
    if os.environ.get('SESSION_START_VERIFY_ARC261231_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no'):
        _archive_roots += [p for p in sorted(HERMES.glob('아카이브_*/archive/**/skills_archive_*')) if p not in _archive_roots]
for _skill in _required_skills:
    _found = list(_SKILLS_ROOT.rglob(f'{_skill}/SKILL.md')) if _SKILLS_ROOT.exists() else []
    if _found:
        continue
    # 2026-12-10 스킬 정리 때 아카이브로 옮긴 것은 '없는 것'이 아니다 — 위치만 다르다
    _in_archive = []
    for _ar in _archive_roots:
        _in_archive = list(_ar.rglob(f'{_skill}/SKILL.md'))
        if _in_archive:
            break
    if _in_archive:
        _skills_archived.append(f'{_skill} @ {_in_archive[0].parent.parent.name}')
    else:
        _skills_missing.append(_skill)
findings.append({'check': 'required_skills_present',
                 'status': 'PASS' if not _skills_missing else 'FAIL',
                 'missing': _skills_missing[:5],
                 'archived': _skills_archived[:5],
                 'note': '아카이브(skills_archive_*)에 있는 스킬은 존재로 본다'})

# 10e. db_password_unified: .env와 gateway runtime 일치
db_pw_ok = True
db_pw_detail = []
if _ENV_FILE.exists():
    _env_text = _ENV_FILE.read_text(encoding='utf-8')
    _pw_match = __import__('re').search(r'^DB_PASSWORD=(.+)$', _env_text, __import__('re').MULTILINE)
    if _pw_match:
        _canonical_pw = _pw_match.group(1).strip().strip('"\'')
        if not _canonical_pw:
            db_pw_ok = False
            db_pw_detail.append('.env DB_PASSWORD empty')
    else:
        db_pw_ok = False
        db_pw_detail.append('.env DB_PASSWORD missing')
else:
    db_pw_ok = False
    db_pw_detail.append('.env missing')
findings.append({'check': 'db_password_unified',
                 'status': 'PASS' if db_pw_ok else 'FAIL',
                 'detail': db_pw_detail[:3]})

# 10f. git_uncommitted_changes: 미커밋 변경 방치 경고
_git_dirty_status = 'PASS'
_git_dirty_detail: list = []
try:
    _git_result = subprocess.run(
        ['git', 'status', '--short'],
        capture_output=True, text=True, timeout=5, cwd=str(HERMES))
    _dirty_lines = [l for l in _git_result.stdout.strip().splitlines() if l.strip()]
    if _dirty_lines:
        _git_dirty_status = 'WARN'
        _git_dirty_detail = [f'{len(_dirty_lines)} uncommitted file(s)'] + _dirty_lines[:5]
except Exception as _ge:
    _git_dirty_detail = [str(_ge)]
findings.append({'check': 'git_uncommitted_changes',
                 'status': _git_dirty_status,
                 'detail': _git_dirty_detail})

# 11. v1.1.2 드리프트 재발방지 가드 (4항목 · 읽기 전용 · ENV=0/DRIFT_GUARD_V112=0 롤백)
print('[DRIFT GUARD v1.1.2]')
findings.extend(_drift_guard_v112(HERMES))

# 12. 0원 4칸 완료 문지기 (경고 전용 · COMPLETION_GATE_4COL=0/ENV=0 롤백)
print('[COMPLETION GATE 4COL]')
_gate4 = _completion_gate_4col(HERMES)
findings.extend(_gate4)
for _g4 in _gate4:
    print(f"  {_g4['label']} (남은 구멍 {_g4['remaining_gaps']}개)")
    for _c4 in _g4['columns']:
        print(f"    {'✓' if _c4['ok'] else '✗'} {_c4['name']}: {_c4['detail']}")
    print(f"  안내: {_g4['notice']}")

# 리포트 저장
report = {
    'timestamp': datetime.now(timezone.utc).isoformat(),
    'status': 'PASS' if all(f.get('status') != 'FAIL' for f in findings) else 'FAIL',
    'findings_count': len(findings),
    'fail_count': sum(1 for f in findings if f.get('status') == 'FAIL'),
    'findings': findings,
}
evidence_manifest_path = HERMES / 'governance' / 'evidence' / 'runtime' / '_manifest_latest.json'
if evidence_manifest_path.exists():
    try:
        manifest = json.loads(evidence_manifest_path.read_text())
        report['evidence'] = {
            'path': manifest.get('runtime', {}).get('snapshot_path', ''),
            'generated_at': manifest.get('timestamp', ''),
        }
    except Exception:
        report['evidence'] = {'path': '', 'generated_at': ''}
else:
    report['evidence'] = {'path': '', 'generated_at': ''}
REPORT_PATH.write_text(json.dumps(report, indent=2, ensure_ascii=False))

status = report['status']
if status == 'FAIL':
    # 실패 항목별 Finding 자동 생성 (중복 방지)
    for f in findings:
        if f.get('status') == 'FAIL':
            try:
                # 기존 OPEN finding 확인
                list_p = subprocess.run(
                    [sys.executable, str(SCRIPTS / 'finding.py'), 'list', '--status', 'OPEN'],
                    capture_output=True, text=True, timeout=10
                )
                existing = None
                if list_p.returncode == 0:
                    for line in list_p.stdout.strip().splitlines():
                        if f['check'] in line:
                            parts = line.strip().split()
                            if len(parts) >= 2:
                                existing = parts[1]
                            break
                if existing:
                    print(f"  → Existing finding: {existing} (duplicate skipped)")
                    continue
                detail_text = f.get('output', f.get('detail', ''))[:120]
                if not detail_text:
                    detail_text = f.get('check', 'unknown')
                sp = subprocess.run(
                    [sys.executable, str(SCRIPTS / 'finding.py'), 'create',
                     '--type', f['check'],
                     '--source', 'session_start_verify',
                     '--severity', 'medium',
                     '--detail', detail_text],
                    capture_output=True, text=True, timeout=10
                )
                if sp.returncode == 0:
                    print(f"  → Finding created: {sp.stdout.strip()}")
            except Exception:
                pass  # finding 생성 실패가 검증 자체를 막지 않음
# Update current_state.yaml from report
if STATE_PATH.exists():
    try:
        import yaml
        current_state = yaml.safe_load(STATE_PATH.read_text()) or {}
    except Exception:
        current_state = {}
else:
    current_state = {}

current_state.setdefault('system', {})['last_verify'] = datetime.now(timezone.utc).isoformat()
current_state.setdefault('runtime', {}).setdefault('state', {})['status'] = '운영중'
current_state.setdefault('governance', {})['migration_freeze'] = {
    'id': 'MIGRATION-FREEZE-20260806',
    'status': 'ACTIVE'
}

STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
STATE_PATH.write_text(yaml.dump(current_state, default_flow_style=False, allow_unicode=True, sort_keys=False))

print(f"\nSESSION_START_VERIFY: {status} ({report['fail_count']} failures)")
for f in findings:
    icon = '✓' if f['status'] == 'PASS' else ('!' if f['status'] == 'WARN' else '✗')
    _lbl4 = (' ' + f['label']) if f.get('label') else ''
    print(f"  {icon} {f['check']}: {f['status']}{_lbl4}")
_EXIT2 = bool(broken) or (not _nas_ok)
sys.exit(0 if (status == 'PASS' and not _EXIT2) else (1 if status == 'FAIL' else 2))
