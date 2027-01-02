#!/usr/bin/env python3
"""0-token Conveyor Queue Router (REPLY #56).
Classifies 대기/*.md into exec_pool vs support_pool + 3:4:3 priority mix + backpressure check.
Dry-run by default. Rollback: CONVEYOR_AUTO_ASSIGN=0."""
import json, os, pathlib, re, sys

try:  # 261225 LEGACY-RELIC: 부하 임계값 정본(load5)
    import load_thresholds as _LT_RELIC
except Exception:
    class _LT_RELIC:
        WAKE_HIGH = 22.0

H = pathlib.Path.home() / ".hermes"
QWAIT = H / "local_queue/백로그_큐/대기"
QING = H / "local_queue/백로그_큐/진행중"

SUPPORT_KEYS = ("check", "warn", "summary", "audit", "scan", "digest", "doc", "manual", "dr-", "lint", "report", "backup-dedup", "nas-dedup")
EXEC_KEYS = ("ui", "html", "css", "deploy", "proxy", "api", "db", "pg", "sqlite", "mcp", "route", "core-", "invest", "study", "music", "shift", "health", "growth")

def classify(name: str, text: str) -> str:
    low = (name + " " + text[:600]).lower()
    if any(k in low for k in EXEC_KEYS):
        return "exec_pool"
    if any(k in low for k in SUPPORT_KEYS):
        return "support_pool"
    return "support_pool"

def main() -> int:
    if os.getenv("CONVEYOR_AUTO_ASSIGN", "1") == "0":
        print(json.dumps({"enabled": False, "reason": "CONVEYOR_AUTO_ASSIGN=0"}))
        return 0
    in_flight = len([p for p in QING.rglob("*.md") if p.name != "index.md"]) if QING.exists() else 0
    try:
        import load_gate as _lg_qr
        load1 = float(_lg_qr.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        load1 = 0.0
    backpressure = (load1 >= _LT_RELIC.WAKE_HIGH or in_flight >= 12)  # 261225 LEGACY-RELIC: 정본
    buckets = {"P0": [], "P1": [], "P2+": []}
    pools = {"exec_pool": 0, "support_pool": 0}
    missing_verify = 0
    for p in sorted(QWAIT.glob("*.md")):
        if p.name == "index.md": continue
        txt = p.read_text(encoding="utf-8", errors="ignore")[:1200]
        m = re.search(r"^priority:\s*(\S+)", txt, re.M)
        pri = m.group(1) if m else "P2"
        if "verify_cmd:" not in txt:
            missing_verify += 1
        pool = classify(p.name, txt)
        pools[pool] += 1
        bkey = "P0" if pri == "P0" else ("P1" if pri == "P1" else "P2+")
        buckets[bkey].append({"id": p.name, "pool": pool})
    # 3:4:3 next-batch recommendation (10 slots)
    pick = buckets["P0"][:3] + buckets["P1"][:4] + buckets["P2+"][:3]
    out = {
        "router": "queue_router_v1",
        "mode": "dry_run",
        "load1": round(load1, 2),
        "in_flight": in_flight,
        "backpressure": backpressure,
        "pools": pools,
        "missing_verify_cmd": missing_verify,
        "counts": {k: len(v) for k, v in buckets.items()},
        "next_batch_3_4_3": pick,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())

# SSOT_OPS_KNOW_V1: read canonical ops & knowledge policies
def _load_ops_and_knowledge():
    import json as _j, pathlib as _p
    st = _p.Path.home() / ".hermes" / "state"
    return {
        "ops_core": _j.loads((st / "ops_core.json").read_text(encoding="utf-8")),
        "knowledge_core": _j.loads((st / "knowledge_core.json").read_text(encoding="utf-8")),
    }

def _get_queue_router_ssot():
    import json as _j, pathlib as _p
    try:
        return _j.loads((_p.Path.home() / ".hermes/state/queue_router.json").read_text(encoding="utf-8"))
    except Exception:
        return {"weights": {"P0": 3, "P1": 4, "P2+": 3}}
_QR_SSOT = _get_queue_router_ssot()


# HUMAN_APPROVAL_GATE (#12 n8n): 사전 승인은 고위험 예외만 (2027-01-02 전 코어 자율 실행 10원칙 §20)
# 기본값 = 자율 실행. 조사·코드수정·문서·티켓발급·테스트는 승인 없이 진행한다.
# 롤백: AUTONOMY10_APPROVAL_V1=0 → 옛 단어 목록(삭제·결제·발송·재시작) 그대로.
AUTONOMY10_APPROVAL = os.getenv("AUTONOMY10_APPROVAL_V1", "1") != "0"
HUMAN_APPROVAL_WORDS = ('삭제', '결제', '발송', '재시작', 'delete', 'payment', 'restart')  # 옛 목록(롤백용)
APPROVAL_EXCEPTION_KINDS = {
    "삭제": ("삭제", "영구삭제", "영구 삭제", "delete", "rm -rf", "rm -r "),
    "결제": ("결제", "payment", "유료 구매", "충전"),
    "비밀정보": ("비밀번호", "비밀정보", "비밀값", "secret", "api_key", "api key", "access token",
              "자격증명", "credential", "토큰 발급", "키 발급"),
    "핵심설정": ("핵심 설정", "핵심설정", "systemd", "재시작", "restart", "config.yaml", "방화벽", "포트 변경"),
    "외부전송": ("발송", "공개 게시", "외부 전송", "외부전송", "push 알림"),
}
def approval_exception_kind(text: str) -> str:
    # 270102: 단어 언급(삭제 금지 조사·결제 코드 분석)은 승인 대상이 아니다.
    # 중앙 판정기(human_approval_gate.classify)와 같은 안전 맥락 규칙을 쓴다.
    t = (text or "").lower()
    try:
        import sys as _sys
        _td = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools")
        if _td not in _sys.path: _sys.path.insert(0, _td)
        import human_approval_gate as _hag
        _cats = _hag.classify(t)
        if _cats:
            return {"비밀": "비밀정보", "발송": "외부전송", "재시작": "핵심설정"}.get(_cats[0], _cats[0])
        for kind, words in APPROVAL_EXCEPTION_KINDS.items():
            for w in words:
                _start = 0
                while True:
                    _i = t.find(w, _start)
                    if _i < 0: break
                    if not _hag.occurrence_is_safe_mention(t, _i, _i + len(w)):
                        return kind
                    _start = _i + len(w)
        return ""
    except Exception:
        for kind, words in APPROVAL_EXCEPTION_KINDS.items():
            if any(w in t for w in words):
                return kind
        return ""
def needs_human_approval(text: str) -> bool:
    if not AUTONOMY10_APPROVAL:
        t = (text or '').lower()
        return any(w in t for w in HUMAN_APPROVAL_WORDS)
    return bool(approval_exception_kind(text))
_APPROVAL_GATE_READY = needs_human_approval('삭제') is True


# COMPOUND_POWER_PARTS_V1: wire llm_router.json + prompt_compact + ast_slice + markitdown
_LLM_ROUTER_PATH = pathlib.Path.home() / ".hermes/state/llm_router.json" if "pathlib" in globals() else __import__("pathlib").Path.home() / ".hermes/state/llm_router.json"
_TOOLS_DIR = _LLM_ROUTER_PATH.parent.parent / "scripts/tools"

def load_enabled_llm_roles() -> dict:
    """Read enabled providers/roles from single-source state/llm_router.json (0-token)."""
    try:
        data = __import__("json").loads(_LLM_ROUTER_PATH.read_text(encoding="utf-8"))
        provs = data.get("providers") or {}
        if isinstance(provs, dict):
            return {k: v.get("role", "") for k, v in provs.items() if isinstance(v, dict) and v.get("enabled", True)}
        return {"loaded": True}
    except Exception:
        return {}

def pick_compound_tools(task_text: str) -> dict:
    """Route a ticket through existing zero-token power parts (no bloat, no copies)."""
    t = (task_text or "").lower()
    use_compact = len(task_text or "") > 1200
    use_ast_slice = any(k in t for k in (".py", "함수", "코드", "버그", "patch"))
    use_markitdown = any(k in t for k in (".pdf", ".docx", ".pptx", "문서", "변환"))
    return {
        "needs_approval": needs_human_approval(task_text) if "needs_human_approval" in globals() else False,
        "enabled_roles": load_enabled_llm_roles(),
        "use_prompt_compact": use_compact and (_TOOLS_DIR / "prompt_compact.py").exists(),
        "use_ast_slice": use_ast_slice and (_TOOLS_DIR / "ast_slice.py").exists(),
        "use_markitdown": use_markitdown and (
            __import__("shutil").which("markitdown") is not None
            or (__import__("pathlib").Path.home() / ".local/bin/markitdown").exists()
        ),
    }

_COMPOUND_ROLES_READY = load_enabled_llm_roles()


# ROLE_POOL_LEASE_V1: route by role pool (not fixed individual) + 30-min lease expiry
DEFAULT_LEASE_MINUTES = 30
ROLE_KEYWORDS = (
    ("화면", (".html", ".css", "ui", "화면", "디자인", "svg")),
    ("서버", ("systemd", "docker", "proxy", "브리지", "서버", "nas", "backup")),
    ("문서", (".md", ".pdf", "문서", "정리", "패치노트", "가이드")),
    ("분류", ("분류", "중복", "정규화", "스캔", "triage")),
)

def assign_role_pool(task_text: str, same_file_lock: bool = False) -> dict:
    """Pick role pool instead of fixed owner; keep fixed lock only for approval or file collision."""
    t = (task_text or "").lower()
    role = "공용"
    for rname, kws in ROLE_KEYWORDS:
        if any(k in t for k in kws):
            role = rname
            break
    approval_needed = needs_human_approval(task_text) if "needs_human_approval" in globals() else False
    return {
        "role_pool": role,
        "lease_minutes": DEFAULT_LEASE_MINUTES,
        "allow_fixed_owner": bool(same_file_lock or approval_needed),
        "reason": "사람 승인 필요" if approval_needed else ("같은 파일 충돌 방지" if same_file_lock else "먼저 비는 일꾼 선점"),
    }

_ROLE_POOL_READY = assign_role_pool("화면 수정")["role_pool"] == "화면"


# === SSOT_LEASE_DUAL_WRITE_V1 (5-year structural fix #1) ===
def set_ticket_lease_atomic(md_path, db_path, ticket_id, lease_until_iso):
    """Single entry point: write lease_until to Markdown frontmatter AND queue.db together.
    Prevents queue_db.py sync from ever wiping lease_until back to empty.
    """
    import os, re, sqlite3, pathlib as _pl
    mp = _pl.Path(md_path)
    txt = mp.read_text(encoding="utf-8")
    if txt.startswith("---\n"):
        end = txt.find("\n---", 4)
        if end != -1:
            fm = txt[4:end]
            if re.search(r"^lease_until\s*:", fm, re.M):
                new_fm = re.sub(r"^lease_until\s*:.*$", f'lease_until: "{lease_until_iso}"', fm, flags=re.M)
            else:
                new_fm = fm + f'\nlease_until: "{lease_until_iso}"'
            new_txt = "---\n" + new_fm + txt[end:]
        else:
            new_txt = f'---\nlease_until: "{lease_until_iso}"\n---\n' + txt
    else:
        new_txt = f'---\nlease_until: "{lease_until_iso}"\n---\n' + txt
    tmp = mp.with_suffix(mp.suffix + ".tmp")
    tmp.write_text(new_txt, encoding="utf-8")
    os.replace(str(tmp), str(mp))
    conn = sqlite3.connect(str(db_path))
    conn.execute("UPDATE tickets SET lease_until=? WHERE id=?", (lease_until_iso, ticket_id))
    conn.commit()
    conn.close()
    return True


# === COMPLETED_BY_SCORECARD_V1 (dual-write worker attribution for AI scorecard) ===
def mark_ticket_completed_by(md_path, worker: str):
    """Record `completed_by:` in ticket YAML frontmatter (idempotent, atomic)."""
    import pathlib as _pl, re as _re, os as _os
    p = _pl.Path(md_path)
    if not p.exists():
        return False
    w = (worker or "").strip() or "unknown"
    txt = p.read_text(encoding="utf-8")
    if txt.startswith("---"):
        parts = txt.split("---", 2)
        if len(parts) == 3:
            fm, body = parts[1], parts[2]
            if _re.search(r"(?m)^completed_by\s*:", fm):
                fm = _re.sub(r"(?m)^completed_by\s*:.*$", f"completed_by: {w}", fm)
            else:
                fm = fm.rstrip() + f"\ncompleted_by: {w}\n"
            new_txt = "---" + fm + "---" + body
            tmp = p.with_suffix(".md.tmp")
            tmp.write_text(new_txt, encoding="utf-8")
            _os.replace(tmp, p)
            return True
    return False


# 261223-ABSORB20A (#12): 삭제·발송·결제 앞 사람 승인 게이트 — 원장 승인 없으면 차단
def enforce_human_approval(action_text: str):
    """되돌릴 수 없는 행동(삭제·발송·결제)을 실행하기 전에 부른다.
    승인 원장(~/.hermes/state/human_approval_ledger.jsonl)에 사람 승인이 있으면 (True, APPROVED_BY:..),
    없으면 (False, HUMAN_APPROVAL_REQUIRED:..). 롤백: HUMAN_APPROVAL_GATE_ENABLE=0."""
    try:
        import sys as _sys, os as _os
        _td = _os.path.join(_os.path.dirname(_os.path.abspath(__file__)), "tools")
        if _td not in _sys.path: _sys.path.insert(0, _td)
        import human_approval_gate as _hag
    except Exception:
        return (False, "GATE_UNAVAILABLE")
    return _hag.check(action_text)
