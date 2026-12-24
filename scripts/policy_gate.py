#!/usr/bin/env python3
import json, pathlib, sys

RULES = [
    "R01_NO_CIFS_LOCK", "R02_EVIDENCE_SPLIT", "R03_STUDY_KORAIL_ZERO", "R04_INVEST_READ_ONLY",
    "R05_HEALTH_PERM_0600", "R06_NO_INU_NAS_ACCESS", "R07_MEDIA_PRIVATE_ISOLATION", "R08_ONE_IN_ONE_OUT",
    "R09_NO_LEGACY_PATH_REF", "R10_FIVE_STAGE_IMMUNITY",
]

LEGACY_TOKENS = (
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


if __name__ == "__main__":
    canary_selftest()
    assert modularity_selftest(), "MODULARITY_CANARY_FAIL"
    try:
        print_modularity_report(modularity_report())
    except Exception as _ex:  # 문지기는 어떤 경우에도 canary rc=0 을 깨지 않는다
        print("MODULARITY_REPORT status=skip reason=%s" % type(_ex).__name__)
