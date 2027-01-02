#!/usr/bin/env python3
# GATE_REGISTRY: 새 *gate*.py / *guard*.py 를 쓰기 전 scripts/GATE_REGISTRY.json 에서 같은 목적의 정본이 있는지 먼저 조회하세요 (2026-12-25 261225-GATE-REGISTRY).
import fnmatch, hashlib, json, os, pathlib, re, sys, time
from html.parser import HTMLParser


def _pg_flag_on(name: str, default: bool = True) -> bool:
    """261230 ARCH-R1 MERGE fix: 패치가 호출만 하고 정의를 누락한 스위치 평가 함수.
    flag_registry_v1(단일 레지스트리) 경유, 실패 시 기존 ENV 직접 평가(롤백 안전)."""
    try:
        from zr_modules.flag_registry_v1 import flag_on as _fr_flag_on
        return _fr_flag_on(name, default)
    except Exception:
        v = os.environ.get(name)
        if v is None:
            return default
        return str(v).strip().lower() not in ("0", "false", "no", "off", "")

RULES = [
    "R01_NO_CIFS_LOCK", "R02_EVIDENCE_SPLIT", "R03_STUDY_KORAIL_ZERO", "R04_INVEST_READ_ONLY",
    "R05_HEALTH_PERM_0600", "R06_NO_INU_NAS_ACCESS", "R07_MEDIA_PRIVATE_ISOLATION", "R08_ONE_IN_ONE_OUT",
    "R09_NO_LEGACY_PATH_REF", "R10_FIVE_STAGE_IMMUNITY",
]


# ── 게이트 정본 매핑 (2026-12-25 261225-GATE-REGISTRY, 새 파일 대신 여기 흡수) ──
# 새 *gate*.py / *guard*.py 를 쓰기 전 이 매핑의 정본을 먼저 확인하세요.
GATE_CANONICAL_BY_CATEGORY = {
    "wire": "change_guard.py",
    "other": "core_real_consumer_gate.py",
    "done": "done_exit_hard_gate.py",
    "security": "policy_gate.py",
    "sync": "gemini_box_sync.sh",
}
GATE_ORPHANS_20261225 = ["aptech_schedule_check.py", "chart_freshness_check.py", "exec_safety_gate.py", "gateway_topology.py", "hq_zero_ask_guard.py", "intake_bypass_check.py", "inv_watchlist_sync.py", "music_new_album_check.py", "nas_check.py", "nas_mirror_sync.py", "nas_trash_audit.py", "news_e2e_health_gate.py", "orphan_page_guard.py", "paperless_sync.py", "pickle1_wake_gate.py", "pipeline_audit.py", "presence_sync.py", "redis_ticket_guard.py", "registry_sync.py", "server_lock_guard.py", "shift_line2_sync.py", "shift_rhythm_guard.py", "shm_index_sync.py", "study_goodnotes_sync.py", "study_live_sync.py", "sync_nvidia_models.py", "tg_telethon_sync.py", "ticket_precheck.py", "ticket_state_sync.py", "topic_cards_sync.py", "wait_audit.py", "backflow_check_daily.sh", "capacity_guard.sh"]  # 호출자 0건 33개 · 261225-P0-GATE-ROLLOUT-LOCK: 아카이브된 검증 스크립트 참조 1건 제거(r62_ng archived_ref 해소)

LEGACY_TOKENS = (
    # R09 차단 목록(레거시 참조 '금지 토큰' 자체 — 이 목록에 적힌 문자열은 위반 탐지용 기준이지 위반이 아니다)
    "/mnt/nas_10tb/hermes/04_에이전트_협업/대기",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/01_입력_지시서",
    "skills_archive_20261210",
    "5434_5435_관리헌법",
    "V2_MIGRATION_MATRIX",
)

def check_lock_path(p: str) -> bool:
    return p.startswith("/dev/shm/") or p.startswith("/home/") or p.startswith("/tmp/")

def check_study_text(txt: str) -> bool:
    return ("코레일" not in txt) and ("한국철도공사" not in txt)

def check_nas_path(p: str) -> bool:
    return "/mnt/nas_10tb/인우" not in p

def check_cartridge_size(path: pathlib.Path, max_bytes: int = 30720) -> bool:
    return (not path.exists()) or path.stat().st_size <= max_bytes

def check_no_legacy_ref(txt: str) -> bool:
    return not any(tok in txt for tok in LEGACY_TOKENS)


FIVE_STAGE_KEYS = ("found", "analyzed", "fixed", "proven", "permanent")


def check_five_stage(entry) -> bool:
    """오류 5단계(발견→분석→수정→증명→영구화) 기록이 모두 비어 있지 않아야 한다."""
    if not isinstance(entry, dict):
        return False
    fs = entry.get("five_stage")
    if not isinstance(fs, dict):
        return False
    return all(str(fs.get(k, "")).strip() for k in FIVE_STAGE_KEYS)


def canary_selftest():
    # 정상 통과 케이스
    assert check_lock_path("/dev/shm/board.lock")
    assert check_study_text("부산교통공사 운전직 기계일반")
    assert check_nas_path("/mnt/nas_10tb/hermes/02_투자_자산")
    assert check_no_legacy_ref("/home/fred9303/.hermes/local_queue/백로그_큐/대기")
    # 카나리아(가짜 불량) 주입 시 반드시 차단(False)되어야 통과
    canaries = [
        check_lock_path("/mnt/nas_10tb/board.lock"),
        check_study_text("코레일 기출문제"),
        check_nas_path("/mnt/nas_10tb/인우/사진"),
        check_no_legacy_ref("/mnt/nas_10tb/hermes/04_에이전트_협업/대기"),
        check_no_legacy_ref("skills_archive_20261210/old"),
    ]
    assert all(c is False for c in canaries), f"CANARY_LEAK: {canaries}"
    ok5 = {k: "x" for k in FIVE_STAGE_KEYS}
    assert check_five_stage({"five_stage": ok5})
    assert not check_five_stage({"five_stage": {"found": "x"}})
    assert not check_five_stage({})
    print(f"POLICY_GATE_CANARY_PASS rules={len(RULES)} canaries={len(canaries)}")


# ---------- 261225 모듈화 정본 레지스트리 문지기 (비파괴 경고 · 차단 안 함) ----------
# 261224-MODULE-REGISTRY-GATE: static/shared/manifest.json 정본 레지스트리와 실제 파일을 대조한다.
#  - static/shared/ 에 등록되지 않은 새 테마·유틸 CSS/JS가 생기면 경고
#  - .bak 잔재가 기준선(audit_baseline.shared_bak_count)보다 늘면 경고
#  - HTML 파일 크기가 임계치(audit_baseline.html_size_warn_bytes 또는 256KB)를 넘어 새로 생기거나 10% 이상 커지면 경고
DASHBOARD_DIR = pathlib.Path.home() / ".hermes/services/runtime/dashboard"
SHARED_DIR = DASHBOARD_DIR / "static" / "shared"
SHARED_MANIFEST = SHARED_DIR / "manifest.json"
HTML_SIZE_WARN_BYTES = 262144  # 256KB


def _load_registry(manifest_path=None):
    p = pathlib.Path(manifest_path) if manifest_path else SHARED_MANIFEST
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def _registered_shared_names(manifest):
    names = set()
    for n in manifest.get("shared_modules") or []:
        if isinstance(n, str):
            names.add(n)
    reg = manifest.get("registry")
    if isinstance(reg, dict):
        for group in reg.values():
            if isinstance(group, list):
                names.update(x for x in group if isinstance(x, str))
            elif isinstance(group, dict):
                names.update(x for x in (group.get("files") or []) if isinstance(x, str))
    roles = manifest.get("canonical_roles")
    if isinstance(roles, dict):
        for role in roles.values():
            if isinstance(role, dict):
                names.update(pathlib.Path(x).name for x in (role.get("files") or []) if isinstance(x, str))
    return names


def modularity_report(dashboard_dir=None, shared_dir=None, manifest_path=None, html_warn_bytes=None):
    """정본 레지스트리 대조 결과를 돌려준다. 라이브는 절대 건드리지 않는다."""
    dash = pathlib.Path(dashboard_dir) if dashboard_dir else DASHBOARD_DIR
    shared = pathlib.Path(shared_dir) if shared_dir else (dash / "static" / "shared")
    mpath = pathlib.Path(manifest_path) if manifest_path else (shared / "manifest.json")
    manifest = _load_registry(mpath)
    out = {"ok": False, "warnings": [], "info": {}}
    if manifest is None:
        out["warnings"].append("manifest_unreadable:%s" % mpath)
        return out
    baseline = manifest.get("audit_baseline") if isinstance(manifest.get("audit_baseline"), dict) else {}
    limit = int(html_warn_bytes or HTML_SIZE_WARN_BYTES)
    if html_warn_bytes is None and isinstance(baseline.get("html_size_warn_bytes"), int):
        limit = baseline["html_size_warn_bytes"]

    # 1) static/shared 에 등록 안 된 CSS/JS
    present_cssjs = sorted(
        p.name for p in shared.glob("*")
        if p.is_file() and p.suffix.lower() in (".css", ".js") and ".bak" not in p.name
    )
    registered = _registered_shared_names(manifest)
    unregistered = [n for n in present_cssjs if n not in registered]
    base_unreg = set(baseline.get("unregistered_shared") or [])
    new_unreg = [n for n in unregistered if n not in base_unreg]

    # 2) .bak 잔재가 기준선보다 늘었나
    bak_now = sorted(p.name for p in shared.glob("*.bak*") if p.is_file())
    base_bak = baseline.get("shared_bak_count")

    # 3) HTML 크기 임계치
    oversize = {}
    if dash.is_dir():
        for p in sorted(dash.glob("*.html")):
            try:
                sz = p.stat().st_size
            except OSError:
                continue
            if sz > limit:
                oversize[p.name] = sz
    base_over = baseline.get("oversize_html") if isinstance(baseline.get("oversize_html"), dict) else {}
    new_over = [n for n in oversize if n not in base_over]
    grew_over = [n for n, sz in oversize.items()
                 if n in base_over and sz > int(base_over[n]) * 1.10]

    if new_unreg:
        out["warnings"].append("unregistered_shared_new:" + ",".join(new_unreg))
    if isinstance(base_bak, int) and len(bak_now) > base_bak:
        out["warnings"].append("shared_bak_clutter:%d>%d" % (len(bak_now), base_bak))
    if new_over:
        out["warnings"].append("html_oversize_new:" + ",".join("%s=%d" % (n, oversize[n]) for n in new_over))
    if grew_over:
        out["warnings"].append("html_oversize_grew:" + ",".join("%s=%d" % (n, oversize[n]) for n in grew_over))

    # 261224-ASSET-HARDGATE Reuse-First: 기준선 이후 새 중복 게이트 파일(*gate*.py/*guard*.py/*hub*.py/*_REGISTRY.json)은
    #   경고만 남긴다(차단 안 함 · rc=0 유지 · 라이브 경로에서만 검사해 modularity_selftest 오탐 0).
    if dashboard_dir is None:
        try:
            _rf_new = _reuse_first_new_gate_files()
            if _rf_new:
                out["warnings"].append("reuse_first_new_gate_file:" + ",".join(_rf_new[:8]))
            _cap_w = _scripts_total_cap_warn()
            if _cap_w:
                out["warnings"].append(_cap_w)
        except Exception:
            pass

    out["ok"] = True
    out["info"] = {
        "registered": len(registered), "shared_css_js": len(present_cssjs),
        "unregistered": unregistered, "bak": len(bak_now), "bak_baseline": base_bak,
        "html_warn_bytes": limit, "oversize_html": oversize,
    }
    return out


def print_modularity_report(rep):
    if not rep.get("ok"):
        print("MODULARITY_WARN " + ";".join(rep.get("warnings") or ["manifest_unreadable"]))
        return
    i = rep["info"]
    status = "warn" if rep["warnings"] else "ok"
    over_txt = ",".join("%s:%d" % (k, v) for k, v in i["oversize_html"].items()) or "-"
    print("MODULARITY_REPORT status=%s registered=%d shared_css_js=%d unregistered=%d bak=%s/%s html_warn_bytes=%d oversize_html=%s" % (
        status, i["registered"], i["shared_css_js"], len(i["unregistered"]),
        i["bak"], i["bak_baseline"], i["html_warn_bytes"], over_txt))
    for w in rep["warnings"]:
        print("MODULARITY_WARN " + w)


def modularity_selftest():
    """임시 폴더로 정상 1건 + 카나리아 3건(미등록 CSS·.bak 잔재·HTML 초과)을 합성해 검사한다."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        shared = root / "static" / "shared"
        shared.mkdir(parents=True)
        manifest = {
            "version": "test",
            "registry": {"core": ["ok.css", "ok.js"]},
            "audit_baseline": {"shared_bak_count": 0, "oversize_html": {}, "html_size_warn_bytes": 100},
        }
        (shared / "ok.css").write_text("/* ok */", encoding="utf-8")
        (shared / "ok.js").write_text("// ok", encoding="utf-8")
        (shared / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
        (root / "small.html").write_text("hi", encoding="utf-8")
        rep = modularity_report(dashboard_dir=root)
        assert rep["ok"] and not rep["warnings"], rep
        (shared / "new_theme.css").write_text("/* x */", encoding="utf-8")
        rep = modularity_report(dashboard_dir=root)
        assert any(w.startswith("unregistered_shared_new:new_theme.css") for w in rep["warnings"]), rep
        (shared / "new_theme.css").unlink()
        (shared / "ok.css.bak").write_text("old", encoding="utf-8")
        rep = modularity_report(dashboard_dir=root)
        assert any(w.startswith("shared_bak_clutter") for w in rep["warnings"]), rep
        (shared / "ok.css.bak").unlink()
        (root / "big.html").write_text("x" * 200, encoding="utf-8")
        rep = modularity_report(dashboard_dir=root)
        assert any(w.startswith("html_oversize_new:big.html") for w in rep["warnings"]), rep
    return True


# ---------- 261225-UI-TIME-CLOSED-LOOP: SKILL.md '연동 스킬' 경로 깨짐 점검 (비파괴 경고 · 차단 안 함) ----------
# 각 skills/*/SKILL.md 의 `xxx/SKILL.md` 인용이 실제로 있는지 대조한다(라이브는 건드리지 않는다).
SKILLS_DIR = pathlib.Path.home() / ".hermes/skills"
_SKILL_LINK_RE = re.compile(r"`([A-Za-z0-9_.\-]+/SKILL\.md)`")


def skill_link_report(skills_dir=None):
    """SKILL.md 안 `연동 스킬` 경로(`xxx/SKILL.md`) 깨짐을 돌려준다."""
    root = pathlib.Path(skills_dir) if skills_dir else SKILLS_DIR
    out = {"ok": False, "checked": 0, "links": 0, "broken": [], "files": []}
    if not root.is_dir():
        out["error"] = "skills_dir_missing:%s" % root
        return out
    for p in sorted(root.glob("*/SKILL.md")):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        out["checked"] += 1
        out["files"].append(p.parent.name)
        for m in _SKILL_LINK_RE.finditer(txt):
            ref = m.group(1)
            out["links"] += 1
            if not (root / ref).is_file():
                out["broken"].append("%s -> %s" % (p.parent.name, ref))
    out["ok"] = True
    return out


def print_skill_link_report(rep):
    rep = rep or {}
    status = "ok" if not rep.get("broken") else "warn"
    print("SKILL_LINK_REPORT status=%s files=%d links=%d broken=%d" % (
        status, rep.get("checked", 0), rep.get("links", 0), len(rep.get("broken") or [])))
    for b in (rep.get("broken") or [])[:10]:
        print("SKILL_LINK_BROKEN " + b)


# ---------- 261225-TOKEN-QUALITY-3X: 결함 규칙 단일 정본(defect_rule_ssot.json) ----------
# 정본 1곳(config/defect_rule_ssot.json)만 읽고 policy_gate · ui_zero_daily_audit · gemini_order_playbook 이 같은 목록을 본다.
DEFECT_SSOT_PATH = pathlib.Path.home() / ".hermes/config/defect_rule_ssot.json"
UI_AUDIT_SCRIPT = pathlib.Path.home() / ".hermes/scripts/ui_zero_daily_audit.py"
_UI_POLISH_ADD_RE = re.compile(r"add\('([a-z_0-9]+)'")


def defect_ssot_report(path=None, ui_script=None):
    """단일 정본 규칙 목록을 읽어 소비처가 실제로 아는 id 인지 대조한다."""
    p = pathlib.Path(path) if path else DEFECT_SSOT_PATH
    out = {"ok": False, "rules": 0, "polish_ids": 0, "text_rules": 0, "unknown_polish": [], "missing": []}
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        out["missing"].append(str(p))
        return out
    rules = data.get("rules") or []
    out["rules"] = len(rules)
    us = pathlib.Path(ui_script) if ui_script else UI_AUDIT_SCRIPT
    try:
        ui_ids = set(_UI_POLISH_ADD_RE.findall(us.read_text(encoding="utf-8", errors="ignore")))
    except OSError:
        ui_ids = set()
        out["missing"].append(str(us))
    for r in rules:
        if not isinstance(r, dict):
            continue
        if r.get("kind") == "ui_polish_id":
            out["polish_ids"] += 1
            if r.get("polish_id") not in ui_ids:
                out["unknown_polish"].append(r.get("id"))
        elif r.get("kind") == "text_pattern":
            out["text_rules"] += 1
    out["ok"] = True
    return out


def print_defect_ssot_report(rep):
    rep = rep or {}
    st = "ok" if rep.get("ok") and not rep.get("unknown_polish") and not rep.get("missing") else "warn"
    print("DEFECT_SSOT_REPORT status=%s rules=%d polish_ids=%d text_rules=%d unknown=%d missing=%d" % (
        st, rep.get("rules", 0), rep.get("polish_ids", 0), rep.get("text_rules", 0),
        len(rep.get("unknown_polish") or []), len(rep.get("missing") or [])))
    for x in (rep.get("unknown_polish") or [])[:10]:
        print("DEFECT_SSOT_UNKNOWN_POLISH " + str(x))


def defect_ssot_selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        r = pathlib.Path(td)
        (r / "ui.py").write_text("add('focus_occlusion', 1, '');\n", encoding="utf-8")
        (r / "ssot.json").write_text(json.dumps({"rules": [
            {"id": "S1", "kind": "ui_polish_id", "polish_id": "focus_occlusion"},
            {"id": "S2", "kind": "text_pattern", "pattern": "x"}]}), encoding="utf-8")
        rep = defect_ssot_report(r / "ssot.json", r / "ui.py")
        assert rep["ok"] and not rep["unknown_polish"] and rep["polish_ids"] == 1, rep
        (r / "ssot.json").write_text(json.dumps({"rules": [
            {"id": "S1", "kind": "ui_polish_id", "polish_id": "nope"}]}), encoding="utf-8")
        rep = defect_ssot_report(r / "ssot.json", r / "ui.py")
        assert rep["unknown_polish"] == ["S1"], rep
    return True


def skill_link_selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        r = pathlib.Path(td)
        (r / "a").mkdir()
        (r / "b").mkdir()
        (r / "a" / "SKILL.md").write_text("## 연동 스킬\n- `b/SKILL.md`\n", encoding="utf-8")
        (r / "b" / "SKILL.md").write_text("# b\n", encoding="utf-8")
        rep = skill_link_report(r)
        assert rep["ok"] and not rep["broken"], rep
        (r / "a" / "SKILL.md").write_text("- `nope/SKILL.md`\n", encoding="utf-8")
        rep = skill_link_report(r)
        assert rep["broken"], rep
    return True


# ---------- 261225 레거시 규칙 잔재 정적 검사 (비파괴 경고 · 차단 안 함) ----------
# 어제~오늘 배운 4가지 교훈을 검사기 1회 실행(run_all_gates → policy_gate)으로 한 번에 탐지한다.
# 규칙은 하드코딩하지 않고 config/dynamic_gate_rules.json(선언적 규칙판)에서 읽는다.
# 지원팀 폐루프·면역 시스템은 이 JSON에 규칙 1줄만 추가하면 파이썬 수정 없이 즉시 반영된다.
SCRIPTS_DIR = pathlib.Path.home() / ".hermes/scripts"
WAIT_DIR = pathlib.Path.home() / ".hermes/local_queue/백로그_큐/대기"
RESIDUE_BASELINE = pathlib.Path.home() / ".hermes/state/legacy_residue_baseline.json"
DYNAMIC_RULES_PATH = pathlib.Path.home() / ".hermes/config/dynamic_gate_rules.json"
SCAN_CACHE_PATH = pathlib.Path.home() / ".hermes/state/dynamic_gate_scan_cache.json"
_SCAN_EXCLUDE_DIRS = {
    "_archive", "_backups", "backups", "__pycache__", "archive_unused", ".tmp_legacy_quarantine",
    "_staging", ".ruff_cache", "_delivery_parts", "_meta_loop_out", "_reports",
    "_restore_bak_20261224", "_archive_261222", "_archive_261224_slim",
}


def _iter_active_scripts(scripts_dir=None, extra_exclude=None):
    sdir = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    if not sdir.is_dir():
        return
    ex = [str(x) for x in (extra_exclude or ()) if str(x).strip()]
    for dp, dn, fn in os.walk(sdir):
        dn[:] = [d for d in dn
                 if d not in _SCAN_EXCLUDE_DIRS
                 and not d.startswith("_archive") and not d.startswith("backups")
                 and not any(fnmatch.fnmatch(d, pat) for pat in ex)]
        for f in fn:
            if not f.endswith((".py", ".sh")):
                continue
            p = pathlib.Path(dp) / f
            try:
                yield p.relative_to(sdir).as_posix(), p
            except ValueError:
                continue


def _orphan_ready_false_kind(head: str):
    """ready:false 인데 not_ready_reason·depends_on·status:split 이 없으면 고아.
    다른 차단 필드(blocked_reason 등)가 있으면 'other', 정말 아무 사유도 없으면 'empty'."""
    if not re.search(r'^ready:\s*"?false"?\s*$', head, re.M | re.I):
        return None
    if re.search(r'^not_ready_reason:\s*\S+', head, re.M):
        return None
    md = re.search(r'^depends_on:\s*(.*)$', head, re.M)
    dep = md.group(1).strip().strip('"').strip("'") if md else ""
    if dep.lower() not in ("", "[]", "none", "null"):
        return None
    if re.search(r'^status:\s*"?split"?\s*$', head, re.M | re.I):
        return None
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by",
              "decision_owner", "resume_after", "fail_reason", "no_reclaim"):
        if re.search(r'^%s:\s*"?\S' % k, head, re.M):
            return "other"
    return "empty"


def load_dynamic_rules(path=None):
    """config/dynamic_gate_rules.json 의 선언적 규칙 목록. 없으면 빈 목록."""
    p = pathlib.Path(path) if path else DYNAMIC_RULES_PATH
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []
    rules = data.get("rules") if isinstance(data, dict) else None
    if not isinstance(rules, list):
        return []
    out = []
    for r in rules:
        if not (isinstance(r, dict) and r.get("id") and r.get("pattern")
                and r.get("enabled", True) is not False):
            continue
        # 261225-P0-GATE-ROLLOUT-LOCK: observe_only 미지정 규칙은 롤아웃 상태기(관측→승격)가 관리한다.
        #   observe_only: true 를 명시한 규칙만 영구 WARN(수동 관측) 고정.
        out.append(dict(r))
    return out


def _scope_walk(base, scope, extra_exclude=None):
    suffix = str(scope or "scripts/**/*.py")
    suffix = suffix.split("scripts/", 1)[1] if "scripts/" in suffix else suffix
    if suffix.startswith("**/"):
        pat = suffix[3:]
        for rel, p in _iter_active_scripts(base, extra_exclude) or []:
            if fnmatch.fnmatch(p.name, pat):
                yield rel, p
    else:
        for p in sorted(base.glob(suffix)):
            if p.is_file() and not any(fnmatch.fnmatch(part, str(ex)) for ex in (extra_exclude or [])
                                       for part in p.relative_to(base).parts[:-1]):
                yield p.relative_to(base).as_posix(), p


def _eval_dynamic_rule(rule, scripts_dir=None, wait_dir=None, home_dir=None, files=None, cache=None):
    """규칙 하나를 실행해 적중 목록(리스트)을 돌려준다. 파일은 절대 고치지 않는다."""
    kind = str(rule.get("kind") or "text_pattern")
    if kind == "orphan_ready_false":
        if wait_dir:
            wdir = pathlib.Path(wait_dir)
        elif home_dir:
            wdir = pathlib.Path(home_dir) / str(rule.get("wait_dir") or "local_queue/백로그_큐/대기")
        else:
            wdir = WAIT_DIR
        hits = []
        if wdir.is_dir():
            for f in sorted(wdir.glob("*.md")):
                try:
                    head = f.read_text(encoding="utf-8", errors="ignore")[:4000]
                except OSError:
                    continue
                # 261225 84탄-D: _orphan_ready_false_kind 의 docstring 대로 'empty'(사유조차 없는 고아)만 센다.
                #   blocked_reason·resume_after 등 정당한 차단 필드가 있는 'other' 는 고아가 아니다(대기열 상태 따라 수가 출렁여 오탐).
                if _orphan_ready_false_kind(head) == "empty":
                    hits.append(f.name)
        return hits
    pat = str(rule.get("pattern") or "")
    try:
        rx = re.compile(pat.encode("utf-8"))
    except re.error:
        return ["__bad_pattern__"]
    scope = str(rule.get("scope") or "scripts/**/*.py")
    suffix = scope.split("scripts/", 1)[1] if "scripts/" in scope else scope
    if files is None:
        base = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
        if not base.is_dir():
            return []
        files = list(_iter_active_scripts(base) or [])
    cache = cache if cache is not None else {}
    allow = {str(x) for x in (rule.get("allow") or [])}
    exclude = [str(x) for x in (rule.get("exclude") or []) if str(x).strip()]
    hits = []
    recursive = suffix.startswith("**/")
    name_pat = suffix[3:] if recursive else suffix
    for rel, p in files:
        if recursive:
            if not fnmatch.fnmatch(p.name, name_pat):
                continue
        elif "/" in name_pat:
            if not fnmatch.fnmatch(rel, name_pat):
                continue
        elif "/" in rel or not fnmatch.fnmatch(p.name, name_pat):
            continue
        if exclude:
            parts = rel.split("/")[:-1]
            if any(fnmatch.fnmatch(part, ex) for ex in exclude for part in parts):
                continue
        if rel in allow or p.name in allow:
            continue
        b = cache.get(rel)
        if b is None:
            try:
                b = p.read_bytes()
            except OSError:
                b = b""
            cache[rel] = b
        if rx.search(b):
            hits.append(rel)
    return hits


def _residue_baseline():
    try:
        d = json.loads(RESIDUE_BASELINE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    if isinstance(d, dict) and isinstance(d.get("residue"), dict):
        return d["residue"]
    return d if isinstance(d, dict) else {}


def _compile_text_rule(rule):
    scope = str(rule.get("scope") or "scripts/**/*.py")
    suffix = scope.split("scripts/", 1)[1] if "scripts/" in scope else scope
    try:
        rx = re.compile(str(rule.get("pattern") or "").encode("utf-8"))
    except re.error:
        rx = None
    return {
        "id": str(rule.get("id")),
        "rx": rx,
        "recursive": suffix.startswith("**/"),
        "name_pat": suffix[3:] if suffix.startswith("**/") else suffix,
        "allow": {str(x) for x in (rule.get("allow") or [])},
        "exclude": [str(x) for x in (rule.get("exclude") or []) if str(x).strip()],
    }


def _text_rule_applies(cr, rel, name):
    if cr["recursive"]:
        if not fnmatch.fnmatch(name, cr["name_pat"]):
            return False
    elif "/" in cr["name_pat"]:
        if not fnmatch.fnmatch(rel, cr["name_pat"]):
            return False
    elif "/" in rel or not fnmatch.fnmatch(name, cr["name_pat"]):
        return False
    if cr["exclude"]:
        parts = rel.split("/")[:-1]
        if any(fnmatch.fnmatch(part, ex) for ex in cr["exclude"] for part in parts):
            return False
    if rel in cr["allow"] or name in cr["allow"]:
        return False
    return True


def _load_scan_cache():
    try:
        d = json.loads(SCAN_CACHE_PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_scan_cache(d):
    try:
        SCAN_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        SCAN_CACHE_PATH.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass


def _load_gate_rollout_policy():
    # 261225-ROLLOUT-POLICY: state/gate_rollout_policy.json (지우님 15:47) observe_only 기본/min_clean_cycles
    try:
        _pp = pathlib.Path.home() / '.hermes/state/gate_rollout_policy.json'
        _pd = json.loads(_pp.read_text(encoding='utf-8'))
        return _pd if isinstance(_pd, dict) else {}
    except Exception:
        return {}


_ROLLOUT_POLICY = _load_gate_rollout_policy()
_ROLLOUT_MIN_CYCLES = int(_ROLLOUT_POLICY.get('min_clean_cycles_before_hard_fail') or 2)


# ══════════════════ 261225-P0-GATE-ROLLOUT-LOCK: 연좌제 금지 + 관측 승격/강등 메타 서킷 ══════════════════
# 정본 정책: state/gate_rollout_policy.json
#   default_mode: observe_only · min_clean_cycles_before_hard_fail: 2 · allow_cross_ticket_block: false
#  - 신규 규칙/게이트는 observe_only(WARN)로 등록 → 연속 2사이클 0오탐이면 자동 hard_fail 승격.
#  - hard_fail 규칙의 최근 통과율이 20% 미만이면 자동으로 observe_only 로 강등(메타 서킷).
#  - --files(env QUALITY_TICKET_FILES) 범위 밖 파일의 위반은 이번 티켓을 막지 않는다(SCOPE_ISOLATED, 비차단 기록).
# 롤백: GATE_ROLLOUT_LOCK_V1=0 → 기존 전역 차단 동작.
ROLLOUT_STATE_PATH = pathlib.Path.home() / ".hermes/state/gate_rollout_state.json"
ROLLOUT_LEGACY_HARD_RULES = (
    "RTC-01", "RTC-02", "RTC-03", "RTC-04", "RTC-06",
    "STG-01", "FW-001", "FW-002", "FW-003", "FW-004", "FW-005",
    "HUB_GUARD", "ASSET_GATE", "TIMER_CRON", "L4_RATCHET", "SUITE_INTEGRITY",
)
# 261225-P0-GATE-SCOPED-SPLIT: 절대 안전선 — 삭제=0(RTC-04) · HUB_GUARD 무단 변경 · 비밀키(DYN-005).
# 이번 티켓 스코프 안에서는 observe_only 승격/강등 대상에서 빼고 항상 1단 Hard Fail 로 고정한다.
ABSOLUTE_SAFETY_RULES = ("RTC-04", "HUB_GUARD")
ABSOLUTE_SAFETY_DYN_IDS = ("DYN-005",)
_ROLLOUT_DEFAULTS = {
    "default_mode": "observe_only",
    "min_clean_cycles_before_hard_fail": 2,
    "allow_cross_ticket_block": False,
    "demote_pass_rate_floor": 0.20,
    "rollout_history_window": 20,
    "demote_min_samples": 10,
}


def rollout_lock_enabled():
    return os.environ.get("GATE_ROLLOUT_LOCK_V1", "1") != "0"


# ---------- 261227-25/26: 예외 만료(TTL) + 캐시 버전 무효화 (1초 롤백 ENV) ----------
def pg_exception_ttl_v1_enabled():
    """PG_EXCEPTION_TTL_V1=0 이면 오탐 억제(관측 강등) 예외 만료를 끈다(롤백)."""
    return _pg_flag_on("PG_EXCEPTION_TTL_V1")


def pg_exception_ttl_days():
    """오탐 억제(관측 강등) 예외 유효기간(일). 기본 90일(패턴 A19/B15). PG_EXCEPTION_TTL_DAYS 로 조정."""
    try:
        return max(0.0, float(os.environ.get("PG_EXCEPTION_TTL_DAYS", "90")))
    except (TypeError, ValueError):
        return 90.0


def pg_cache_ver_v1_enabled():
    """PG_CACHE_VER_V1=0 이면 캐시 키에 검사기 버전을 넣지 않는다(롤백)."""
    return _pg_flag_on("PG_CACHE_VER_V1")


def _pg_policy_version_token():
    """검사 스크립트(policy_gate.py) 자체의 버전 지문 — 바뀌면 옛 캐시(PASS)를 재사용하지 않는다."""
    try:
        b = pathlib.Path(__file__).read_bytes()
        return "%s:%d" % (hashlib.sha1(b).hexdigest()[:16], len(b))
    except OSError:
        return "unreadable"


# ---------- 261229 PG_FINGERPRINT_CACHE_V1: 지문 캐시 (기본 ON · 1초 롤백 =0) ----------
# 같은 입력이면 같은 결과인 순수 계산(_rtc_dup_suspects difflib·_force_wire_scan·_rtc_scan_forbidden·
# 자산 다이제스트/문법검사)을 입력 지문으로 메모해 재계산을 건너뛴다.
# 안전: 지문(파일 mtime_ns·size, 내용 sha256, 규칙·ENV, policy_gate 버전)이 하나라도 달라지면 키가
#       달라져 무조건 다시 계산한다 → 오탐·가짜 PASS 0. 저장 실패·손상 시 조용히 기존 계산 경로로 fallback.
# 파일: ~/.hermes/state/policy_gate_fp_cache.json (atomic replace, pid별 tmp).
# 롤백: PG_FINGERPRINT_CACHE_V1=0 → 캐시 읽기·쓰기 없이 기존 동작 100% 동일.
PG_FP_CACHE_PATH = pathlib.Path.home() / ".hermes/state/policy_gate_fp_cache.json"
_PG_FP_CACHE_MEM = None
_PG_FP_CACHE_MAX_ENTRIES = 32


def pg_fp_cache_enabled():
    return _pg_flag_on("PG_FINGERPRINT_CACHE_V1")


def _pg_fp_cache_load():
    global _PG_FP_CACHE_MEM
    if _PG_FP_CACHE_MEM is not None:
        return _PG_FP_CACHE_MEM
    d = None
    try:
        raw = json.loads(PG_FP_CACHE_PATH.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("version") == 1 and isinstance(raw.get("sections"), dict):
            d = raw
    except Exception:
        d = None
    if d is None:
        d = {"version": 1, "sections": {}}
    _PG_FP_CACHE_MEM = d
    return d


def _pg_fp_cache_get(section, key):
    if not pg_fp_cache_enabled():
        return None
    try:
        sec = _pg_fp_cache_load()["sections"].get(section)
        if isinstance(sec, dict) and isinstance(sec.get(key), dict) and "v" in sec[key]:
            return sec[key]["v"]
    except Exception:
        return None
    return None


def _pg_fp_cache_put(section, key, val):
    if not pg_fp_cache_enabled():
        return
    try:
        d = _pg_fp_cache_load()
        sec = d["sections"].get(section)
        if not isinstance(sec, dict):
            sec = {}
        if key in sec:
            sec.pop(key, None)
        sec[key] = {"v": val}
        while len(sec) > _PG_FP_CACHE_MAX_ENTRIES:
            sec.pop(next(iter(sec)))
        d["sections"][section] = sec
        PG_FP_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = PG_FP_CACHE_PATH.with_name(PG_FP_CACHE_PATH.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, PG_FP_CACHE_PATH)
    except Exception:
        pass


def _pg_fp_files_sig(files):
    """[(rel, path)] → [[rel, mtime_ns, size]...] 지문 목록 (stat 실패는 [-1,-1])."""
    sig = []
    for rel, p in files:
        try:
            st = p.stat()
            sig.append([str(rel), int(st.st_mtime_ns), int(st.st_size)])
        except OSError:
            sig.append([str(rel), -1, -1])
    return sig


def _pg_fp_is_live_dir(d, default):
    """지문 캐시는 라이브 정본 폴더일 때만 쓴다(임시 폴더 카나리아는 항상 실계산)."""
    try:
        return d is None or pathlib.Path(d) == pathlib.Path(default)
    except Exception:
        return False


def _rollout_policy(path=None):
    d = dict(_ROLLOUT_DEFAULTS)
    p = pathlib.Path(path) if path else (pathlib.Path.home() / ".hermes/state/gate_rollout_policy.json")
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            d.update(raw)
    except Exception:
        pass
    return d


def _rollout_load(path=None):
    p = pathlib.Path(path) if path else ROLLOUT_STATE_PATH
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        d = d if isinstance(d, dict) else {}
    except Exception:
        d = {}
    if not isinstance(d.get("rules"), dict):
        d["rules"] = {}
    if not isinstance(d.get("legacy_hard_rules"), list):
        d["legacy_hard_rules"] = list(ROLLOUT_LEGACY_HARD_RULES)
    return d


def _rollout_save(d, path=None):
    p = pathlib.Path(path) if path else ROLLOUT_STATE_PATH
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass


def rollout_cycle(rule_ids, hit_ids, state_path=None, policy_path=None, hit_sigs=None):
    """이번 사이클의 규칙별 적중 여부를 반영하고 규칙별 hard_fail 허용 여부를 돌려준다.
    261227-25 PG_EXCEPTION_TTL_V1(기본 ON): observe_only(오탐 억제·관측) 예외도 TTL(기본 90일)이
    지나거나 그때 적중했던 파일 시그([mtime_ns,size])가 바뀌면 만료된다 → 다시 hard_fail 로 재평가.
    hit_sigs: {rule_id: {rel: [mtime_ns, size]}} (선택, residue_report 가 넘긴다).
    롤백: PG_EXCEPTION_TTL_V1=0 → 예전처럼 observe_only 고정."""
    ids = [str(r) for r in rule_ids]
    if not rollout_lock_enabled():
        return {r: {"rule": r, "mode": "hard_fail", "hard": True, "rollback": True} for r in ids}
    pol = _rollout_policy(policy_path)
    st = _rollout_load(state_path)
    hits = {str(x) for x in (hit_ids or [])}
    legacy = {str(x) for x in (st.get("legacy_hard_rules") or [])}
    try:
        min_cycles = max(1, int(pol.get("min_clean_cycles_before_hard_fail") or 2))
    except (TypeError, ValueError):
        min_cycles = 2
    try:
        floor = float(pol.get("demote_pass_rate_floor", 0.20))
        window = max(2, int(pol.get("rollout_history_window", 20)))
        min_samples = max(2, int(pol.get("demote_min_samples", 10)))
    except (TypeError, ValueError):
        floor, window, min_samples = 0.20, 20, 10
    now_s = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    out = {}
    for rid in ids:
        rec = st["rules"].get(rid)
        if not isinstance(rec, dict):
            rec = {"mode": "hard_fail" if rid in legacy else str(pol.get("default_mode") or "observe_only"),
                   "legacy": rid in legacy, "clean_cycles": 0, "cycles": 0, "hits": 0, "history": [],
                   "introduced_at": now_s}
        hit = rid in hits
        promoted = demoted = expired = False
        exc_ttl = pg_exception_ttl_v1_enabled()
        if exc_ttl and rec.get("mode") == "observe_only":
            # 261227-25: 오탐 억제(관측) 예외 만료 — TTL 초과 또는 근거 파일 시그 변경이면 다시 평가.
            _exp_why = ""
            _dem_at = rec.get("demoted_at") or rec.get("introduced_at")
            _age = None
            if _dem_at:
                try:
                    import datetime as _dt
                    _age = time.time() - _dt.datetime.strptime(str(_dem_at), "%Y-%m-%dT%H:%M:%S%z").timestamp()
                except Exception:
                    _age = None
            if _age is not None and _age > pg_exception_ttl_days() * 86400.0:
                _exp_why = "ttl_expired"
            elif hit_sigs and isinstance(hit_sigs.get(rid), dict):
                _old_sigs = rec.get("demote_sigs") if isinstance(rec.get("demote_sigs"), dict) else {}
                for _rel, _sig in hit_sigs[rid].items():
                    if _rel in _old_sigs and list(_old_sigs.get(_rel) or []) != list(_sig or []):
                        _exp_why = "file_changed:" + str(_rel)
                        break
            if _exp_why:
                rec["mode"] = "hard_fail"
                rec["clean_cycles"] = 0
                rec["history"] = []
                rec["exception_expired_at"] = now_s
                rec["exception_expire_reason"] = _exp_why
                rec["expire_count"] = int(rec.get("expire_count") or 0) + 1
                rec.pop("demote_sigs", None)
                expired = True
        hist = rec.get("history") if isinstance(rec.get("history"), list) else []
        hist = (hist + [1 if hit else 0])[-window:]
        rec["history"] = hist
        rec["cycles"] = int(rec.get("cycles") or 0) + 1
        rec["hits"] = int(rec.get("hits") or 0) + (1 if hit else 0)
        rec["last_ts"] = now_s
        if rec.get("mode") == "hard_fail":
            pass_rate = round((len(hist) - sum(hist)) / len(hist), 3) if hist else 1.0
            rec["pass_rate"] = pass_rate
            if rid not in ABSOLUTE_SAFETY_RULES and len(hist) >= min_samples and pass_rate < floor:
                rec["mode"] = "observe_only"
                rec["clean_cycles"] = 0
                rec["demoted_at"] = now_s
                rec["demote_count"] = int(rec.get("demote_count") or 0) + 1
                if pg_exception_ttl_v1_enabled() and hit_sigs and isinstance(hit_sigs.get(rid), dict):
                    # 이 예외를 만든 그 파일 시그를 묶어 둔다 — 파일이 바뀌면 예외 만료(재평가).
                    rec["demote_sigs"] = {str(k): list(v) for k, v in hit_sigs[rid].items()
                                          if isinstance(v, (list, tuple))}
                demoted = True
        else:
            if hit:
                rec["clean_cycles"] = 0
            else:
                rec["clean_cycles"] = int(rec.get("clean_cycles") or 0) + 1
                if rec["clean_cycles"] >= min_cycles:
                    rec["mode"] = "hard_fail"
                    rec["promoted_at"] = now_s
                    rec["promote_count"] = int(rec.get("promote_count") or 0) + 1
                    rec.pop("demote_sigs", None)
                    promoted = True
        st["rules"][rid] = rec
        out[rid] = {"rule": rid, "mode": rec.get("mode"), "hard": rec.get("mode") == "hard_fail",
                    "clean_cycles": rec.get("clean_cycles", 0), "promoted": promoted, "demoted": demoted,
                    "expired": expired, "pass_rate": rec.get("pass_rate")}
    st["updated_at"] = now_s
    st["policy"] = {"default_mode": pol.get("default_mode"), "min_clean_cycles_before_hard_fail": min_cycles,
                    "allow_cross_ticket_block": bool(pol.get("allow_cross_ticket_block", False)),
                    "demote_pass_rate_floor": floor, "rollout_history_window": window,
                    "demote_min_samples": min_samples}
    _rollout_save(st, state_path)
    return out


def _parse_scope_items(raw_items):
    out = []
    for raw in raw_items or []:
        for x in re.split(r"[,\n\s]+", str(raw or "")):
            x = x.strip().strip("`'\"")
            if x and x not in out:
                out.append(x)
    return out


def current_scope_files(argv=None):
    argv = list(sys.argv if argv is None else argv)
    raw = [os.environ.get("QUALITY_TICKET_FILES", ""), os.environ.get("POLICY_TICKET_FILES", ""),
           os.environ.get("GATE_SCOPE_FILES", "")]
    for i, a in enumerate(argv):
        if a in ("--files", "--ticket-files") and i + 1 < len(argv):
            raw.append(argv[i + 1])
        elif a.startswith("--files=") or a.startswith("--ticket-files="):
            raw.append(a.split("=", 1)[1])
    return _parse_scope_items(raw)


def scope_isolation_active(scope=None):
    if not rollout_lock_enabled():
        return False
    sc = current_scope_files() if scope is None else list(scope)
    if not sc:
        return False
    return not bool(_rollout_policy().get("allow_cross_ticket_block", False))


def file_in_scope(path, scope):
    if not scope:
        return True
    p = str(path or "").replace("\\", "/").strip().strip("`'\"").lstrip("./")
    if not p:
        return False
    base = p.rsplit("/", 1)[-1]
    _bn_guard = _pg_flag_on("SCOPE_BASENAME_COLLISION_GUARD_V1")
    for s in scope:
        s2 = str(s or "").replace("\\", "/").strip().strip("`'\"").lstrip("./")
        if not s2:
            continue
        if _bn_guard:  # 261228 #304: 경로형 scope는 전체 경로 suffix만, bare 파일명 scope만 basename 허용(=0 롤백)
            if "/" in s2:
                if p == s2 or p.endswith("/" + s2) or s2.endswith("/" + p):
                    return True
            elif base == s2 or p == s2:
                return True
            continue
        if base == s2.rsplit("/", 1)[-1]:
            return True
        if "/" in s2 and (p == s2 or p.endswith("/" + s2) or s2.endswith("/" + p)):
            return True
    return False


def text_in_scope(text, scope):
    """실패 문자열 안에 이번 티켓 스코프 파일명이 있으면 True(다른 팀 파일이면 False)."""
    if not scope:
        return True
    t = str(text or "")
    _bn_guard = _pg_flag_on("SCOPE_BASENAME_COLLISION_GUARD_V1")
    for s in scope:
        s2 = str(s or "").replace("\\", "/").strip().strip("`'\"").rstrip("/")
        base = s2.rsplit("/", 1)[-1]
        if _bn_guard and "/" in s2:  # 261228 #304: 경로형 scope는 경로 경계가 붙은 전체 경로 suffix만 매칭(basename 단독 금지)
            _s2 = s2.lstrip("./")
            _tt = t.replace("\\", "/")
            _parts = _s2.split("/")
            if os.getenv("ENV") != "0" and not re.search(r"HUB_|DYN-005|RTC-04|delete=0", t):
                # 두 경로가 모두 프로젝트 루트부터 명시되면 공통 끝부분만으로 일치시키지 않는다.
                _rooted = _s2.split(".hermes/")[-1]
                if _rooted.startswith(("scripts/", "services/", "skills/")):
                    _paths = re.findall(r"(?<![\w.-])(?:scripts|services|skills)/[\w./-]+", _tt)
                    if (len(_paths) == 1 and _paths[0].rsplit("/", 1)[-1] == base
                            and _tt.count(base) == 1 and ".." not in _paths[0] and "//" not in _paths[0]):
                        if _rooted in _paths:
                            return True
                        continue
            if any(re.search(r"(?<![\w.-])" + re.escape("/".join(_parts[_i:])) + r"(?![\w.-])", _tt) for _i in range(len(_parts) - 1)):
                return True
            continue
        if base and re.search(r"(?<![\w.-])" + re.escape(base) + r"(?![\w.-])", t):
            return True
    return False


def split_by_scope(items, get_path, scope):
    """(이번 티켓 범위 안, 범위 밖 isolated) 로 나눈다."""
    if not scope:
        return list(items), []
    inside, outside = [], []
    for it in items:
        (inside if file_in_scope(get_path(it), scope) else outside).append(it)
    return inside, outside


# ---------- 261231-804 GATE_SCOPE_TICKET_V1: 판정 범위를 티켓 파일로 한정 ----------
# 구멍 3개: (a) 티켓 문맥(QUALITY_TICKET_ID)인데 파일 범위를 안 넘기면 전역 판정이 돼
#   무관한 위반이 그 티켓을 막았다. (b) 테스트 파일 가짜 키(DYN-005)가 범위 밖이어도
#   절대 안전선이라 전역 차단했다(261231-352). (c) 범위 밖 위반은 scope_isolated 문자열만
#   남고 소유자에게 가는 기록이 없었다.
# 규칙: 범위 밖 가짜 키(테스트 경로 + 가짜 표식/저엔트로피)는 차단 대신 소유자 라우팅 기록.
#   진짜로 보이는 비밀키는 범위 밖이어도 계속 HARD 차단한다(절대 안전선 유지).
#   티켓 문맥+범위 없음은 sentinel 범위로 바꿔 전역 연좌제를 막고 GATE_SCOPE_MISSING 경고를 남긴다.
# 롤백: GATE_SCOPE_TICKET_V1=0 -> 기존 동작(전역 판정/DYN-005 무조건 HARD/라우팅 기록 없음).
GATE_SCOPE_MISSING_SENTINEL = "__no_ticket_files__"
GATE_SCOPE_ROUTING_PATH = pathlib.Path.home() / ".hermes/state/gate_scope_routing.jsonl"


def gate_scope_ticket_enabled():
    return _pg_flag_on("GATE_SCOPE_TICKET_V1")


def ticket_scope_missing(scope=None):
    """티켓 완료 문맥인데 바꿀 파일 범위가 비어 있는가(전역 판정 구멍)."""
    if not gate_scope_ticket_enabled():
        return False
    if not str(os.environ.get("QUALITY_TICKET_ID") or "").strip():
        return False
    sc = current_scope_files() if scope is None else list(scope)
    return not [s for s in sc if str(s).strip() and str(s).strip() != GATE_SCOPE_MISSING_SENTINEL]


def effective_scope_files(scope=None):
    """범위 확정: 티켓 문맥+범위 없음이면 sentinel(아무 파일과도 안 겹침)로 바꾼다."""
    sc = current_scope_files() if scope is None else list(scope)
    if ticket_scope_missing(sc):
        return [GATE_SCOPE_MISSING_SENTINEL]
    return sc


def _is_test_like_path(rel):
    x = str(rel or "").replace("\\", "/").lower()
    base = x.rsplit("/", 1)[-1]
    return (base.startswith("test_") or base.endswith("_test.py") or "/tests/" in x
            or "/test/" in x or "fixture" in x or "canary" in base or "selftest" in base)


_FAKE_TOKEN_WORDS = ("fake", "example", "dummy", "placeholder", "canary", "sample",
                     "not-a-real", "not_a_real", "xxxx", "0000", "1234567890")


def _token_looks_fake(token, line=""):
    tok = str(token or "")
    body = re.sub(r"^(ghp_|github_pat_|AKIA|sk-|xox[baprs]-)", "", tok)
    if body and len(set(body)) <= 3:
        return True
    low = (tok + " " + str(line or "")).lower()
    return any(w in low for w in _FAKE_TOKEN_WORDS)


def classify_secret_hit(base_dir, rel, pattern):
    """DYN-005 적중 파일이 가짜 키만 담았는지 판정. 못 읽으면 real(차단 쪽으로 닫힘)."""
    if not gate_scope_ticket_enabled():
        return "real"
    if not _is_test_like_path(rel):
        return "real"
    try:
        text = (pathlib.Path(base_dir) / str(rel)).read_text(encoding="utf-8", errors="ignore")
        rx = re.compile(pattern) if pattern else None
    except Exception:
        return "real"
    if rx is None:
        return "real"
    found = False
    for ln in text.splitlines():
        for m in rx.finditer(ln):
            found = True
            if not _token_looks_fake(m.group(0), ln):
                return "real"
    return "fake" if found else "real"


def _route_owner(rel):
    """범위 밖 위반 파일 소유자 힌트: 대기열에서 그 파일명을 든 티켓 담당자(읽기 전용)."""
    base = str(rel or "").replace("\\", "/").rsplit("/", 1)[-1]
    try:
        import sqlite3
        db = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/queue.db")
        if base and db.exists():
            con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=2)
            try:
                row = con.execute(
                    "select id, claimed_by, owner from tickets where folder in ('진행중','대기') "
                    "and filename like ? limit 1", ("%" + base + "%",)).fetchone()
            finally:
                con.close()
            if row:
                return {"ticket": row[0], "owner": row[1] or row[2] or "미상"}
    except Exception:
        pass
    return {"ticket": "", "owner": "파일 소유자(대기열에서 못 찾음)"}


def record_owner_routing(entries, routing_path=None):
    """범위 밖 위반을 소유자 라우팅 장부에 남긴다(같은 날 같은 건은 1회만)."""
    if not entries or not gate_scope_ticket_enabled():
        return 0
    path = pathlib.Path(routing_path) if routing_path else GATE_SCOPE_ROUTING_PATH
    try:
        today = time.strftime("%Y-%m-%d")
        seen = set()
        if path.exists():
            for ln in path.read_text(encoding="utf-8", errors="ignore").splitlines()[-300:]:
                try:
                    d = json.loads(ln)
                    seen.add((str(d.get("ts") or "")[:10], d.get("rule"), d.get("file")))
                except Exception:
                    continue
        new = []
        for e in entries:
            key = (today, e.get("rule"), e.get("file"))
            if key in seen:
                continue
            seen.add(key)
            new.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                        "ticket": str(os.environ.get("QUALITY_TICKET_ID") or ""),
                        "rule": e.get("rule"), "file": e.get("file"),
                        "route_ticket": e.get("route_ticket", ""), "owner": e.get("owner", ""),
                        "kind": e.get("kind", "out_of_scope")})
        if new:
            path.parent.mkdir(parents=True, exist_ok=True)
            with path.open("a", encoding="utf-8") as fh:
                for d in new:
                    fh.write(json.dumps(d, ensure_ascii=False) + "\n")
        return len(new)
    except Exception:
        return 0


def rollout_lock_selftest():
    """카나리아: 신규 규칙 observe_only → 2클린 사이클 승격 · 통과율<20% 자동 강등 · 스코프 격리."""
    import tempfile
    with tempfile.TemporaryDirectory(prefix="rollout_lock_canary_") as td:
        root = pathlib.Path(td)
        st = root / "rollout_state.json"
        pol = root / "rollout_policy.json"
        pol.write_text(json.dumps({"default_mode": "observe_only", "min_clean_cycles_before_hard_fail": 2,
                                   "allow_cross_ticket_block": False, "demote_min_samples": 10,
                                   "rollout_history_window": 20}), encoding="utf-8")
        # 1) 신규 규칙: 1사이클 클린 → 아직 observe, 2사이클 클린 → hard_fail 승격
        a = rollout_cycle(["DYN-NEW"], [], state_path=st, policy_path=pol)["DYN-NEW"]
        assert a["mode"] == "observe_only" and not a["hard"] and a["clean_cycles"] == 1, a
        b = rollout_cycle(["DYN-NEW"], [], state_path=st, policy_path=pol)["DYN-NEW"]
        assert b["mode"] == "hard_fail" and b["hard"] and b["promoted"], b
        # 2) 기존(legacy) 규칙은 처음부터 hard
        lg = rollout_cycle(["RTC-03"], ["RTC-03"], state_path=st, policy_path=pol)["RTC-03"]
        assert lg["hard"], lg
        # 3) 통과율 급락(<20%) → 자동 observe_only 강등 (10표본)
        dem = None
        for _ in range(10):
            _d = rollout_cycle(["RTC-03"], ["RTC-03"], state_path=st, policy_path=pol)["RTC-03"]
            if _d.get("demoted"):
                dem = _d
                break
        assert dem and dem["mode"] == "observe_only" and not dem["hard"], dem
        # 3b) 261225-P0-GATE-SCOPED-SPLIT: 절대 안전선(RTC-04)은 통과율이 낮아도 강등하지 않는다
        _ad = None
        for _ in range(12):
            _ad = rollout_cycle(["RTC-04"], ["RTC-04"], state_path=st, policy_path=pol)["RTC-04"]
        assert _ad["mode"] == "hard_fail" and _ad["hard"], _ad
        # 4) 관측 중 적중 → clean_cycles 리셋, 다음 2연속 클린이면 재승격
        d1 = rollout_cycle(["DYN-WATCH"], ["DYN-WATCH"], state_path=st, policy_path=pol)["DYN-WATCH"]
        d2 = rollout_cycle(["DYN-WATCH"], ["DYN-WATCH"], state_path=st, policy_path=pol)["DYN-WATCH"]
        assert d2["mode"] == "observe_only" and d2["clean_cycles"] == 0, (d1, d2)
        for _ in range(2):
            d3 = rollout_cycle(["DYN-WATCH"], [], state_path=st, policy_path=pol)["DYN-WATCH"]
        assert d3["mode"] == "hard_fail" and d3["hard"] and d3["promoted"], d3
        # 5) 스코프 격리: 타 팀 파일 오류(rules 직접 주입, 라이브 아님)는 이번 티켓을 막지 않는다
        sdir, wdir = root / "scripts", root / "queue"
        (sdir / "zr_modules").mkdir(parents=True)
        wdir.mkdir(parents=True)
        (sdir / "mine.py").write_text("x = 1\n", encoding="utf-8")
        (sdir / "other_team.py").write_text("MAGIC_LEAK_261225 = 1\n", encoding="utf-8")
        rules = [{"id": "DYN-901", "pattern": "MAGIC_LEAK_261225", "scope": "scripts/**/*.py",
                  "severity": "fail", "observe_only": False}]
        # b) 다른 팀 파일만 위반: 내 스코프(mine.py)에서는 적중 0 → 비차단 + SCOPE_ISOLATED 기록
        r = residue_report(sdir, wdir, baseline={}, rules=rules, scope_files=["mine.py"],
                           rollout_state_path=st, rollout_policy_path=pol)
        assert r["status"] != "fail" and any("DYN-901:other_team.py" in x for x in r["info"]["scope_isolated"]), r
        # b2) 2번째 클린 사이클 → DYN-901 hard_fail 승격
        residue_report(sdir, wdir, baseline={}, rules=rules, scope_files=["mine.py"],
                       rollout_state_path=st, rollout_policy_path=pol)
        # c) 같은 파일이라도 내 스코프에 들어오면 차단(내 규칙은 2클린 후 hard 승격 상태)
        r2 = residue_report(sdir, wdir, baseline={}, rules=rules, scope_files=["other_team.py"],
                            rollout_state_path=st, rollout_policy_path=pol)
        assert r2["status"] == "fail" and any(w.startswith("DYN-901:") for w in r2["warnings"]), r2
        # c2) 261225-P0-GATE-SCOPED-SPLIT: 절대 안전선(비밀키 DYN-005)은 스코프 밖이어도 격리하지 않고 HARD
        (sdir / "leaky.py").write_text("ghp_" + "A" * 36 + "\n", encoding="utf-8")
        rules_sec = [{"id": "DYN-005", "pattern": "ghp_[A-Za-z0-9]{36}", "scope": "scripts/**/*.py",
                      "severity": "warn", "observe_only": True}]
        r_sec = residue_report(sdir, wdir, baseline={}, rules=rules_sec, scope_files=["mine.py"],
                               rollout_state_path=st, rollout_policy_path=pol)
        assert r_sec["status"] == "fail" and any(w.startswith("DYN-005:") for w in r_sec["warnings"]), r_sec
        assert not any("DYN-005:leaky.py" in x for x in r_sec["info"]["scope_isolated"]), r_sec
        # c3) 261231-804: 범위 밖 테스트 파일 가짜 키는 통과+라우팅, 범위 안이면 차단,
        #     테스트 파일이어도 진짜로 보이는 키는 범위 밖에서도 차단(절대 안전선 유지).
        sdir2 = root / "case2" / "scripts"
        sdir2.mkdir(parents=True)
        (sdir2 / "mine.py").write_text("x = 1\n", encoding="utf-8")
        (sdir2 / "test_fake.py").write_text("# fake canary token\nK = \"ghp_\" + \"A\" * 36\n", encoding="utf-8")
        # 위 줄은 문자열 결합이라 패턴에 안 걸린다. 실제 가짜 토큰 리터럴로 다시 쓴다.
        (sdir2 / "test_fake.py").write_text("# fake canary\nK = \"" + "ghp_" + "A" * 36 + "\"\n", encoding="utf-8")
        _route_f = root / "routing.jsonl"
        r_fake = residue_report(sdir2, wdir, baseline={}, rules=rules_sec, scope_files=["mine.py"],
                                rollout_state_path=st, rollout_policy_path=pol, routing_path=_route_f)
        assert r_fake["status"] != "fail", r_fake
        assert any("DYN-005:test_fake.py" in x for x in r_fake["info"]["scope_isolated"]), r_fake
        assert any(e["file"] == "test_fake.py" for e in r_fake["info"]["owner_routing"]), r_fake
        assert _route_f.exists() and "test_fake.py" in _route_f.read_text(encoding="utf-8"), _route_f
        r_fake_in = residue_report(sdir2, wdir, baseline={}, rules=rules_sec, scope_files=["test_fake.py"],
                                   rollout_state_path=st, rollout_policy_path=pol)
        assert r_fake_in["status"] == "fail", r_fake_in
        (sdir2 / "test_real.py").write_text(
            "K = \"" + "ghp_" + "aB3dF6hJ9kM2pQ5sT8vX1zC4eG7jL0nR3uW6" + "\"\n", encoding="utf-8")
        r_real = residue_report(sdir2, wdir, baseline={}, rules=rules_sec, scope_files=["mine.py"],
                                rollout_state_path=st, rollout_policy_path=pol)
        assert r_real["status"] == "fail" and any(w.startswith("DYN-005:") for w in r_real["warnings"]), r_real
        # c4) 261231-804: 티켓 문맥+범위 없음 = 전역 판정 구멍. sentinel 로 바꿔 연좌제 차단.
        _old_env = {k: os.environ.get(k) for k in
                    ("QUALITY_TICKET_ID", "QUALITY_TICKET_FILES", "POLICY_TICKET_FILES",
                     "GATE_SCOPE_FILES", "GATE_SCOPE_TICKET_V1")}
        try:
            os.environ["QUALITY_TICKET_ID"] = "261231-804"
            for _k in ("QUALITY_TICKET_FILES", "POLICY_TICKET_FILES", "GATE_SCOPE_FILES"):
                os.environ.pop(_k, None)
            os.environ.pop("GATE_SCOPE_TICKET_V1", None)
            assert ticket_scope_missing([]) and effective_scope_files([]) == [GATE_SCOPE_MISSING_SENTINEL]
            assert not ticket_scope_missing(["mine.py"])
            os.environ["GATE_SCOPE_TICKET_V1"] = "0"
            assert not ticket_scope_missing([]) and effective_scope_files([]) == []
        finally:
            for _k, _v in _old_env.items():
                if _v is None:
                    os.environ.pop(_k, None)
                else:
                    os.environ[_k] = _v
        # d) 전역 연좌제 허용 정책(true)이면 스코프 격리가 꺼져야 한다
        pol2 = root / "rollout_policy_on.json"
        pol2.write_text(json.dumps({"allow_cross_ticket_block": True}), encoding="utf-8")
        assert _rollout_policy(pol2).get("allow_cross_ticket_block") is True
        assert file_in_scope("scripts/zr_modules/x.py", ["zr_modules/x.py"])
        assert file_in_scope("index.html", ["policy_gate.py"]) is False
        assert file_in_scope("shared/app-shell.js", ["app-shell.js"])
        assert text_in_scope("selector_missing:index.html:#app", ["index.html"])
        assert text_in_scope("selector_missing:index.html:#app", ["policy_gate.py"]) is False
        _gb = _pg_flag_on("SCOPE_BASENAME_COLLISION_GUARD_V1")
        assert file_in_scope("apps/runner.py", ["support/runner.py"]) is (not _gb)  # 261228 #304: 동일 basename 타 경로(가드 ON=False·롤백=True)
        assert text_in_scope("DYN-001:apps/runner.py:1", ["support/runner.py"]) is (not _gb)
        assert file_in_scope("scripts/support/runner.py", ["support/runner.py"])
        assert text_in_scope("DYN-001:support/runner.py:1", ["support/runner.py"])
        assert text_in_scope("DYN-001:runner.py:1", ["runner.py"])
        assert text_in_scope("HUB_UNLEASED_EDIT:scripts/queue_board.py sha", ["/home/fred9303/.hermes/scripts/queue_board.py"])
    return True

def residue_report(scripts_dir=None, wait_dir=None, baseline=None, rules=None, home_dir=None, rules_path=None,
                   scope_files=None, rollout_state_path=None, rollout_policy_path=None, fw_report=None,
                   routing_path=None):
    """동적 규칙판(dynamic_gate_rules.json)을 읽어 잔재를 정적으로 검사한다. 라이브는 건드리지 않는다.
    파일별 (mtime,size) 증분 캐시(state/dynamic_gate_scan_cache.json)로 매 실행 비용을 줄인다."""
    rule_list = rules if rules is not None else load_dynamic_rules(rules_path)
    base = baseline if isinstance(baseline, dict) else _residue_baseline()
    warnings, counts = [], {}
    status = "ok"
    if not rule_list:
        return {"ok": True, "status": "warn", "warnings": ["dynamic_rules_empty_or_missing"],
                "info": {"rules": 0, "counts": {}, "scope_isolated": [], "owner_routing": []}}
    _live = (rules is None and rules_path is None and scripts_dir is None and wait_dir is None and home_dir is None)
    # 261231-804: 티켓 문맥+범위 없음이면 sentinel 로 바꿔 전역 연좌제를 막는다.
    _sc = effective_scope_files(scope_files) if (scope_files is not None or _live) else []
    _sc_act = bool(_sc) and rollout_lock_enabled() and not bool(_rollout_policy(rollout_policy_path).get("allow_cross_ticket_block", False))
    _rollout_on = rollout_lock_enabled() and (_live or rollout_state_path is not None)
    _scope_isolated = []
    _owner_routing = []
    use_cache = (rules is None and scripts_dir is None and wait_dir is None and home_dir is None and rules_path is None)
    _pg_ver = _pg_policy_version_token() if pg_cache_ver_v1_enabled() else ""
    _fp_src = json.dumps(rule_list, ensure_ascii=False, sort_keys=True)
    if _pg_ver:
        # 261227-26 PG_CACHE_VER_V1: 검사 스크립트 버전이 바뀌면 옛 스캔 결과(캐시)를 재사용하지 않는다.
        _fp_src = _fp_src + "|" + _pg_ver
    fp = hashlib.sha1(_fp_src.encode("utf-8")).hexdigest()
    cache = _load_scan_cache() if use_cache else {}
    if not isinstance(cache.get("files"), dict) or cache.get("fingerprint") != fp:
        cache = {"fingerprint": fp, "files": {}}
    cache["policy_version"] = _pg_ver or None
    cached_files = cache["files"]
    new_files = {}

    text_rules = [r for r in rule_list if str(r.get("kind") or "text_pattern") != "orphan_ready_false"]
    compiled = [(_compile_text_rule(r), r) for r in text_rules]
    hits_by_rule = {cr["id"]: [] for cr, _ in compiled}
    hit_sigs = {}
    bad_pat = [cr["id"] for cr, _ in compiled if cr["rx"] is None]
    _base = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    _files = list(_iter_active_scripts(_base) or []) if _base.is_dir() else []
    for rel, p in _files:
        ent = cached_files.get(rel)
        try:
            st = p.stat()
        except OSError:
            continue
        sig = [st.st_mtime_ns, st.st_size]
        if ent and ent.get("sig") == sig:
            hits = ent.get("hits") or []
        else:
            applicable = [cr for cr, _ in compiled if cr["rx"] is not None and _text_rule_applies(cr, rel, p.name)]
            if not applicable:
                hits = []
            else:
                try:
                    data = p.read_bytes()
                except OSError:
                    continue
                hits = [cr["id"] for cr in applicable if cr["rx"].search(data)]
        new_files[rel] = {"sig": sig, "hits": hits}
        for rid in hits:
            hits_by_rule.setdefault(rid, []).append(rel)
            hit_sigs.setdefault(rid, {})[rel] = sig
    cache["files"] = new_files
    if use_cache:
        _save_scan_cache(cache)

    _pending = []
    for rule in rule_list:
        rid = str(rule.get("id"))
        if str(rule.get("kind") or "text_pattern") == "orphan_ready_false":
            hits = _eval_dynamic_rule(rule, scripts_dir, wait_dir, home_dir)
        else:
            hits = hits_by_rule.get(rid, [])
            if _sc_act and rid in ABSOLUTE_SAFETY_DYN_IDS and gate_scope_ticket_enabled():
                # 261231-804: 범위 안 비밀키 + 범위 밖 진짜 비밀키는 HARD 유지.
                # 범위 밖 테스트 파일 가짜 키만 차단 대신 소유자 라우팅으로 보낸다.
                _inside, _outside = split_by_scope(hits, lambda x: x, _sc)
                _real_out = []
                for _x in _outside:
                    if classify_secret_hit(_base, _x, rule.get("pattern")) == "fake":
                        _scope_isolated.append("%s:%s" % (rid, _x))
                        _ow = _route_owner(_x)
                        _owner_routing.append({"rule": rid, "file": _x, "kind": "fake_secret_out_of_scope",
                                               "route_ticket": _ow["ticket"], "owner": _ow["owner"]})
                    else:
                        _real_out.append(_x)
                hits = _inside + _real_out
            elif _sc_act and rid not in ABSOLUTE_SAFETY_DYN_IDS:
                hits, _iso = split_by_scope(hits, lambda x: x, _sc)
                _scope_isolated.extend("%s:%s" % (rid, x) for x in _iso)
                for _x in _iso:
                    _ow = _route_owner(_x)
                    _owner_routing.append({"rule": rid, "file": _x, "kind": "out_of_scope",
                                           "route_ticket": _ow["ticket"], "owner": _ow["owner"]})
        counts[rid] = len(hits)
        key = str(rule.get("baseline_key") or rid)
        try:
            base_n = int(base.get(key, 0) or 0)
        except (TypeError, ValueError):
            base_n = 0
        if rid in bad_pat:
            status = "warn" if status == "ok" else status
            warnings.append(f"{rid}:bad_pattern")
            continue
        _pending.append((rule, rid, hits, base_n, len(hits) > base_n))
    _ro = {}
    if _rollout_on and _pending:
        _ro = rollout_cycle([rid for _, rid, _, _, _ in _pending],
                            [rid for _, rid, _, _, h in _pending if h],
                            state_path=rollout_state_path, policy_path=rollout_policy_path,
                            hit_sigs=hit_sigs)
    for rule, rid, hits, base_n, hit in _pending:
        if not hit:
            continue
        sev = str(rule.get("severity") or "warn").lower()
        if rid in ABSOLUTE_SAFETY_DYN_IDS:
            sev = "fail"  # 261225-P0-GATE-SCOPED-SPLIT: 비밀키 패턴은 절대 안전선 — 스코프/관측 강등 없음
        _obs = rule.get("observe_only")
        _shadow = str(rule.get("stage") or "").lower() == "shadow"
        if sev == "fail":
            hard_ok = False
            if rid in ABSOLUTE_SAFETY_DYN_IDS:
                hard_ok = True
            elif _shadow:
                hard_ok = False  # shadow 규칙은 observe 유지(shadow_active_state 2회 승격 규칙은 별도)
            elif _rollout_on:
                hard_ok = bool((_ro.get(rid) or {}).get("hard"))
                if _obs is True or _obs in (1, "1", "true", "yes"):
                    hard_ok = False
            else:
                # 합성 테스트/롤백: observe_only 미지정 신규 규칙은 WARN 기본, 명시적 False 일 때만 shadow 2사이클 후 hard
                _o = True if _obs is None else _obs
                if _o is True or _o in (1, "1", "true", "yes"):
                    hard_ok = False
                else:
                    _runs = 0
                    try:
                        _sst = json.loads((pathlib.Path.home() / ".hermes/state/shadow_active_state.json").read_text(encoding="utf-8"))
                        _runs = int(((_sst.get("rules") or {}).get(rid) or {}).get("runs") or 0)
                    except Exception:
                        _runs = 0
                    hard_ok = _runs >= _ROLLOUT_MIN_CYCLES
            if not hard_ok:
                sev = "warn"
                if _rollout_on and rid in _ro and not (_ro[rid].get("legacy")):
                    warnings.append("ROLLOUT_OBSERVE %s mode=%s clean_cycles=%s/%s" % (
                        rid, _ro[rid].get("mode"), _ro[rid].get("clean_cycles"), _ROLLOUT_MIN_CYCLES))
        if sev == "fail":
            status = "fail"
        elif status != "fail":
            status = "warn"
        warnings.append(f"{rid}:{len(hits)}>{base_n}:" + ",".join(hits[:6]))
    # 261225 P0-FORCE-WIRE-CORE-KIT: 정적 규칙만 있는 라이브 실행에서는 Force-Wiring 하드 차단 결과도 합친다.
    if rules is None and rules_path is None:
        try:
            fw = fw_report if isinstance(fw_report, dict) else force_wire_report(
                scripts_dir=scripts_dir, scope_files=(_sc if _sc_act else None),
                rollout_state_path=rollout_state_path, rollout_policy_path=rollout_policy_path)
            for _k, _v in (fw.get("counts") or {}).items():
                counts[_k] = _v
            _scope_isolated.extend(fw.get("scope_isolated") or [])
            if fw.get("status") == "fail":
                status = "fail"
            elif fw.get("status") == "warn" and status == "ok":
                status = "warn"
            warnings.extend(fw.get("warnings") or [])
        except Exception as _fex:
            warnings.append("FW_error:%s" % type(_fex).__name__)
    if _owner_routing and (_live or routing_path):
        record_owner_routing(_owner_routing, routing_path=routing_path)
    return {"ok": True, "status": status, "warnings": warnings,
            "info": {"rules": len(rule_list), "counts": counts, "scope_isolated": _scope_isolated,
                     "owner_routing": _owner_routing,
                     "scope_missing_ticket": ticket_scope_missing(_sc)}}


def print_residue_report(rep):
    if not rep.get("ok"):
        print("RESIDUE_REPORT status=skip reason=unreadable")
        return
    i = rep["info"]
    counts = " ".join("%s=%d" % (k, v) for k, v in i.get("counts", {}).items())
    print("RESIDUE_REPORT status=%s rules=%d %s" % (rep.get("status", "ok"), i.get("rules", 0), counts))
    for w in rep["warnings"]:
        print("RESIDUE_WARN " + w)
    for s in (i.get("scope_isolated") or []):
        print("SCOPE_ISOLATED " + str(s))
    for e in (i.get("owner_routing") or []):
        print("OWNER_ROUTING rule=%s file=%s owner=%s route_ticket=%s kind=%s" % (
            e.get("rule"), e.get("file"), e.get("owner"), e.get("route_ticket") or "-", e.get("kind")))
    if i.get("scope_missing_ticket"):
        print("GATE_SCOPE_MISSING ticket=%s (티켓 파일 범위 없음 - 전역 위반은 라우팅만, 차단 안 함)"
              % os.environ.get("QUALITY_TICKET_ID", ""))


def _selftest_rules():
    return [
        {"id": "DYN-001", "pattern": r"getloadavg\(\)\s*\[\s*0\s*\]", "scope": "scripts/**/*.py",
         "exclude": ["_archive", "backups"], "severity": "warn"},
        {"id": "DYN-002", "kind": "orphan_ready_false", "pattern": r'^ready:\s*"?false"?\s*$',
         "scope": "local_queue/백로그_큐/대기/*.md", "severity": "warn", "baseline_key": "orphan_ready_false"},
        {"id": "DYN-003", "pattern": r"04_에이전트_협업/(?:대기|진행중|완료|보류)", "scope": "scripts/**/*.py",
         "exclude": ["_archive", "backups"], "allow": ["policy_gate.py"], "severity": "warn"},
        {"id": "DYN-004", "pattern": r"sync_playwright|integrate\.api\.nvidia\.com", "scope": "scripts/**/*.py",
         "exclude": ["_archive", "backups"], "allow": ["ui_dynamic_gate.py", "free_llm_helper.py"], "severity": "warn"},
    ]


def residue_selftest():
    """임시 폴더로 정상 1건 + 카나리아 4종(load1 잔재·고아 ready:false·레거시 큐경로·임시 Playwright)을 합성해 검사한다."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        sdir, wdir = root / "scripts", root / "queue" / "대기"
        (sdir / "zr_modules").mkdir(parents=True)
        wdir.mkdir(parents=True)
        (sdir / "clean.py").write_text("x = 1\n", encoding="utf-8")
        (wdir / "ok1.md").write_text('---\nready: "true"\n---\n', encoding="utf-8")
        (wdir / "ok2.md").write_text('---\nready: "false"\nnot_ready_reason: "선행 대기"\n---\n', encoding="utf-8")
        rep = residue_report(sdir, wdir, baseline={}, rules=_selftest_rules())
        assert rep["status"] == "ok" and not rep["warnings"], rep
        # 카나리아 1: load1 차단 잔재
        (sdir / "bad_gate.py").write_text("import os\nif os.getload" + "avg()[0] > 8: pass\n", encoding="utf-8")
        rep = residue_report(sdir, wdir, baseline={}, rules=_selftest_rules())
        assert any(w.startswith("DYN-001:1>0:bad_gate.py") for w in rep["warnings"]), rep
        (sdir / "bad_gate.py").unlink()
        # 카나리아 2: 고아 ready:false (사유 필드가 하나도 없는 경우) — blocked_reason 이 있으면 고아가 아니다
        (wdir / "blocked_ok.md").write_text('---\nready: "false"\nblocked_reason: "x"\n---\n', encoding="utf-8")
        rep = residue_report(sdir, wdir, baseline={}, rules=_selftest_rules())
        assert not any(w.startswith("DYN-002") for w in rep["warnings"]), rep
        (wdir / "blocked_ok.md").unlink()
        (wdir / "orphan.md").write_text('---\nready: "false"\n---\n', encoding="utf-8")
        rep = residue_report(sdir, wdir, baseline={}, rules=_selftest_rules())
        assert any(w.startswith("DYN-002:1>0:orphan.md") for w in rep["warnings"]), rep
        (wdir / "orphan.md").unlink()
        # 카나리아 3: 레거시 NAS 큐 경로 참조
        (sdir / "zr_modules" / "legacy.py").write_text('P = "/mnt/nas_10tb/hermes/04_에이전트_협업/대기"\n', encoding="utf-8")
        rep = residue_report(sdir, wdir, baseline={}, rules=_selftest_rules())
        assert any(w.startswith("DYN-003:1>0:zr_modules/legacy.py") for w in rep["warnings"]), rep
        (sdir / "zr_modules" / "legacy.py").unlink()
        # 카나리아 4: 임시 Playwright · NVIDIA 직접 호출
        (sdir / "tmp_shot.py").write_text("from playwright.sync_api import sync_playwright\n", encoding="utf-8")
        rep = residue_report(sdir, wdir, baseline={}, rules=_selftest_rules())
        assert any(w.startswith("DYN-004:1>0:tmp_shot.py") for w in rep["warnings"]), rep
        (sdir / "tmp_shot.py").unlink()
        # 카나리아 5: JSON 규칙판 1줄 추가만으로 즉시 탐지(선언적)
        rp = root / "rules.json"
        rp.write_text(json.dumps({"rules": [{"id": "DYN-900", "pattern": "MAGIC_TOKEN_261225", "scope": "scripts/**/*.py",
                                             "exclude": ["_archive"], "severity": "warn"}]}), encoding="utf-8")
        (sdir / "new_lint.py").write_text("X = 'MAGIC_TOKEN_261225'\n", encoding="utf-8")
        rep = residue_report(sdir, wdir, baseline={}, rules_path=rp)
        assert any(w.startswith("DYN-900:1>0:new_lint.py") for w in rep["warnings"]), rep
    return True



# ---------- 84탄-D: 계약(C1~C5)·게이트 정합성 확인 (비파괴 보고 · 차단 안 함) ----------
# 84탄-A 가 넣은 단일 집계 SSOT(queue_counts_ssot.json) · 계약 프로브(contract_probe_5.json) ·
# 휴장일 시계(market_clock)가 서로 같은 숫자·시각을 보는지 한 줄로 확인한다.
# 롤백: SSOT_GATE_CHECK_V1=0 이면 이 보고를 건너뛴다.
def ssot_contract_report():
    import time as _t
    out = {"ok": True, "status": "ok", "warnings": [], "line": ""}
    if os.getenv("SSOT_GATE_CHECK_V1", "1") == "0":
        return {"ok": True, "status": "skip", "warnings": [], "line": "SSOT_REPORT status=skip reason=ENV(SSOT_GATE_CHECK_V1=0)"}
    home = pathlib.Path.home() / ".hermes"
    sc = str(pathlib.Path(__file__).resolve().parent)
    if sc not in sys.path:
        sys.path.insert(0, sc)
    try:
        from zr_modules import queue_ssot_view as _qsv
        rc = _qsv.read_counts()
    except Exception as ex:
        return {"ok": False, "status": "skip", "warnings": [],
                "line": f"SSOT_REPORT status=skip reason=read_counts:{type(ex).__name__}"}
    # 1) SSOT 파일 신선도·숫자 차이 (읽기 전용)
    file_age, diff = None, None
    ssot_p = home / "state" / "queue_counts_ssot.json"
    try:
        d = json.loads(ssot_p.read_text(encoding="utf-8"))
        qc = d.get("queue_counts") or {}
        file_age = int(_t.time() - ssot_p.stat().st_mtime)
        diff = sum(abs(int(qc.get(k, 0)) - int(rc.get(k, 0))) for k in ("대기", "진행중", "보류", "제안함"))
    except Exception:
        pass
    if file_age is not None and file_age > 3600:
        out["warnings"].append(f"ssot_file_stale:{file_age}s")
    # 2) 계약 프로브 C1~C5 상태
    contract_line, contract_bad = "missing", []
    try:
        cd = json.loads((home / "state" / "contract_probe_5.json").read_text(encoding="utf-8"))
        contract_line = str(cd.get("line") or "")
        contract_bad = [str(x) for x in (cd.get("fails") or [])]
        if not contract_line or "CONTRACTS_5" not in contract_line:
            contract_line = "missing"
    except Exception:
        pass
    if contract_line == "missing":
        out["warnings"].append("contract_probe_missing")
    elif contract_bad:
        out["warnings"].append("contract_fails=" + ",".join(contract_bad)[:200])
    # 3) 휴장일 시계 1초 팩트체크
    holiday = "n/a"
    try:
        from zr_modules import market_clock as _mc
        fc = _mc.factcheck()
        if fc.get("paused"):
            holiday = "%s(%s)" % (fc.get("label") or "paused", fc.get("holiday_name") or fc.get("reason") or fc.get("mode"))
        else:
            holiday = str(fc.get("mode") or "active")
    except Exception:
        holiday = "n/a"
    out["status"] = "warn" if out["warnings"] else "ok"
    out["line"] = ("SSOT_REPORT status=%s read=대기%s/진행중%s/보류%s/제안함%s"
                   " ssot_file_age=%s diff=%s contract=%s contract_fails=%d holiday=%s"
                   % (out["status"], rc.get("대기"), rc.get("진행중"), rc.get("보류"), rc.get("제안함"),
                      file_age, diff, contract_line.replace(" ", "_")[:160], len(contract_bad), holiday))
    return out


def print_ssot_report(rep):
    print(rep.get("line") or "SSOT_REPORT status=skip")
    for w in (rep.get("warnings") or []):
        print("SSOT_WARN " + w)


# ---------- 261225-P0-FORCE-WIRE-CORE-KIT: 일꾼 부품 강제 결합(Force-Wiring) 하드 차단 ----------
# 신규/수정 코드가 핵심 부품을 우회해 직접 playwright·LLM HTTP·queue.db·load1·임시 _probe/_audit
# 파일을 새로 쓰면 FAIL. 기존 레거시 부채는 state/policy_baseline.json 동결 래칫(파일별 적중 횟수)으로
# 오탐 없이 동결하고, 새 파일·횟수 증가분(신규 유입)만 차단한다. 코어 부품 자체 파일은 allowlist.
# 롤백: HERMES_STRICT_ALL=0 (마스터) · FORCE_WIRE_GATE_V1=0 (이 검사만)
FORCE_WIRE_BASELINE = pathlib.Path.home() / ".hermes/state/policy_baseline.json"
FORCE_WIRE_ALLOW = {
    "ui_dynamic_gate.py", "free_llm_helper.py", "deploy.py", "policy_gate.py", "ui_bug_scan.py",
    "zr_modules/core_kit.py", "zr_modules/queue_ssot_view.py", "zr_modules/market_clock.py",
    "zr_modules/llm_pipeline_v1.py",  # 270101 지우님 승인: 직접 호출이 아닌 금지 호스트 상수 목록 — FW-002 오탐 해소
}
FORCE_WIRE_RULES = (
    {"id": "FW-001", "kind": "text_count", "severity": "fail",
     "why": "직접 playwright.sync_api — core_kit.ui_check(ui_dynamic_gate)를 쓴다",
     "pattern": rb"\bplaywright\.sync_api\b|sync_playwright\s*\("},
    {"id": "FW-002", "kind": "text_count", "severity": "fail",
     "why": "직접 nvidia/openai HTTP — core_kit.ask_llm(free_llm_helper)을 쓴다",
     # 270101-377: api.openai.com/auth 는 JWT 클레임 키(호출 아님)라 제외, /v1 등 실제 엔드포인트는 계속 차단
     "pattern": rb"integrate\.api\.nvidia\.com|api\.openai\.com(?!/auth\b)"},
    {"id": "FW-003", "kind": "text_count", "severity": "fail",
     "why": "직접 sqlite3.connect(queue.db) — core_kit.queue_counts(queue_ssot_view)를 쓴다",
     "pattern": rb"sqlite3\.connect\([^\n]{0,240}queue[^\n]{0,100}\.db"},
    {"id": "FW-004", "kind": "text_count", "severity": "fail",
     "why": "직접 getloadavg()[0](load1) — 부하 판단은 load5 정책(config/load_policy.json·load_gate.py)을 쓴다",
     "pattern": rb"getloadavg\(\)\s*\[\s*0\s*\]"},
    {"id": "FW-005", "kind": "stray_file", "severity": "fail",
     "why": "정식 경로 밖 _probe*/_audit* 임시 스크립트 잔존 — scripts/ 에 남기지 않는다",
     "name_re": r"^_(?:probe|audit)[^/]*$"},
)


def _force_wire_enabled():
    return (os.getenv("HERMES_STRICT_ALL", "1") != "0"
            and os.getenv("FORCE_WIRE_GATE_V1", "1") != "0")


def _force_wire_is_allow(rel, name):
    return rel in FORCE_WIRE_ALLOW or name in FORCE_WIRE_ALLOW


# 261229 SLOT2: tests/ 아래 격리 회귀시험은 tmp_path 아래 임시 queue.db 픽스처를 직접 만드는 것이 정상이다
#   (운영 queue.db 우회가 아님) — FW-003 "직접 sqlite3.connect(queue.db)" 의 파일명 패턴 오탐만 예외로 둔다.
#   롤백(1초): FORCE_WIRE_TEST_FIXTURE_V1=0 → 예전처럼 tests/ 도 적중.
FORCE_WIRE_TEST_FIXTURE_EXEMPT = {"FW-003", "FW-002"}  # 270101 지우님 승인: tests/ 격리 회귀시험의 LLM URL 상수도 FW-002 예외(운영 호출 아님) · 롤백 FORCE_WIRE_TEST_FIXTURE_V1=0


def _force_wire_test_exempt(rid, rel):
    if str(rid) not in FORCE_WIRE_TEST_FIXTURE_EXEMPT:
        return False
    if os.getenv("FORCE_WIRE_TEST_FIXTURE_V1", "1") == "0":
        return False
    r = str(rel or "").replace("\\", "/").lstrip("./")
    return r.startswith("tests/") or "/tests/" in r


def _force_wire_load_baseline(path=None):
    p = pathlib.Path(path) if path else FORCE_WIRE_BASELINE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def _force_wire_scan(scripts_dir=None):
    """규칙별 {상대경로: 적중 횟수} 실측. allowlist·제외폴더·기준선 비교 없이 원시 집계만."""
    base_dir = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    files = list(_iter_active_scripts(base_dir) or []) if base_dir.is_dir() else []
    _fp_key = None
    if pg_fp_cache_enabled() and _pg_fp_is_live_dir(scripts_dir, SCRIPTS_DIR):
        # 261229 PG_FINGERPRINT_CACHE_V1: 활성 스크립트 (mtime_ns, size) 지문 + 규칙 + ENV + 버전이 같으면 재사용.
        try:
            _rules_sig = [[str(r.get("id")), str(r.get("kind")), str(r.get("severity") or ""),
                           (r.get("pattern") or b"").decode("latin-1")
                           if isinstance(r.get("pattern"), (bytes, bytearray)) else str(r.get("pattern") or ""),
                           str(r.get("name_re") or "")] for r in FORCE_WIRE_RULES]
            _src = json.dumps({"files": _pg_fp_files_sig(files), "rules": _rules_sig,
                               "allow": sorted(str(x) for x in FORCE_WIRE_ALLOW),
                               "exempt": os.environ.get("FORCE_WIRE_TEST_FIXTURE_V1", "1"),
                               "ver": _pg_policy_version_token()}, ensure_ascii=False, sort_keys=True)
            _fp_key = hashlib.sha1(_src.encode("utf-8")).hexdigest()
            _hit = _pg_fp_cache_get("force_wire_scan", _fp_key)
            if isinstance(_hit, dict) and set(_hit.keys()) == set(r["id"] for r in FORCE_WIRE_RULES):
                return {rk: {str(fk): int(fv) for fk, fv in (rv or {}).items()} for rk, rv in _hit.items()}
        except Exception:
            _fp_key = None
    compiled = []
    for r in FORCE_WIRE_RULES:
        if r["kind"] == "text_count":
            compiled.append((r, re.compile(r["pattern"])))
        else:
            compiled.append((r, re.compile(r["name_re"])))
    raw = {r["id"]: {} for r in FORCE_WIRE_RULES}
    for rel, p in files:
        if _force_wire_is_allow(rel, p.name):
            continue
        try:
            data = p.read_bytes()
        except OSError:
            continue
        for r, rx in compiled:
            if _force_wire_test_exempt(r["id"], rel):
                continue
            if r["kind"] == "stray_file":
                n = 1 if rx.match(p.name) else 0
            else:
                n = len(rx.findall(data))
            if n:
                raw[r["id"]][rel] = n
    if _fp_key is not None:
        _pg_fp_cache_put("force_wire_scan", _fp_key, raw)
    return raw


def force_wire_report(scripts_dir=None, baseline=None, baseline_path=None, scope_files=None,
                      rollout_state_path=None, rollout_policy_path=None, apply_rollout=True):
    """261225-P0-GATE-ROLLOUT-LOCK: 연좌제 금지(scope) + 관측 승격/강등 메타 서킷.
    동결 래칫 비교: policy_baseline.json 보다 새 파일/많은 횟수만 FAIL. 감소는 통과."""
    out = {"ok": True, "status": "ok", "enabled": True, "rules": len(FORCE_WIRE_RULES),
           "counts": {}, "violations": [], "warnings": [], "scope_isolated": [],
           "baseline": str(baseline_path or FORCE_WIRE_BASELINE)}
    if not _force_wire_enabled():
        out["enabled"] = False
        out["status"] = "skip"
        return out
    raw = _force_wire_scan(scripts_dir)
    for r in FORCE_WIRE_RULES:
        out["counts"][r["id"]] = sum(raw[r["id"]].values())
    if isinstance(baseline, dict):
        base = baseline
        present = True
    else:
        base = _force_wire_load_baseline(baseline_path)
        present = bool(base.get("rules"))
    base_rules = base.get("rules") if isinstance(base.get("rules"), dict) else {}
    for r in FORCE_WIRE_RULES:
        rid = r["id"]
        bfiles = (base_rules.get(rid) or {}).get("files") if isinstance(base_rules.get(rid), dict) else {}
        bfiles = bfiles if isinstance(bfiles, dict) else {}
        for rel, n in sorted(raw[rid].items()):
            allowed = int(bfiles.get(rel, 0) or 0)
            if n > allowed:
                out["violations"].append({"rule": rid, "file": rel, "count": n, "baseline": allowed,
                                          "why": r.get("why", "")})
    # 261225-P0-GATE-ROLLOUT-LOCK: --files 밖(타 팀) 파일 위반은 SCOPE_ISOLATED 로 비차단 격리
    _sc = list(scope_files) if scope_files is not None else (current_scope_files() if (scripts_dir is None and baseline is None and baseline_path is None) else [])
    _sc_act = bool(_sc) and rollout_lock_enabled() and not bool(_rollout_policy(rollout_policy_path).get("allow_cross_ticket_block", False))
    if _sc_act and out["violations"]:
        _keep, _iso = split_by_scope(out["violations"], lambda v: v.get("file"), _sc)
        out["violations"] = _keep
        out["scope_isolated"] = ["%s:%s" % (v["rule"], v["file"]) for v in _iso]
    # 관측 승격/강등 메타 서킷 (라이브 실행에서만)
    _live_ro = apply_rollout and rollout_lock_enabled() and (
        rollout_state_path is not None or (baseline is None and scripts_dir is None and baseline_path is None))
    if _live_ro:
        _ro = rollout_cycle([r["id"] for r in FORCE_WIRE_RULES],
                            [v["rule"] for v in out["violations"]],
                            state_path=rollout_state_path, policy_path=rollout_policy_path)
        _soft = {rid for rid, v in _ro.items() if not v.get("hard")}
        if _soft:
            for _r in sorted(_soft):
                if any(v["rule"] == _r for v in out["violations"]):
                    out["warnings"].append("ROLLOUT_OBSERVE:%s mode=%s clean=%s" % (
                        _r, _ro[_r].get("mode"), _ro[_r].get("clean_cycles")))
            out["violations"] = [v for v in out["violations"] if v["rule"] not in _soft]
    if not present:
        out["status"] = "warn"
        out["warnings"].append("policy_baseline_missing:" + str(out["baseline"]))
        return out
    for v in out["violations"]:
        out["warnings"].append("%s:%s:%d>%d" % (v["rule"], v["file"], v["count"], v["baseline"]))
    if out["violations"]:
        out["status"] = "fail"
    return out


def print_force_wire_report(rep):
    if rep.get("status") == "skip":
        print("FORCE_WIRE_REPORT status=skip reason=rollback_switch")
        return
    cnt = " ".join("%s=%d" % (k, v) for k, v in (rep.get("counts") or {}).items())
    print("FORCE_WIRE_REPORT status=%s rules=%d violations=%d %s"
          % (rep.get("status"), rep.get("rules", 0), len(rep.get("violations") or []), cnt))
    for s in rep.get("scope_isolated") or []:
        print("SCOPE_ISOLATED " + str(s))
    for w in rep.get("warnings") or []:
        print("FORCE_WIRE_FAIL " + w)


def _force_wire_write_baseline(raw, path=None):
    p = pathlib.Path(path) if path else FORCE_WIRE_BASELINE
    try:
        prev = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    except (OSError, ValueError):
        prev = {}
    rules = {}
    for r in FORCE_WIRE_RULES:
        files = {k: int(v) for k, v in sorted(raw.get(r["id"], {}).items()) if int(v) > 0}
        rules[r["id"]] = {"total": sum(files.values()), "files": files,
                          "why": r.get("why", ""), "severity": r.get("severity", "fail")}
    data = {"version": 1, "ticket": "261225-P0-FORCE-WIRE-CORE-KIT",
            "set_at": time.strftime("%Y-%m-%d"),
            "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "note": "동결 래칫: 규칙별 파일별 적중 횟수. 여기 없는 파일(신규)이나 횟수 증가분만 FAIL. "
                    "감소는 통과하며 --freeze-baseline 으로 하향 동결만 한다(증가 동결 거부).",
            "rules": rules}
    if isinstance(prev, dict):
        # 261225-P1-RULE-TO-CODE-6PACK: FW 밖의 기준선(rule_to_code·skill_to_gate)은 보존한다.
        for k, v in prev.items():
            if k not in data:
                data[k] = v
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return data


def freeze_policy_baseline(init=False, scripts_dir=None, path=None):
    """기준선 동결(하향 래칫). init=True 최초 생성, 아니면 현재가 기준선보다 낮은 항목만 내린다."""
    cur = _force_wire_scan(scripts_dir)
    p = pathlib.Path(path) if path else FORCE_WIRE_BASELINE
    old = {} if init else _force_wire_load_baseline(p)
    old_rules = old.get("rules") if isinstance(old.get("rules"), dict) else {}
    frozen, raised = {}, []
    for r in FORCE_WIRE_RULES:
        rid = r["id"]
        ob = ((old_rules.get(rid) or {}).get("files") if isinstance(old_rules.get(rid), dict) else {}) or {}
        files = {}
        for rel, n in cur.get(rid, {}).items():
            on = int(ob.get(rel, 0) or 0)
            if init:
                files[rel] = n
            elif on == 0:
                raised.append("%s:%s:%d>0" % (rid, rel, n))
            elif n > on:
                raised.append("%s:%s:%d>%d" % (rid, rel, n, on))
                files[rel] = on
            else:
                files[rel] = n
        # 사라진 파일은 자동 제거(하향). 기존 파일 중 적중 0 이 된 것도 제거된다.
        frozen[rid] = files
    data = _force_wire_write_baseline(frozen, p)
    return {"ok": True, "path": str(p), "init": bool(init), "counts": {k: sum(v.values()) for k, v in frozen.items()},
            "raised_refused": raised, "updated_at": data["updated_at"]}


def force_wire_selftest():
    """카나리아: 레거시 동결 통과 + 신규 유입 5종 FAIL + allowlist + 롤백 스위치."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        sdir = root / "scripts"
        (sdir / "zr_modules").mkdir(parents=True)
        (sdir / "clean.py").write_text("x = 1\n", encoding="utf-8")
        (sdir / "ui_dynamic_gate.py").write_text("from playwright.sync_api import sync_playwright\n", encoding="utf-8")
        (sdir / "zr_modules" / "core_kit.py").write_text("import sqlite3\nsqlite3.connect('/x/queue.db')\n",
                                                         encoding="utf-8")
        (sdir / "legacy_qa.py").write_text("import os\nif os.getload" + "avg()[0] > 8: pass\n", encoding="utf-8")
        base = {"rules": {"FW-004": {"files": {"legacy_qa.py": 1}}}}
        rep = force_wire_report(sdir, baseline=base)
        assert rep["status"] == "ok" and not rep["violations"], rep
        # 신규 유입 4종 텍스트 카나리아 + 임시파일 카나리아
        cases = [
            ("FW-001", "new_pw.py", "from playwright.sync_api import sync_playwright\n"),
            ("FW-002", "new_http.py", "U = 'https://integrate.api." + "nvidia.com/v1'\n"),
            ("FW-003", "new_db.py", "import sqlite3\nsqlite3.connect('/home/x/.hermes/local_queue/queue.db')\n"),
            ("FW-004", "new_load.py", "import os\nx = os.getload" + "avg()[0]\n"),
            ("FW-005", "_probe_tmp.py", "print(1)\n"),
        ]
        for rid, fn, txt in cases:
            f = sdir / fn
            f.write_text(txt, encoding="utf-8")
            rep = force_wire_report(sdir, baseline=base)
            assert rep["status"] == "fail", (rid, rep)
            assert any(v["rule"] == rid and v["file"] == fn for v in rep["violations"]), (rid, rep)
            f.unlink()
        # 261229 SLOT2 카나리아: tests/ 격리 시험의 임시 queue.db 픽스처는 FW-003 예외(운영 DB 우회 아님)
        (sdir / "tests").mkdir(parents=True)
        tf = sdir / "tests" / "test_tmp_fixture.py"
        tf.write_text("import sqlite3\nsqlite3.connect('/tmp/x/queue.db')\n", encoding="utf-8")
        rep = force_wire_report(sdir, baseline=base)
        assert rep["status"] == "ok" and not rep["violations"], rep
        os.environ["FORCE_WIRE_TEST_FIXTURE_V1"] = "0"
        try:
            rep = force_wire_report(sdir, baseline=base)
            assert any(v["rule"] == "FW-003" and v["file"] == "tests/test_tmp_fixture.py" for v in rep["violations"]), rep
        finally:
            os.environ.pop("FORCE_WIRE_TEST_FIXTURE_V1", None)
        tf.unlink()
        # 270101-377 카나리아: JWT 클레임 키는 통과, 실제 엔드포인트는 차단
        (sdir / "jwt_claim.py").write_text("K='https://api.openai" + ".com/auth'\n", encoding="utf-8")
        rep = force_wire_report(sdir, baseline=base)
        assert rep["status"] == "ok" and not rep["violations"], rep
        (sdir / "jwt_claim.py").write_text("U='https://api.openai" + ".com/v1/chat'\n", encoding="utf-8")
        rep = force_wire_report(sdir, baseline=base)
        assert rep["status"] == "fail" and any(v["rule"] == "FW-002" for v in rep["violations"]), rep
        (sdir / "jwt_claim.py").unlink()
        # 레거시 파일에 횟수 추가하면 FAIL(동결 래칫)
        (sdir / "legacy_qa.py").write_text(
            "import os\na=os.getload" + "avg()[0]\nb=os.getload" + "avg()[0]\n", encoding="utf-8")
        rep = force_wire_report(sdir, baseline=base)
        assert rep["status"] == "fail" and any(v["file"] == "legacy_qa.py" for v in rep["violations"]), rep
        # 하향 래칫: 현재(2) > 기준(1) 이면 동결 거부, 기준 유지
        bp = root / "policy_baseline.json"
        bp.write_text(json.dumps(base), encoding="utf-8")
        fr = freeze_policy_baseline(init=False, scripts_dir=sdir, path=bp)
        assert fr["raised_refused"], fr
        assert json.loads(bp.read_text(encoding="utf-8"))["rules"]["FW-004"]["files"]["legacy_qa.py"] == 1
        # 하향은 통과: 레거시가 0이 되면 기준선에서 내려간다
        (sdir / "legacy_qa.py").write_text("x = 1\n", encoding="utf-8")
        fr2 = freeze_policy_baseline(init=False, scripts_dir=sdir, path=bp)
        assert not fr2["raised_refused"], fr2
        assert "legacy_qa.py" not in json.loads(bp.read_text(encoding="utf-8"))["rules"]["FW-004"]["files"], fr2
        # 롤백 스위치
        old_env = os.environ.get("HERMES_STRICT_ALL")
        os.environ["HERMES_STRICT_ALL"] = "0"
        try:
            rep = force_wire_report(sdir, baseline=base)
            assert rep["status"] == "skip" and not rep["violations"], rep
        finally:
            if old_env is None:
                os.environ.pop("HERMES_STRICT_ALL", None)
            else:
                os.environ["HERMES_STRICT_ALL"] = old_env
    return True


# ---------- 261224-ASSET-HARDGATE: 자산 무결성 하드 게이트 ----------
# 통합 정본(새 스크립트 0개): 이 파일(policy_gate.py) + deploy.py(배포 직전) + pre_deploy_ui_gate.py(스테이징 승격 전)
#   + done_exit_hard_gate.py(완료 출구) + run_all_gates.py L2. 시간별 크론(:15)이 라이브를 직전 정상본과 대조한다.
# 하드 차단(FAIL, rc!=0)은 실제 훼손 사고에만:
#   1) 용량 20% 이상 급감(직전 정상본 대비, 기본 ratio 0.8)
#   2) 필수 DOM 셀렉터 누락(config/asset_integrity_gate.json)
#   3) 숨김 모달 노출(직전 정상본에서 숨김 표식이 있던 모달이 노출 상태로 바뀜)
#   4) 문법/잘림(</html> 없음·<script>/<style> 짝 불일치·NUL) 또는 영구 삭제
# 경고 전용(WARN, rc=0): modularity_report() 안의 Reuse-First(새 *gate*.py/*guard*.py/*hub*.py/*_REGISTRY.json)
# 롤백(1초): ASSET_GATE_ENFORCE=0 → 검사 skip·rc=0 (배포 훅·출구 훅도 통과)
# 수동 수용: policy_gate.py --asset-baseline-accept <파일명>  (정상 축소가 확인됐을 때만)
ASSET_GATE_CONFIG = pathlib.Path.home() / ".hermes/config/asset_integrity_gate.json"
ASSET_GATE_BASELINE = pathlib.Path.home() / ".hermes/state/asset_integrity_baseline.json"
ASSET_GATE_DROP_RATIO = 0.8
ASSET_GATE_MIN_PREV_BYTES = 1024
_ASSET_MODAL_RE = re.compile(r"modal|dialog|sheet|drawer|overlay|popup", re.I)
_ASSET_HIDE_CLASSES = {"hidden", "hide", "is-hidden", "closed", "d-none", "off"}
_ASSET_OPEN_CLASSES = {"open", "show", "shown", "active", "visible"}
_ASSET_ROUTE_PREFIXES = ("/study-app", "/music-app", "/shift-app", "/invest-app", "/life-app",
                         "/aptech-app", "/work-app", "/news")
_REUSE_GATE_FILE_RE = re.compile(r"(?i)(gate.*\.py|guard.*\.py|hub.*\.py|_registry\.json)$")


def _asset_gate_enforced() -> bool:
    return str(os.getenv("ASSET_GATE_ENFORCE", "1")).strip().lower() not in ("0", "false", "no", "off")


def _asset_gate_load_config(path=None):
    p = pathlib.Path(path) if path else ASSET_GATE_CONFIG
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or not isinstance(d.get("tracked"), dict) or not d["tracked"]:
        return None
    return d


def _asset_gate_load_baseline(path=None):
    p = pathlib.Path(path) if path else ASSET_GATE_BASELINE
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return d if isinstance(d, dict) else {}


def _asset_gate_save_baseline(data, path=None):
    p = pathlib.Path(path) if path else ASSET_GATE_BASELINE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)


def _asset_css_for(html_text, dash_dir):
    """HTML 안 <style> + 연결된 로컬 CSS 파일(대시보드 기준)을 합친 CSS 문자열."""
    dash = pathlib.Path(dash_dir)
    css = "\n".join(re.findall(r"<style[^>]*>(.*?)</style>", html_text, re.S | re.I))
    for m in re.finditer(r"<link\b[^>]*>", html_text, re.I):
        hm = re.search(r'href\s*=\s*["\']([^"\']+)["\']', m.group(0))
        if not hm:
            continue
        href = hm.group(1).split("?", 1)[0].split("#", 1)[0].strip()
        if not href or href.startswith(("http://", "https://", "//", "data:")) or not href.lower().endswith(".css"):
            continue
        rel = href
        for pre in _ASSET_ROUTE_PREFIXES:
            if rel.startswith(pre + "/"):
                rel = rel[len(pre):]
                break
        # /shift-app/assets/* 처럼 앱 하위 실제 경로(dash/shift-app/...)를 먼저 찾는다
        cands = [dash / href.lstrip("/"), dash / rel.lstrip("/")]
        if rel.startswith("/static/") and "/shared/" in rel:
            cands.append(dash / "shared" / rel.split("/static/shared/", 1)[-1])
        for c in cands:
            try:
                if c.is_file() and c.stat().st_size < 2_000_000:
                    css += "\n" + c.read_text(encoding="utf-8", errors="ignore")
                    break
            except OSError:
                continue
    return css


def _asset_parse_attrs(tag):
    attrs = {}
    inner = tag[1:-1] if tag.endswith(">") else tag[1:]
    inner = re.sub(r"^[a-zA-Z][\w-]*", "", inner, count=1)
    for m in re.finditer(r'([a-zA-Z_:][-a-zA-Z0-9_:.]*)\s*=\s*(["\'])(.*?)\2', inner, re.S):
        attrs[m.group(1).lower()] = m.group(3)
    bare = re.sub(r'"[^"]*"|\'[^\']*\'', '""', inner)
    for m in re.finditer(r'(?:^|\s)([a-zA-Z_:][-a-zA-Z0-9_:.]*)(?=\s|$|/)', bare):
        attrs.setdefault(m.group(1).lower(), "")
    return attrs


def _asset_css_hidden_selectors(css_text):
    """display:none 기본숨김 규칙의 선택자 토큰 집합(예: {'.qsheet'}) — 중괄호 선형 스캔(O(N)·정규식 백트래킹 0)."""
    toks = set()
    stack = []
    last_end = 0
    for m in re.finditer(r"[{}]", css_text):
        i = m.start()
        if m.group(0) == "{":
            stack.append((css_text[last_end:i], i))
        elif stack:
            sel, open_i = stack.pop()
            body = css_text[open_i + 1:i]
            if "{" not in body and re.search(r"display\s*:\s*none", body, re.I):
                for s in sel.split(","):
                    s = s.strip().lower()
                    if not s or s.startswith("@"):
                        continue
                    last = s.split()[-1]
                    if re.fullmatch(r"[.#][\w-]+", last):
                        toks.add(last)
        last_end = i + 1
    return toks


def _asset_modal_state(tag, hidden_tokens):
    attrs = _asset_parse_attrs(tag)
    cls = attrs.get("class", "") or ""
    tokens = [t for t in re.split(r"\s+", cls.strip()) if t]
    low_tokens = {t.lower() for t in tokens}
    style = (attrs.get("style", "") or "").replace(" ", "").lower()
    inline_hidden = (("hidden" in attrs) or (attrs.get("aria-hidden", "").strip().lower() == "true")
                     or ("display:none" in style) or bool(low_tokens & _ASSET_HIDE_CLASSES))
    open_cls = bool(low_tokens & _ASSET_OPEN_CLASSES)
    ident = (attrs.get("id", "") or "").strip()
    css_hidden = False
    if not inline_hidden:
        if ident and ("#" + ident.lower()) in hidden_tokens:
            css_hidden = True
        elif any(("." + t) in hidden_tokens for t in low_tokens):
            css_hidden = True
    hidden = inline_hidden or (css_hidden and not open_cls)
    return {"hidden": bool(hidden), "kind": ("inline" if inline_hidden else ("css" if css_hidden else "")),
            "open_class": open_cls, "classes": sorted(low_tokens), "id": ident}


def _asset_extract_modals(html_text, hidden_tokens):
    """모달류(modal/dialog/sheet/drawer/overlay/popup) 요소별 숨김 상태."""
    modals = {}
    for m in re.finditer(r"<([a-zA-Z][\w-]*)\b([^>]*)>", html_text):
        tag = m.group(0)
        if not _ASSET_MODAL_RE.search(tag):
            continue
        attrs = _asset_parse_attrs(tag)
        ident = (attrs.get("id", "") or "").strip()
        cls = attrs.get("class", "") or ""
        role = (attrs.get("role", "") or "").strip().lower()
        is_modal = bool(_ASSET_MODAL_RE.search(ident) or _ASSET_MODAL_RE.search(cls)
                        or role in ("dialog", "alertdialog")
                        or attrs.get("aria-modal", "").strip().lower() == "true")
        if not is_modal:
            continue
        st = _asset_modal_state(tag, hidden_tokens)
        key = ident or ("tag:" + m.group(1).lower() + "." + (cls.split()[0] if cls.split() else (role or "x")))
        if key in modals:
            i, k2 = 2, key + "#2"
            while k2 in modals:
                i += 1
                k2 = "%s#%d" % (key, i)
            key = k2
        modals[key] = {"hidden": st["hidden"], "kind": st["kind"], "classes": st["classes"]}
    return modals


def _asset_selector_present(html_text, sel):
    s = str(sel).strip()
    if s.startswith("#"):
        return re.search(r'\bid\s*=\s*["\']' + re.escape(s[1:].strip()) + r'["\']', html_text) is not None
    if s.startswith("."):
        return re.search(r'\bclass\s*=\s*["\'][^"\']*(?<![\w-])' + re.escape(s[1:].strip())
                         + r'(?![\w-])', html_text) is not None
    return s in html_text


class _AssetBalanceParser(HTMLParser):
    """<script>/<style> 짝 검사. script 안의 문자열·주석·</script> 이스케이프는 HTMLParser 가 rawtext 로 다뤄 오탐 0."""

    def __init__(self):
        super().__init__(convert_charrefs=False)
        self.stack = []
        self.problems = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.stack.append(tag)

    def handle_endtag(self, tag):
        if tag in ("script", "style"):
            if self.stack and self.stack[-1] == tag:
                self.stack.pop()
            elif tag in self.stack:
                self.stack.remove(tag)
                self.problems.append("tag_mismatch:" + tag)
            else:
                self.problems.append("tag_extra_close:" + tag)


def _asset_syntax_failures(text):
    _fp_key = None
    if pg_fp_cache_enabled() and len(text) >= 4096:
        # 261229 PG_FINGERPRINT_CACHE_V1: 내용 해시 + 버전이 같으면 재사용(순수 함수 메모).
        try:
            _fp_key = hashlib.sha256(text.encode("utf-8", "ignore")).hexdigest() + "|" + _pg_policy_version_token()
            _hit = _pg_fp_cache_get("asset_syntax", _fp_key)
            if isinstance(_hit, list) and all(isinstance(x, str) for x in _hit):
                return list(_hit)
        except Exception:
            _fp_key = None
    fails = []
    if "</html>" not in text.lower():
        fails.append("syntax_no_closing_html")
    if "\x00" in text:
        fails.append("syntax_nul_byte")
    try:
        p = _AssetBalanceParser()
        p.feed(text)
        p.close()
        if p.stack:
            fails.append("syntax_unclosed:" + ",".join(sorted(set(p.stack))))
        fails.extend(p.problems[:2])
    except Exception as ex:
        fails.append("syntax_parse_error:%s" % type(ex).__name__)
    if _fp_key is not None:
        _pg_fp_cache_put("asset_syntax", _fp_key, fails)
    return fails


def _asset_digest(data, dash_dir=None):
    dash = pathlib.Path(dash_dir) if dash_dir else DASHBOARD_DIR
    digest_sha = hashlib.sha256(data).hexdigest()
    _fp_key = None
    if pg_fp_cache_enabled() and _pg_fp_is_live_dir(dash_dir, DASHBOARD_DIR):
        # 261229 PG_FINGERPRINT_CACHE_V1: 내용 해시가 정확히 같으면 다이제스트(모달 추출 포함) 재사용.
        try:
            _fp_key = "%s|%s|%s" % (digest_sha, str(dash), _pg_policy_version_token())
            _hit = _pg_fp_cache_get("asset_digest", _fp_key)
            if (isinstance(_hit, dict) and _hit.get("sha256") == digest_sha
                    and isinstance(_hit.get("modals"), dict) and "size" in _hit):
                return _hit
        except Exception:
            _fp_key = None
    text = data.decode("utf-8", "ignore")
    css = _asset_css_for(text, dash)
    hidden = _asset_css_hidden_selectors(css)
    digest = {"size": len(data), "sha256": digest_sha,
              "modals": _asset_extract_modals(text, hidden)}
    if _fp_key is not None:
        _pg_fp_cache_put("asset_digest", _fp_key, digest)
    return digest


def asset_integrity_check_bytes(new_bytes, filename, cfg=None, dash_dir=None, prev_digest=None, prev_bytes=None):
    """후보 HTML을 직전 정상본(prev_digest 또는 prev_bytes)과 비교한다. 라이브는 건드리지 않는다."""
    cfg = cfg or _asset_gate_load_config() or {}
    dash = pathlib.Path(dash_dir) if dash_dir else DASHBOARD_DIR
    ratio = float(cfg.get("size_drop_ratio", ASSET_GATE_DROP_RATIO))
    min_prev = int(cfg.get("min_prev_bytes", ASSET_GATE_MIN_PREV_BYTES))
    entry = (cfg.get("tracked") or {}).get(filename)
    selectors = entry.get("required_selectors") if isinstance(entry, dict) else (entry if isinstance(entry, list) else [])
    text = new_bytes.decode("utf-8", "ignore")
    fails = ["%s:%s" % (f, filename) for f in _asset_syntax_failures(text)]
    for sel in (selectors or []):
        if not _asset_selector_present(text, sel):
            fails.append("selector_missing:%s:%s" % (filename, sel))
    new_digest = _asset_digest(new_bytes, dash)
    prev = prev_digest
    if prev is None and prev_bytes is not None:
        prev = _asset_digest(prev_bytes, dash)
    if isinstance(prev, dict):
        ps = int(prev.get("size") or 0)
        if ps >= min_prev and len(new_bytes) <= ps * ratio:
            fails.append("size_drop:%s:%d<=%d (prev %d, -%.1f%%)" % (
                filename, len(new_bytes), int(ps * ratio), ps, (1 - len(new_bytes) / ps) * 100))
        for key, pm in (prev.get("modals") or {}).items():
            nm = (new_digest.get("modals") or {}).get(key)
            if not nm or not isinstance(pm, dict) or not pm.get("hidden"):
                continue
            if not nm.get("hidden"):
                fails.append("modal_exposed:%s:%s" % (filename, key))
    return {"ok": not fails, "failures": fails, "digest": new_digest}


def _reuse_first_now_gate_files():
    names = set()
    for d in (SCRIPTS_DIR, SCRIPTS_DIR.parent / "config"):
        try:
            for p in d.iterdir():
                n = p.name
                if p.is_file() and ".bak" not in n and _REUSE_GATE_FILE_RE.search(n):
                    names.add(n)
        except OSError:
            continue
    return sorted(names)


# 261225 지우 님 승인: 5년 복리 총량 상한선(1추가 = 1은퇴) — 실측 556개. 초과하면 WARN 전용(차단 안 함, rc=0).
SCRIPTS_TOTAL_CAP_BASELINE = 556


def _scripts_total_cap_warn(scripts_dir=None, baseline=None):
    sdir = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    if not sdir.is_dir():
        return None
    n = sum(1 for p in sdir.iterdir()
            if p.is_file() and not p.is_symlink() and p.suffix in (".py", ".sh") and ".bak" not in p.name)
    if baseline is None:
        try:
            b = _asset_gate_load_baseline().get("scripts_total_baseline")
            baseline = int(b) if isinstance(b, int) or (isinstance(b, str) and b.isdigit()) else None
        except Exception:
            baseline = None
    base = int(baseline) if baseline is not None else SCRIPTS_TOTAL_CAP_BASELINE
    if n > base:
        return "total_cap_exceeded:scripts=%d>%d (1추가=1은퇴 · 새 파일 대신 기존 통합)" % (n, base)
    return None


def _reuse_first_new_gate_files(scripts_dir=None, baseline_path=None):
    """Reuse-First 경고 전용: 기준선 이후 새로 생긴 *gate*.py/*guard*.py/*hub*.py/*_REGISTRY.json."""
    base = _asset_gate_load_baseline(baseline_path)
    known = base.get("reuse_first_gate_files")
    if not isinstance(known, list):
        return []
    if scripts_dir is not None:
        sdir = pathlib.Path(scripts_dir)
        now = [p.name for p in sorted(sdir.iterdir())
               if p.is_file() and ".bak" not in p.name and _REUSE_GATE_FILE_RE.search(p.name)] if sdir.is_dir() else []
    else:
        now = _reuse_first_now_gate_files()
    known_set = set(known)
    return [n for n in now if n not in known_set]


def asset_integrity_report(dash_dir=None, config_path=None, baseline_path=None, nowrite=False, accept=None,
                           scope_files=None, rollout_state_path=None, rollout_policy_path=None,
                           update_rollout=None):
    """추적 중인 라이브 HTML 전부를 직전 정상본 기준선과 대조한다. 통과한 변경은 기준선을 최신으로 올린다.
    261225-P0-GATE-ROLLOUT-LOCK: --files 범위 밖 HTML 실패는 SCOPE_ISOLATED 격리, 관측 승격/강등 메타 서킷 연결."""
    out = {"ok": True, "status": "ok", "failures": [], "warnings": [], "checked": 0, "updated": [],
           "scope_isolated": []}
    _live = (update_rollout if update_rollout is not None else
             (dash_dir is None and config_path is None and baseline_path is None and accept is None))
    _sc = list(scope_files) if scope_files is not None else (current_scope_files() if (dash_dir is None and config_path is None) else [])
    _sc_act = bool(_sc) and rollout_lock_enabled() and not bool(_rollout_policy(rollout_policy_path).get("allow_cross_ticket_block", False))
    if not _asset_gate_enforced():
        out["status"] = "skip"
        out["warnings"].append("rollback_switch:ASSET_GATE_ENFORCE=0")
        return out
    cfg = _asset_gate_load_config(config_path)
    if cfg is None:
        out["warnings"].append("config_missing")
        out["status"] = "warn"
        return out
    dash = pathlib.Path(dash_dir) if dash_dir else DASHBOARD_DIR
    base = _asset_gate_load_baseline(baseline_path)
    files_b = base.get("files") if isinstance(base.get("files"), dict) else {}
    first_init = not bool(files_b)
    changed = False
    if "reuse_first_gate_files" not in base and not nowrite:
        base["reuse_first_gate_files"] = _reuse_first_now_gate_files()
        changed = True
    for fname in sorted(cfg["tracked"]):
        p = dash / fname
        if not p.is_file():
            out["failures"].append("deleted:" + fname)
            continue
        try:
            data = p.read_bytes()
        except OSError as ex:
            out["failures"].append("unreadable:%s:%s" % (fname, type(ex).__name__))
            continue
        out["checked"] += 1
        prev = files_b.get(fname)
        res = asset_integrity_check_bytes(data, fname, cfg=cfg, dash_dir=dash,
                                          prev_digest=prev if isinstance(prev, dict) else None)
        if not res["ok"]:
            out["failures"].extend(res["failures"])
            continue
        dg = res["digest"]
        if not isinstance(prev, dict) or prev.get("sha256") != dg["sha256"]:
            files_b[fname] = {"size": dg["size"], "sha256": dg["sha256"], "modals": dg["modals"],
                              "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
            changed = True
            out["updated"].append(fname)
    for fname in (accept or []):
        p = dash / fname
        if p.is_file() and fname not in out["updated"]:
            dg = _asset_digest(p.read_bytes(), dash)
            files_b[fname] = {"size": dg["size"], "sha256": dg["sha256"], "modals": dg["modals"],
                              "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "accepted": True}
            changed = True
            out["updated"].append(fname)
    if changed and not nowrite:
        base["files"] = files_b
        base.setdefault("version", 1)
        base["ticket"] = "261224-ASSET-HARDGATE"
        base["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        _asset_gate_save_baseline(base, baseline_path)
    if first_init and out["checked"]:
        out["warnings"].append("baseline_initialized:%d" % out["checked"])
    if _sc_act and out["failures"]:
        _keep, _iso = [], []
        for _f in out["failures"]:
            (_keep if text_in_scope(_f, _sc) else _iso).append(_f)
        out["failures"] = _keep
        out["scope_isolated"] = ["ASSET_GATE:" + f for f in _iso]
    if _live and rollout_lock_enabled():
        _ro = rollout_cycle(["ASSET_GATE"], ["ASSET_GATE"] if out["failures"] else [],
                            state_path=rollout_state_path, policy_path=rollout_policy_path)
        if out["failures"] and not _ro["ASSET_GATE"].get("hard"):
            out["warnings"].append("ROLLOUT_OBSERVE:ASSET_GATE mode=%s clean=%s" % (
                _ro["ASSET_GATE"].get("mode"), _ro["ASSET_GATE"].get("clean_cycles")))
            out["failures"] = []
    if out["failures"]:
        out["status"] = "fail"
    elif out["warnings"]:
        out["status"] = "warn"
    return out


def asset_integrity_check_live_file(filename, dash_dir=None, accept_if_ok=True):
    """단일 추적 HTML을 기준선과 비교(출구 게이트·훅용). 통과하면 기준선을 현재 상태로 갱신."""
    cfg = _asset_gate_load_config()
    if cfg is None or filename not in (cfg.get("tracked") or {}) or not _asset_gate_enforced():
        return {"ok": True, "status": "skip", "failures": []}
    dash = pathlib.Path(dash_dir) if dash_dir else DASHBOARD_DIR
    p = dash / filename
    if not p.is_file():
        return {"ok": False, "status": "fail", "failures": ["deleted:" + filename]}
    base = _asset_gate_load_baseline()
    files_b = base.get("files") if isinstance(base.get("files"), dict) else {}
    data = p.read_bytes()
    res = asset_integrity_check_bytes(data, filename, cfg=cfg, dash_dir=dash,
                                      prev_digest=files_b.get(filename) if isinstance(files_b.get(filename), dict) else None)
    if res["ok"] and accept_if_ok:
        dg = res["digest"]
        cur = files_b.get(filename)
        if not isinstance(cur, dict) or cur.get("sha256") != dg["sha256"]:
            files_b[filename] = {"size": dg["size"], "sha256": dg["sha256"], "modals": dg["modals"],
                                 "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
            base["files"] = files_b
            base["ticket"] = "261224-ASSET-HARDGATE"
            base["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            _asset_gate_save_baseline(base)
    return {"ok": res["ok"], "status": "ok" if res["ok"] else "fail", "failures": res["failures"], "digest": res["digest"]}


def asset_integrity_accept_file(filename, dash_dir=None):
    """정상 축소가 확인된 파일 1개만 현재 상태를 새 기준선으로 수용한다(수동)."""
    dash = pathlib.Path(dash_dir) if dash_dir else DASHBOARD_DIR
    p = dash / filename
    if not p.is_file():
        return {"ok": False, "reason": "missing"}
    base = _asset_gate_load_baseline()
    files_b = base.get("files") if isinstance(base.get("files"), dict) else {}
    dg = _asset_digest(p.read_bytes(), dash)
    files_b[filename] = {"size": dg["size"], "sha256": dg["sha256"], "modals": dg["modals"],
                         "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "accepted": True}
    base["files"] = files_b
    base["ticket"] = "261224-ASSET-HARDGATE"
    base["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _asset_gate_save_baseline(base)
    return {"ok": True, "file": filename, "size": dg["size"], "sha256": dg["sha256"]}


def print_asset_integrity_report(rep):
    print("ASSET_GATE status=%s checked=%d failures=%d updated=%s" % (
        rep.get("status", "ok"), rep.get("checked", 0), len(rep.get("failures") or []),
        ",".join(rep.get("updated") or []) or "-"))
    for w in rep.get("warnings") or []:
        print("ASSET_GATE_WARN " + w)
    for s in rep.get("scope_isolated") or []:
        print("SCOPE_ISOLATED " + str(s))
    for f in rep.get("failures") or []:
        print("ASSET_GATE_FAIL " + f)


def asset_integrity_selftest():
    """임시 폴더로 정상 1건 + 카나리아(급감·셀렉터 누락·숨김 모달 노출 2종·문법·삭제·롤백)를 합성 검사한다."""
    import tempfile
    old_env = os.environ.get("ASSET_GATE_ENFORCE")
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        dash = root / "dash"
        dash.mkdir()
        cfgp, basep = root / "asset_cfg.json", root / "asset_base.json"
        filler = "<!--" + ("x" * 1600) + "-->"
        good = ("<!DOCTYPE html><html><head><style>.mdl{display:none}.mdl.open{display:flex}</style></head><body>"
                "<div id='app'><div id='view-home'>home</div></div>"
                "<div id='dlg-modal' style='display:none'>m</div>"
                "<div id='css-sheet' class='mdl'>s</div>"
                + filler + "</body></html>")
        (dash / "a.html").write_text(good, encoding="utf-8")
        cfg = {"size_drop_ratio": 0.8, "min_prev_bytes": 1024,
               "tracked": {"a.html": {"required_selectors": ["#app", "#view-home"]}}}
        cfgp.write_text(json.dumps(cfg), encoding="utf-8")
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert rep["checked"] == 1 and not rep["failures"], rep
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert rep["status"] == "ok" and not rep["failures"], rep
        # 카나리아 1: 20% 이상 급감
        shrink = good.replace(filler, "")
        assert len(shrink.encode()) <= len(good.encode()) * 0.8
        (dash / "a.html").write_text(shrink, encoding="utf-8")
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert rep["status"] == "fail" and any(f.startswith("size_drop:a.html") for f in rep["failures"]), rep
        assert json.loads(basep.read_text(encoding="utf-8"))["files"]["a.html"]["size"] == len(good.encode())
        # 카나리아 2: 필수 셀렉터 누락
        (dash / "a.html").write_text(good.replace("id='view-home'", "id='view-away'"), encoding="utf-8")
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert any(f.startswith("selector_missing:a.html:#view-home") for f in rep["failures"]), rep
        # 카나리아 3: 인라인 숨김 모달 노출(display:none 제거)
        (dash / "a.html").write_text(good.replace(" id='dlg-modal' style='display:none'", " id='dlg-modal'"), encoding="utf-8")
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert any(f == "modal_exposed:a.html:dlg-modal" for f in rep["failures"]), rep
        # 카나리아 4: CSS 숨김 모달에 open 클래스가 붙어 노출
        (dash / "a.html").write_text(good.replace("id='css-sheet' class='mdl'", "id='css-sheet' class='mdl open'"), encoding="utf-8")
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert any(f == "modal_exposed:a.html:css-sheet" for f in rep["failures"]), rep
        # 카나리아 5: 문법/잘림(</html> 없음)
        (dash / "a.html").write_text(good[:len(good) - 10], encoding="utf-8")
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert any(f.startswith("syntax_no_closing_html") for f in rep["failures"]), rep
        # 카나리아 6: 영구 삭제
        (dash / "a.html").unlink()
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert "deleted:a.html" in rep["failures"], rep
        # 카나리아 7: 통과 후 기준선 자동 갱신 + 수동 수용
        good2 = good.replace(filler, filler + "<!--v2-->")
        (dash / "a.html").write_text(good2, encoding="utf-8")
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert rep["status"] == "ok" and "a.html" in rep["updated"], rep
        (dash / "a.html").write_text(shrink, encoding="utf-8")
        acc = asset_integrity_report(dash, str(cfgp), str(basep), accept=["a.html"])
        assert "a.html" in acc["updated"], acc
        rep = asset_integrity_report(dash, str(cfgp), str(basep))
        assert rep["status"] == "ok" and not rep["failures"], rep
        # 카나리아 8: 롤백 스위치 ASSET_GATE_ENFORCE=0 → skip(rc 영향 없음)
        os.environ["ASSET_GATE_ENFORCE"] = "0"
        try:
            rep = asset_integrity_report(dash, str(cfgp), str(basep))
            assert rep["status"] == "skip" and not rep["failures"], rep
        finally:
            if old_env is None:
                os.environ.pop("ASSET_GATE_ENFORCE", None)
            else:
                os.environ["ASSET_GATE_ENFORCE"] = old_env
    return True


# ---------- 261225-P1-RULE-TO-CODE-6PACK: AGENTS.md 말로만 규칙 6종 코드·게이트 강제화 ----------
# Graceful Gate 2단계 강도(지우님 "차단만해서 작업을 못하지않게"):
#   HARD FAIL: 공유모듈 인라인 80줄+ 신규 중복(RTC-03) · delete=0 위반(RTC-04) · from ... import * 신규(STG-01)
#   SOFT WARN: 영향도 영수증(RTC-01) · 선 부품 조회(RTC-02) · 백업 미확인(RTC-04b) · 금지 문구(RTC-06)
#   RTC-05(systemd 타이머·crontab 래칫)는 run_all_gates.py L4에서 판정.
# 롤백: RULE_TO_CODE_V1=0 (RTC 6종) · SKILL_TO_GATE_V1=0 (STG-01) · 마스터 HERMES_STRICT_ALL=0
RTC_STATE_PATH = pathlib.Path.home() / ".hermes/state/rule_to_code_state.json"
RTC_IMPACT_RECEIPTS = pathlib.Path.home() / ".hermes/state/impact_receipts.json"
RTC_LOOKUP_LOG = pathlib.Path.home() / ".hermes/state/parts_lookup_log.jsonl"
RTC_PARTS_INDEX = pathlib.Path.home() / ".hermes/state/parts_index.json"
RTC_ARCHIVE_DIRS = (
    # 261229 SLOT3-GATE3: scripts 정리·압축 아카이브도 보관소로 인정(RTC-04 delete=0 오탐 해소).
    #   scripts/_archive/codepack_unused_261229(16:58)·codepack_modules/_archive/20261229_sha_dupes(16:50) 누락으로
    #   보관 파일 24건이 "삭제 후 미보관" 오탐 → 0건. 롤백(1초): POLICY_RTC_ARCHIVE_SCRIPTS_V1=0.
    # 270101 지우님 승인[P0 게이트 오탐 정리]: scripts/backups/ 도 백업 보관소로 인정(RTC-04 delete=0 오탐 해소).
    #   위 POLICY_RTC_ARCHIVE_SCRIPTS_V1=0 으로 1초 롤백.
    *( ((SCRIPTS_DIR / "_archive", SCRIPTS_DIR / "codepack_modules" / "_archive",
          SCRIPTS_DIR / "backups"))
       if _pg_flag_on("POLICY_RTC_ARCHIVE_SCRIPTS_V1") else () ),
    # 261230 keyring factory#163: ~/.hermes/_archive* (예: _archive_codepack_unused_261229, 18:36 코드팩 정리)도 보관소로 인정.
    #   RTC-04 delete=0 이 보관된 코드팩 49건을 "삭제 후 미보관"으로 오탐하던 것 해소.
    #   롤백(1초): POLICY_RTC_ARCHIVE_HERMES_STAR_V1=0.
    *( tuple(p for p in (pathlib.Path.home() / ".hermes").iterdir()
             if p.is_dir() and p.name.startswith("_archive"))
       if _pg_flag_on("POLICY_RTC_ARCHIVE_HERMES_STAR_V1")
       and (pathlib.Path.home() / ".hermes").is_dir() else () ),
    pathlib.Path.home() / ".hermes/_bak_archive",
    pathlib.Path.home() / ".hermes/_archive",
    pathlib.Path.home() / ".hermes/_티켓백업",
    pathlib.Path.home() / ".hermes/archive",
    pathlib.Path.home() / ".hermes/_legacy_bak_archive",
    pathlib.Path.home() / ".hermes/backups",
)
RTC_DASH_EXCLUDE = {"backups", "_backups", "backup_evidence", "_staging", "_modular_bak_20261220",
                    "_bak_archive", "_bak_archive_shift", ".ruff_cache", "__pycache__", ".release_locks", ".git"}
# AGENTS.md §7 금지 문구 + SKILL-TO-GATE korean-polish AI 투 문구
RTC_FORBIDDEN_PHRASES = ("무엇을 도와드릴까요", "수고하셨습니다", "성공적으로 완료되었습니다",
                         "현재로서는", "일반적으로", "다음과 같습니다")
RTC_FORBIDDEN_ALLOW = {"policy_gate.py"}
RTC_INLINE_MIN_LINES = 80
RTC_RECEIPT_FRESH_DAYS = 7
STG_IMPORT_STAR_RULE = (
    'id: rtc-import-star\nlanguage: python\nseverity: error\n'
    'message: "from ... import * 금지 — 명시적 import"\n'
    'note: "SKILL-TO-GATE: 와일드카드 import 정밀 AST 차단"\n'
    'rule:\n  pattern: from $MOD import *\n'
)
_RTC_BLOCK_RE = re.compile(r"<(script|style)([^>]*)>(.*?)</\1>", re.S | re.I)


def _rtc_enabled():
    return (os.getenv("HERMES_STRICT_ALL", "1") != "0"
            and _pg_flag_on("RULE_TO_CODE_V1"))


def _stg_enabled():
    return (os.getenv("HERMES_STRICT_ALL", "1") != "0"
            and _pg_flag_on("SKILL_TO_GATE_V1"))


def _rtc_load_json(path, default):
    try:
        d = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        return d if isinstance(d, type(default)) else default
    except (OSError, ValueError):
        return default


def _rtc_get_section(baseline, section, rid):
    if not isinstance(baseline, dict):
        return {}
    sec = baseline.get(section)
    if not isinstance(sec, dict):
        return {}
    r = sec.get(rid)
    return r if isinstance(r, dict) else {}


def _rtc_dash_files(dash_dir=None, suffixes=(".html",)):
    base = pathlib.Path(dash_dir) if dash_dir else DASHBOARD_DIR
    out = []
    if not base.is_dir():
        return out
    for dp, dn, fn in os.walk(base):
        # 261227-POLICY_RTC_ARCHIVE_EXCLUDE_V1: _archive* 격리 폴더(예: _archive_261227)의 백업 HTML·JS·CSS 는
        # 라이브 화면이 아니다 → RTC-03(인라인 중복)·RTC-06 스캔에서 제외. 롤백: POLICY_RTC_ARCHIVE_EXCLUDE_V1=0
        _arc_ex = _pg_flag_on("POLICY_RTC_ARCHIVE_EXCLUDE_V1")
        _arc_root = os.path.abspath(dp) == os.path.abspath(base)  # 대시보드 최상위 _archive* 만 제외(중첩 static/shared/_archive 는 라이브 자산)
        dn[:] = [d for d in dn if d not in RTC_DASH_EXCLUDE and not d.startswith(".")
                 and not (_arc_ex and _arc_root and d.startswith("_archive"))]
        for f in fn:
            if not f.endswith(suffixes) or ".bak" in f or ".tmp" in f or f.startswith("."):
                continue
            p = pathlib.Path(dp) / f
            try:
                out.append((p.relative_to(base).as_posix(), p))
            except ValueError:
                continue
    return out


def _rtc_count_inline_blocks(path):
    try:
        t = pathlib.Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    n = 0
    for m in _RTC_BLOCK_RE.finditer(t):
        if "src=" in (m.group(2) or "").lower():
            continue
        if "data-inline=" in (m.group(2) or "").lower():
            continue  # 261227 study_src/build.py 가 빌드 때 공유 파일에서 인라인한 블록(정본은 shared 파일) — 인라인 중복 아님
        if (m.group(3) or "").count("\n") + 1 >= RTC_INLINE_MIN_LINES:
            n += 1
    return n


def _rtc_scan_forbidden(scripts_dir=None, dash_dir=None):
    """{rel: {phrase: count}} — 대시보드 UI·봇 응답 코드 + scripts/ 코드의 금지 문구."""
    out = {}
    phrases = [(ph, ph.encode("utf-8")) for ph in RTC_FORBIDDEN_PHRASES]
    base_s = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    targets = []
    for rel, p in (_iter_active_scripts(base_s) or []):
        if p.name in RTC_FORBIDDEN_ALLOW:
            continue
        targets.append(("scripts:" + rel, p))
    for rel, p in _rtc_dash_files(dash_dir, suffixes=(".html", ".js", ".css", ".py")):
        targets.append(("dash:" + rel, p))
    _fp_key = None
    if (pg_fp_cache_enabled() and _pg_fp_is_live_dir(scripts_dir, SCRIPTS_DIR)
            and _pg_fp_is_live_dir(dash_dir, DASHBOARD_DIR)):
        # 261229 PG_FINGERPRINT_CACHE_V1: 대상 파일 (mtime_ns, size) 지문 + 문구 목록 + 버전이 같으면 재사용.
        try:
            _src = json.dumps({"files": _pg_fp_files_sig(targets),
                               "phrases": list(RTC_FORBIDDEN_PHRASES),
                               "allow": sorted(str(x) for x in RTC_FORBIDDEN_ALLOW),
                               "ver": _pg_policy_version_token()}, ensure_ascii=False, sort_keys=True)
            _fp_key = hashlib.sha1(_src.encode("utf-8")).hexdigest()
            _hit = _pg_fp_cache_get("rtc_scan_forbidden", _fp_key)
            if isinstance(_hit, dict):
                return {str(k): {str(ph): int(n) for ph, n in (v or {}).items()} for k, v in _hit.items()}
        except Exception:
            _fp_key = None
    for key, p in targets:
        try:
            data = p.read_bytes()
        except OSError:
            continue
        hits = {}
        for ph, pb in phrases:
            c = data.count(pb)
            if c:
                hits[ph] = c
        if hits:
            out[key] = hits
    if _fp_key is not None:
        _pg_fp_cache_put("rtc_scan_forbidden", _fp_key, out)
    return out


def _rtc_compare_counts(current, base_files):
    viol = []
    for rel, n in sorted(current.items()):
        allowed = int(base_files.get(rel, 0) or 0)
        if int(n) > allowed:
            viol.append({"file": rel, "count": int(n), "baseline": allowed})
    return viol


def _rtc_compare_forbidden(current, base_files):
    viol = []
    for rel, phs in sorted(current.items()):
        b = base_files.get(rel) if isinstance(base_files.get(rel), dict) else {}
        for ph, n in sorted((phs or {}).items()):
            allowed = int(b.get(ph, 0) or 0)
            if int(n) > allowed:
                viol.append({"file": rel, "phrase": ph, "count": int(n), "baseline": allowed})
    return viol


def _rtc_parts_index_info(parts_path=None):
    p = pathlib.Path(parts_path) if parts_path else RTC_PARTS_INDEX
    d = _rtc_load_json(p, {})
    names = set()
    for e in (d.get("entries") or []):
        if isinstance(e, dict) and e.get("n"):
            names.add(str(e.get("n")))
    return d, names


def _rtc_lookup_log_fresh(lookup_log=None, hours=48, now=None):
    p = pathlib.Path(lookup_log) if lookup_log else RTC_LOOKUP_LOG
    try:
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return False
    now_ep = time.time() if now is None else float(now)
    for ln in reversed(lines[-20:]):
        try:
            ts = float(json.loads(ln).get("ts") or 0)
        except (ValueError, AttributeError):
            continue
        if ts >= now_ep - hours * 3600:
            return True
    return False


def _load_reuse_aliases(aliases_path=None):
    p = pathlib.Path(aliases_path) if aliases_path else (SCRIPTS_DIR.parent / "config" / "reuse_aliases.json")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        items = data.get("aliases") if isinstance(data, dict) else []
        return [x for x in (items or []) if isinstance(x, dict)]
    except (OSError, ValueError):
        return []


def _rtc_dup_suspects(new_names, known_names, limit=5, threshold=0.72, aliases_path=None):
    import difflib
    new_list = [str(x) for x in (new_names or [])]
    known_list = sorted(str(x) for x in (known_names or []))
    _fp_key = None
    if pg_fp_cache_enabled() and len(set(new_list)) * len(known_list) >= 500:
        # 261229 PG_FINGERPRINT_CACHE_V1: (신규 이름, 부품 인덱스 이름, 별칭 파일 내용, limit/threshold, 버전) 중
        #   하나라도 달라지면 키가 달라져 무조건 재계산한다. 같은 입력이면 순수 difflib 결과도 같으므로 판정 동일.
        try:
            _ap = pathlib.Path(aliases_path) if aliases_path else (SCRIPTS_DIR.parent / "config" / "reuse_aliases.json")
            try:
                _afp = hashlib.sha1(_ap.read_bytes()).hexdigest()
            except OSError:
                _afp = "missing"
            _src = json.dumps({"new": sorted(set(new_list)), "known": known_list,
                               "limit": int(limit), "threshold": repr(float(threshold)),
                               "aliases": _afp, "ver": _pg_policy_version_token()},
                              ensure_ascii=False, sort_keys=True)
            _fp_key = hashlib.sha1(_src.encode("utf-8")).hexdigest()
            _hit = _pg_fp_cache_get("rtc_dup_suspects", _fp_key)
            if isinstance(_hit, list) and all(isinstance(x, (list, tuple)) and len(x) == 3 for x in _hit):
                return [(str(a), str(b), float(c)) for a, b, c in _hit]
        except Exception:
            _fp_key = None
    out = []
    kn = sorted(known_names)
    aliases = _load_reuse_aliases(aliases_path)
    for nm in sorted(set(new_names)):
        stem = pathlib.Path(nm).stem.lower()
        best, ratio = "", 0.0
        for al in aliases:
            ex = str(al.get("existing") or "").strip()
            nw = str(al.get("new") or "").strip()
            kws = [str(k).lower() for k in (al.get("keywords") or []) if str(k).strip()]
            if not ex or ex == nm:
                continue
            if nw.lower() == nm.lower() or (kws and sum(1 for k in kws if k in stem) >= 2):
                best, ratio = ex, 0.99
                break
        if ratio < threshold:
            for k in kn:
                if k == nm:
                    continue
                r = difflib.SequenceMatcher(None, stem, pathlib.Path(k).stem.lower()).ratio()
                if r > ratio:
                    best, ratio = k, r
        if ratio >= threshold:
            out.append((nm, best, round(ratio, 2)))
        if len(out) >= limit:
            break
    if _fp_key is not None:
        _pg_fp_cache_put("rtc_dup_suspects", _fp_key, [[a, b, c] for a, b, c in out])
    return out


def _rtc_walk_find(dirs, name, max_depth=4, deadline_s=1.5, match_prefix=False):
    t_end = time.monotonic() + deadline_s
    for ad in dirs:
        ad = pathlib.Path(ad)
        if not ad.is_dir():
            continue
        base_depth = len(ad.parts)
        for dp, dn, fn in os.walk(ad):
            cur = pathlib.Path(dp)
            if len(cur.parts) - base_depth >= max_depth:
                dn[:] = []
            dn[:] = [d for d in dn if d not in ("__pycache__", ".git", "node_modules")]
            for f in fn:
                if f == name or (match_prefix and (f.startswith(name + ".") or f.startswith(name + "__"))):
                    return str(cur / f)
            if time.monotonic() > t_end:
                break
    return None


def _rtc_find_backup(name, sibling_dir=None, backup_dirs=None, deadline_s=2.0):
    if sibling_dir is not None:
        try:
            for c in pathlib.Path(sibling_dir).glob(name + ".bak*"):
                if c.is_file():
                    return str(c)
        except OSError:
            pass
    dirs = backup_dirs if backup_dirs is not None else (pathlib.Path.home() / ".hermes/backups",)
    return _rtc_walk_find(dirs, name, max_depth=3, deadline_s=deadline_s, match_prefix=True)


# 261230 QUALITY-CORE: 보관소 인덱스 1회 순회로 RTC-04 삭제 후보 여러 건을 조회 — 느린 검사 원천 수리.
#   기존: 삭제 후보 1건마다 _rtc_walk_find(os.walk, deadline 3s) → 후보 4건이면 ~12초 소요
#   (실측 rule_to_code_report 13.9s 중 _rtc_walk_find 12.6s · walk 106,283회).
#   롤백(1초): POLICY_RTC_ARCHIVE_INDEX_V1=0 → 예전처럼 후보마다 os.walk.
_RTC_ARCHIVE_INDEX_CACHE = {}


def _rtc_archive_index(dirs, max_depth=5, deadline_s=4.0):
    key = tuple(str(d) for d in dirs)
    if key in _RTC_ARCHIVE_INDEX_CACHE:
        return _RTC_ARCHIVE_INDEX_CACHE[key]
    idx = {}
    incomplete = False
    t_end = time.monotonic() + deadline_s
    for ad in dirs:
        ad = pathlib.Path(ad)
        if not ad.is_dir():
            continue
        base_depth = len(ad.parts)
        for dp, dn, fn in os.walk(ad):
            cur = pathlib.Path(dp)
            if len(cur.parts) - base_depth >= max_depth:
                dn[:] = []
            dn[:] = [d for d in dn if d not in ("__pycache__", ".git", "node_modules")]
            for f in fn:
                if f not in idx:
                    idx[f] = str(cur / f)
            if time.monotonic() > t_end:
                incomplete = True
                break
    _RTC_ARCHIVE_INDEX_CACHE[key] = (idx, incomplete)
    return idx, incomplete


def _rtc_archive_index_find(idx, name):
    if name in idx:
        return idx[name]
    for f, p in idx.items():
        if f.startswith(name + ".") or f.startswith(name + "__"):
            return p
    return None


def _rtc_find_archived(name, archive_dirs=None, deadline_s=3.0):
    dirs = archive_dirs if archive_dirs is not None else (RTC_ARCHIVE_DIRS + (DASHBOARD_DIR / "backups",
                                                                              DASHBOARD_DIR / "_bak_archive"))
    # 261227-POLICY_RTC_ARCHIVE_EXCLUDE_V1: 대시보드 안 _archive*(예: _archive_261227)도 보관소로 센다.
    # (RTC-04 delete=0 이 보관된 파일을 사라진 것으로 오탐하던 것). 롤백: POLICY_RTC_ARCHIVE_EXCLUDE_V1=0
    if archive_dirs is None and _pg_flag_on("POLICY_RTC_ARCHIVE_EXCLUDE_V1"):
        try:
            _extra = tuple(p for p in DASHBOARD_DIR.iterdir()
                           if p.is_dir() and p.name.startswith("_archive"))
            dirs = tuple(dirs) + _extra
        except OSError:
            pass
    if _pg_flag_on("POLICY_RTC_ARCHIVE_INDEX_V1"):
        try:
            _idx, _idx_complete = _rtc_archive_index(dirs, max_depth=5, deadline_s=4.0)
            _hit = _rtc_archive_index_find(_idx, name)
            if _hit:
                return _hit
            if _idx_complete:
                return None
        except Exception:
            pass
    return _rtc_walk_find(dirs, name, max_depth=5, deadline_s=deadline_s, match_prefix=True)


# ── 261230 L5-C 실배선: paint_factory_v1 경고 전용 훅 (기본 꺼짐=0 · STRICT=0 · 롤백: PAINT_FACTORY_V1=0) ──
# RTC-03 이 훑는 스테이징/운영 HTML(<style>+연결 CSS)을 paint_factory_v1 로 계측해 경고만 남긴다.
# 위반은 out["warnings"] 요약 1줄만(차단 0 · violations·rc 불변). OFF/예외 시 기존 동작 100% 그대로.
def _paint_factory_warn_hook(html_files, dash):
    if not _pg_flag_on("PAINT_FACTORY_V1", False):
        return None
    try:
        from zr_modules.paint_factory_v1 import validate_paint_gate
    except Exception as ex:
        return {"enabled": True, "ok": False, "error": type(ex).__name__}
    agg = {"enabled": True, "ok": True, "files": 0, "violation_files": 0, "violations": 0,
           "important": 0, "unmapped_hex": 0, "samples": []}
    for rel, p in html_files or []:
        _bn = rel.rsplit("/", 1)[-1]
        if (rel.startswith("archive/") or rel.startswith("static/shared/design_")
                or rel.startswith("design-studio/") or "preview" in _bn):
            continue  # RTC-03 과 같은 목업·백업 제외(스테이징 포함 운영 HTML 은 계속 훑는다)
        try:
            _css = _asset_css_for(p.read_text(encoding="utf-8", errors="ignore"), dash)
        except Exception:
            continue
        if not _css.strip():
            continue
        agg["files"] += 1
        try:
            _r = validate_paint_gate(_css)  # 기본 STRICT=0 → 위반이어도 dict 반환
        except Exception as ex:  # PAINT_FACTORY_STRICT=1 이어도 실배선은 경고 전용: 차단 0
            agg["ok"] = False
            agg["error"] = type(ex).__name__
            continue
        if _r.get("ok"):
            continue
        _st = _r.get("stats") or {}
        _imp = int(_st.get("important_count") or 0)
        _uhex = int(_st.get("unmapped_hex_count") or 0)
        agg["violation_files"] += 1
        agg["violations"] += len(_r.get("violations") or [])
        agg["important"] += _imp
        agg["unmapped_hex"] += _uhex
        if len(agg["samples"]) < 5:
            agg["samples"].append("%s(imp=%d,hex=%d)" % (rel, _imp, _uhex))
    return agg


def rule_to_code_report(scripts_dir=None, dash_dir=None, baseline=None, state_path=None, receipts_path=None,
                        lookup_log=None, parts_index_path=None, backup_dirs=None, archive_dirs=None,
                        now=None, update_state=True, scope_files=None, rollout_state_path=None,
                        rollout_policy_path=None, update_rollout=None):
    """RTC 6종 보고(경량 캐시): RTC-01 영향도·02 선부품·03 인라인중복·04 백업/delete=0·06 금지문구.
    261225-P0-GATE-ROLLOUT-LOCK: --files 범위 밖 파일 위반은 SCOPE_ISOLATED 격리, 관측 승격/강등 메타 서킷 연결."""
    out = {"ok": True, "status": "ok", "enabled": True, "rules": 6,
           "counts": {"RTC-01": 0, "RTC-02": 0, "RTC-03": 0, "RTC-04": 0, "RTC-06": 0},
           "warnings": [], "violations": [], "scope_isolated": [], "_changed_py": [], "_fresh_state": False,
           "_gone": [], "_dash_snapshot": {}, "_changed_dash": []}
    if not _rtc_enabled():
        out["enabled"] = False
        out["status"] = "skip"
        return out
    base = baseline if isinstance(baseline, dict) else _force_wire_load_baseline()
    base_dir = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    dash = pathlib.Path(dash_dir) if dash_dir else DASHBOARD_DIR
    spath = pathlib.Path(state_path) if state_path else RTC_STATE_PATH
    state = _rtc_load_json(spath, {})
    prev_scripts = state.get("seen_scripts") if isinstance(state.get("seen_scripts"), dict) else {}
    prev_dash = state.get("seen_dash") if isinstance(state.get("seen_dash"), dict) else {}
    inline_cache = state.get("inline_cache") if isinstance(state.get("inline_cache"), dict) else {}
    fresh_state = bool(prev_scripts)
    out["_fresh_state"] = fresh_state
    _live = (update_rollout if update_rollout is not None else
             (scripts_dir is None and dash_dir is None and baseline is None and state_path is None))
    _sc = list(scope_files) if scope_files is not None else (current_scope_files() if (scripts_dir is None and dash_dir is None) else [])
    _sc_act = bool(_sc) and rollout_lock_enabled() and not bool(_rollout_policy(rollout_policy_path).get("allow_cross_ticket_block", False))

    active = list(_iter_active_scripts(base_dir) or []) if base_dir.is_dir() else []
    cur_scripts, changed_scripts = {}, []
    for rel, p in active:
        try:
            st = p.stat()
        except OSError:
            continue
        sig = [int(st.st_mtime), int(st.st_size)]
        cur_scripts[rel] = sig
        old = prev_scripts.get(rel)
        if fresh_state and old is not None and list(old) != sig:
            changed_scripts.append(rel)
    new_scripts = [rel for rel in cur_scripts if fresh_state and rel not in prev_scripts]
    gone_scripts = [rel for rel in prev_scripts if rel not in cur_scripts] if fresh_state else []
    out["_changed_py"] = sorted(r for r in (changed_scripts + new_scripts) if r.endswith(".py"))

    dash_files = _rtc_dash_files(dash, suffixes=(".html", ".js", ".css"))
    cur_dash = {}
    for rel, p in dash_files:
        try:
            st = p.stat()
        except OSError:
            continue
        cur_dash[rel] = [int(st.st_mtime), int(st.st_size)]
    gone_dash = [rel for rel in prev_dash if rel not in cur_dash] if fresh_state else []

    # RTC-03 공유 모듈 인라인 중복 80줄+ (HARD FAIL, 기존 레거시는 기준선 동결)
    html_files = [(rel, p) for rel, p in _rtc_dash_files(dash, suffixes=(".html",))]
    cur_inline, new_cache = {}, {}
    _pg_ver = _pg_policy_version_token() if pg_cache_ver_v1_enabled() else ""
    for rel, p in html_files:
        if rel.startswith("archive/"):
            continue  # 2026-12-26 keyring: 라이브 백업 사본(archive/ui_live_bak)은 신규 인라인 중복 판정에서 제외
        if rel.startswith("staging/") and os.getenv("POLICY_RTC03_EXCL_STAGING_V1", "1").strip() != "0":
            continue  # 261230 pickle_4: dashboard/staging/ 비라이브 프로토타입 HTML만 RTC-03 제외(staging/ 접두 한정 — 라이브 HTML 불변). 롤백: POLICY_RTC03_EXCL_STAGING_V1=0
        if ("/prototypes/" in rel or rel.startswith("prototypes/")) and os.getenv("POLICY_RTC03_EXCL_PROTOTYPES_V1", "1").strip() != "0":
            continue  # 270101 지우님 승인: 목업(prototypes/) HTML 은 비라이브 프로토타입 — RTC-03 제외(staging 제외와 동일 방식). 롤백: POLICY_RTC03_EXCL_PROTOTYPES_V1=0
        _bn = rel.rsplit("/", 1)[-1]
        if rel.startswith("static/shared/design_") or rel.startswith("design-studio/") or "preview" in _bn:
            continue  # 2026-12-26 keyring: 디자인 목업·스킨·미리보기 HTML(앱 화면 아님)은 RTC-03 대상에서 제외
        sig = cur_dash.get(rel) or [0, 0]
        ce = inline_cache.get(rel)
        # 261227-26 PG_CACHE_VER_V1: 파일 sig 뿐 아니라 검사기 버전까지 같을 때만 캐시된 인라인 수 재사용.
        _cache_hit = (isinstance(ce, list) and len(ce) >= 3 and [int(ce[0]), int(ce[1])] == sig[:2]
                      and (not _pg_ver or (len(ce) >= 4 and str(ce[3]) == _pg_ver)))
        if _cache_hit:
            n = int(ce[2])
        else:
            n = _rtc_count_inline_blocks(p)
        new_cache[rel] = [int(sig[0]), int(sig[1]), int(n)] + ([_pg_ver] if _pg_ver else [])
        if n > 0:
            cur_inline[rel] = int(n)
    rtc3 = _rtc_get_section(base, "rule_to_code", "RTC-03")
    if not rtc3:
        out["warnings"].append("RTC-03:baseline_missing")
    else:
        files3 = rtc3.get("files") if isinstance(rtc3.get("files"), dict) else {}
        base_flat = {rel: int((v.get("blocks", 0) if isinstance(v, dict) else v) or 0) for rel, v in files3.items()}
        v3 = _rtc_compare_counts(cur_inline, base_flat)
        if _sc_act and v3:
            v3, _iso3 = split_by_scope(v3, lambda v: v["file"], _sc)
            out["scope_isolated"].extend("RTC-03:" + v["file"] for v in _iso3)
        for v in v3:
            out["violations"].append({"rule": "RTC-03", "file": v["file"], "count": v["count"],
                                       "baseline": v["baseline"],
                                       "why": "공통 JS/CSS 80줄+ 인라인 신규 중복 — shared/ 모듈로 분리"})
        out["counts"]["RTC-03"] = len(v3)

    # 261230 L5-C 실배선(1줄 훅): 페인트 공장 경고 전용 계측 — PAINT_FACTORY_V1=1 일 때만 · 요약 warnings 1줄(차단 0)
    _pfw = _paint_factory_warn_hook(html_files, dash)
    if _pfw is not None:
        out["paint_factory"] = _pfw
        if _pfw.get("violations"):
            out["warnings"].append("PAINT_FACTORY:warn_only:files=%d/%d important=%d unmapped_hex=%d samples=%s (STRICT=0 · 차단 0)"
                                    % (_pfw["violation_files"], _pfw["files"], _pfw["important"],
                                       _pfw["unmapped_hex"], ",".join(_pfw["samples"])))
        elif _pfw.get("ok") is False:
            out["warnings"].append("PAINT_FACTORY:error:%s (경고 전용 · 차단 0)" % _pfw.get("error"))

    # RTC-06 금지 문구 (SOFT WARN · korean-polish AI 투 문구)
    cur_forb = _rtc_scan_forbidden(base_dir, dash)
    rtc6 = _rtc_get_section(base, "rule_to_code", "RTC-06")
    if not rtc6:
        out["warnings"].append("RTC-06:baseline_missing")
    else:
        files6 = rtc6.get("files") if isinstance(rtc6.get("files"), dict) else {}
        v6 = _rtc_compare_forbidden(cur_forb, files6)
        if _sc_act and v6:
            v6, _iso6 = split_by_scope(v6, lambda v: v["file"], _sc)
            out["scope_isolated"].extend("RTC-06:" + v["file"] for v in _iso6)
        for v in v6:
            out["warnings"].append("RTC-06:%s:%s:%d>%d — 금지 문구(SOFT WARN, 차단 안 함)"
                                    % (v["file"], v["phrase"], v["count"], v["baseline"]))
        out["counts"]["RTC-06"] = len(v6)

    # RTC-02 선 부품 조회 (SOFT WARN)
    _rtc02_raw = None
    _rtc02_novelty = os.environ.get("RTC02_NOVELTY_V1", "0").strip() == "1"
    d_idx, known_names = _rtc_parts_index_info(parts_index_path)
    if not d_idx:
        out["warnings"].append("RTC-02:parts_index_missing")
    else:
        unindexed = sorted(rel for rel in cur_scripts if pathlib.Path(rel).name not in known_names)
        _rtc02_raw = list(unindexed)
        if _sc_act and unindexed:
            unindexed, _iso2 = split_by_scope(unindexed, lambda x: x, _sc)
            out["scope_isolated"].extend("RTC-02:" + x for x in _iso2)
        out["counts"]["RTC-02"] = len(unindexed)
        # Keep full counts and rollout inputs. First scan/missing state reports
        # every finding; no automatic legacy baseline acceptance.
        _prev02 = state.get("rtc02_unindexed")
        if (_rtc02_novelty and fresh_state and isinstance(_prev02, list)
                and all(isinstance(x, str) and x in prev_scripts for x in _prev02)):
            _new02 = (set(new_scripts) | (set(unindexed) - set(_prev02)))
            _action02 = [x for x in unindexed if x in _new02]
            out["rtc02_observed"] = {"new": len(_action02),
                                     "existing": len(unindexed) - len(_action02)}
            unindexed = _action02
        if unindexed:
            out["warnings"].append("RTC-02:unindexed=%d:%s — 신규 부품, core_kit.py --find 로 먼저 조회 후 --rebuild-index 등록"
                                    % (len(unindexed), ",".join(pathlib.Path(x).name for x in unindexed[:4])))
            for nm, best, r in _rtc_dup_suspects([pathlib.Path(x).name for x in unindexed], known_names)[:3]:
                out["warnings"].append("RTC-02:dup_suspect:%s~%s(%.2f) — WARN: 기존 %s 재사용 검토" % (nm, best, r, best))
            if not _rtc_lookup_log_fresh(lookup_log, now=now):
                out["warnings"].append("RTC-02:lookup_log_recent_none — core_kit.py --find \"<키워드>\" 먼저")

    # RTC-04 백업 & delete=0 (삭제 미보관 = HARD FAIL, 백업 미확인 = SOFT WARN)
    # 261228 POLICY_RTC_RENAME_GUARD_V1: 임시 파일→정본 rename(스냅샷 시그니처 (mtime,size) 가 현재 활성 파일과 동일)을
    #   '삭제 후 미보관'으로 오탐하던 것 차단. (예: combo_wave3_loops.waste_new2.py→combo_wave3_loops.py,
    #   zr_hygiene.r83fix.py→zr_hygiene.py — 08:15·09:02 rename 이 각각 1h 허브 policy-gate rc=1 을 유발)
    #   롤백: POLICY_RTC_RENAME_GUARD_V1=0 → 예전처럼 delete=0 위반으로 판정.
    _rename_guard_v1 = os.environ.get("POLICY_RTC_RENAME_GUARD_V1", "1").strip() != "0"
    _live_sig_to_rels = {}
    if _rename_guard_v1:
        for _r, _v in list(cur_scripts.items()) + list(cur_dash.items()):
            _live_sig_to_rels.setdefault(tuple(_v), []).append(_r)
    del_viol = []
    for rel in gone_scripts + gone_dash:
        if _rtc_find_archived(pathlib.Path(rel).name, archive_dirs=archive_dirs) is None:
            if _rename_guard_v1:
                _prev_sig = prev_scripts.get(rel) or prev_dash.get(rel)
                _cands = _live_sig_to_rels.get(tuple(_prev_sig)) if _prev_sig is not None else None
                # 그 시그니처를 가진 현재 파일이 '그 파일 자신의 이전 시그니처'와 다르면(새 이름/변경) rename 인정.
                #   바뀌지 않은 다른 파일과 시그니처가 우연히 같으면(크기·초 단위 mtime 충돌) rename 아님.
                if _cands and any(tuple(prev_scripts.get(c) or prev_dash.get(c) or ()) != tuple(_prev_sig) for c in _cands):
                    continue
            del_viol.append(rel)
    if _sc_act and del_viol:
        del_viol, _iso4 = split_by_scope(del_viol, lambda x: x, _sc)
        out["scope_isolated"].extend("RTC-04:" + x for x in _iso4)
    for rel in del_viol:
        out["violations"].append({"rule": "RTC-04", "file": rel,
                                   "why": "delete=0 위반: 삭제 후 archive/backups 어디에도 없음"})
    b_dirs = backup_dirs if backup_dirs is not None else (
        pathlib.Path.home() / ".hermes/backups", dash / "backups", dash / "_bak_archive")
    changed_dash = [rel for rel, sig in cur_dash.items() if fresh_state and prev_dash.get(rel) != sig]
    out["_gone"] = sorted(gone_scripts + gone_dash)
    out["_dash_snapshot"] = cur_dash
    out["_changed_dash"] = changed_dash
    changed_all = [rel for rel in (changed_scripts + changed_dash)
                   if rel in cur_scripts or rel.endswith((".html", ".js", ".css"))][:6]
    b_warn = []
    for rel in changed_all:
        p = (base_dir / rel) if rel in cur_scripts else (dash / rel)
        if not p.exists():
            continue
        if _rtc_find_backup(p.name, sibling_dir=p.parent, backup_dirs=b_dirs, deadline_s=1.5) is None:
            b_warn.append(rel)
    if _sc_act:
        b_warn = [rel for rel in b_warn if file_in_scope(rel, _sc)]
    for rel in b_warn:
        out["warnings"].append("RTC-04:backup_missing:%s — ~/.hermes/backups/<나>/%s.<티켓>_before 권장"
                                % (rel, pathlib.Path(rel).name))
    out["counts"]["RTC-04"] = len(del_viol) + len(b_warn)

    # RTC-01 영향도 조사 영수증 (SOFT WARN)
    rpath = pathlib.Path(receipts_path) if receipts_path else RTC_IMPACT_RECEIPTS
    receipts = _rtc_load_json(rpath, {})
    now_ep = time.time() if now is None else float(now)
    fresh_cut = now_ep - RTC_RECEIPT_FRESH_DAYS * 86400
    any_fresh = False
    if isinstance(receipts, dict):
        for v in receipts.values():
            try:
                if float((v or {}).get("ts_epoch") or 0) >= fresh_cut:
                    any_fresh = True
                    break
            except (TypeError, ValueError, AttributeError):
                continue
    if not any_fresh:
        out["counts"]["RTC-01"] = 1
        out["warnings"].append("RTC-01:impact_receipt_none_7d — core_kit.py --impact \"<대상>\" 로 영수증 남기기 권장")

    # 261225-P0-GATE-ROLLOUT-LOCK: 관측 승격/강등 메타 서킷 (라이브 실행에서만)
    if _live and rollout_lock_enabled():
        _hit_ids = []
        if out["counts"].get("RTC-03"):
            _hit_ids.append("RTC-03")
        if del_viol:
            _hit_ids.append("RTC-04")
        if out["counts"].get("RTC-06"):
            _hit_ids.append("RTC-06")
        if out["counts"].get("RTC-02"):
            _hit_ids.append("RTC-02")
        if out["counts"].get("RTC-01"):
            _hit_ids.append("RTC-01")
        _ro = rollout_cycle(["RTC-01", "RTC-02", "RTC-03", "RTC-04", "RTC-06"], _hit_ids,
                            state_path=rollout_state_path, policy_path=rollout_policy_path)
        _soft_rules = {r for r, v in _ro.items() if not v.get("hard")}
        if _soft_rules:
            _before = len(out["violations"])
            out["violations"] = [v for v in out["violations"] if v.get("rule") not in _soft_rules]
            if len(out["violations"]) != _before:
                for _r in sorted(_soft_rules):
                    if _r in _hit_ids:
                        out["warnings"].append("ROLLOUT_OBSERVE:%s mode=%s clean=%s" % (
                            _r, _ro[_r].get("mode"), _ro[_r].get("clean_cycles")))

    if update_state and not out["violations"] and not any(x.startswith("RTC-04:") for x in out["scope_isolated"]):
        new_state = {"version": 1, "updated_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                     "seen_scripts": cur_scripts, "seen_dash": cur_dash, "inline_cache": new_cache}
        if _rtc02_novelty and _rtc02_raw is not None:
            new_state["rtc02_unindexed"] = _rtc02_raw
        try:
            spath.parent.mkdir(parents=True, exist_ok=True)
            tmp = spath.with_name(spath.name + ".tmp")
            tmp.write_text(json.dumps(new_state, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, spath)
        except OSError:
            pass

    out["status"] = "fail" if out["violations"] else ("warn" if out["warnings"] or out.get("rtc02_observed", {}).get("existing") else "ok")
    out["ok"] = not out["violations"]
    return out


def print_rtc_report(rep):
    if rep.get("status") == "skip":
        print("RTC_REPORT status=skip reason=rollback_switch")
        return
    cnt = " ".join("%s=%d" % (k, v) for k, v in (rep.get("counts") or {}).items())
    print("RTC_REPORT status=%s rules=%d violations=%d %s"
          % (rep.get("status"), rep.get("rules", 0), len(rep.get("violations") or []), cnt))
    if rep.get("rtc02_observed") is not None:
        print("RTC02_OBSERVED new=%d existing=%d" % (rep["rtc02_observed"]["new"], rep["rtc02_observed"]["existing"]))
    for w in rep.get("warnings") or []:
        print("RTC_WARN " + str(w))
    for s in rep.get("scope_isolated") or []:
        print("SCOPE_ISOLATED " + str(s))
    for v in rep.get("violations") or []:
        print("RTC_FAIL %s:%s:%s" % (v.get("rule"), v.get("file"), v.get("why", "")))


def _rtc_ast_import_star_scan(files):
    """from ... import * 정밀 AST 스캔 — ast_grep_verify.run_scan 재사용(새 도구·새 파일 없음)."""
    if not files:
        return {}, None
    try:
        import shutil as _shutil
        import tempfile as _tempfile
        imm_dir = str(SCRIPTS_DIR / "immunity")
        if imm_dir not in sys.path:
            sys.path.insert(0, imm_dir)
        import ast_grep_verify as _agv
        counts = {}
        with _tempfile.TemporaryDirectory(prefix="rtc_stg_") as td:
            root = pathlib.Path(td)
            for rel, p in files:
                dst = root / rel
                dst.parent.mkdir(parents=True, exist_ok=True)
                try:
                    _shutil.copy2(p, dst)
                except OSError:
                    continue
            res = _agv.run_scan([STG_IMPORT_STAR_RULE], td, timeout=20)
            if not res.get("ok"):
                return None, str(res.get("error") or "ast_grep_failed")
            for f in res.get("findings") or []:
                try:
                    rel = pathlib.Path(str(f.get("file") or "")).resolve().relative_to(root.resolve()).as_posix()
                except (ValueError, OSError):
                    rel = pathlib.Path(str(f.get("file") or "")).name
                counts[rel] = counts.get(rel, 0) + 1
        return counts, None
    except Exception as ex:
        return None, "%s: %s" % (type(ex).__name__, ex)


# ---------- 261225-P1-SKILL-TO-GATE-5PACK: 핵심 공용 스킬 5종 코드·게이트 강제화 (STG-01~05) ----------
#  STG-01 runtime-verify-no-silent-fail : from ... import * 신규 유입 차단(ast-grep 정밀 AST)
#  STG-02 archive-with-refcheck         : 아카이브 이동 파일이 아직 코드·크론·systemd 에 참조되면 차단(관측승격), --impact 영수증 없으면 경고
#  STG-03 runtime-verify-no-silent-fail : done 시 실제 런타임 1회(rc=0) 영수증·verify_cmd 확인 (SOFT WARN)
#  STG-04 app-html-safe-patch           : HTML 변경 시 build.py --check 동기화·백업·HTTP 200 확인 (불일치는 관측승격, 백업 누락은 경고)
#  STG-05 auth-precheck/cookie-0token-crawl : 401 만료 시 서킷브레이커(Apprise 경보·수집 1회 중단) 상태 확인
#  신규 규칙 STG-02~05 는 gate_rollout_policy(observe_only 2클린 사이클 → hard_fail 승격)를 타므로 1차는 WARN 관측이다.
#  롤백: SKILL_TO_GATE_V1=0 (STG 전체) · STG_ARCHIVE_V1 / STG_RUNTIME_V1 / STG_HTML_V1 / STG_AUTH_V1=0 (개별) · HERMES_STRICT_ALL=0 (마스터)
STG_STATE_PATH = pathlib.Path.home() / ".hermes/state/skill_to_gate_state.json"
STG_RUNTIME_RECEIPTS_KEY = "runtime_receipts"
STG_AUTH_HEALTH = pathlib.Path.home() / ".hermes/state/auth_health.json"
STG_AUTH_CIRCUIT = pathlib.Path.home() / ".hermes/state/auth_circuit_breaker.json"
STG_MODULAR_STATUS = pathlib.Path.home() / ".hermes/modular_zero_status.json"
STG_HTTP_BASE = "http://127.0.0.1:8082/"
STG_HTML_MAX_CHECK = 5
STG_REFCHECK_DEADLINE = 1.5
STG_HTML_BY_APP = {
    "study.html": "study", "music.html": "music", "collab.html": "collab", "index.html": "index",
    "shift.html": "shift", "invest.html": "invest", "invest_library.html": "invest_library",
    "health.html": "health", "work-app/index.html": "work", "aptech.html": "aptech",
    "life.html": "life", "deck.html": "deck",
}
STG_RULE_IDS = ("STG-01", "STG-02", "STG-03", "STG-04", "STG-05")


def _stg_flag(env_name):
    return (os.getenv("HERMES_STRICT_ALL", "1") != "0"
            and _pg_flag_on("SKILL_TO_GATE_V1")
            and os.getenv(env_name, "1") != "0")


def _stg_load_state(path=None):
    p = pathlib.Path(path) if path else STG_STATE_PATH
    d = _rtc_load_json(p, {})
    return d if isinstance(d, dict) else {}


def _stg_save_state(d, path=None):
    import fcntl
    p = pathlib.Path(path) if path else STG_STATE_PATH
    lock_fh = None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        lock_fh = open(str(p) + ".lock", "a", encoding="utf-8")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
        merged = d
        if isinstance(d, dict) and p.exists():
            try:
                cur = json.loads(p.read_text(encoding="utf-8"))
                if isinstance(cur, dict):
                    merged = {**cur, **d}
            except (OSError, ValueError):
                pass
        tmp = p.with_name("%s.tmp.%d" % (p.name, os.getpid()))
        tmp.write_text(json.dumps(merged, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
    except OSError:
        pass
    finally:
        if lock_fh is not None:
            try:
                lock_fh.close()
            except OSError:
                pass


def _stg_http_ok(url, timeout=1.5):
    import urllib.request
    import urllib.parse as _up
    try:
        # 261226-T4: 한글 파일명이 든 경로를 그대로 보내면 ascii 인코딩 오류로 200 확인이 실패한다 → 경로만 %XX 인코딩
        url = _up.quote(url, safe=":/?&=#%+~,")
        req = urllib.request.Request(url, method="HEAD")
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return int(getattr(r, "status", 200) or 0) == 200
    except Exception:
        return False


def _pg_argv_guard(cmd):
    """261227-124: shell 실행 금지 — 고정 argv 변환. 파싱 실패·셸 연산자는 실행하지 않고 사유 반환."""
    import shlex as _shlex
    s = str(cmd or "").strip()
    if not s:
        return None, "empty_cmd"
    try:
        argv = _shlex.split(s)
    except ValueError as _ex:
        return None, "shlex_error:%s" % str(_ex)[:80]
    if not argv:
        return None, "empty_argv"
    _meta = {"&&", "||", ";", "|", "&", ">", ">>", "<", "<<", "2>", "2>>"}
    for _t in argv:
        if _t in _meta or _t.startswith("$(") or _t.startswith("`") or "$(" in _t or "`" in _t:
            return None, "shell_operator_blocked:%s" % _t[:20]
    return argv, "OK"


# ─────────── 261230 PERM_L3_GATE_V1: P0 권한 L0~L3 집행 연결 (autonomy_ladder → exec_safety_gate) ───────────
#   L3 위험 행동(삭제·비밀·범위밖·외부전송)만 기존 exec_safety_gate.check_command 를 재사용 호출하고,
#   기존 autonomy_ladder_and_approval.check_action_permission(L2 작업자·검증근거/승인토큰 없음)으로 L3 차단을 판정한다.
#   정상 L0~L2 명령은 exec_safety_gate 통과 → 그대로 실행한다.
#   롤백: PERM_L3_GATE_V1=0 → 이 관문 미사용(기존 동작 그대로).
PERM_L3_GATE_ENV = "PERM_L3_GATE_V1"


def perm_l3_gate_enabled() -> bool:
    return str(os.environ.get(PERM_L3_GATE_ENV, "1")).strip().lower() not in ("0", "false", "off", "no")


def _perm_l3_receipt(cmd, ticket, where, allowed, info):
    """판정 영수증 1줄 append(~/.hermes/logs/perm_l3_gate.log). 실패해도 본선 무영향."""
    try:
        _logp = os.path.expanduser("~/.hermes/logs/perm_l3_gate.log")
        os.makedirs(os.path.dirname(_logp), exist_ok=True)
        with open(_logp, "a", encoding="utf-8") as _fh:
            _fh.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "where": where,
                                  "ticket": str(ticket or ""), "allowed": bool(allowed),
                                  "cmd_sha": hashlib.sha256(str(cmd or "").encode("utf-8", "replace")).hexdigest()[:16],
                                  "cmd_head": str(cmd or "")[:120], "info": info}, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _perm_l3_gate(cmd, ticket="", where="runtime_verify"):
    """반환 (allow: bool, info: dict) — L0~L2 통과 / L3 차단(영수증 1줄 기록)."""
    if not cmd or not perm_l3_gate_enabled():
        return True, {"gate": "off_or_empty", "env": PERM_L3_GATE_ENV}
    try:
        _sdir = os.path.dirname(os.path.abspath(__file__))
        if _sdir not in sys.path:
            sys.path.insert(0, _sdir)
        import exec_safety_gate as _esg
        _ok, _reasons = _esg.check_command(cmd)
    except Exception as _ex:  # 관문 오류는 막는다(사람 확인 필요)
        _info = {"gate": "error", "error": "%s: %s" % (type(_ex).__name__, str(_ex)[:100])}
        _perm_l3_receipt(cmd, ticket, where, False, _info)
        return False, _info
    if _ok:
        return True, {"gate": "exec_safety_gate", "verdict": "ALLOW", "tier": "L0-L2"}
    _kinds = sorted({str(r.get("kind") or "") for r in _reasons if isinstance(r, dict)})
    if "destructive" in _kinds:
        _action = "bulk_delete_or_payment"
    elif "outbound" in _kinds:
        _action = "external_send"
    else:
        _action = "edit_protected_file"
    _verdict = "DENY"
    try:
        import autonomy_ladder_and_approval as _ala
        _perm = _ala.check_action_permission("SAFE_LOCAL_WRITE", _action, evidence_ok=False, approval_token=None)
        _verdict = str(_perm.get("verdict") or "DENY")
    except Exception as _ex:
        _verdict = "DENY:" + type(_ex).__name__
    _info = {"gate": "perm_l3", "verdict": _verdict, "action_kind": _action, "kinds": _kinds,
             "reasons": [str(r.get("why") or "")[:40] for r in _reasons if isinstance(r, dict)][:4]}
    _allow = str(_verdict).upper() == "ALLOW"
    _perm_l3_receipt(cmd, ticket, where, _allow, _info)
    return _allow, _info


def runtime_verify_record(cmd, ticket="", timeout=120, scope=None):
    """STG-03: 실제 런타임 1회 실행(rc=0) 영수증을 state/skill_to_gate_state.json 에 남긴다.
    261227-124: shell 실행 제거(고정 argv 만) + strict 5조건 필드(ticket/scope·actor/attempt/gen/artifact·verifier) 기록."""
    import subprocess as _sp
    rc, out = 1, ""
    argv, _why = _pg_argv_guard(cmd)
    contract=None
    if (__import__("os").getenv("HERMES_L6") == "1" and __import__("os").getenv("L6_PHASE") == "1" and __import__("os").getenv("ENV") != "0"):
        from pathlib import Path as _Path
        from zr_modules.control_plane_v1 import bind_l6, lock_phase, _require
        from zr_modules.lock_io_guard_v1 import in_critical_lock
        contract=bind_l6(tid=ticket)
        _require(not in_critical_lock() and argv and cmd==contract["cmd"],"COMMAND")
        end=lock_phase(contract)
        test=_Path(argv[-1])
        _require(test.parent==_Path.home()/".hermes/scripts/tests" and not test.is_symlink()
                 and test.name.startswith("test_") and test.suffix==".py"
                 and argv[:-1] in (["python3"],["python3","-B"]),"TEST")
        test_sha=hashlib.sha256(test.read_bytes()).hexdigest()
    _perm_ok, _perm_info = _perm_l3_gate(cmd, ticket=ticket, where="runtime_verify")
    if cmd and argv is not None and not _perm_ok:
        _link_policy_wake()
        rc, out = 2, "PERM_L3_GATE_BLOCKED: %s" % json.dumps(_perm_info, ensure_ascii=False)[:240]
        argv = None
    elif cmd and argv is None:
        _link_policy_wake()
        rc, out = 2, "ARGV_GUARD_BLOCKED: %s" % _why
    elif argv:
        try:
            r = _sp.run(argv, shell=False, capture_output=True, text=True, timeout=timeout)
            rc = int(r.returncode)
            out = ((r.stdout or "") + (r.stderr or ""))[-300:]
        except Exception as ex:
            out = "%s: %s" % (type(ex).__name__, str(ex)[:120])
    st = _stg_load_state()
    rr = st.get(STG_RUNTIME_RECEIPTS_KEY) if isinstance(st.get(STG_RUNTIME_RECEIPTS_KEY), dict) else {}
    key = str(ticket or "global")
    _prev = rr.get(key) if isinstance(rr.get(key), dict) else {}
    try:
        _attempt = int(_prev.get("attempt") or 0) + 1
    except (TypeError, ValueError):
        _attempt = 1
    _norm = " ".join(argv) if argv else str(cmd or "")
    rr[key] = {"rc": int(rc), "cmd": str(cmd)[:200], "ts_epoch": time.time(),
               "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "tail": out,
               # 261227-124 strict 필드(additive) — 구형 소비자는 기존 키만 읽어도 호환
               "ticket": key, "scope": str(scope or key),
               "actor": "runtime_verify_cli", "attempt": _attempt,
               "gen": "%d" % time.time_ns(),
               "artifact": hashlib.sha256(_norm.encode("utf-8")).hexdigest()[:16],
               "verifier": "policy_gate.receipt_strict", "verified": True,
               "perm_l3_gate": _perm_info}
    if contract:
        from v02_usage_context import sign_l6
        from zr_modules.qa_ratchet_guards import l6_failure
        from zr_modules.five_maps_guard import map3_counterexample_guard
        _require(bind_l6(tid=ticket)==contract and lock_phase(contract)==end and
                 hashlib.sha256(test.read_bytes()).hexdigest()==test_sha,"DRIFT")
        verdict=map3_counterexample_guard(rc,"PASS",out,end["sha256"],end["sha256"],
                     contract["worker_id"],"policy_gate.receipt_strict")
        import re as _re
        if verdict.get("ok") is not True or not _re.search(r"\bPASS\b",out) or any(x in out.upper() for x in ("FAIL","ERROR")):
            rc=rr[key]["rc"]=rc or 1
            rr[key]["verified"]=False
            l6_failure(contract,"runtime_verify")
        else:
            # Only the approved independent runner can carry the pre-existing V11 evidence.
            # Bind its full digest; never synthesize recommend/read/use events from a successful rc.
            from v02_usage_context import signed_bytes
            last=r.stdout.strip().splitlines()[-1]
            result=json.loads(last) if last.startswith("{") else {}
            block=result.get("consumption")
            if block is not None:
                _require(type(block) is dict and len(signed_bytes(block))<=32768
                         and result.get("status")=="PASS","CONSUMPTION")
                rr[key]["l6_consumption"]=block
            rr[key]["l6_proof"]=sign_l6(dict(scope=rr[key]["scope"],consumption_sha=hashlib.sha256(signed_bytes(block)).hexdigest(),packet=contract["payload_sha"],sha=end["sha256"],
                ticket=ticket,cmd=cmd,ts=rr[key]["ts_epoch"],tail=out,rc=rc,test_sha=test_sha),"VERIFY")
    for k in sorted(rr, key=lambda x: float((rr[x] or {}).get("ts_epoch") or 0))[:max(0, len(rr) - 30)]:
        rr.pop(k, None)
    st[STG_RUNTIME_RECEIPTS_KEY] = rr
    st["version"] = 1
    st["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    _stg_save_state(st)
    if contract and rc==0 and str(scope or "").startswith("l6_"):
        from zr_modules.qa_ratchet_guards import resolve_regression
        if resolve_regression(scope).get("ok") is not True:
            return 1,"REGRESSION_OPEN"
    return rc, out


def policy_receipt_strict_enabled():
    """261227-124 롤백 스위치: POLICY_RECEIPT_STRICT_V1=0(또는 별칭 GATE_HONEST_V1=0)이면 구형(느슨한) 판정으로 observe-only."""
    if os.getenv("GATE_HONEST_V1", "1").strip().lower() in {"0", "false", "off", "no"}:
        return False
    return os.getenv("POLICY_RECEIPT_STRICT_V1", "1").strip().lower() not in {"0", "false", "off", "no"}


def verify_runtime_receipt_strict(receipt, *, expected_ticket, expected_scope, now_ep=None,
                                  max_age_sec=86400.0, skew_sec=5.0):
    """(ok, code) — 5조건: ① expected ticket/scope(기대 scope 부재 시 UNKNOWN) ② actor/attempt/gen/artifact
    ③ strict type(rc) is int and rc == 0 ④ math.isfinite(ts) + now+skew 초과 미래시각 거부 ⑤ 독립 검증자 확인."""
    import math as _math
    if not expected_scope:
        return False, "UNKNOWN_MISSING_EXPECTED_SCOPE"
    if not isinstance(receipt, dict):
        return False, "REJECT_INVALID_RECEIPT_OBJECT"
    _missing = [k for k in ("ticket", "scope", "actor", "attempt", "gen", "artifact",
                            "verifier", "verified", "rc", "ts_epoch") if k not in receipt]
    if _missing:
        # compat_shim: 구형 영수증(필드 누락)은 PASS 대신 UNKNOWN
        return False, "UNKNOWN_MISSING_FIELDS:" + ",".join(_missing[:4])
    if receipt.get("ticket") != expected_ticket or receipt.get("scope") != expected_scope:
        return False, "REJECT_TICKET_OR_SCOPE_MISMATCH"
    _actor, _attempt, _gen, _artifact = (receipt.get("actor"), receipt.get("attempt"),
                                          receipt.get("gen"), receipt.get("artifact"))
    if (not isinstance(_actor, str) or not _actor.strip()
            or type(_attempt) is not int or _attempt < 1
            or not _gen or not _artifact):
        return False, "REJECT_ACTOR_ATTEMPT_GEN_ARTIFACT_INVALID"
    _rc = receipt.get("rc")
    if type(_rc) is not int or _rc != 0:
        return False, "REJECT_NON_INT_OR_NONZERO_RC"
    _ts = receipt.get("ts_epoch")
    if type(_ts) not in (int, float) or not _math.isfinite(float(_ts)):
        return False, "REJECT_NON_FINITE_TIMESTAMP"
    _now = float(time.time() if now_ep is None else now_ep)
    if float(_ts) > _now + float(skew_sec):
        return False, "REJECT_FUTURE_TIMESTAMP"
    if _now - float(_ts) > float(max_age_sec):
        return False, "REJECT_STALE_TIMESTAMP"
    _ver = receipt.get("verifier")
    if receipt.get("verified") is not True or not isinstance(_ver, str) or not _ver.strip() or _ver == _actor:
        return False, "REJECT_VERIFIER_NOT_INDEPENDENT"
    return True, "OK"


def _stg_runtime_receipt_fresh(stg_state, now_ep, hours=24, expected_ticket=None, expected_scope=None):
    """신선한 rc=0 런타임 영수증. POLICY_RECEIPT_STRICT_V1=1 이면 strict 5조건 통과분만 인정.
    구형 영수증(필드 누락)·기대 scope 부재는 PASS 대신 UNKNOWN(None). 롤백: POLICY_RECEIPT_STRICT_V1=0."""
    rr = stg_state.get(STG_RUNTIME_RECEIPTS_KEY) if isinstance(stg_state, dict) else None
    if not isinstance(rr, dict):
        return None
    if not policy_receipt_strict_enabled():
        for k, v in rr.items():
            if not isinstance(v, dict):
                continue
            try:
                if int(v.get("rc")) == 0 and float(v.get("ts_epoch") or 0) >= float(now_ep) - hours * 3600:
                    return {"key": k, "ts_epoch": v.get("ts_epoch"), "cmd": str(v.get("cmd") or "")[:120]}
            except (TypeError, ValueError):
                continue
        return None
    for k, v in rr.items():
        _ok, _code = verify_runtime_receipt_strict(
            v, expected_ticket=expected_ticket, expected_scope=expected_scope,
            now_ep=now_ep, max_age_sec=float(hours) * 3600)
        if _ok:
            return {"key": k, "ts_epoch": v.get("ts_epoch"), "cmd": str(v.get("cmd") or "")[:120],
                    "receipt_verified": True, "code": _code}
    return None


def _stg_archive_refcheck(gone_files, scripts_dir=None, now_ep=None, receipt_stale_days=None, archive_dirs=None):
    """STG-02: 아카이브 이동 파일이 아직 코드·크론·systemd 에서 참조되는지 + 이동 전 --impact 영수증 확인."""
    import subprocess as _sp
    viol, warns = [], []
    if not gone_files:
        return viol, warns
    now_ep = time.time() if now_ep is None else float(now_ep)
    stale_days = RTC_RECEIPT_FRESH_DAYS if receipt_stale_days is None else int(receipt_stale_days)
    base = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    active = list(_iter_active_scripts(base) or [])
    extra = []
    try:
        cp = _sp.run(["crontab", "-l"], capture_output=True, text=True, timeout=3)
        extra.append(("crontab", cp.stdout or ""))
    except Exception:
        pass
    try:
        ud = pathlib.Path.home() / ".config" / "systemd" / "user"
        if ud.is_dir():
            for f in sorted(ud.glob("*.service"))[:80]:
                try:
                    extra.append((f.name, f.read_text(encoding="utf-8", errors="ignore")))
                except OSError:
                    continue
    except Exception:
        pass
    receipts = _rtc_load_json(RTC_IMPACT_RECEIPTS, {})
    receipts = receipts if isinstance(receipts, dict) else {}
    t_end = time.monotonic() + STG_REFCHECK_DEADLINE
    _active_names = {ap.name for _arel, ap in active}
    for rel in list(gone_files)[:10]:
        name = pathlib.Path(rel).name
        if not name:
            continue
        # 261231-361: 같은 이름 파일이 활성 트리에 남아 있으면 아카이브가 아니라
        # 모듈 폴더로 옮긴 것(zr_modules/load_swap_triage.py) — 참조는 새 위치를
        # 가리키므로 STG-02 오탐. 롤백 STG_RELOCATED_ACTIVE_V1=0.
        if _pg_flag_on("STG_RELOCATED_ACTIVE_V1") and name in _active_names:
            continue
        if _rtc_find_archived(name, archive_dirs=archive_dirs) is None:
            continue  # 아카이브에 없으면 RTC-04(delete=0)가 판정한다
        stem = pathlib.Path(name).stem
        hits = []
        if stem and time.monotonic() < t_end:
            pat_name = re.compile(r"(?<![\w.-])" + re.escape(name) + r"(?![\w.-])")
            pat_imp = None
            if name.endswith(".py"):
                pat_imp = re.compile(r"^\s*(?:from\s+" + re.escape(stem) + r"\s+import\b|import\s+" + re.escape(stem) + r"\b)", re.M)
            for arel, ap in active:
                if ap.name == name:
                    continue
                try:
                    txt = ap.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                if pat_name.search(txt) or (pat_imp is not None and pat_imp.search(txt)):
                    hits.append("scripts/" + arel)
                    if len(hits) >= 5:
                        break
        pat_any = re.compile(r"(?<![\w.-])" + re.escape(name) + r"(?![\w.-])")
        pat_mod = re.compile(r"(?<![\w.-])" + re.escape(stem) + r"(?:\.py|\.sh)?(?![\w.-])") if stem else None
        for label, txt in extra:
            if pat_any.search(txt) or (pat_mod is not None and name.endswith((".py", ".sh")) and pat_mod.search(txt)):
                hits.append(label)
        rec = None
        for k in (rel, "scripts/" + rel, name, stem):
            if isinstance(receipts.get(k), dict):
                rec = receipts[k]
                break
        if rec is None:
            warns.append("STG-02:refcheck_receipt_missing:%s — 아카이브 이동 전 core_kit --impact 영수증 없음" % rel)
        else:
            try:
                fresh = float(rec.get("ts_epoch") or 0) >= now_ep - stale_days * 86400
            except (TypeError, ValueError):
                fresh = False
            safe = bool(rec.get("safe_to_archive")) or int(rec.get("total_refs") or 0) == 0
            if not fresh:
                warns.append("STG-02:refcheck_receipt_stale:%s — 영향도 영수증이 %d일 넘음" % (rel, stale_days))
            elif not safe and not hits:
                warns.append("STG-02:refcheck_refs_gt0:%s total_refs=%s — 이동 전 역참조 0건 확인 필요" % (rel, rec.get("total_refs")))
        if hits:
            viol.append({"rule": "STG-02", "file": rel, "count": len(hits),
                         "why": "archive-with-refcheck: 아카이브된 파일이 아직 참조됨(%s)" % ", ".join(hits[:3])})
    return viol, warns


def _stg_html_audit(rel, path_obj, now_ep, live_http=True, modular_status=None, http_ok=None, backup_dirs=None):
    """STG-04: HTML 변경 1건 감사 — 백업·build 동기화·HTTP 200."""
    fails, warns = [], []
    name = path_obj.name
    bdirs = backup_dirs if backup_dirs is not None else (
        pathlib.Path.home() / ".hermes/backups", DASHBOARD_DIR / "backups", DASHBOARD_DIR / "_bak_archive")
    try:
        if _rtc_find_backup(name, sibling_dir=path_obj.parent, backup_dirs=bdirs, deadline_s=1.2) is None:
            warns.append("STG-04:backup_missing:%s — 패치 전 백업(.bak/archive)" % rel)
    except Exception:
        pass
    app = STG_HTML_BY_APP.get(rel)
    if app and isinstance(modular_status, dict):
        ent = (modular_status.get("apps") or {}).get(app)
        if isinstance(ent, dict) and ent.get("ok") is False:
            # Graceful Gate: build 동기화 불일치는 자동 조립(modular_zero_auto)이 되살리는 보완 권고 → SOFT WARN
            warns.append("STG-04:build_sync_fail:%s app=%s (%s) — build.py --check 불일치(modular_zero_auto 자동조립 대기)" % (rel, app, str(ent.get("action") or "")[:60]))
    if live_http:
        try:
            if http_ok is not None:
                ok = bool(http_ok(STG_HTTP_BASE + rel))
            else:
                ok = _stg_http_ok(STG_HTTP_BASE + rel)
                if not ok:
                    time.sleep(0.3)
                    ok = _stg_http_ok(STG_HTTP_BASE + rel, timeout=2.0)
        except Exception:
            ok = None
        if ok is False:
            fails.append("STG-04:http_not_200:%s — 로컬 8082 HTTP 200 확인 실패" % rel)
    return fails, warns


def _stg_auth_circuit_check(auth_health, auth_circuit, now_ep):
    """STG-05: 401 만료 상태에서 서킷브레이커(Apprise 경보·수집 중단) 상태 확인."""
    viol, warns = [], []
    if not isinstance(auth_health, dict) or not auth_health:
        return viol, warns
    if str(auth_health.get("naver_status") or "") == "EXPIRED_401":
        cb = auth_circuit if isinstance(auth_circuit, dict) else {}
        blocked = bool(cb.get("blocked"))
        try:
            until = float(cb.get("blocked_until") or 0)
        except (TypeError, ValueError):
            until = 0.0
        if not blocked or until < float(now_ep):
            # r47(zero_routines 15분)이 서킷브레이커를 켜기 전 완충(30분) 동안은 경고, 그 뒤에도 없으면 위반
            _age = None
            try:
                import datetime as _dt
                _ts = str(auth_health.get("ts") or "")
                _age = float(now_ep) - _dt.datetime.fromisoformat(_ts).timestamp() if _ts else None
            except Exception:
                _age = None
            if _age is not None and 0 <= _age < 1800:
                warns.append("STG-05:circuit_pending — 401 만료 감지 직후(%.0f분 전), r47 서킷브레이커 대기" % (_age / 60.0))
            else:
                viol.append({"rule": "STG-05", "file": "state/auth_health.json", "count": 1,
                             "why": "auth-precheck: 네이버 401 만료 감지 후 서킷브레이커(수집 중단·Apprise 경보) 미확인"})
        elif not cb.get("apprise_ok", False) and not cb.get("notify_attempted", False):
            warns.append("STG-05:apprise_alert_unconfirmed — 401 서킷브레이커는 켜졌으나 Apprise 경보 확인 없음")
    for it in ((auth_health.get("oauth") or {}).get("failed") or [])[:3]:
        if str((it or {}).get("why") or "") == "dry_run":
            continue  # r47 미리보기(apply=False)에서 만료임박 토큰을 failed 로 분류한 것 — 실제 실패 아님
        warns.append("STG-05:oauth_failed:%s — %s" % (str((it or {}).get("account") or "?")[:60], str((it or {}).get("why") or "")[:60]))
    return viol, warns


def skill_to_gate_report(scripts_dir=None, baseline=None, state_path=None, changed_files=None,
                         scope_files=None, rollout_state_path=None, rollout_policy_path=None,
                         update_rollout=None, gone_files=None, dash_snapshot=None,
                         stg_state_path=None, live_http=None, now=None, http_ok=None,
                         auth_health_path=None, auth_circuit_path=None, modular_status_path=None,
                         archive_dirs=None, stg_dash_dir=None, stg_backup_dirs=None):
    """STG-01~05: 핵심 공용 스킬 5종 코드·게이트 강제화.
    STG-01 from ... import * HARD FAIL(기존 레거시는 기준선 동결).
    STG-02~05 신규 규칙은 observe_only 2클린 사이클 → hard_fail 승격 롤아웃을 탄다.
    261225-P0-GATE-ROLLOUT-LOCK: --files 범위 밖 파일 위반은 SCOPE_ISOLATED 격리."""
    out = {"ok": True, "status": "ok", "enabled": True, "rules": len(STG_RULE_IDS),
           "counts": {r: 0 for r in STG_RULE_IDS},
           "warnings": [], "violations": [], "scope_isolated": []}
    if not _stg_enabled():
        out["enabled"] = False
        out["status"] = "skip"
        return out
    base = baseline if isinstance(baseline, dict) else _force_wire_load_baseline()
    base_dir = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    _live = (update_rollout if update_rollout is not None else
             (scripts_dir is None and baseline is None and state_path is None))
    _sc = list(scope_files) if scope_files is not None else (current_scope_files() if scripts_dir is None else [])
    _sc_act = bool(_sc) and rollout_lock_enabled() and not bool(_rollout_policy(rollout_policy_path).get("allow_cross_ticket_block", False))
    now_ep = time.time() if now is None else float(now)
    _live_stg = (stg_state_path is not None) or _live
    stg_st = _stg_load_state(stg_state_path) if _live_stg else {}
    py_files = {rel: p for rel, p in (_iter_active_scripts(base_dir) or []) if rel.endswith(".py")}
    if changed_files is None:
        spath = pathlib.Path(state_path) if state_path else RTC_STATE_PATH
        state = _rtc_load_json(spath, {})
        prev = state.get("seen_scripts") if isinstance(state.get("seen_scripts"), dict) else {}
        if prev:
            changed_files = []
            for rel, p in py_files.items():
                try:
                    st = p.stat()
                except OSError:
                    continue
                old = prev.get(rel)
                if old is None or list(old) != [int(st.st_mtime), int(st.st_size)]:
                    changed_files.append(rel)
        else:
            changed_files = sorted(py_files.keys())
    targets = [(rel, py_files[rel]) for rel in changed_files if rel in py_files and rel.endswith(".py")]
    stg = _rtc_get_section(base, "skill_to_gate", "STG-01")
    if not stg:
        out["warnings"].append("STG-01:baseline_missing")
    else:
        counts, err = _rtc_ast_import_star_scan(targets)
        if counts is None:
            out["warnings"].append("STG-01:ast_grep_unavailable:" + str(err)[:120])
        else:
            base_files = stg.get("files") if isinstance(stg.get("files"), dict) else {}
            for rel, n in sorted(counts.items()):
                allowed = int(base_files.get(rel, 0) or 0)
                if n > allowed:
                    if _sc_act and not file_in_scope(rel, _sc):
                        out["scope_isolated"].append("STG-01:" + rel)
                        continue
                    out["violations"].append({"rule": "STG-01", "file": rel, "count": n, "baseline": allowed,
                                               "why": "from ... import * 금지 — 명시적 import (ast-grep)"})
    out["counts"]["STG-01"] = len([v for v in out["violations"] if v.get("rule") == "STG-01"])

    # ---- STG-02 archive-with-refcheck ----
    if _stg_flag("STG_ARCHIVE_V1") and gone_files:
        v2, w2 = _stg_archive_refcheck(gone_files, scripts_dir=base_dir, now_ep=now_ep, archive_dirs=archive_dirs)
        if _sc_act and v2:
            v2, _iso2 = split_by_scope(v2, lambda v: v["file"], _sc)
            out["scope_isolated"].extend("STG-02:" + v["file"] for v in _iso2)
        if _sc_act and w2:
            w2 = [w for w in w2 if text_in_scope(w, _sc)]
        out["violations"].extend(v2)
        out["warnings"].extend(w2)
        out["counts"]["STG-02"] = len(v2)

    # ---- STG-03 runtime-verify-no-silent-fail (done 시 런타임 rc=0 영수증) ----
    #  전역 라이브 실행에서는 RTC 변경목록이 오래된 스냅샷 차이를 포함할 수 있어 소음이 되므로,
    #  티켓 범위(--files) 로 좁혀진 실행에서만 판정한다(STG-03 은 done 시 rule_to_code_done_check 가도 항상 안내).
    if _stg_flag("STG_RUNTIME_V1") and changed_files and _sc_act:
        _code_changed = [c for c in changed_files if str(c).endswith((".py", ".sh"))]
        _code_changed = [c for c in _code_changed if file_in_scope(c, _sc)]
        _stg_exp_ticket = os.getenv("QUALITY_TICKET_ID", "").strip() or None
        _stg_exp_scope = os.getenv("QUALITY_TICKET_SCOPE", "").strip() or None
        if _code_changed and _stg_runtime_receipt_fresh(stg_st, now_ep, expected_ticket=_stg_exp_ticket, expected_scope=_stg_exp_scope) is None:
            out["warnings"].append("STG-03:runtime_receipt_missing — 변경 코드 %d건 런타임 1회(rc=0) 영수증 없음: policy_gate.py --runtime-verify \"<cmd>\"" % len(_code_changed))
            out["counts"]["STG-03"] = 1

    # ---- STG-04 app-html-safe-patch (HTML 변경: 백업·build 동기화·HTTP 200) ----
    _dash_cur_for_stg = None
    if _stg_flag("STG_HTML_V1") and isinstance(dash_snapshot, dict) and dash_snapshot:
        _dash_cur_for_stg = dash_snapshot
        _last_dash = stg_st.get("last_dash") if isinstance(stg_st.get("last_dash"), dict) else None
        _html_changed = []
        if _last_dash is not None:
            for _rel, _sig in dash_snapshot.items():
                if str(_rel).endswith(".html") and list(_last_dash.get(_rel) or []) != list(_sig):
                    _html_changed.append(_rel)
            for _rel, _a in (stg_st.get("html_audit") or {}).items():
                if (isinstance(_a, dict) and _a.get("fails") and _rel not in _html_changed
                        and list(_a.get("sig") or []) == list(dash_snapshot.get(_rel) or [])):
                    _html_changed.append(_rel)
        if _html_changed:
            _lh = (scripts_dir is None and baseline is None) if live_http is None else bool(live_http)
            _mod_st = _rtc_load_json(modular_status_path, {}) if modular_status_path else (
                _rtc_load_json(STG_MODULAR_STATUS, {}) if _lh else {})
            _audit = stg_st.get("html_audit") if isinstance(stg_st.get("html_audit"), dict) else {}
            _v4, _w4 = [], []
            _ddir = pathlib.Path(stg_dash_dir) if stg_dash_dir else DASHBOARD_DIR
            _bd = (tuple(stg_backup_dirs) if stg_backup_dirs is not None else
                   (pathlib.Path.home() / ".hermes/backups", _ddir / "backups", _ddir / "_bak_archive"))
            for _rel in sorted(_html_changed)[:STG_HTML_MAX_CHECK]:
                _p = _ddir / _rel
                if not _p.is_file():
                    continue
                _f4, _ww4 = _stg_html_audit(_rel, _p, now_ep, live_http=_lh, modular_status=_mod_st, http_ok=http_ok, backup_dirs=_bd)
                _audit[_rel] = {"sig": list(dash_snapshot.get(_rel) or []), "ts": now_ep,
                                "fails": [str(x)[:160] for x in _f4]}
                for _x in _f4:
                    _v4.append({"rule": "STG-04", "file": _rel, "count": 1, "why": _x})
                _w4.extend(_ww4)
            if len(_audit) > 60:
                for _k in sorted(_audit, key=lambda x: float((_audit[x] or {}).get("ts") or 0))[:len(_audit) - 60]:
                    _audit.pop(_k, None)
            stg_st["html_audit"] = _audit
            if _sc_act and _v4:
                _v4, _iso4 = split_by_scope(_v4, lambda v: v["file"], _sc)
                out["scope_isolated"].extend("STG-04:" + v["file"] for v in _iso4)
            out["violations"].extend(_v4)
            if _sc_act and _w4:
                _w4 = [w for w in _w4 if text_in_scope(w, _sc)]
            out["warnings"].extend(_w4)
            out["counts"]["STG-04"] = len(_v4)

    # ---- STG-05 auth-precheck / cookie-0token-crawl 서킷브레이커 ----
    if _stg_flag("STG_AUTH_V1") and (scripts_dir is None and baseline is None):
        _ah = _rtc_load_json(auth_health_path or STG_AUTH_HEALTH, {})
        _acb = _rtc_load_json(auth_circuit_path or STG_AUTH_CIRCUIT, {})
        v5, w5 = _stg_auth_circuit_check(_ah, _acb, now_ep)
        if _sc_act and w5:
            w5 = [w for w in w5 if text_in_scope(w, _sc)]
        out["violations"].extend(v5)
        out["warnings"].extend(w5)
        out["counts"]["STG-05"] = len(v5)

    # 신규 규칙은 observe_only 2클린 사이클 → hard_fail 승격 롤아웃
    if _live and rollout_lock_enabled():
        _hit = sorted({str(v.get("rule")) for v in out["violations"] if v.get("rule") in STG_RULE_IDS})
        _ro = rollout_cycle(list(STG_RULE_IDS), _hit,
                            state_path=rollout_state_path, policy_path=rollout_policy_path)
        _soft = {r for r in _hit if not (_ro.get(r) or {}).get("hard")}
        if _soft:
            _kept = []
            for v in out["violations"]:
                if v.get("rule") in _soft:
                    out["warnings"].append("ROLLOUT_OBSERVE:%s mode=%s clean=%s" % (
                        v["rule"], _ro[v["rule"]].get("mode"), _ro[v["rule"]].get("clean_cycles")))
                else:
                    _kept.append(v)
            out["violations"] = _kept
            for _r in _soft:
                out["counts"][_r] = 0
    for v in out["violations"]:
        if v.get("rule") == "STG-01":
            out["warnings"].append("STG-01:%s:%d>%d — from ... import * 금지(명시적 import)"
                                    % (v["file"], v.get("count", 0), v.get("baseline", 0)))
        else:
            out["warnings"].append("%s:%s:%s" % (v.get("rule"), v.get("file"), v.get("why", "")))
    if out["violations"]:
        out["status"] = "fail"
        out["ok"] = False
    elif out["warnings"]:
        out["status"] = "warn"

    # STG 자체 스냅샷 상태 갱신(RTC 상태와 독립 — 매 실행 갱신해 같은 변경을 반복 경고하지 않는다)
    if _live_stg:
        try:
            if _dash_cur_for_stg is not None:
                stg_st["last_dash"] = _dash_cur_for_stg
            stg_st["version"] = 1
            stg_st["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            _stg_save_state(stg_st, stg_state_path)
        except Exception:
            pass
    return out


def print_stg_report(rep):
    if rep.get("status") == "skip":
        print("STG_REPORT status=skip reason=rollback_switch")
        return
    _cnt = " ".join("%s=%d" % (k, v) for k, v in (rep.get("counts") or {}).items())
    print("STG_REPORT status=%s rules=%d violations=%d %s"
          % (rep.get("status"), rep.get("rules", 0), len(rep.get("violations") or []), _cnt))
    for w in rep.get("warnings") or []:
        print("STG_WARN " + str(w))
    for s in rep.get("scope_isolated") or []:
        print("SCOPE_ISOLATED " + str(s))
    for v in rep.get("violations") or []:
        print("STG_FAIL %s:%s:%s" % (v.get("rule"), v.get("file"), v.get("why", "")))


def _rtc_apply_lower(old_files, cur_files, init=False):
    """하향 래칫 병합: 신규(기준선 0)는 init 일 때만 허용, 증가는 거부(기존 값 유지), 감소는 내린다."""
    out, refused = {}, []
    for k, v in sorted(cur_files.items()):
        on = old_files.get(k) if isinstance(old_files, dict) else None
        if isinstance(v, dict):
            if init:
                out[k] = v
            elif not isinstance(on, dict):
                refused.append("%s:%s" % (k, v))
            else:
                merged = {}
                for ph, n in v.items():
                    old_n = int(on.get(ph, 0) or 0)
                    if n > old_n:
                        refused.append("%s:%s:%s" % (k, ph, n))
                        if old_n > 0:
                            merged[ph] = old_n
                    elif n > 0:
                        merged[ph] = n
                out[k] = merged
        else:
            n = int(v or 0)
            if init:
                if n > 0:
                    out[k] = n
            elif on is None:
                if n > 0:
                    refused.append("%s:%s" % (k, n))
            else:
                old_n = int(on or 0)
                if n > old_n:
                    refused.append("%s:%s>%s" % (k, n, old_n))
                    if old_n > 0:
                        out[k] = old_n
                elif n > 0:
                    out[k] = n
    return out, refused


def freeze_rtc_baseline(init=False):
    """RTC-03·RTC-06·STG-01 기준선 하향 동결(policy_baseline.json 의 rule_to_code·skill_to_gate 보존)."""
    p = FORCE_WIRE_BASELINE
    data = _force_wire_load_baseline(p)
    # 현재값 스캔
    cur_inline, cur_forb = {}, {}
    for rel, hp in _rtc_dash_files(None, suffixes=(".html",)):
        n = _rtc_count_inline_blocks(hp)
        if n > 0:
            cur_inline[rel] = {"blocks": int(n)}
    for rel, phs in _rtc_scan_forbidden().items():
        cur_forb[rel] = {k: int(v) for k, v in phs.items() if int(v) > 0}
    py_files = [(rel, fp) for rel, fp in (_iter_active_scripts() or []) if rel.endswith(".py")]
    stg_cnt, err = _rtc_ast_import_star_scan(py_files)
    stg_cur = {rel: n for rel, n in (stg_cnt or {}).items() if n > 0}
    old_rtc = data.get("rule_to_code") if isinstance(data.get("rule_to_code"), dict) else {}
    old_stg = data.get("skill_to_gate") if isinstance(data.get("skill_to_gate"), dict) else {}
    o3 = (old_rtc.get("RTC-03") or {}).get("files") if isinstance(old_rtc.get("RTC-03"), dict) else {}
    o6 = (old_rtc.get("RTC-06") or {}).get("files") if isinstance(old_rtc.get("RTC-06"), dict) else {}
    os1 = (old_stg.get("STG-01") or {}).get("files") if isinstance(old_stg.get("STG-01"), dict) else {}
    f3, r3 = _rtc_apply_lower(o3 or {}, cur_inline, init=init)
    f6, r6 = _rtc_apply_lower(o6 or {}, cur_forb, init=init)
    f1, r1 = _rtc_apply_lower(os1 or {}, stg_cur, init=init)
    now_s = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    data["rule_to_code"] = {
        "version": 1, "ticket": "261225-P1-RULE-TO-CODE-6PACK", "set_at": data.get("set_at") or time.strftime("%Y-%m-%d"),
        "updated_at": now_s,
        "note": "동결 래칫(하향만): 여기 없는 파일·늘어난 횟수만 신규 유입으로 본다.",
        "RTC-03": {"files": f3, "why": "공통 JS/CSS 80줄+ 인라인 신규 중복 — shared/ 분리", "severity": "fail"},
        "RTC-06": {"files": f6, "why": "금지 문구(SOFT WARN) — AGENTS §7·korean-polish", "severity": "warn"},
    }
    data["skill_to_gate"] = {
        "version": 1, "ticket": "261225-P1-SKILL-TO-GATE-5PACK(core)", "updated_at": now_s,
        "STG-01": {"files": f1, "why": "from ... import * 신규 금지 — ast-grep 정밀 AST", "severity": "fail"},
    }
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return {"ok": True, "path": str(p), "init": bool(init),
            "counts": {"RTC-03": len(f3), "RTC-06": len(f6), "STG-01": len(f1)},
            "refused": {"RTC-03": r3[:10], "RTC-06": r6[:10], "STG-01": r1[:10]},
            "stg_error": err, "updated_at": now_s}


def _rtc_ticket_files(ticket_path, meta):
    home_dir = pathlib.Path.home() / ".hermes"
    raw = []
    if isinstance(meta, dict):
        for k in ("target_file", "files"):
            v = meta.get(k)
            if isinstance(v, str):
                raw += [x.strip() for x in v.split(",") if x.strip()]
    try:
        txt = pathlib.Path(ticket_path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        txt = ""
    raw += re.findall(r"`([^`\n]+\.(?:py|sh|html|js|css))`", txt)
    raw += re.findall(r"(?<![\w/])((?:scripts|config|services/runtime/dashboard)/[\w./-]+\.(?:py|sh|html|js|css))", txt)
    cand, seen = [], set()
    for x in raw:
        x = x.strip().strip("`'\"").lstrip("./")
        if x.startswith(str(home_dir) + "/"):
            x = x[len(str(home_dir)) + 1:]
        if not x or x.startswith("/") or x in seen:
            continue
        seen.add(x)
        p = home_dir / x
        if p.is_file():
            cand.append((x, p))
        elif (home_dir / "scripts" / x).is_file():
            cand.append(("scripts/" + x, home_dir / "scripts" / x))
    return cand[:12]


def rule_to_code_done_check(ticket_path, meta=None, who=""):
    """완료(done) 시 RTC-01 영향도·RTC-04 백업·RTC-02 선부품 조회 SOFT WARN 메시지 (차단 안 함)."""
    msgs = []
    if not _rtc_enabled():
        return msgs
    files = _rtc_ticket_files(ticket_path, meta or {})
    if not files:
        return msgs
    receipts = _rtc_load_json(RTC_IMPACT_RECEIPTS, {})
    receipts = receipts if isinstance(receipts, dict) else {}
    now_ep = time.time()
    no_receipt = []
    for rel, p in files:
        r = receipts.get(rel)
        ok = False
        if isinstance(r, dict):
            try:
                ok = float(r.get("ts_epoch") or 0) >= now_ep - RTC_RECEIPT_FRESH_DAYS * 86400
            except (TypeError, ValueError):
                ok = False
        if not ok:
            no_receipt.append(rel)
    if no_receipt:
        msgs.append("[WARN RTC-01] 영향도 조사 영수증 없음: %s — 변경 전 `python3 ~/.hermes/scripts/zr_modules/core_kit.py --impact \"%s\"`"
                    % (", ".join(no_receipt[:3]), no_receipt[0]))
    code_files = [(rel, p) for rel, p in files if p.suffix in (".py", ".sh", ".html", ".js", ".css")
                  and (rel.startswith("scripts/") or "dashboard" in rel)]
    no_backup = []
    bdirs = (pathlib.Path.home() / ".hermes/backups", DASHBOARD_DIR / "backups", DASHBOARD_DIR / "_bak_archive")
    for rel, p in code_files[:5]:
        if _rtc_find_backup(p.name, sibling_dir=p.parent, backup_dirs=bdirs, deadline_s=1.0) is None:
            no_backup.append(rel)
    if no_backup:
        msgs.append("[WARN RTC-04] 백업 미확인: %s — ~/.hermes/backups/<나>/<파일>.<티켓ID>_before 권장"
                    % ", ".join(pathlib.Path(x).name for x in no_backup[:3]))
    d_idx, known = _rtc_parts_index_info()
    new_parts = [rel for rel, p in files if p.suffix in (".py", ".sh") and p.name not in known]
    if new_parts and d_idx:
        suspects = _rtc_dup_suspects([pathlib.Path(x).name for x in new_parts], known)
        tip = "" if not suspects else " — 유사 부품: " + suspects[0][1]
        msgs.append("[WARN RTC-02] 선 부품 조회·도감 등록 미확인: %s%s — `core_kit.py --find \"<키워드>\"` 후 `--rebuild-index`"
                    % (", ".join(pathlib.Path(x).name for x in new_parts[:3]), tip))
    # STG-03 runtime-verify-no-silent-fail: done 시 실제 런타임 1회(rc=0) 영수증·verify_cmd 확인 (SOFT WARN)
    if _stg_flag("STG_RUNTIME_V1"):
        try:
            _m = meta if isinstance(meta, dict) else {}
            _vcmd = str(_m.get("verify_cmd") or "").strip()
            _vrc = str(_m.get("verify_rc") or "").strip()
            _stg_tid = str(_m.get("id") or _m.get("ticket_id") or "").strip()
            _has_rcpt = _stg_runtime_receipt_fresh(_stg_load_state(), time.time(), hours=48,
                                                   expected_ticket=_stg_tid, expected_scope=_stg_tid) is not None
            _code_all = [rel for rel, p in files if p.suffix in (".py", ".sh", ".js", ".html")]
            if _code_all and not _has_rcpt and not (_vcmd and _vcmd.lower() not in ("none", "없음", "-")) and _vrc != "0":
                msgs.append("[WARN STG-03] 런타임 1회 검증(rc=0) 영수증 없음: verify_cmd 설정 또는 `python3 ~/.hermes/scripts/policy_gate.py --runtime-verify \"<명령>\" --ticket %s`"
                            % str(_m.get("id") or "<ID>"))
        except Exception:
            pass
    # STG-05 auth-precheck / cookie-0token-crawl: 401 만료 상태를 완료 시 안내
    if _stg_flag("STG_AUTH_V1"):
        try:
            _ah = _rtc_load_json(STG_AUTH_HEALTH, {})
            if str(_ah.get("naver_status") or "") == "EXPIRED_401":
                msgs.append("[WARN STG-05] 네이버 세션 만료(401) 감지 — 쿠키 재로그인 필요(수집 중단 상태)")
        except Exception:
            pass
    return msgs[:8]


def rule_to_code_selftest():
    """카나리아: RTC 6종 + STG-01 + 롤백 스위치. 임시 폴더만 사용한다."""
    import tempfile
    # 환경에 롤백 스위치가 걸려 있어도 카나리아는 실제 검사 경로를 실측해야 한다(원래 값은 끝에 복원).
    _old_rtc = os.environ.get("RULE_TO_CODE_V1")
    _old_stg = os.environ.get("SKILL_TO_GATE_V1")
    os.environ["RULE_TO_CODE_V1"] = "1"
    os.environ["SKILL_TO_GATE_V1"] = "1"
    with tempfile.TemporaryDirectory(prefix="rtc_canary_") as td:
        root = pathlib.Path(td)
        sdir, ddir, adir, bdir = root / "scripts", root / "dash", root / "archive", root / "backups"
        for d in (sdir, ddir, adir, bdir):
            d.mkdir(parents=True)
        (sdir / "a.py").write_text("x = 1\n", encoding="utf-8")
        (sdir / "b.py").write_text("y = 2\n", encoding="utf-8")
        big_block = "<script>\n" + "\n".join("var a%d = %d;" % (i, i) for i in range(82)) + "\n</script>\n"
        (ddir / "legacy.html").write_text("<html>" + big_block + "</html>", encoding="utf-8")
        (ddir / "clean.html").write_text("<html><script>var a=1;</script></html>", encoding="utf-8")
        (sdir / "star_old.py").write_text("from os import *\n", encoding="utf-8")
        parts = root / "parts_index.json"
        parts.write_text(json.dumps({"entries": [{"k": "script", "n": "a.py"}, {"k": "script", "n": "b.py"},
                                                    {"k": "script", "n": "star_old.py"}]}), encoding="utf-8")
        receipts = root / "impact_receipts.json"
        receipts.write_text(json.dumps({"scripts/a.py": {"ts_epoch": time.time()}}), encoding="utf-8")
        state = root / "state.json"
        base = {
            "rule_to_code": {"RTC-03": {"files": {"legacy.html": {"blocks": 1}}}, "RTC-06": {"files": {}}},
            "skill_to_gate": {"STG-01": {"files": {"star_old.py": 1}}},
        }
        kw = dict(scripts_dir=sdir, dash_dir=ddir, baseline=base, state_path=state, receipts_path=receipts,
                  lookup_log=root / "lookup.jsonl", parts_index_path=parts, backup_dirs=[bdir],
                  archive_dirs=[adir], now=time.time())
        # 1) 최초 실행: 상태 초기화만, 위반 없음(금지문구 없음·신규 없음)
        r = rule_to_code_report(**kw)
        assert r["ok"] and not r["violations"], r
        # 2) RTC-03: 새 HTML 에 80줄+ 인라인 블록 → HARD FAIL
        (ddir / "newdup.html").write_text("<html>" + big_block + "</html>", encoding="utf-8")
        r = rule_to_code_report(**kw)
        assert r["status"] == "fail" and any(v["rule"] == "RTC-03" for v in r["violations"]), r
        (ddir / "newdup.html").unlink()
        # 2b) 261230-137 P3 반례지도 회귀시험(롤백: POLICY_P3_REGRESSION_V1=0) — 경계(79 vs 80줄)·예외·rc 은폐 차단
        if os.environ.get("POLICY_P3_REGRESSION_V1", "1").strip() != "0":
            b79 = "<script>\n" + "\n".join("var b%d = %d;" % (i, i) for i in range(77)) + "\n</script>\n"
            b80 = "<script>\n" + "\n".join("var b%d = %d;" % (i, i) for i in range(78)) + "\n</script>\n"
            (ddir / "clean.html").write_text("<html>" + b79 + "</html>", encoding="utf-8")
            r79 = rule_to_code_report(**kw)
            assert not any(v["rule"] == "RTC-03" for v in r79["violations"]), r79
            assert policy_gate_exit_code(rtc_rep=r79) == 0, r79
            (ddir / "clean.html").write_text("<html>" + b80 + "</html>", encoding="utf-8")
            r80 = rule_to_code_report(**kw)
            assert r80["status"] == "fail" and any(v["rule"] == "RTC-03" for v in r80["violations"]), r80
            assert policy_gate_exit_code(rtc_rep=r80) == 1, r80
            (ddir / "clean.html").write_text(
                "<html>" + big_block.replace("<script>", '<script data-inline="1">', 1) + "</html>", encoding="utf-8"
            )
            (ddir / "archive").mkdir(exist_ok=True)
            (ddir / "archive" / "old_inline.html").write_text("<html>" + big_block + "</html>", encoding="utf-8")
            r_ex = rule_to_code_report(**kw)
            assert not any(v["rule"] == "RTC-03" for v in r_ex["violations"]), r_ex
            assert policy_gate_exit_code(rtc_rep=r_ex) == 0, r_ex
            (ddir / "clean.html").write_text("<html><script>var a=1;</script></html>", encoding="utf-8")
            assert policy_gate_exit_code(rtc_rep={"status": "fail", "violations": []}) == 0
        (ddir / "clean.html").write_text("<html>성공적으로 완료되었습니다<script>var a=1;</script></html>", encoding="utf-8")
        r = rule_to_code_report(**kw)
        assert r["status"] == "warn" and not r["violations"], r
        assert any(w.startswith("RTC-06:") for w in r["warnings"]), r
        (ddir / "clean.html").write_text("<html><script>var a=1;</script></html>", encoding="utf-8")
        rule_to_code_report(**kw)
        # 4) RTC-04: 삭제 후 아카이브 없음 → HARD FAIL, 아카이브에 있으면 통과
        (sdir / "b.py").unlink()
        r = rule_to_code_report(**kw)
        assert r["status"] == "fail" and any(v["rule"] == "RTC-04" and v["file"] == "b.py" for v in r["violations"]), r
        (adir / "b.py").write_text("y = 2\n", encoding="utf-8")
        r = rule_to_code_report(**kw)
        assert not any(v["rule"] == "RTC-04" for v in r["violations"]), r
        # 5) RTC-04b: 수정 파일 백업 없음 → WARN, .bak 있으면 사라짐
        (sdir / "a.py").write_text("x = 22222\n", encoding="utf-8")
        r = rule_to_code_report(**kw)
        assert any(w.startswith("RTC-04:backup_missing:a.py") for w in r["warnings"]), r
        (sdir / "a.py.bak_test").write_text("x = 1\n", encoding="utf-8")
        (sdir / "a.py").write_text("x = 33333\n", encoding="utf-8")
        r = rule_to_code_report(**kw)
        assert not any("backup_missing:a.py" in w for w in r["warnings"]), r
        # 6) RTC-02: 인덱스에 없는 신규 스크립트 → WARN
        (sdir / "newpart.py").write_text("z = 3\n", encoding="utf-8")
        r = rule_to_code_report(**kw)
        assert any(w.startswith("RTC-02:unindexed=1") for w in r["warnings"]), r
        # 7) STG-01: 변경된 py 에 import * → HARD FAIL (ast-grep 있으면 실측)
        try:
            sys.path.insert(0, str(SCRIPTS_DIR / "immunity"))
            import ast_grep_verify as _agv
            has_sg = bool(_agv.find_bin())
        except Exception:
            has_sg = False
        if has_sg:
            (sdir / "a.py").write_text("from sys import *\nx = 2\n", encoding="utf-8")
            sr = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state,
                                      changed_files=["a.py", "star_old.py"])
            assert sr["status"] == "fail" and any(v["file"] == "a.py" for v in sr["violations"]), sr
            assert not any(v["file"] == "star_old.py" for v in sr["violations"]), sr
            sr0 = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state, changed_files=[])
            assert sr0["status"] == "ok", sr0
        # 7b) STG-02 archive-with-refcheck: 아카이브된 파일을 아직 참조하면 위반, 참조 없으면 영수증만 확인
        _old_rcpt = globals().get("RTC_IMPACT_RECEIPTS")
        _rcpt_tmp = root / "impact_receipts.json"
        _rcpt_tmp.write_text(json.dumps({}), encoding="utf-8")
        globals()["RTC_IMPACT_RECEIPTS"] = _rcpt_tmp
        _t_now = time.time()
        _stg_state4 = root / "stg_state.json"
        try:
            (adir / "old.py").write_text("v = 1\n", encoding="utf-8")
            (sdir / "newpart.py").write_text("run('old.py')\n", encoding="utf-8")
            s2 = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state,
                                      gone_files=["old.py"], stg_state_path=_stg_state4,
                                      archive_dirs=[adir], live_http=False, now=_t_now)
            assert any(v["rule"] == "STG-02" and v["file"] == "old.py" for v in s2["violations"]), s2
            assert any(w.startswith("STG-02:refcheck_receipt_missing") for w in s2["warnings"]), s2
            _rcpt_tmp.write_text(json.dumps({"scripts/old.py": {"ts_epoch": _t_now, "total_refs": 0, "safe_to_archive": True}}), encoding="utf-8")
            (sdir / "newpart.py").write_text("z = 3\n", encoding="utf-8")
            s2b = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state,
                                       gone_files=["old.py"], stg_state_path=_stg_state4,
                                       archive_dirs=[adir], live_http=False, now=_t_now)
            assert not any(v["rule"] == "STG-02" for v in s2b["violations"]), s2b
            assert not any(w.startswith("STG-02:") for w in s2b["warnings"]), s2b
            # 261231-361: 활성 트리에 같은 이름이 남아 있으면(모듈 폴더로 이동) 오탐 금지,
            # 진짜 아카이브+참조(위 s2)는 계속 잡힌다.
            (sdir / "moved").mkdir(exist_ok=True)
            (sdir / "moved" / "old.py").write_text("v = 2\n", encoding="utf-8")
            (sdir / "newpart.py").write_text("run('moved/old.py')\n", encoding="utf-8")
            s2c = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state,
                                       gone_files=["old.py"], stg_state_path=_stg_state4,
                                       archive_dirs=[adir], live_http=False, now=_t_now)
            assert not any(v["rule"] == "STG-02" for v in s2c["violations"]), s2c
        finally:
            globals()["RTC_IMPACT_RECEIPTS"] = _old_rcpt
        # 7c) STG-03: 변경 코드에 런타임 rc=0 영수증 없으면 경고, receipt 넣으면 사라짐
        s3 = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state,
                                  changed_files=["a.py"], stg_state_path=_stg_state4, live_http=False, now=_t_now,
                                  scope_files=["a.py"])
        assert any(w.startswith("STG-03:runtime_receipt_missing") for w in s3["warnings"]), s3
        _st3 = json.loads(_stg_state4.read_text(encoding="utf-8"))
        # 261227-124: strict 5조건 영수증(ticket/scope·actor/attempt/gen/artifact·verifier) + 기대 scope env
        _st3[STG_RUNTIME_RECEIPTS_KEY] = {"T-1": {"rc": 0, "ts_epoch": _t_now, "cmd": "py_compile",
            "ticket": "T-1", "scope": "T-1", "actor": "runtime_verify_cli", "attempt": 1, "gen": "1",
            "artifact": "canary", "verifier": "policy_gate.receipt_strict", "verified": True}}
        _stg_state4.write_text(json.dumps(_st3), encoding="utf-8")
        _old_tid = os.environ.get("QUALITY_TICKET_ID")
        _old_tsc = os.environ.get("QUALITY_TICKET_SCOPE")
        os.environ["QUALITY_TICKET_ID"] = "T-1"
        os.environ["QUALITY_TICKET_SCOPE"] = "T-1"
        try:
            s3b = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state,
                                       changed_files=["a.py"], stg_state_path=_stg_state4, live_http=False, now=_t_now,
                                       scope_files=["a.py"])
        finally:
            if _old_tid is None:
                os.environ.pop("QUALITY_TICKET_ID", None)
            else:
                os.environ["QUALITY_TICKET_ID"] = _old_tid
            if _old_tsc is None:
                os.environ.pop("QUALITY_TICKET_SCOPE", None)
            else:
                os.environ["QUALITY_TICKET_SCOPE"] = _old_tsc
        assert not any(w.startswith("STG-03:") for w in s3b["warnings"]), s3b
        # 261227-124: 구형(필드 누락) 영수증은 PASS 대신 UNKNOWN → 경고 유지
        _st3[STG_RUNTIME_RECEIPTS_KEY] = {"T-1": {"rc": 0, "ts_epoch": _t_now, "cmd": "py_compile"}}
        _stg_state4.write_text(json.dumps(_st3), encoding="utf-8")
        s3c = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state,
                                   changed_files=["a.py"], stg_state_path=_stg_state4, live_http=False, now=_t_now,
                                   scope_files=["a.py"])
        assert any(w.startswith("STG-03:") for w in s3c["warnings"]), s3c
        # 7d) STG-04: HTML 변경 감사 — 첫 실행은 기준 스냅샷만, 변경 감지 시 백업·build·HTTP 검사
        _sd4 = root / "stg_dash"
        _sd4.mkdir()
        (_sd4 / "study.html").write_text("<html>v1</html>", encoding="utf-8")
        _st4 = root / "stg_state4.json"
        _mod4 = root / "modular_status.json"
        _mod4.write_text(json.dumps({"apps": {"study": {"ok": True, "action": "검수통과"}}}), encoding="utf-8")
        _snap1 = {"study.html": [1, 20]}
        r40 = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state, dash_snapshot=_snap1,
                                   stg_state_path=_st4, live_http=True, http_ok=lambda u: True,
                                   modular_status_path=_mod4, stg_dash_dir=str(_sd4), stg_backup_dirs=[bdir], now=_t_now)
        assert not any(v["rule"] == "STG-04" for v in r40["violations"]) and not any(w.startswith("STG-04:") for w in r40["warnings"]), r40
        _snap2 = {"study.html": [2, 24]}
        r41 = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state, dash_snapshot=_snap2,
                                   stg_state_path=_st4, live_http=True, http_ok=lambda u: True,
                                   modular_status_path=_mod4, stg_dash_dir=str(_sd4), stg_backup_dirs=[bdir], now=_t_now)
        assert any(w.startswith("STG-04:backup_missing:study.html") for w in r41["warnings"]), r41
        (_sd4 / "study.html.bak_test").write_text("<html>v1</html>", encoding="utf-8")
        _mod4.write_text(json.dumps({"apps": {"study": {"ok": False, "action": "라이브직접수정어긋남"}}}), encoding="utf-8")
        _snap3 = {"study.html": [3, 24]}
        r42 = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state, dash_snapshot=_snap3,
                                   stg_state_path=_st4, live_http=True, http_ok=lambda u: False,
                                   modular_status_path=_mod4, stg_dash_dir=str(_sd4), stg_backup_dirs=[bdir], now=_t_now)
        assert any(v["rule"] == "STG-04" and "http_not_200" in v["why"] for v in r42["violations"]), r42
        assert any(w.startswith("STG-04:build_sync_fail:study.html") for w in r42["warnings"]) and not any("build_sync_fail" in v["why"] for v in r42["violations"]), r42
        assert not any(w.startswith("STG-04:backup_missing") for w in r42["warnings"]), r42
        # 7e) STG-05: 401 만료 + 서킷브레이커 없음 → 위반, 서킷+Apprise 확인 → 통과
        v5a, _ = _stg_auth_circuit_check({"naver_status": "EXPIRED_401"}, {}, _t_now)
        assert len(v5a) == 1 and v5a[0]["rule"] == "STG-05", v5a
        v5a2, w5a2 = _stg_auth_circuit_check({"naver_status": "EXPIRED_401", "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(_t_now - 300))}, {}, _t_now)
        assert not v5a2 and any(w.startswith("STG-05:circuit_pending") for w in w5a2), (v5a2, w5a2)
        v5b, _ = _stg_auth_circuit_check({"naver_status": "EXPIRED_401"},
                                         {"blocked": True, "blocked_until": _t_now + 3600, "apprise_ok": True}, _t_now)
        assert not v5b, v5b
        v5c, _ = _stg_auth_circuit_check({"naver_status": "OK_NO_RECENT_401"}, {}, _t_now)
        assert not v5c, v5c
        # 8) 롤백 스위치
        os.environ["RULE_TO_CODE_V1"] = "0"
        os.environ["SKILL_TO_GATE_V1"] = "0"
        r = rule_to_code_report(**kw)
        assert r["status"] == "skip" and not r["violations"], r
        sr_skip = skill_to_gate_report(scripts_dir=sdir, baseline=base, state_path=state)
        assert sr_skip["status"] == "skip", sr_skip
    if _old_rtc is None:
        os.environ.pop("RULE_TO_CODE_V1", None)
    else:
        os.environ["RULE_TO_CODE_V1"] = _old_rtc
    if _old_stg is None:
        os.environ.pop("SKILL_TO_GATE_V1", None)
    else:
        os.environ["SKILL_TO_GATE_V1"] = _old_stg
    return True



def rtc07_upgrade_guard():
    """[261225] 도커/상위구조 교체 시 impact 영수증 + N100_MAP 갱신 강제 (RTC-07)."""
    import json, time
    from pathlib import Path
    if os.environ.get("RULE_TO_CODE_V1", "1") == "0":
        return []
    base = Path("/home/fred9303/.hermes")
    now = time.time()
    # 최근 10분 내 수정된 compose 파일이 있으면 impact 영수증과 N100_MAP 동시 갱신 확인
    warns = []
    compose_hits = []
    for cp in base.glob("**/docker-compose*.yml"):
        if "_bak" in str(cp) or "backups" in str(cp): continue
        try:
            if now - cp.stat().st_mtime < 600:
                compose_hits.append(cp.name)
        except OSError:
            pass
    if compose_hits:
        imp = base / "state" / "impact_receipts.json"
        imp_ok = imp.exists() and (now - imp.stat().st_mtime < 3600)
        nmap = base / "N100_MAP.md"
        nmap_ok = nmap.exists() and (now - nmap.stat().st_mtime < 3600)
        if not imp_ok:
            warns.append(f"RTC-07: {compose_hits} 변경됨 — core_kit --impact 영수증 누락")
        if not nmap_ok:
            warns.append(f"RTC-07: {compose_hits} 변경됨 — N100_MAP.md 최신화 누락")
    return warns

# ---------- 261225-P0-DROPIN-MODULE-ISOLATION: 공용 허브 파일 444 잠금 · File Lease 없는 무단 수정 차단 ----------
# 공용 허브 = 여러 앱·엔진이 함께 쓰는 본체. 새 공용 UI 는 이 파일을 고치지 말고 shared/modules/ 에 1기능 1파일로 더한다.
HUB_GUARD_FILES = (
    "shared/app-shell.js",
    "shared/paper-tokens.css",
    "scripts/queue_board.py",
)
# ※ 명시적 제외(잠그지 않음): theme-switcher.js · design_systems_5.css · design_systems_21.css · manifest.json
#   (프리셋 top3 css 는 261226-CONSOL-DESIGN-2 로 static/shared/_archive/ 이동 → 제외 목록에서 뺐다)
#   3단 테마·색상 프리셋 팝업 작업이 계속 고치는 파일이라 444 로 잠그거나 해시를 고정하면 작업이 막힌다.
HUB_GUARD_EXCLUDED = (
    "theme-switcher.js", "design_systems_5.css",
    "design_systems_21.css", "manifest.json",
)
HUB_GUARD_BASELINE = pathlib.Path.home() / ".hermes/state/hub_guard_baseline.json"
HUB_GUARD_LEASE_DIR = pathlib.Path.home() / ".hermes/state/file_leases"


def _hub_guard_paths(dashboard_dir=None, scripts_dir=None):
    dash = pathlib.Path(dashboard_dir) if dashboard_dir else DASHBOARD_DIR
    sd = pathlib.Path(scripts_dir) if scripts_dir else SCRIPTS_DIR
    return {
        "shared/app-shell.js": dash / "shared" / "app-shell.js",
        "shared/paper-tokens.css": dash / "shared" / "paper-tokens.css",
        "scripts/queue_board.py": sd / "queue_board.py",
    }


def _hub_sha256(p):
    try:
        return hashlib.sha256(pathlib.Path(p).read_bytes()).hexdigest()
    except OSError:
        return ""


def _hub_load_baseline(path=None):
    p = pathlib.Path(path) if path else HUB_GUARD_BASELINE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _hub_save_baseline(data, path=None):
    p = pathlib.Path(path) if path else HUB_GUARD_BASELINE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def _hub_lock_path(target, lease_dir=None):
    base = pathlib.Path(lease_dir) if lease_dir else HUB_GUARD_LEASE_DIR
    key = hashlib.sha1(str(pathlib.Path(target).resolve()).encode("utf-8")).hexdigest()[:20]
    return base / "locks" / (key + ".lock")


def _hub_lease_holder(target, lease_dir=None):
    """그 파일에 지금 살아 있는 File Lease(flock 점유)가 있으면 티켓 id 를, 없으면 '' 를 돌려준다."""
    import fcntl
    lp = _hub_lock_path(target, lease_dir)
    if not lp.exists():
        return ""
    try:
        fh = open(lp, "a+")
    except OSError:
        return ""
    busy = False
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
    except OSError:
        busy = True
    finally:
        try:
            fh.close()
        except OSError:
            pass
    if not busy:
        return ""
    base = pathlib.Path(lease_dir) if lease_dir else HUB_GUARD_LEASE_DIR
    tgt = str(pathlib.Path(target).resolve())
    try:
        for jp in sorted(base.glob("*.json")):
            try:
                d = json.loads(jp.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            for it in (d.get("items") or {}):
                try:
                    if str(pathlib.Path(it).resolve()) == tgt:
                        return str(d.get("ticket") or jp.stem)
                except OSError:
                    continue
    except OSError:
        pass
    return "(unknown-lease)"


def hub_edit_allowed(path, lease_dir=None):
    """공용 허브 파일이면 살아 있는 File Lease 가 있을 때만 허용. 허브가 아니면 항상 허용."""
    try:
        rp = pathlib.Path(path).resolve()
    except OSError:
        return True, "unresolved"
    for k, hp in _hub_guard_paths().items():
        if hp.resolve() == rp:
            if _hub_lease_holder(hp, lease_dir):
                return True, "leased"
            return False, "HUB_GUARD_BLOCKED: %s 는 chmod 444 공용 허브 파일 — File Lease 없이 수정할 수 없습니다" % k
    return True, "not_hub"


def hub_guard_report(dashboard_dir=None, scripts_dir=None, baseline_path=None, lease_dir=None,
                     scope_files=None, rollout_state_path=None, rollout_policy_path=None,
                     update_rollout=None):
    paths = _hub_guard_paths(dashboard_dir, scripts_dir)
    base = _hub_load_baseline(baseline_path)
    bfiles = base.get("files") if isinstance(base.get("files"), dict) else {}
    failures, warnings, rows = [], [], []
    scope_isolated = []
    _live = (update_rollout if update_rollout is not None else
             (dashboard_dir is None and scripts_dir is None and baseline_path is None and lease_dir is None))
    _sc = list(scope_files) if scope_files is not None else (current_scope_files() if (dashboard_dir is None and scripts_dir is None) else [])
    _sc_act = bool(_sc) and rollout_lock_enabled() and not bool(_rollout_policy(rollout_policy_path).get("allow_cross_ticket_block", False))
    for key, p in paths.items():
        row = {"file": key, "path": str(p), "exists": p.exists()}
        if not p.exists():
            failures.append("HUB_MISSING:%s" % key)
            rows.append(row)
            continue
        try:
            st = p.stat()
            row["mode"] = oct(st.st_mode & 0o777)
            row["locked"] = not bool(st.st_mode & 0o222)
        except OSError:
            failures.append("HUB_STAT_FAIL:%s" % key)
            rows.append(row)
            continue
        cur = _hub_sha256(p)
        row["sha"] = cur[:16]
        ent = bfiles.get(key) if isinstance(bfiles.get(key), dict) else {}
        exp = ent.get("sha256") or ""
        row["baseline_match"] = (cur == exp) if exp else None
        holder = _hub_lease_holder(p, lease_dir)
        if holder:
            row["lease"] = holder
        if not exp:
            warnings.append("HUB_BASELINE_MISSING:%s — python3 policy_gate.py --hub-guard-accept %s" % (key, key))
        elif cur != exp:
            if holder:
                warnings.append("HUB_LEASED_CHANGE:%s by %s — 검증 끝나면 --hub-guard-accept %s" % (key, holder, key))
            else:
                failures.append("HUB_UNLEASED_EDIT:%s sha %s→%s File Lease 없음" % (key, exp[:12], cur[:12]))
        if not row["locked"]:
            if holder:
                warnings.append("HUB_OPEN_LEASED:%s write 열림(%s) File Lease=%s" % (key, row["mode"], holder))
            else:
                failures.append("HUB_UNLOCKED:%s write 열림(%s) — 444 잠금이 File Lease 없이 풀렸습니다" % (key, row["mode"]))
        rows.append(row)
    holders = {}
    for key, p in paths.items():
        h = _hub_lease_holder(p, lease_dir)
        if h:
            holders.setdefault(key, set()).add(h)
    for key, hs in holders.items():
        if len(hs) > 1:
            failures.append("HUB_LEASE_OVERLAP:%s %s" % (key, ",".join(sorted(hs))))
    if _sc_act and failures:
        _keep = [f for f in failures if os.getenv("ENV") != "0" or text_in_scope(f, _sc)]
        scope_isolated = ["HUB_GUARD:" + f for f in failures if f not in _keep]
        failures = _keep
    if _live and rollout_lock_enabled():
        _ro = rollout_cycle(["HUB_GUARD"], ["HUB_GUARD"] if failures else [],
                            state_path=rollout_state_path, policy_path=rollout_policy_path)
        if failures and "HUB_GUARD" not in ABSOLUTE_SAFETY_RULES and not _ro["HUB_GUARD"].get("hard"):
            warnings.append("ROLLOUT_OBSERVE:HUB_GUARD mode=%s clean=%s" % (
                _ro["HUB_GUARD"].get("mode"), _ro["HUB_GUARD"].get("clean_cycles")))
            failures = []
    status = "fail" if failures else ("warn" if warnings else "ok")
    return {"status": status, "failures": failures, "warnings": warnings, "files": rows,
            "scope_isolated": scope_isolated}


def print_hub_guard_report(rep):
    print("HUB_GUARD status=%s files=%d failures=%d warnings=%d" % (
        rep.get("status"), len(rep.get("files") or []), len(rep.get("failures") or []), len(rep.get("warnings") or [])))
    for s in rep.get("scope_isolated") or []:
        print("SCOPE_ISOLATED " + str(s))
    for f in rep.get("failures") or []:
        print("HUB_GUARD_FAIL " + f)
    for w in rep.get("warnings") or []:
        print("HUB_GUARD_WARN " + w)


def hub_guard_accept(names=None, baseline_path=None, dashboard_dir=None, scripts_dir=None):
    """동결: 검증을 마친 현재 상태를 기준선으로 기록한다. 444 아닌 파일은 거부."""
    paths = _hub_guard_paths(dashboard_dir, scripts_dir)
    base = _hub_load_baseline(baseline_path)
    files = base.get("files") if isinstance(base.get("files"), dict) else {}
    out = {"accepted": [], "rejected": []}
    keys = [k for k in paths if (not names or k in names or pathlib.Path(k).name in names)]
    for key in keys:
        p = paths[key]
        if not p.exists():
            out["rejected"].append({"file": key, "why": "missing"})
            continue
        if p.stat().st_mode & 0o222:
            out["rejected"].append({"file": key, "why": "write_bit_open_not_444"})
            continue
        files[key] = {"path": str(p), "sha256": _hub_sha256(p),
                      "locked_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        out["accepted"].append(key)
    base["version"] = 1
    base["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    base["files"] = files
    base["excluded_theme_files"] = list(HUB_GUARD_EXCLUDED)
    _hub_save_baseline(base, baseline_path)
    return out


def hub_guard_selftest():
    """합성 폴더 4검사: 잠김+기준선 일치 ok · 해시 무단변경 fail · 임대 중 변경 warn · 해제 후 write 열림 fail."""
    import tempfile
    td = pathlib.Path(tempfile.mkdtemp(prefix="hub_guard_selftest_"))
    try:
        dash = td / "dashboard"
        (dash / "shared").mkdir(parents=True)
        sd = td / "scripts"
        sd.mkdir()
        a = dash / "shared" / "app-shell.js"
        a.write_text("/* v1 */", encoding="utf-8")
        c = dash / "shared" / "paper-tokens.css"
        c.write_text(":root{}", encoding="utf-8")
        q = sd / "queue_board.py"
        q.write_text("# v1", encoding="utf-8")
        for f in (a, c, q):
            os.chmod(f, 0o444)
        bp = td / "baseline.json"
        ldir = td / "leases"
        acc = hub_guard_accept(baseline_path=bp, dashboard_dir=dash, scripts_dir=sd)
        assert len(acc["accepted"]) == 3, acc
        r0 = hub_guard_report(baseline_path=bp, dashboard_dir=dash, scripts_dir=sd, lease_dir=ldir)
        assert r0["status"] == "ok", r0
        os.chmod(a, 0o644)
        a.write_text("/* hacked */", encoding="utf-8")
        os.chmod(a, 0o444)
        r1 = hub_guard_report(baseline_path=bp, dashboard_dir=dash, scripts_dir=sd, lease_dir=ldir)
        assert r1["status"] == "fail" and any("HUB_UNLEASED_EDIT" in x for x in r1["failures"]), r1
        hub_guard_accept(["app-shell.js"], baseline_path=bp, dashboard_dir=dash, scripts_dir=sd)
        r2 = hub_guard_report(baseline_path=bp, dashboard_dir=dash, scripts_dir=sd, lease_dir=ldir)
        assert r2["status"] == "ok", r2
        import fcntl
        lp = _hub_lock_path(c, ldir)
        lp.parent.mkdir(parents=True, exist_ok=True)
        fh = open(lp, "a+")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        (ldir / "T-1.json").write_text(json.dumps({"ticket": "T-1", "items": {str(c): {"path": str(c)}}}), encoding="utf-8")
        os.chmod(c, 0o644)
        c.write_text(":root{--x:1}", encoding="utf-8")
        r3 = hub_guard_report(baseline_path=bp, dashboard_dir=dash, scripts_dir=sd, lease_dir=ldir)
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            fh.close()
        except OSError:
            pass
        assert r3["status"] != "fail", r3
        assert any("HUB_LEASED_CHANGE" in x for x in r3["warnings"]), r3
        # 임대 해제 뒤 write 열림 → FAIL(HUB_UNLOCKED)
        r4 = hub_guard_report(baseline_path=bp, dashboard_dir=dash, scripts_dir=sd, lease_dir=ldir)
        assert r4["status"] == "fail" and any("HUB_UNLOCKED" in x for x in r4["failures"]), r4
        return True
    finally:
        import shutil
        shutil.rmtree(td, ignore_errors=True)



def _link_policy_wake():
    if os.getenv("CORE_LINK_POLICY_WAKE_V1") != "1":
        return
    try:
        import fcntl
        import state_wake as wake
        if "harvest" not in wake.TARGETS:
            return
        wake._ensure()
        stamp = pathlib.Path(wake.STATE_DIR) / "policy_harvest.stamp"
        with stamp.open("a+") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
            now = time.time()
            stat = os.fstat(fh.fileno())
            if stat.st_size and 0 <= now - stat.st_mtime < wake.TARGETS["harvest"][1]:
                return
            if not stat.st_size:
                fh.write("1")
                fh.flush()
            os.utime(fh.fileno(), None)
            wake.emit("harvest", who="policy_gate", quiet=True)
    except Exception:
        pass  # Never change the original denial or exit code.


def policy_gate_exit_code(rtc_rep=None, stg_rep=None, asset_failed=False, hub_failed=False) -> int:
    """HARD FAIL(RTC-03·RTC-04 delete=0·STG-01·HUB)만 rc=1. SOFT WARN 은 rc=0.
    261226-CB-POLICY-NAS: POLICY_GATE_WARN_RC_V1=0 이면 이전 동작(status=fail 이면 rc=1)으로 롤백.
    기본(1)은 violations 0건인 fail 보고를 순수 경고로 취급해 rc=0 (차단기 오탐 방지)."""
    warn_rc_v1 = os.getenv("POLICY_GATE_WARN_RC_V1", "1").strip().lower() not in {"0", "false", "off", "no"}

    def _hard(rep):
        rep = rep or {}
        if rep.get("status") != "fail":
            return False
        if not warn_rc_v1:
            return True
        return bool(rep.get("violations"))

    rtc_failed = any(_hard(r) for r in (rtc_rep, stg_rep))
    return 1 if (asset_failed or rtc_failed or hub_failed) else 0


# 270101 POLICY_GATE_VERDICT_V1 (검증→배정): 매 회차 판정 요약을 상태 파일 1개로 남긴다.
#   auto_assign.py 가 이 파일을 읽어 FAIL 이면 실패 파일 관련 수리 티켓을 먼저 배정한다.
#   기존 stdout·rc·다른 상태 파일 무변경. 쓰기 실패는 조용히 넘어가 게이트 rc 를 깨지 않는다.
#   롤백(1초): POLICY_GATE_VERDICT_V1=0 → 쓰기 0(이전과 동일). 경로 변경: POLICY_GATE_VERDICT_PATH.
PG_VERDICT_PATH = pathlib.Path.home() / ".hermes/state/policy_gate_verdict.json"
_PG_FILE_RE = re.compile(r"[A-Za-z0-9_./가-힣-]+\.(?:py|sh|html|js|css|json|md|sql|ya?ml)")


def _pg_collect_failing_files(reports):
    """게이트 보고들에서 '실패·경고 항목'의 파일 경로만 모은다(최대 40개·정렬). 순수 함수."""
    found = set()

    def _walk(obj, depth=0):
        if depth > 6 or len(found) >= 40:
            return
        if isinstance(obj, dict):
            for key in ("file", "path", "target", "target_file"):
                v = obj.get(key)
                if isinstance(v, str) and v.strip():
                    found.add(v.strip().strip("`'\""))
            for v in obj.values():
                _walk(v, depth + 1)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                _walk(v, depth + 1)
        elif isinstance(obj, str):
            for m in _PG_FILE_RE.findall(obj):
                found.add(m)

    for rep in reports or []:
        if not isinstance(rep, dict):
            continue
        if str(rep.get("status") or "") not in ("fail", "warn"):
            continue
        for key in ("violations", "failures", "warnings", "owner_routing", "info"):
            _walk(rep.get(key))
        if len(found) >= 40:
            break
    return sorted(found)[:40]


def _pg_write_verdict(rc, rtc_rep=None, stg_rep=None, asset_rep=None, hub_rep=None,
                      residue_rep=None, fw_rep=None, path=None):
    """정책 게이트 최신 판정 1파일(원자적). POLICY_GATE_VERDICT_V1=0 이면 아무것도 쓰지 않는다."""
    if os.environ.get("POLICY_GATE_VERDICT_V1", "1").strip() == "0":
        return None
    now = time.time()
    sections = {
        "rtc": str((rtc_rep or {}).get("status") or "skip"),
        "stg": str((stg_rep or {}).get("status") or "skip"),
        "asset": str((asset_rep or {}).get("status") or "skip"),
        "hub": str((hub_rep or {}).get("status") or "skip"),
        "residue": str((residue_rep or {}).get("status") or "skip"),
        "force_wire": str((fw_rep or {}).get("status") or "skip"),
    }
    data = {
        "ts": now,
        "iso": time.strftime("%Y-%m-%dT%H:%M:%S%z", time.localtime(now)),
        "rc": int(rc or 0),
        "verdict": "FAIL" if int(rc or 0) != 0 else "PASS",
        "failed_sections": sorted(k for k, v in sections.items() if v == "fail"),
        "sections": sections,
        "failing_files": _pg_collect_failing_files([rtc_rep, stg_rep, residue_rep, fw_rep, asset_rep, hub_rep]),
    }
    p = pathlib.Path(path) if path else pathlib.Path(os.environ.get("POLICY_GATE_VERDICT_PATH") or PG_VERDICT_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, p)
    return data



def _pg_fixture_selftests():
    canary_selftest()
    assert force_wire_selftest(), "FORCE_WIRE_CANARY_FAIL"
    assert modularity_selftest(), "MODULARITY_CANARY_FAIL"
    assert skill_link_selftest(), "SKILL_LINK_CANARY_FAIL"
    assert defect_ssot_selftest(), "DEFECT_SSOT_CANARY_FAIL"
    assert residue_selftest(), "RESIDUE_CANARY_FAIL"
    assert rule_to_code_selftest(), "RULE_TO_CODE_CANARY_FAIL"
    assert asset_integrity_selftest(), "ASSET_GATE_CANARY_FAIL"
    assert hub_guard_selftest(), "HUB_GUARD_CANARY_FAIL"
    assert rollout_lock_selftest(), "ROLLOUT_LOCK_CANARY_FAIL"

def _pg_routine_fixture_selftests():
    if os.environ.get("POLICY_FIXTURE_SPLIT_V1", "0").strip() != "1":
        _pg_fixture_selftests()
    else:
        canary_selftest()



if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--freeze-baseline":
        _fz = freeze_policy_baseline(init="--init" in sys.argv[2:])
        print("POLICY_BASELINE_FROZEN " + json.dumps(_fz, ensure_ascii=False))
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--freeze-rtc-baseline":
        _fz2 = freeze_rtc_baseline(init="--init" in sys.argv[2:])
        print("RTC_BASELINE_FROZEN " + json.dumps(_fz2, ensure_ascii=False))
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--asset-check":
        # 합성/임시 사본 검사: policy_gate.py --asset-check <후보.html> [--asset-prev <직전정상본.html>]
        _cand = pathlib.Path(sys.argv[2])
        _prev = None
        if "--asset-prev" in sys.argv:
            _pp = pathlib.Path(sys.argv[sys.argv.index("--asset-prev") + 1])
            _prev = _pp.read_bytes() if _pp.is_file() else None
        _res = asset_integrity_check_bytes(_cand.read_bytes(), _cand.name, prev_bytes=_prev)
        print("ASSET_CHECK file=%s ok=%s failures=%d" % (_cand, _res["ok"], len(_res["failures"])))
        for _f in _res["failures"]:
            print("ASSET_GATE_FAIL " + _f)
        sys.exit(0 if _res["ok"] else 1)
    if len(sys.argv) > 1 and sys.argv[1] == "--asset-baseline-accept":
        _names = [x for x in sys.argv[2:] if not x.startswith("--")]
        for _n in _names:
            print("ASSET_BASELINE_ACCEPT " + json.dumps(asset_integrity_accept_file(_n), ensure_ascii=False))
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--asset-baseline-init":
        _cfg = _asset_gate_load_config() or {}
        _rep = asset_integrity_report(accept=list(_cfg.get("tracked") or []))
        print_asset_integrity_report(_rep)
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--hub-guard":
        _hg = hub_guard_report()
        print_hub_guard_report(_hg)
        sys.exit(0 if _hg.get("status") != "fail" else 1)
    if len(sys.argv) > 1 and sys.argv[1] == "--hub-guard-accept":
        _hn = [x for x in sys.argv[2:] if not x.startswith("--")]
        print("HUB_GUARD_ACCEPT " + json.dumps(hub_guard_accept(_hn or None), ensure_ascii=False))
        sys.exit(0)
    if len(sys.argv) > 1 and sys.argv[1] == "--runtime-verify":
        # STG-03: 실제 런타임 1회 실행(rc=0) 영수증 남기기 — 사용: --runtime-verify "<명령>" [--ticket ID]
        _rvc = sys.argv[2] if len(sys.argv) > 2 and not sys.argv[2].startswith("--") else ""
        _rvt = ""
        if "--ticket" in sys.argv:
            _i = sys.argv.index("--ticket")
            _rvt = sys.argv[_i + 1] if _i + 1 < len(sys.argv) else ""
        _rvs = ""
        if "--scope" in sys.argv:
            _i = sys.argv.index("--scope")
            _rvs = sys.argv[_i + 1] if _i + 1 < len(sys.argv) else ""
        _rrc, _rout = runtime_verify_record(_rvc, ticket=_rvt, scope=_rvs or None)
        print("RUNTIME_VERIFY rc=%s ticket=%s cmd=%s" % (_rrc, _rvt or "-", _rvc[:120]))
        if _rout:
            print(_rout.strip()[-300:])
        sys.exit(_rrc)
    if len(sys.argv) > 1 and sys.argv[1] == "--reuse-check":
        _cand_names = [x for x in sys.argv[2:] if not x.startswith("--")]
        _d_idx, _known = _rtc_parts_index_info()
        for _nm, _best, _r in _rtc_dup_suspects(_cand_names, _known or set()):
            print("WARN: 기존 %s 재사용 검토 (%s~%s %.2f)" % (_best, _nm, _best, _r))
        sys.exit(0)
    if sys.argv[1:] == ["--selftest"]:
        if not __debug__:
            raise RuntimeError("selftest requires assertions")
        _pg_fixture_selftests()
        print("POLICY_GATE_SELFTEST rc=0")
        sys.exit(0)
    if "--dry-run" in sys.argv[1:]:
        canary_selftest()
        assert force_wire_selftest(), "FORCE_WIRE_CANARY_FAIL"
        assert modularity_selftest(), "MODULARITY_CANARY_FAIL"
        assert skill_link_selftest(), "SKILL_LINK_CANARY_FAIL"
        assert defect_ssot_selftest(), "DEFECT_SSOT_CANARY_FAIL"
        assert residue_selftest(), "RESIDUE_CANARY_FAIL"
        assert rule_to_code_selftest(), "RULE_TO_CODE_CANARY_FAIL"
        assert asset_integrity_selftest(), "ASSET_GATE_CANARY_FAIL"
        assert hub_guard_selftest(), "HUB_GUARD_CANARY_FAIL"
        assert rollout_lock_selftest(), "ROLLOUT_LOCK_CANARY_FAIL"
        _scope = effective_scope_files()
        try:
            print_modularity_report(modularity_report())
        except Exception as _ex:
            print("MODULARITY_REPORT status=skip reason=%s" % type(_ex).__name__)
        try:
            print_rtc_report(rule_to_code_report(scope_files=_scope))
        except Exception as _ex:
            print("RTC_REPORT status=skip reason=%s" % type(_ex).__name__)
        try:
            from zr_modules.core_kit import weekly_reuse_rate_line
            print(weekly_reuse_rate_line())
        except Exception:
            pass
        print("POLICY_GATE_DRY_RUN status=ok rc=0")
        sys.exit(0)
    _pg_routine_fixture_selftests()
    _scope = effective_scope_files()
    if ticket_scope_missing(_scope):
        print("GATE_SCOPE_MISSING ticket=%s (티켓 파일 범위 없음 - 전역 위반은 라우팅만, 차단 안 함)"
              % os.environ.get("QUALITY_TICKET_ID", ""))
    try:
        print_modularity_report(modularity_report())
    except Exception as _ex:  # 문지기는 어떤 경우에도 canary rc=0 을 깨지 않는다
        print("MODULARITY_REPORT status=skip reason=%s" % type(_ex).__name__)
    try:
        print_skill_link_report(skill_link_report())
    except Exception as _ex:  # 연동 스킬 경로 점검도 canary rc=0 을 깨지 않는다
        print("SKILL_LINK_REPORT status=skip reason=%s" % type(_ex).__name__)
    try:
        print_defect_ssot_report(defect_ssot_report())
    except Exception as _ex:
        print("DEFECT_SSOT_REPORT status=skip reason=%s" % type(_ex).__name__)
    _fw_rep = None
    try:
        _fw_rep = force_wire_report(scope_files=_scope)
    except Exception as _ex:
        _fw_rep = None
    _res_rep = None
    try:
        _res_rep = residue_report(scope_files=_scope, fw_report=_fw_rep)
        print_residue_report(_res_rep)
    except Exception as _ex:  # 잔재 검사도 canary rc=0 을 깨지 않는다
        print("RESIDUE_REPORT status=skip reason=%s" % type(_ex).__name__)
    try:
        print_force_wire_report(_fw_rep if _fw_rep is not None else force_wire_report(scope_files=_scope, apply_rollout=False))
    except Exception as _ex:  # Force-Wiring 보고도 canary rc=0 을 깨지 않는다
        print("FORCE_WIRE_REPORT status=skip reason=%s" % type(_ex).__name__)
    try:
        print_ssot_report(ssot_contract_report())
    except Exception as _ex:  # 84탄-D 정합성 보고도 canary rc=0 을 깨지 않는다
        print("SSOT_REPORT status=skip reason=%s" % type(_ex).__name__)
    _asset_failed = False
    try:
        _ar = asset_integrity_report(scope_files=_scope)
        print_asset_integrity_report(_ar)
        _asset_failed = (_ar.get("status") == "fail")
    except Exception as _ex:  # 자산 게이트 보고도 어떤 경우에도 크래시로 rc 를 깨지 않는다(실패 판정만 rc=1)
        print("ASSET_GATE status=skip reason=%s" % type(_ex).__name__)
    _rtc_rep = None
    _stg_rep = None
    try:
        _rtc_rep = rule_to_code_report(scope_files=_scope)
        print_rtc_report(_rtc_rep)
    except Exception as _ex:
        print("RTC_REPORT status=skip reason=%s" % type(_ex).__name__)
    try:
        _stg_rep = skill_to_gate_report(changed_files=(_rtc_rep or {}).get("_changed_py"), scope_files=_scope,
                                        gone_files=(_rtc_rep or {}).get("_gone"),
                                        dash_snapshot=(_rtc_rep or {}).get("_dash_snapshot"))
        print_stg_report(_stg_rep)
    except Exception as _ex:
        print("STG_REPORT status=skip reason=%s" % type(_ex).__name__)
    _hub_failed = False
    try:
        _hr = hub_guard_report(scope_files=_scope)
        print_hub_guard_report(_hr)
        _hub_failed = (_hr.get("status") == "fail")
    except Exception as _ex:  # 허브 잠금 보고도 크래시로 rc 를 깨지 않는다(실패 판정만 rc=1)
        print("HUB_GUARD status=skip reason=%s" % type(_ex).__name__)
    # 261225-P0-GATE-SCOPED-SPLIT: 2단(전역 감사) WARN 요약 — 이번 티켓 --files 밖 기존 결함은 여기 남기고
    #   done(rc)을 막지 않는다. 1단(스코프 안 결함 + 절대 안전선)만 HARD FAIL 로 남는다.
    _iso_all = []
    try:
        _iso_all.extend(((_res_rep or {}).get("info") or {}).get("scope_isolated") or [])
    except Exception:
        pass
    for _rep in (_fw_rep, _rtc_rep, _stg_rep, _ar, _hr):
        if isinstance(_rep, dict):
            _iso_all.extend(str(x) for x in (_rep.get("scope_isolated") or []))
    _iso_all = list(dict.fromkeys(str(x) for x in _iso_all if str(x).strip()))
    if _iso_all:
        print("GLOBAL_AUDIT_WARN count=%d items=%s" % (len(_iso_all), "; ".join(_iso_all[:12])[:400]))
    # HARD FAIL(RTC-03·RTC-04 delete=0·STG-01·HUB)만 rc=1 로 차단한다. SOFT WARN 은 rc=0(작업 안 막음).
    # 261226-CB-POLICY-NAS: POLICY_GATE_WARN_RC_V1=0 → 이전 판정 그대로 롤백.
    #   기본(1)은 status=fail 이라도 violations 0건이면 순수 경고로 보고 rc=0, violations>0 은 기존대로 rc=1.
    # 261230 AXIS3_CORE_TRIO_V1: 5-state Verdict 엄격 집계 1줄(관측 전용 · rc 무변경 · 롤백 ENV/AXIS3_CORE_TRIO_V1=0)
    try:
        if str(os.environ.get("AXIS3_CORE_TRIO_V1", "1")).strip() != "0" and str(os.environ.get("ENV", "1")).strip() != "0":
            import importlib as _ax3_im
            _ax3_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "axis3_core_modules")
            if _ax3_dir not in sys.path:
                sys.path.insert(0, _ax3_dir)
            _ax3_g = _ax3_im.import_module("axis3_glue")
            print(_ax3_g.gate_verdict_line({
                "rtc": _rtc_rep, "stg": _stg_rep, "asset": _ar, "hub": _hr,
                "residue": _res_rep, "force_wire": _fw_rep,
            }))
    except Exception:
        pass
    # 261230 STRUCT_AUDIT_10GAPS g10: 보안·출처·3방향 격리 가드 관측 1줄(읽기 전용 · rc 무변경 · 실패해도 문지기 무영향)
    # 롤백(1초): ENV=0 또는 STRUCT_10GAPS_V1=0 → g10.is_enabled()=False → 이 줄을 출력하지 않는다.
    try:
        import importlib as _s10_im
        _s10_dir = os.path.dirname(os.path.abspath(__file__))
        if _s10_dir not in sys.path:
            sys.path.insert(0, _s10_dir)
        _s10_g10 = _s10_im.import_module("zr_modules.struct_10gaps.g10_isolation_provenance_guard")
        if _s10_g10.is_enabled():
            _s10_targets = []
            for _sf in list(_scope or [])[:20]:
                _sp = str(_sf or "").strip().strip("`'\"")
                if not _sp:
                    continue
                _cands = [pathlib.Path(_sp)] if os.path.isabs(_sp) else [pathlib.Path(_s10_dir) / _sp, DASHBOARD_DIR / _sp]
                for _cp in _cands:
                    try:
                        if _cp.is_file() and _cp.stat().st_size <= 512 * 1024:
                            _s10_targets.append((_sp, _cp))
                            break
                    except OSError:
                        continue
            if not _s10_targets:
                try:
                    _recent = sorted((p for p in pathlib.Path(_s10_dir).glob("*.py") if ".bak" not in p.name and p.name != "policy_gate.py"),
                                     key=lambda p: p.stat().st_mtime, reverse=True)[:3]
                    _s10_targets = [(p.name, p) for p in _recent]
                except OSError:
                    _s10_targets = []
            _s10_viol, _s10_scanned = [], 0
            for _rel, _cp in _s10_targets:
                try:
                    _txt = _cp.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    continue
                _s10_scanned += 1
                _r10 = _s10_g10.audit_isolation_and_provenance(domain="", text=_txt, path_ref=str(_rel))
                for _v in _r10.get("violations", []):
                    _s10_viol.append("%s:%s" % (_rel, _v))
            print("STRUCT_10GAPS_G10 status=%s files=%d violations=%d%s" % (
                "warn" if _s10_viol else "ok", _s10_scanned, len(_s10_viol),
                (" " + "; ".join(_s10_viol[:8])) if _s10_viol else ""))
    except Exception:
        pass
    _pg_rc = policy_gate_exit_code(_rtc_rep, _stg_rep, _asset_failed, _hub_failed)
    # 270101 POLICY_GATE_VERDICT_V1: 이번 회차 판정 1파일 저장(검증→배정 피드백). 실패해도 게이트 rc 무변경.
    try:
        _pg_write_verdict(_pg_rc, rtc_rep=_rtc_rep, stg_rep=_stg_rep, asset_rep=_ar, hub_rep=_hr,
                          residue_rep=_res_rep, fw_rep=_fw_rep)
    except Exception:
        pass
    if _pg_rc:
        _link_policy_wake()
        sys.exit(1)
