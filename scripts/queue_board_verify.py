#!/usr/bin/env python3
"""queue_board_verify.py — queue_board 검증·게이트·증거검사 보조 (2026-12-16, 261216-168 1단계 분리).

queue_board.py 에서 다음 보조 함수군을 그대로 옮겼다(동작 변경 없음).
  * verify_cmd 조회·실행(run_verify), 검사 3단 분류(verify_level), 기본 검사 생성(derive_verify_cmd)
  * 완료 전 검증 게이트(run_gate)와 검증 전용 티켓 예외(_gate_verify_only_pass ...)
  * 완료 요약 증거 검사(_check_evidence_for_done)·구문 게이트(_check_syntax_gate_for_done)·다음 추천

queue_board.py 는 이 이름들을 from queue_board_verify import ... 로 그대로 다시 써서 기존 호출부가
바뀌지 않는다. 순환 import 를 피하려고 queue_board 의 핵심 함수 4개(find_ticket·parse·append_log·write_fm)는
queue_board.py 가 파일 끝에서 bind_core(...) 로 이 모듈 전역에 넣어 준다.
"""
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

from queue_board_notify import say

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

VERIFY_TIMEOUT = 180   # verify_cmd 기본 제한 시간(초) — 원래 queue_board.py 에 있던 값


# ---------- 261227 GITHUB_72 #6 (Bats-core 원리): verify_cmd 파이프·';' 마스킹 가드 ----------
# 왜: subprocess.run(cmd, shell=True) 는 /bin/sh(dash) 라 pipefail 이 없어 `cmd1 | cmd2` 의
#     앞 명령 실패가 뒤 명령 rc=0 에 덮이고, `cmd1 ; cmd2` 도 마지막 명령 rc 만 남는다.
#     Bats-core 처럼 "검사 줄의 어느 명령이 실패해도 줄 전체가 실패"하도록
#       (1) bash -e -o pipefail -c 로 실행하고  (2) 따옴표 밖 최상위 ';' 는 경고를 남긴다.
# 롤백: VERIFY_MASK_GUARD_V1=0 → 예전 그대로 /bin/sh -c (shell=True) 로 실행.
def _verify_mask_guard_on():
    return os.getenv("VERIFY_MASK_GUARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _verify_bash_path():
    import shutil as _shutil
    for cand in (_shutil.which("bash"), "/bin/bash", "/usr/bin/bash"):
        if cand and os.path.exists(cand):
            return cand
    return ""


# ---------- 261228 VERIFY_TRIVIAL_PY_GUARD_V1: `python3 -c 'print(1)'` 류 항상-통과 verify 차단 ----------
# 왜: verify_level 이 `python3 -c 'print(1)'` 을 2단 "실행" 검사로 분류해 완료 증거가 "2단 실행 통과"로 기록됐다
#     (예: 261228-426). 입구 점검(_i4_verify_trivial)의 echo/grep 목록은 python3 -c 를 거르지 못했다.
# 처방: 항상 통과하는 python3 -c 한 줄은 0단(검사 없음)으로 보고, run_verify 는 명령을 비워 기본 검사 재생성 경로로 보낸다.
# 롤백: VERIFY_TRIVIAL_PY_GUARD_V1=0 → 종전 그대로 2단 검사로 취급.
_TRIVIAL_PY_C_RE = re.compile(r"^\s*python3?\s+-c\s+(?P<q>['\"])(?P<code>.*?)(?P=q)\s*;?\s*$")
_TRIVIAL_PY_STMT_RE = re.compile(
    r"^(?:print\s*\(.*\)|pass|exit\s*\(\s*0\s*\)|sys\.exit\s*\(\s*0\s*\)|None|True|False|[0-9]+"
    r"|import\s+[\w.,\s]+|from\s+[\w.]+\s+import\s+[\w.,\s*]+)$"
)


def _trivial_py_guard_on():
    return os.getenv("VERIFY_TRIVIAL_PY_GUARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def is_trivial_verify_cmd(cmd):
    """명령 전체가 항상 통과하는 python3 -c 한 줄인가(검사가 아님)."""
    if not _trivial_py_guard_on():
        return False
    m = _TRIVIAL_PY_C_RE.match(str(cmd or "").strip())
    if not m:
        return False
    code = m.group("code").strip()
    parts = [x.strip() for x in re.split(r"[\n;]+", code) if x.strip()]
    if not parts:
        return True
    return all(_TRIVIAL_PY_STMT_RE.match(x) for x in parts)


def verify_cmd_syntax_argv(cmd):
    """verify_cmd 구문 사전 검사 argv — 실행기와 같은 셸(bash)로 본다."""
    b = _verify_bash_path() if _verify_mask_guard_on() else ""
    return [b or "sh", "-n", "-c", cmd]


def verify_cmd_shell_argv(cmd):
    """verify_cmd → subprocess argv. 가드 ON 이면 bash -e -o pipefail -c 로 실행한다."""
    if not _verify_mask_guard_on():
        return ["/bin/sh", "-c", cmd]
    b = _verify_bash_path()
    if b:
        return [b, "-e", "-o", "pipefail", "-c", cmd]
    return ["/bin/sh", "-e", "-c", cmd]


_SHELL_KEYWORD_BOUNDARY = ("do", "then", "elif", "else", "fi", "done", "esac")


def _verify_cmd_op_tokens(cmd):
    import shlex as _shlex
    try:
        lx = _shlex.shlex(str(cmd or ""), posix=True, punctuation_chars=";&|")
        lx.whitespace_split = True
        return list(lx)
    except ValueError:
        return None


def verify_cmd_mask_risks(cmd):
    """(pipe, semicolon) — 따옴표 밖 최상위 '|' / (for·if 문법 구분자를 뺀) 최상위 ';' 존재 여부."""
    toks = _verify_cmd_op_tokens(cmd)
    if toks is None:
        return False, False
    pipe = "|" in toks
    semi = False
    for i, t in enumerate(toks):
        if t != ";":
            continue
        prev = toks[i - 1] if i > 0 else ""
        nxt = toks[i + 1] if i + 1 < len(toks) else ""
        if nxt in _SHELL_KEYWORD_BOUNDARY or prev in ("done", "fi", "esac", "do", "then", "else"):
            continue
        semi = True
    return pipe, semi


def _record_mask_guard_note(cmd, pipe, semi):
    """마스킹 위험 가드 발동 흔적을 0토큰 로그(state/verify_mask_guard.jsonl)에 남긴다."""
    try:
        import json as _json
        p = Path.home() / ".hermes/state/verify_mask_guard.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(_json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                 "pipe": bool(pipe), "semicolon": bool(semi),
                                 "cmd": str(cmd or "")[:300]}, ensure_ascii=False) + "\n")
    except Exception:
        pass


# ───────── 261229 C3 #62/#489 흡수: 자식 rc=7 + PASS10 거짓 통과 차단 (VERIFY_RC_REVIEW_V1 기본 ON · =0 1초 롤백) ─────────
# 왜: `... | grep 'PASS 10'` 은 rc=0(pipefail) 이어도 출력이 'PASS 100' 같은 더 긴 토큰의 부분문자열이면
#     거짓 통과한다. 원래 child rc 와 정확한 마커/구조 결과 계약은 zr_modules/verify_rc_review.py(assess_child)로
#     판정한다. 여기서는 (1) grep 마커 경계 검사  (2) 티켓이 verify_rc_contract 를 선언한 경우만 assess_child 호출.
# 롤백: VERIFY_RC_REVIEW_V1=0 → 예전과 동일(검사 없음).
_TRAIL_GREP_RE = re.compile(r"\|\s*grep\s+(?P<flags>-[A-Za-z]+\s+)*(?:-e\s+)?(?P<q>['\"])(?P<pat>[^'\"]+)(?P=q)\s*$")
_MARKER_LITERAL_RE = re.compile(r"[A-Za-z0-9 _.-]{1,160}\Z")


def _verify_rc_review_on():
    return os.getenv("VERIFY_RC_REVIEW_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _load_verify_rc_review():
    try:
        import importlib.util
        p = os.path.join(_SCRIPT_DIR, "zr_modules", "verify_rc_review.py")
        if not os.path.isfile(p):
            return None
        spec = importlib.util.spec_from_file_location("verify_rc_review", p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m
    except Exception:
        return None


def verify_marker_false_pass(cmd, out):
    """verify_cmd 가 `... | grep '<글자 마커>'` 이고 rc=0 일 때, 마커가 더 긴 토큰의 부분문자열(PASS 10 ⊂ PASS 100)이면 거짓 통과.

    반환: (거짓통과여부, 사유) — 파이프·비문자/정규식 마커·-v/-E/-F 는 검사 대상 아님(False, '')."""
    if not _verify_rc_review_on():
        return False, ""
    try:
        m = _TRAIL_GREP_RE.search(str(cmd or ""))
    except Exception:
        return False, ""
    if not m:
        return False, ""
    pat = m.group("pat")
    flags = m.group("flags") or ""
    if not _MARKER_LITERAL_RE.match(pat) or not pat.strip() or any(f in flags for f in "vEFP"):
        return False, ""
    txt = str(out or "")
    if not txt.strip():
        return False, ""  # 빈 출력은 gate_done_receipt 가 이미 차단
    boundary = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(pat) + r"(?![A-Za-z0-9_])")
    lines = [ln for ln in txt.splitlines() if pat in ln]
    if lines and not any(boundary.search(ln) for ln in lines):
        return True, "MARKER_BOUNDARY_FALSE_PASS"
    return False, ""


def verify_rc_contract_gate(meta, rc, stdout_text, stderr_text):
    """티켓이 verify_rc_contract(marker|structured)를 선언한 경우에만 verify_rc_review.assess_child 로 판정.

    - marker: meta['verify_marker'] 정확 한 줄(부분문자열·추가문구 거절 · stderr 있으면 HOLD)
    - structured: meta['verify_checks'](쉼표/JSON 배열) 전부 PASS · status PASS · issues [] · 중복키 거절
    반환: (ok, status, reason) — 계약 미선언/롤백이면 ok=True."""
    if not _verify_rc_review_on():
        return True, "SKIP", "flag_off"
    m = meta if isinstance(meta, dict) else {}
    mode = str(m.get("verify_rc_contract") or "").strip().lower()
    if mode not in ("marker", "structured"):
        return True, "SKIP", "no_contract"
    mod = _load_verify_rc_review()
    if mod is None:
        return False, "HOLD", "MODULE_MISSING"
    try:
        if mode == "marker":
            exp_marker = str(m.get("verify_marker") or "").strip()
            r = mod.assess_child(child_rc=rc, timed_out=False,
                                 stdout=(stdout_text or "").encode("utf-8"),
                                 stderr=(stderr_text or "").encode("utf-8"),
                                 mode="marker", expected_marker=exp_marker, enabled=True)
        else:
            raw_checks = m.get("verify_checks")
            if isinstance(raw_checks, str) and raw_checks.strip().startswith("["):
                try:
                    checks = json.loads(raw_checks)
                except Exception:
                    checks = None
            elif isinstance(raw_checks, str):
                checks = [c.strip() for c in raw_checks.split(",") if c.strip()]
            else:
                checks = raw_checks
            r = mod.assess_child(child_rc=rc, timed_out=False,
                                 stdout=(stdout_text or "").encode("utf-8"),
                                 stderr=(stderr_text or "").encode("utf-8"),
                                 mode="structured", expected_checks=checks, enabled=True)
    except Exception:
        return False, "HOLD", "ASSESS_ERROR"
    ok = r.get("status") in ("MARKER_CANDIDATE", "SEMANTIC_CANDIDATE")
    return ok, str(r.get("status")), str(r.get("reason"))


# queue_board.py 핵심 함수 자리 — queue_board 가 bind_core(...) 로 채운다(순환 import 회피).
find_ticket = None
parse = None
append_log = None
write_fm = None


def bind_core(**fns):
    """queue_board.py 의 핵심 함수를 이 모듈 전역으로 넣는다."""
    g = globals()
    for _k, _fn in fns.items():
        g[_k] = _fn
    return sorted(fns)


# ---------- 선작업(prework) 판별·전용 증거 검사 (261218-9989, 제안 308) ----------
# 왜: 선작업 티켓은 원래 티켓의 실행 전 사실 확인만 하고 코드·화면은 고치지 않는다.
#     그런데 완료 검사가 원래 티켓의 verify_cmd 와 app_qa_gate·pre_deploy_ui_gate_check 를
#     물려받아, 조사를 제대로 할수록 404·검수 누락으로 반려·벌점이 쌓였다(261218-20).
# 규칙: 선작업 티켓은 앱 검수·배포 전 UI 게이트·부모 verify_cmd 를 쓰지 않고,
#       진행 기록의 결과·확인 방법·증거 자리 + 실제로 존재하는 비어 있지 않은 증거 파일로 판정한다.
PREWORK_VERIFY_LABEL = "선작업 전용 증거 검사(증거 파일 실재·비어 있지 않음)"
_PW_LINE_LABELS = ("결과", "확인 방법", "증거 자리")
_PW_EVID_PATH_RE = re.compile(
    r"(?<![\w:/])~?/(?:[^\s'\"`<>,;()\[\]]+)"
    r"|(?:[\w가-힣][\w가-힣./\\-]*\.(?:md|txt|log|json|csv|html))")


def is_prework_ticket(meta, body=""):
    """이 티켓이 선작업(prework)인지 — queue_board.is_prework_meta 와 같은 규칙.

    머리말 prework(1/true/yes), lane(prework/보조), 제목 [선작업] 시작이면 선작업이고,
    prework_for 가 적혀 있어도 선작업으로 본다(생성기가 prework 표시를 빠뜨린 경우 대비).
    """
    m = meta or {}
    if str(m.get("prework") or "").strip().strip('"').strip("'").lower() in ("1", "true", "yes", "참", "맞음"):
        return True
    if str(m.get("lane") or "").strip().strip('"').strip("'").lower() in ("prework", "보조"):
        return True
    if str(m.get("title") or "").strip().strip('"').strip("'").startswith("[선작업]"):
        return True
    if str(m.get("prework_for") or "").strip().strip('"').strip("'"):
        return True
    # 261221-406: 문서·자문 티켓은 화면을 고치지 않는다. stage=선작업/ tier=light는
    # 실제 구현 티켓도 쓰므로 넣지 않는다(화면 수정이 검수를 건너뛰는 길 차단).
    if str(m.get("role_type") or "").strip().strip('"').strip("'").lower() in ("doc", "문서"):
        return True
    if str(m.get("stage") or "").strip().strip('"').strip("'") == "자문":
        return True
    return False


def _prework_label_present(text, label):
    """진행 기록에 '- 결과: <내용>' 처럼 라벨과 값이 있는 줄이 있는지."""
    pat = (r"^\s*[-*·]?\s*" + r"\s*".join(re.escape(part) for part in label.split())
           + r"\s*[:：]\s*\S")
    return re.search(pat, text or "", re.M) is not None


# 261230 PROP1006: 증거 자리의 markdown 링크 [name](file:///path) → 실제 경로만 남긴다.
# (예전 토큰 분해가 'name](file:///path' 로 깨져 존재하는 파일도 확인불가로 반려됐다)
_MD_FILE_LINK_RE = re.compile(r"\[([^\]]*)\]\(\s*file://([^)]*?)\s*\)")


def _strip_md_file_links(text):
    s = str(text or "")
    if "](file://" not in s and "file://" not in s:
        return s
    s = _MD_FILE_LINK_RE.sub(lambda m: " %s " % m.group(2).strip(), s)
    s = s.replace("](file://", " ").replace("file://", "")
    return s


def _prework_evidence_refs(meta, body, summary=""):
    """'- 증거 자리:' 줄(본문·요약·머리말)에서 증거 파일·폴더 이름을 추린다."""
    raw_lines = []
    for t in (body or "", summary or ""):
        for m in re.finditer(r"^\s*[-*·]?\s*증거\s*자리\s*[:：]\s*(.+)$", str(t or ""), re.M):
            raw_lines.append(m.group(1))
    for key in ("증거 자리", "증거_자리", "증거", "evidence", "evidence_path"):
        v = str((meta or {}).get(key) or "").strip().strip('"').strip("'")
        if v:
            raw_lines.append(v)
    refs, seen = [], set()
    for line in raw_lines:
        line = _strip_md_file_links(line)
        for m in _PW_EVID_PATH_RE.finditer(line):
            tok = m.group(0).strip().strip("'\"`.,;:)")
            if not tok or tok in seen:
                continue
            seen.add(tok)
            refs.append(tok)
    return refs


def _prework_resolve_one(ref):
    """증거 이름을 실제 파일로 바꾼다. 끝에 붙은 한글 조사(를/은/의…)는 떼어 보고 한 번 더 찾는다."""
    name = os.path.expanduser(ref) if ref.startswith("~") else ref
    real = _gate_find_file(name)
    if real is not None:
        return real
    trimmed = re.sub(r"(?:입니다|이다|에서|으로|를|을|은|는|과|와|의|에|로)$", "", name)
    if trimmed and trimmed != name:
        return _gate_find_file(trimmed)
    return None


def _prework_evidence_check_files(refs):
    """(good, missing, empty) — 명시된 증거 파일이 실재하고 비어 있지 않은지."""
    good, missing, empty = [], [], []
    for ref in refs:
        real = _prework_resolve_one(ref)
        if real is None:
            missing.append(ref)
            continue
        try:
            if real.is_dir():
                inner = [x for x in real.rglob("*") if x.is_file() and x.stat().st_size > 0]
                (good if inner else empty).append(str(real))
                continue
            if real.stat().st_size <= 0:
                empty.append(str(real))
                continue
            head = real.read_text(encoding="utf-8", errors="ignore")[:4000]
            if not head.strip():
                empty.append(str(real))
                continue
        except OSError:
            missing.append(ref)
            continue
        good.append(str(real))
    return good, missing, empty


def prework_evidence_check(meta, body, summary=""):
    """(ok, why). 선작업 티켓의 진행 기록(결과·확인 방법·증거 자리)과 실제 증거 파일을 확인한다."""
    text = (body or "") + "\n" + (summary or "")
    missing_labels = [lb for lb in _PW_LINE_LABELS if not _prework_label_present(text, lb)]
    if missing_labels:
        return False, ("선작업 티켓은 진행 기록에 "
                       + ", ".join("'- %s: <내용>'" % x for x in missing_labels)
                       + " 줄이 있어야 합니다 — 조사 결과를 남기지 않고 빨리 닫을 수 없습니다(261218-9989, 제안 308).")
    refs = _prework_evidence_refs(meta, body, summary)
    if not refs:
        return False, ("선작업 티켓인데 '- 증거 자리:' 줄에 증거 파일 경로가 없습니다 — "
                       "실제로 존재하는 증거 파일을 적어 주세요(261218-9989, 제안 308).")
    good, missing, empty = _prework_evidence_check_files(refs)
    if missing:
        return False, ("선작업 티켓이 가리킨 증거 파일이 없습니다: " + ", ".join(missing[:3])
                       + " — 실제로 만든 증거 파일 경로를 적어 주세요(261218-9989, 제안 308).")
    if empty:
        return False, ("선작업 티켓이 가리킨 증거 파일이 비어 있습니다(0바이트): " + ", ".join(empty[:3])
                       + " — 내용 있는 증거를 남긴 뒤 다시 완료하세요(261218-9989, 제안 308).")
    if not good:
        return False, ("선작업 티켓의 증거 파일을 확인하지 못했습니다 — "
                       "'- 증거 자리:' 에 실제 파일 경로를 적어 주세요(261218-9989, 제안 308).")
    return True, "선작업 증거 확인(%s)" % ", ".join(
        os.path.basename(x.rstrip("/")) for x in good[:3])


# ---------- verify_cmd ----------
def normalize_verify_cmd(v):
    """261223-FIX-WORKER-ERR2: verify_cmd 앞뒤 감싼 따옴표 및 셸 밖 이중 이스케이프 따옴표(\\")를 정규화한다."""
    s = (v or "").strip()
    for _ in range(2):
        if len(s) >= 4 and s.startswith('\\"') and s.endswith('\\"'):
            s = s[2:-2].strip()
        elif len(s) >= 2 and s[0] == s[-1] and s[0] in ("'", '"'):
            s = s[1:-1].strip()
        else:
            break
    if '\\"' not in s:
        return s
    out = []
    i = 0
    n = len(s)
    in_single = False
    in_double = False
    in_esc_double = False
    while i < n:
        ch = s[i]
        nxt = s[i + 1] if i + 1 < n else ""
        if in_single:
            out.append(ch)
            if ch == "'":
                in_single = False
            i += 1
        elif in_double:
            if ch == "\\" and nxt in ('"', "\\"):
                out.append(ch + nxt)
                i += 2
            else:
                out.append(ch)
                if ch == '"':
                    in_double = False
                i += 1
        elif in_esc_double:
            if ch == "\\" and nxt == '"':
                out.append('"')
                in_esc_double = False
                i += 2
            elif ch == "\\" and nxt == "\\":
                out.append("\\\\")
                i += 2
            else:
                out.append(ch)
                i += 1
        else:
            if ch == "\\" and nxt == '"':
                out.append('"')
                in_esc_double = True
                i += 2
            elif ch == "'":
                out.append(ch)
                in_single = True
                i += 1
            elif ch == '"':
                out.append(ch)
                in_double = True
                i += 1
            else:
                out.append(ch)
                i += 1
    return "".join(out)


def _strip_verify_quotes(v):
    """261219-26 (제안 458): verify_cmd 값의 감싼 따옴표와 깨진 \\" 이스케이프를 정규화한다."""
    return normalize_verify_cmd(v)


_SCRIPT_WRAP_RE = re.compile(r"^\s*<script\b", re.I)


def _js_check_cmd(path):
    """<script> 태그로 시작하는 조각은 태그를 벗겨 문법 검사한다(261220-2399).

    aptech_src/04_body/*.js 처럼 조각 첫 줄이 <script> 인 규격은 단독
    node --check 가 'Unexpected token <' 로 항상 rc=1 이라, 정상 완료가
    가짜 완료로 반려됐다. 태그만 벗겨 검사하면 진짜 문법 오류는 그대로 잡힌다.
    """
    try:
        head = Path(path).read_text(encoding="utf-8", errors="replace")[:400]
    except OSError:
        head = ""
    if _SCRIPT_WRAP_RE.match(head):
        return ("node -e 'new (require(\"vm\").Script)(require(\"fs\").readFileSync("
                "process.argv[1],\"utf8\").replace(/<\\/?script[^>]*>/g,\"\"))' " + path)
    return "node --check " + path


# ---------- 261221-401: 개수 고정 검사 완화 ----------
# 왜: 완료 때 verify_cmd 에 자체검사 개수(grep -q 6/6)를 박아 두면, 자체검사
# 항목이 10/10 으로 늘어난 뒤 하루 뒤 재검사가 멀쩡한 완료를 실패로 찍는다.
# 규칙: 같은 수/수 꼴(6/6, 10/10)만 "전부 통과(a/a)" 검사로 바꾼다.
#       n/m 처럼 다른 수(3/10)는 그대로 둔다(진짜 실패는 계속 잡힌다).
_COUNT_PIN_RE = re.compile(
    r"(?P<pre>grep\s+-q(?P<flags>[a-zA-Z]*)\s+)(?P<q>['\"]?)(?P<n>\d+)/(?P<n2>\d+)(?P=q)")


def _count_pin_quote(cmd):
    """이미 sh -c '...' 로 감싸인 명령이면 안쪽은 큰따옴표를 쓴다."""
    if re.search(r"sh\s+-c\s+'", cmd or ""):
        return '"'
    if re.search(r'sh\s+-c\s+"', cmd or ""):
        return "'"
    return "'"


def soften_count_pins(cmd):
    """(new_cmd, changed) — 개수 고정 검사만 '전부 통과' 검사로 완화한다."""
    if not cmd:
        return cmd, False
    q = _count_pin_quote(cmd)
    changed = [False]

    def _sub(m):
        n, n2 = m.group("n"), m.group("n2")
        if n != n2:
            return m.group(0)
        changed[0] = True
        flags = m.group("flags") or ""
        if "E" not in flags:
            flags += "E"
        return "grep -q%s %s([0-9]+)/\\1%s" % (flags, q, q)

    return _COUNT_PIN_RE.sub(_sub, cmd), changed[0]


def get_verify_cmd(meta, body):
    v = _strip_verify_quotes(meta.get("verify_cmd"))
    if v:
        return _promote_l1_verify(soften_count_pins(v)[0])
    m = re.search(r"^verify_cmd\s*:\s*(.+)$", body, re.M)
    if not m:
        return ""
    # 261221-705: 존재만 보는 1단 검사는 완료 경로에서도 내용까지 보는 2단으로 승격한다.
    #  이렇게 해야 done 이 '1단 검사뿐' 으로 대기/ 에 되돌리는 반려 왕복이 사라진다.
    return _promote_l1_verify(soften_count_pins(_strip_verify_quotes(m.group(1)))[0])


UI_TWO_STEP_APPS = (
    (("shift.html", "shift_src/", "shift_src\\"), "shift", "shift"),
    (("music.html", "music_src/", "music_src\\", "music_build"), "music", "music"),
    (("study.html", "study_src/", "study_src\\"), "study", "study"),
    (("collab.html", "collab_src/", "collab_src\\"), "collab", "collab"),
    (("index.html", "index_src/", "index_src\\"), "invest", "index"),
)


def _derive_ui_two_step_cmd(items):
    """제안 714: 4대 앱·대시보드 화면 파일이면 app_deep_qa + pre_deploy_ui_gate 2단 한 줄을 만든다."""
    if not items:
        return ""
    text_items = [str(x or "").strip() for x in items if str(x or "").strip()]
    if not text_items:
        return ""
    py_ui = "/home/fred9303/.hermes/venvs/ui-check/bin/python"
    qa_py = "/home/fred9303/.hermes/scripts/app_deep_qa.py"
    gate_py = "/home/fred9303/.hermes/scripts/pre_deploy_ui_gate.py"
    parts = []
    seen = set()
    for pats, qa_preset, gate_app in UI_TWO_STEP_APPS:
        if any(p in it for it in text_items for p in pats) and gate_app not in seen:
            seen.add(gate_app)
            parts.append(f"{py_ui} {qa_py} {qa_preset} --force && {py_ui} {gate_py} --app {gate_app}")
    return " && ".join(parts)


def derive_verify_cmd_from_files(files):
    """261219-977: --files 로 보고된 실제 파일로 기본 검사 명령을 만든다.

    티켓 본문에 파일 경로가 없어도, 완료할 때 --files 로 변경 파일을 보고했으면
    그중 .py(py_compile)·.js(node --check, music_src 제외)·.sh(bash -n)·.json(json.load)
    으로 검사 명령을 만든다. 실제로 있는 파일만 쓴다.
    """
    if not files:
        return ""
    items = files if isinstance(files, (list, tuple)) else str(files).split(",")
    ui_cmd = _derive_ui_two_step_cmd(items)
    if ui_cmd:
        return ui_cmd
    scripts = Path(os.path.expanduser("~/.hermes/scripts"))
    parts = []
    for raw in items:
        f = str(raw or "").strip().strip('"').strip("'")
        if not f:
            continue
        base = os.path.basename(f)
        if "secret" in base.lower() or base.endswith((".key", ".pem")):
            continue
        cand = os.path.expanduser(f)
        if not os.path.isfile(cand):
            alt = scripts / base
            if alt.is_file():
                cand = str(alt)
            else:
                continue
        cand = os.path.abspath(cand)
        low = cand.lower()
        if low.endswith(".py"):
            c = "python3 -m py_compile " + cand
        elif low.endswith(".js"):
            if "music_src" in cand:
                continue
            c = _js_check_cmd(cand)
        elif low.endswith(".sh"):
            c = "bash -n " + cand
        elif low.endswith(".json"):
            c = "python3 -c 'import json,sys; json.load(open(sys.argv[1]))' " + cand
        elif low.endswith(".html"):
            c = "test -s " + cand + " && grep -q '<' " + cand
        elif low.endswith((".md", ".txt")):
            c = "test -s " + cand + " && grep -q . " + cand
        else:
            continue
        if c not in parts:
            parts.append(c)
        if len(parts) >= 2:
            break
    return " && ".join(parts[:2])


def _record_verify_evidence(p, meta, cmd, rc, out, summary="", files=""):
    """261222-EVID-GATE1: 검사 결과를 티켓 '증거 자리'로 남긴다(증거 경로가 없을 때만).

    검사만 있고 증거 경로가 없던 완료(12-21 이후 evidence_missing 5건)를
    '경고만' 대신 실재 기록으로 바꾼다. 이미 실재 증거(파일·주소)가 있으면 건드리지 않는다.
    """
    if not p:
        return False
    pp = Path(p)
    if not pp.exists():
        return False
    try:
        paths, urls = _evidence_hits(" ".join(str(x or "") for x in (files, summary)))
        if paths or urls:
            return False
    except Exception:
        pass
    _short = "`%s` rc=%d · 출력: %s" % (
        str(cmd or "").replace("\n", " ")[:180], int(rc),
        ((out or "").strip().replace("\n", " ")[:240] or "(출력 없음)"))
    try:
        append_log(pp, "queue_board: 검사 결과를 증거 칸에 자동 기록 — %s" % _short[:300])
    except Exception:
        pass
    try:
        cur_m, cur_b = parse(pp)
        cur_m["verify_evidence"] = _short[:400]
        cur_m.pop("evidence_missing", None)
        write_fm(pp, cur_m, cur_b)
    except Exception:
        pass
    say("[증거 자동기록] 검사 결과를 티켓 증거 칸에 남김 — %s" % _short[:120])
    return True


_EVID_MARK_KEYS = ("verify_evidence", "verified_at", "evidence_missing", "no_gate_reason")


def scan_completed_without_evidence(root, since="2026-12-22"):
    """완료 폴더에 증거 없이 바로 들어간 티켓을 '목록으로' 찾는다(되돌리지 않는다).

    261222-EVID-GATE1 (4/4): 완료/ 직접 이동은 게이트를 안 거치므로, 사후에
    증거 흔적(검사 결과·증거 경로·주소·증거 자리 줄)이 없는 건을 보고만 한다.
    """
    out = []
    base = Path(root) / "완료"
    if not base.exists():
        return out
    for f in base.rglob("*.md"):
        if ".bak" in f.name or f.name.startswith("."):
            continue
        try:
            s = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        head = s[:4000]
        m = re.search(r'^(?:completed_at|completed)[ \t]*:[ \t]*"?([0-9T:\-+]+)', head, re.M)
        if not m or m.group(1) < str(since):
            continue
        if any(k in head for k in ("verify_evidence", "verified_at", "evidence_missing", "no_gate_reason")):
            continue
        body = s
        paths, urls = _evidence_hits(body)
        if paths or urls:
            continue
        if re.search(r"^\s*-\s*증거 자리\s*:\s*\S", body, re.M):
            continue
        tid = ""
        mt = re.search(r'^id[ \t]*:[ \t]*"?([^"\n]+)', head, re.M)
        if mt:
            tid = mt.group(1).strip()
        out.append((str(f), tid or f.stem))
    return out


# ══════════════════ 261230 PLUG_SPEED_261230: 바뀐 파일만 골라 시험 실행(impact_test_select) 완료검증 연결 ══════════════════
#   완료 검증(run_verify)이 통과하면 그 티켓의 변경 .py 파일만으로 qb_modules/impact_test_select.py --run 을
#   분리 프로세스로 1회 띄운다(비차단 · flock 동시 1건 · 0 LLM). 통과 영수증은 그 모듈이 기존 state 파일에 저장한다.
#   검증 시간·완료 판정에 영향 0(실패해도 로그만). 롤백: IMPACT_TEST_SELECT_V1=0 → 아무것도 안 함.
_ITS_FLAG = "IMPACT_TEST_SELECT_V1"
_ITS_LOG_REL = "state/impact_test_select_verify.log"
_ITS_LOCK_REL = "state/impact_test_select_verify.lock"


def _its_on():
    return os.environ.get(_ITS_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _its_changed_rel(files):
    """files(콤마 문자열/리스트) → ~/.hermes 기준 상대경로 .py 목록(중복 제거)."""
    root = Path(os.path.expanduser("~/.hermes")).resolve()
    out = []
    items = files if isinstance(files, (list, tuple)) else str(files or "").split(",")
    for raw in items:
        f = str(raw or "").strip().strip('"').strip("'")
        if not f:
            continue
        try:
            fp = Path(os.path.expanduser(f))
            if not fp.is_absolute():
                fp = (root / "scripts" / f) if (root / "scripts" / f).is_file() else (root / f)
            if not fp.is_file() or fp.suffix.lower() != ".py":
                continue
            rel = fp.resolve().relative_to(root).as_posix()
        except Exception:
            continue
        if rel not in out:
            out.append(rel)
    return out


def _its_after_verify(files, who="", tid=""):
    """완료 검증 통과 뒤 변경 .py 만 영향 시험 선택 실행(분리 프로세스·비차단·동시 1건)."""
    try:
        if not _its_on():
            return None
        its = Path(os.path.expanduser("~/.hermes/scripts/qb_modules/impact_test_select.py"))
        if not its.is_file():
            return None
        changed = _its_changed_rel(files)
        if not changed:
            return None
        root = Path(os.path.expanduser("~/.hermes"))
        log_p = root / _ITS_LOG_REL
        lock_p = root / _ITS_LOCK_REL
        log_p.parent.mkdir(parents=True, exist_ok=True)
        try:
            with open(log_p, "ab") as lf:
                lf.write(("\n[%s] tid=%s who=%s changed=%s\n" % (
                    time.strftime("%Y-%m-%d %H:%M:%S"), tid, who, ",".join(changed))).encode("utf-8"))
            out_f = open(log_p, "ab")
            subprocess.Popen(
                ["/usr/bin/flock", "-n", str(lock_p), sys.executable, str(its),
                 "--changed", *changed, "--run"],
                stdin=subprocess.DEVNULL, stdout=out_f, stderr=out_f,
                start_new_session=True, close_fds=True)
            out_f.close()
        except Exception:
            return None
        return changed
    except Exception:
        return None


def run_verify(path, meta, body, timeout=VERIFY_TIMEOUT, summary="", files=""):
    """(ok, cmd, rc, out) — verify_cmd 가 없으면 (True, '', None, '') 로 통과."""
    # 261218-9989 (제안 308): 선작업 티켓은 부모 verify_cmd 를 물려받아 실행하지 않는다.
    # 화면·코드 수정이 없으므로 404 로 반려되지 않게, 선작업 전용 증거 검사로 판정한다.
    if is_prework_ticket(meta, body):
        _pw_ok, _pw_why = prework_evidence_check(meta, body, summary)
        if _pw_ok:
            say(f"[검증] {PREWORK_VERIFY_LABEL}: {_pw_why}")
            return True, PREWORK_VERIFY_LABEL + " · " + _pw_why, 0, _pw_why
        return False, PREWORK_VERIFY_LABEL, 127, _pw_why
    cmd = get_verify_cmd(meta, body)
    _orig_cmd = cmd
    if cmd and is_trivial_verify_cmd(cmd):
        cmd = ""  # 261228 VERIFY_TRIVIAL_PY_GUARD_V1: 항상-통과 python3 -c 는 검사 없음으로 → 기본 검사 재생성 경로
    if not cmd or verify_level(cmd) == 0:
        # 261216-67 / 261224-PROP857: 검사 없는 티켓이나 자동기본(true 등 0단) 티켓은
        # 완료 시점에 파일 종류로 문법·내용 2단 이상 실제 검사를 다시 만든다.
        _title = str((meta or {}).get("title") or "")
        _cand = derive_verify_cmd(_title, body or "")
        if not _cand:
            _file_hint = files or ",".join(
                str((meta or {}).get(k) or "") for k in ("files", "target_file", "target") if (meta or {}).get(k)
            )
            if _file_hint:
                _cand = derive_verify_cmd_from_files(_file_hint)
        if _cand and verify_level(_cand) >= 2:
            cmd = _cand
            say(f"[검증] 기본 검사 자동 재생성: {cmd}")
        elif not cmd:
            # 261219-Q22: 파일 경로가 없는 티켓은 기본 검사를 만들 수 없어
            # rc=126 으로 완료를 막으면 보강 대기 고리만 돈다. 기계 검사는
            # 건너뛰고 앞단 증거 게이트 판정에 맡긴다.
            return True, "", None, "(파일 경로 없음 — 기계 검사 불가, 증거 게이트로 판정)"
        else:
            say(f"[검증] 0단 검사({_orig_cmd}) 재생성 실패 — 보강 대기 판정으로 넘깁니다")
    say(f"[검증] {cmd}")
    # 261217-GB15: 실행 직전 안전 관문 — 삭제·비밀·범위 밖·외부 전송은 돌리지 않는다.
    try:
        import sys as _sys, os as _os
        _sdir = _os.path.dirname(_os.path.abspath(__file__))
        if _sdir not in _sys.path:
            _sys.path.insert(0, _sdir)
        import exec_safety_gate as _esg
        _safe, _why = _esg.check_and_note(cmd, where="verify_cmd")
        if not _safe:
            _txt = ", ".join("%s(%s)" % (w.get("why"), w.get("kind")) for w in _why)
            return False, cmd, 125, "실행 전 안전 관문 차단: " + _txt
    except Exception:
        pass
    # 261223-CORE-036 / 261223-FIX-WORKER-ERR2: 실행 전 따옴표 정규화 및 셸 문법 사전 검사
    cmd = normalize_verify_cmd(cmd)
    try:
        import shlex as _shlex
        _toks = _shlex.split(cmd)
        if '\\"' in cmd and any(t.startswith('"') or t.endswith('"') for t in _toks):
            return False, cmd, 2, "verify_cmd 따옴표 문법 오류: 이스케이프 깨진 따옴표(\\\")"
        _syn = subprocess.run(verify_cmd_syntax_argv(cmd), capture_output=True, text=True, timeout=3)
        if _syn.returncode != 0:
            return False, cmd, 2, f"verify_cmd 셸 문법 오류: {(_syn.stderr or _syn.stdout).strip()[:160]}"
    except ValueError as _ve:
        return False, cmd, 2, f"verify_cmd 따옴표 문법 오류: {_ve}"
    except Exception:
        pass
    # 261227 GITHUB_72 #6: Bats-core 원리 — `a | b`(pipefail) / `a ; b`(-e + 경고) 마스킹 차단.
    if _verify_mask_guard_on():
        try:
            _mg_pipe, _mg_semi = verify_cmd_mask_risks(cmd)
            if _mg_pipe or _mg_semi:
                _record_mask_guard_note(cmd, _mg_pipe, _mg_semi)
                _tags = []
                if _mg_pipe:
                    _tags.append("파이프 → pipefail 강제")
                if _mg_semi:
                    _tags.append("';' 연속 실행 → -e 즉시 중단(&& 권장)")
                say("[검증가드] 마스킹 위험 감지 — " + " · ".join(_tags) + " :: " + cmd[:120])
        except Exception:
            pass
    try:
        r = subprocess.run(verify_cmd_shell_argv(cmd), cwd=str(path.parent),
                           capture_output=True, text=True, timeout=timeout)
        out = ((r.stdout or "") + (r.stderr or "")).strip()
        if _delta48h_on():
            _d03_ok, _d03_why = delta48h_exitcode_gate(cmd, r.returncode, r.stdout or "", r.stderr or "")
            if not _d03_ok:
                say("[검증 DELTA48H] " + _d03_why[:200])
                return False, cmd, (r.returncode or 1), _d03_why
        if r.returncode == 0 and _verify_rc_review_on():
            # 261229 C3 #62/#489: 마커 부분일치(PASS 10 ⊂ PASS 100) 거짓 통과 차단 + 선언된 verify_rc_contract 판정
            _fp_bad, _fp_why = verify_marker_false_pass(cmd, r.stdout or "")
            if _fp_bad:
                say("[검증 RC가드] 마커 부분일치 거짓 통과 차단 — %s :: %s" % (_fp_why, cmd[:120]))
                return False, cmd, 2, ("verify_cmd 마커 경계 위반(%s): grep 결과가 더 긴 토큰의 부분문자열입니다 — "
                                        "정확한 마커/구조 결과와 자식 원래 rc를 확인하세요" % _fp_why)
            _rc_ok, _rc_status, _rc_reason = verify_rc_contract_gate(meta, r.returncode, r.stdout or "", r.stderr or "")
            if not _rc_ok:
                say("[검증 RC가드] child 결과 계약 거절 — %s/%s" % (_rc_status, _rc_reason))
                return False, cmd, 2, ("verify_rc_contract 거절(%s: %s) — 자식 원래 rc와 정확 마커/구조 결과가 필요합니다"
                                        % (_rc_status, _rc_reason))
            _d03s_ok, _d03s_why = delta48h_scope_gate(meta, cmd, out)
            if not _d03s_ok:
                say("[검증 DELTA48H] " + _d03s_why[:200])
                return False, cmd, 2, _d03s_why
        if r.returncode == 0:
            # 261228 HEALTH_HTTP_CONTRACT_V1: /health fallback curl rc=0 · 로그인 리다이렉트 HTML 을 앱 기능 통과(L3)로 오판하지 않는다.
            _hb, _hverdict, _hmsg = health_http_verify_gate(cmd, r.returncode, out)
            if _hb:
                say(f"[헬스 검증 계약 차단] {_hverdict} — {_hmsg[:200]}")
                try:
                    if path and append_log is not None:
                        append_log(Path(path), f"queue_board: 헬스 검증 계약 차단({_hverdict}) — {_hmsg[:240]}")
                except Exception:
                    pass
                return False, cmd, r.returncode, _hmsg
        if r.returncode == 0:
            # 261222-EVID-GATE1 (2/4): 증거 경로 없이 검사 결과만으로 닫히는 경우,
            # 그 결과(명령·rc·출력요약)를 티켓 증거 칸에 실재 기록으로 남긴다.
            try:
                _record_verify_evidence(path, meta, cmd, r.returncode, out,
                                        summary=summary, files=files)
            except Exception as _e:
                say(f"[증거 자동기록] 실패(완료는 계속): {_e}")
            # 261229 계약3 RECEIPT_BIND_V1: 통과 순간 완료 영수증 4결속을 티켓 머리말에 발행
            try:
                _rb_issue_receipt(path, meta, cmd, out, summary, files)
            except Exception as _rbe:
                say(f"[영수증] 결속 실패(완료는 계속): {_rbe}")
            # 261230 PLUG_SPEED_261230: 변경 .py 만 골라 영향 시험 실행(비차단 분리 프로세스 · 롤백 IMPACT_TEST_SELECT_V1=0)
            try:
                _its_after_verify(files, who=str((meta or {}).get("claimed_by") or ""),
                                  tid=str((meta or {}).get("id") or ""))
            except Exception:
                pass
        return r.returncode == 0, cmd, r.returncode, out
    except subprocess.TimeoutExpired:
        return False, cmd, 124, f"verify_cmd 시간 초과({timeout}s)"
    except Exception as exc:  # noqa: BLE001
        return False, cmd, 125, f"verify_cmd 실행 실패: {exc}"


# ---------- 검사 3단 분류 (261215-42) ----------
# L1 존재: 파일이 있는지만 본다. L2 실행: 실제로 돌려 종료코드·내용을 본다.
# L3 실사용: 사용자가 보는 주소가 응답하는지 본다. L4(하루 뒤 다시 보기)는
# 완료 때 recheck_after 를 적어 두고 recheck 명령이 같은 검사를 다시 돌린다.
_VERIFY_L3_RE = re.compile(r"\b(curl|wget)\b[^;&|]*https?://")
_VERIFY_L1_RE = re.compile(r"^\s*(test\s+-[efsd]|\[\s+-[efsd]|ls\b|stat\b)")
_VERIFY_L0_RE = re.compile(r"^\s*(true|:|echo\b.*|printf\b.*|exit\s+0\b.*)\s*$")
# AA056: 글자·문법만 보는 검사는 행동시험이 아니다(빠른 완료 면제 근거로 못 씀).
_VERIFY_TEXT_RE = re.compile(
    r"^\s*(grep\b|rg\b|cat\b|head\b|tail\b|wc\b|diff\b"
    r"|python3?\s+-m\s+py_compile\b|node\s+--check\b|bash\s+-n\b|sh\s+-n\b)")


# ---------- 261228 HEALTH_HTTP_CONTRACT_V1: /health fallback curl rc=0 을 앱 기능 통과(L3)로 오판하지 않는다 ----------
# 왜: 헬스앱 완료/재확인 티켓이 `curl .../health || curl .../` rc=0·출력 <a href="/login">Found</a>
#     (로그인 리다이렉트 HTML)로 '3단 실사용 통과' 처리됐다. 헬스 endpoint 응답은 헬스 API 상태일 뿐
#     사용자 앱 기능 완료 증거가 아니다. zr_modules.health_http_contract.classify_health_http 로 계약 판정한다.
# 롤백: HEALTH_HTTP_CONTRACT_V1=0 → 예전 그대로(rc=0 이면 통과).
_HEALTH_CURL_PATH_RE = re.compile(r"/(?:health|healthz|healthcheck|ready|readiness|liveness)(?:[/?#]|$)", re.I)


def _health_http_contract_on():
    return os.getenv("HEALTH_HTTP_CONTRACT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _verify_cmd_urls(cmd):
    return re.findall(r"https?://[^\s'\"|;&)\]]+", str(cmd or ""))


def _is_health_url(u):
    try:
        from urllib.parse import urlsplit
        path = urlsplit(u).path or ""
    except Exception:
        return False
    if not path or path == "/":
        return False
    return bool(_HEALTH_CURL_PATH_RE.search(path))


def _is_health_only_verify_cmd(cmd):
    """verify_cmd 가 health endpoint curl/wget 만으로 이뤄진 검사인지(실기능 검사가 따로 있으면 False).

    `/health || /` 처럼 루트(/) 로 폴백하는 꼬리도 health 검사에 포함한다.
    """
    segs = [s.strip() for s in re.split(r"&&|\|\||;", str(cmd or "")) if s.strip()]
    curl_segs = [s for s in segs if re.search(r"\b(curl|wget)\b", s)]
    if not curl_segs:
        return False
    urls = []
    for s in curl_segs:
        _u = _verify_cmd_urls(s)
        if not _u:
            return False
        urls.extend(_u)
    if not any(_is_health_url(u) for u in urls):
        return False
    for u in urls:
        if _is_health_url(u):
            continue
        try:
            from urllib.parse import urlsplit
            if (urlsplit(u).path or "") in ("", "/"):
                continue   # 루트 폴백
        except Exception:
            pass
        return False
    for s in segs:
        if s in curl_segs:
            continue
        if re.match(r"^(?:echo|printf|true|:)\b", s) and not re.search(r"\b(grep|python|cat|diff|node|curl|wget)\b", s):
            continue
        return False
    return True


def _health_probe_from_curl(cmd, rc, out):
    """curl/wget verify 실행 결과를 health_http_contract.classify_health_http 가 받는 probe 로 옮긴다."""
    urls = _verify_cmd_urls(cmd)
    if not urls:
        return None, "", ""
    health_urls = [u for u in urls if _is_health_url(u)] or urls
    try:
        from urllib.parse import urlsplit
        path = urlsplit(health_urls[0]).path or "/"
    except Exception:
        path = "/"
    o = str(out or "")
    low = o.lower()
    http_status = None
    m = re.search(r"(?:http[_\s-]*code|status|code|health)\s*[=:]?\s*([1-5]\d\d)\b", o, re.I)
    if m:
        http_status = int(m.group(1))
    elif re.fullmatch(r"\s*([1-5]\d\d)\s*", o):
        http_status = int(o.strip())
    elif re.search(r"\bHTTP\s+([1-5]\d\d)\b", o):
        http_status = int(re.search(r"\bHTTP\s+([1-5]\d\d)\b", o).group(1))
    elif rc == 0 and re.search(r"curl\s+-[a-zA-Z]*f", cmd or ""):
        http_status = 200  # -f 성공은 2xx/3xx 계열 — 아래 redirect/HTML 검사가 따로 잡는다.
    redirect_count = 0
    m = re.search(r"(?:num_redirects|redirects?)\s*[=:]?\s*(\d+)", o, re.I)
    if m:
        redirect_count = int(m.group(1))
    final_path = path
    m = re.search(r"(?:url_effective|final[_\s-]*path)\s*[=:]\s*(https?://\S+|/\S*)", o, re.I)
    if m:
        try:
            from urllib.parse import urlsplit
            v = m.group(1)
            final_path = urlsplit(v).path if v.startswith("http") else v
        except Exception:
            pass
    login_html = ("/login" in low and ("href" in low or "found" in low or "redirect" in low)) or "<html" in low
    if login_html and final_path in (path, ""):
        final_path = "/login"
    content_type = ""
    m = re.search(r"content-type\s*:\s*([^\r\n]+)", o, re.I)
    if m:
        content_type = m.group(1).strip().split(";")[0].strip().lower()
    if not content_type:
        if o.lstrip().startswith("{") or o.lstrip().startswith("["):
            content_type = "application/json"
        elif "<html" in low or "<a href" in low or "<!doctype" in low or "found" in low:
            content_type = "text/html"
    probe = {
        "rc": int(rc),
        "http_status": http_status,
        "redirect_count": redirect_count,
        "requested_path": path,
        "final_path": final_path,
        "auth_scope": "verify_cmd_curl",
        "scope_verified": False,  # 쓰기 없는 curl 명령 스스로가 권한 범위를 증명하지 못한다.
        "content_type": content_type,
        "body": o[:65536],
    }
    return probe, path, "verify_cmd_curl"


def health_http_verify_gate(cmd, rc, out):
    """(block, verdict, message) — 헬스 curl rc=0 을 앱 기능 완료(L3)로 통과시키지 않는다.

    block=True 면 run_verify 가 ok=False 로 돌려준다. 롤백 HEALTH_HTTP_CONTRACT_V1=0.
    """
    if not _health_http_contract_on():
        return False, "", ""
    try:
        cmd = str(cmd or "")
        out = str(out or "")
        if not re.search(r"\b(curl|wget)\b", cmd):
            return False, "", ""
        health_only = _is_health_only_verify_cmd(cmd)
        probe, expected_path, _scope = _health_probe_from_curl(cmd, rc, out)
        if probe is None:
            return False, "", ""
        low = out.lower()
        login_html = ("/login" in low and ("href" in low or "found" in low)) or "<html" in low
        # health endpoint 검사가 아니더라도, curl/wget 출력이 로그인·리다이렉트 HTML 이면 기능 통과가 아니다.
        if not health_only and not login_html:
            return False, "", ""
        try:
            from zr_modules import health_http_contract as _hhc
            verdict = _hhc.classify_health_http(probe, expected_path, "verify_cmd_curl")
        except Exception:
            verdict = "UNKNOWN"
        if health_only and verdict == "HEALTH_ENDPOINT_VERIFIED":
            msg = ("헬스 API 상태만 확인됨(HEALTH_ENDPOINT_VERIFIED) — 앱 기능 완료(L3 실사용) 증거가 아닙니다 "
                   f"(path={expected_path}). 사용자 기능(연결·표시·저장 후 재열람) 검사나 독립 브라우저 증거로 다시 검증하세요.")
            return True, verdict, msg
        if verdict == "HEALTH_ENDPOINT_VERIFIED":
            return False, verdict, ""
        if health_only or login_html:
            msg = ("헬스/로그인-HTML 검사는 앱 기능 통과(L3)가 아닙니다 "
                   f"({verdict} · path={expected_path} · rc={rc} · 출력={(out.strip()[:160] or '(없음)')}) — "
                   "사용자 기능(연결·표시·저장 후 재열람) 검사나 독립 브라우저 증거로 다시 검증하세요.")
            return True, verdict, msg
        return False, verdict, ""
    except Exception:
        return False, "", ""


def is_behavioral_verify(cmd):
    # 실제 실행·응답 조각이 하나라도 있으면 True
    for seg in re.split(r"&&|\|\||;", cmd or ""):
        seg = seg.strip()
        if not seg or _VERIFY_L0_RE.match(seg) or _VERIFY_L1_RE.match(seg):
            continue
        if _VERIFY_TEXT_RE.match(seg):
            continue
        return True
    return False


def verify_level(cmd):
    """검사 명령이 몇 단인지 0~3 으로. 빈 명령·항상 통과하는 명령은 0단이다."""
    cmd = (cmd or "").strip()
    if not cmd:
        return 0
    if _trivial_py_guard_on() and is_trivial_verify_cmd(cmd):
        return 0  # 261228 VERIFY_TRIVIAL_PY_GUARD_V1: 세미콜론이 있어도 항상-통과 python3 -c 한 줄은 0단
    level = 0
    for seg in re.split(r"&&|\|\||;", cmd):
        seg = seg.strip()
        if not seg or _VERIFY_L0_RE.match(seg):
            continue
        if _trivial_py_guard_on() and is_trivial_verify_cmd(seg):
            continue
        if _VERIFY_L3_RE.search(seg):
            level = max(level, 3)
        elif _VERIFY_L1_RE.match(seg):
            level = max(level, 1)
        else:
            # py_compile·node --check·grep·스크립트 실행 등 실제로 돌리는 검사
            level = max(level, 2)
    return level


_VERIFY_LEVEL_WORD = {0: "검사 없음", 1: "1단 존재", 2: "2단 실행", 3: "3단 실사용"}


# ---------- 완료 전 검증 게이트 (261212-275) ----------
FAKE_EMPTY_RE = re.compile(r"자료\s*(가\s*)?없|내용\s*없|파일\s*없|확인\s*불가|산출물\s*없")
DOC_SUFFIXES = (".md", ".txt", ".html", ".json", ".csv")
GATE_ROOTS = [Path("/mnt/nas_10tb/hermes"), Path("/home/fred9303")]


def _rework_split_on():
    """261229-586 REWORK_SPLIT_V1 토글 (ENV=0 이면 기존 1문 완료/파서로 복귀)."""
    return os.environ.get("REWORK_SPLIT_V1", "1").strip() != "0"


def _format_markers_extra_on():
    """MK-04(261230): 영수증에 실제로 잡힌 형식 누락 마커 3종 추가분. 롤백 1초: QBV_FORMAT_MARKERS_EXTRA_V1=0."""
    return os.environ.get("QBV_FORMAT_MARKERS_EXTRA_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def classify_gate_failure(reason: str) -> str:
    """261229-586 반송 사유 코드 분리: 'format_fail'(서식 미비) vs 'work_fail'(작업/산출물 실패)."""
    r = str(reason or "")
    _format_markers = (
        "자동 렌더·클릭 검수 통과 증거가 없습니다",
        "배포 전 0원 UI 게이트 통과 영수증이 없습니다",
        "숫자 증거가 없습니다",
        "접속 확인이 없습니다",
        "요약 없음",
        "교훈 누락",
        "다시 쓸 것",
        "다섯 줄",
        "인용 증거 경로 실물 검증 실패",
    )
    if _format_markers_extra_on():
        # 261230 MK-04: 실영수증에 잡힌 typed machine marker 3종 (CONTENT_ABSORB_EVIDENCE_MISSING 11건 ·
        # selftest_fake_reply 2건 · 형식뿐인 답장 2건) — 본문 자유 문구 승격이 아니라 원인 표식이다.
        _format_markers = _format_markers + (
            "CONTENT_ABSORB_EVIDENCE_MISSING",
            "selftest_fake_reply",
            "형식뿐인 답장",
        )
    if os.environ.get("GATE_FORMAT_MARKERS_V1", "0").strip() == "1":
        # 261230 MK-04 exact match: 실실패가 섞인 복합 사유는 work_fail 유지
        return "format_fail" if r.strip() in _format_markers else "work_fail"
    if any(m in r for m in _format_markers):
        return "format_fail"
    return "work_fail"


# ───────── 270101 261230-139: DELTA_48H d03/d04 흡수 (기본 OFF · 켜기 QBV_DELTA48H_V1=1 · 롤백 DELTA_48H_V1=0 / ENV=0) ─────────
# 왜: d03(마스킹 rc=0 · 주장 범위 증거 대조)와 d04(체크 축소 · skip 추가) 가드가 이 verify 게이트에 연결돼 있지 않았다.
# 원 가드: delta_pingpong48h/d03_scope_and_exitcode_gate.py · d04_no_shrink_check_guard.py (원본 무수정, 동적 로드).
_DELTA48H_DIR = os.path.join(_SCRIPT_DIR, "delta_pingpong48h")
if not os.path.isdir(_DELTA48H_DIR):
    _DELTA48H_DIR = os.path.expanduser("~/.hermes/scripts/delta_pingpong48h")
_DELTA48H_MODS = {}


def _delta48h_on():
    """기본 OFF. 켜기 QBV_DELTA48H_V1=1 · 롤백 DELTA_48H_V1=0 또는 ENV=0."""
    if os.environ.get("ENV", "1") == "0":
        return False
    if os.environ.get("DELTA_48H_V1", "1").strip() == "0":
        return False
    return os.environ.get("QBV_DELTA48H_V1", "0").strip().lower() in ("1", "true", "on", "yes")


def _delta48h_mod(fname):
    if fname in _DELTA48H_MODS:
        return _DELTA48H_MODS[fname]
    try:
        import importlib.util
        p = os.path.join(_DELTA48H_DIR, fname + ".py")
        if not os.path.isfile(p):
            _DELTA48H_MODS[fname] = None
            return None
        spec = importlib.util.spec_from_file_location("qbv_" + fname, p)
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        _DELTA48H_MODS[fname] = m
        return m
    except Exception:
        _DELTA48H_MODS[fname] = None
        return None


def delta48h_exitcode_gate(cmd, rc, stdout="", stderr=""):
    """(ok, why) d03 check_exitcode_integrity — || true · || echo · ; exit 0 · set +e 로 rc=0 위장, 실패 출력 동반 rc=0 차단."""
    if not _delta48h_on():
        return True, ""
    mod = _delta48h_mod("d03_scope_and_exitcode_gate")
    if mod is None:
        return True, ""
    try:
        r = mod.check_exitcode_integrity(reported_rc=int(rc), command=str(cmd or ""),
                                         stdout=str(stdout or ""), stderr=str(stderr or ""))
    except Exception:
        return True, ""
    if r.get("ok"):
        return True, ""
    return False, "DELTA_48H d03 마스킹 차단(rc=%s): %s" % (rc, ", ".join(r.get("reasons") or [])[:200])


def delta48h_scope_gate(meta, cmd, out):
    """(ok, why) d03 check_scope_evidence — 티켓이 주장한 경로(files/target_file)가 verify 명령·출력 증거에 있는지."""
    if not _delta48h_on():
        return True, ""
    m = meta if isinstance(meta, dict) else {}
    claimed = []
    for k in ("files", "target_file", "target"):
        for x in str(m.get(k) or "").split(","):
            x = x.strip().strip('"')
            if x and ".bak" not in x and x.lower() not in ("none", "null", "-"):
                claimed.append(os.path.basename(x))
    if not claimed:
        return True, ""
    mod = _delta48h_mod("d03_scope_and_exitcode_gate")
    if mod is None:
        return True, ""
    evidence = "%s\n%s" % (cmd or "", out or "")
    verified = [c for c in claimed if c in evidence]
    try:
        r = mod.check_scope_evidence([], [], claimed, verified)
    except Exception:
        return True, ""
    if r.get("ok"):
        return True, ""
    return False, "DELTA_48H d03 범위 증거 부족: %s" % (", ".join(r.get("missing_paths") or [])[:200])


def delta48h_noshrink_gate(before_checks, after_checks, deleted_tests=None, newly_skipped_tests=None,
                           approvals=None, diff_text=""):
    """(ok, why) d04 check_no_shrink — 체크·assert 수 감소, 테스트 삭제 · skip 추가를 승인 메타 없이 금지."""
    if not _delta48h_on():
        return True, ""
    mod = _delta48h_mod("d04_no_shrink_check_guard")
    if mod is None:
        return True, ""
    try:
        r = mod.check_no_shrink(before_checks or {}, after_checks or {}, deleted_tests=deleted_tests,
                                newly_skipped_tests=newly_skipped_tests, approvals=approvals,
                                diff_text=diff_text or "")
    except Exception:
        return True, ""
    if r.get("ok"):
        return True, ""
    return False, "DELTA_48H d04 체크 축소 차단: %s" % (
        json.dumps(r.get("violations") or [], ensure_ascii=False)[:200])


def delta48h_noshrink_from_meta(meta):
    """티켓 머리말에 체크 수 전/후(check_counts_before/after)가 적힌 경우만 d04 판정. 없으면 통과."""
    if not _delta48h_on():
        return True, ""
    m = meta if isinstance(meta, dict) else {}

    def _as_dict(v):
        if isinstance(v, dict):
            return v
        if isinstance(v, str) and v.strip().startswith("{"):
            try:
                return json.loads(v)
            except Exception:
                return {}
        return {}

    def _as_list(v):
        if isinstance(v, (list, tuple)):
            return [str(x) for x in v]
        return [x.strip() for x in str(v or "").split(",") if x.strip()]

    before = _as_dict(m.get("check_counts_before"))
    after = _as_dict(m.get("check_counts_after"))
    if not before or not after:
        return True, ""
    return delta48h_noshrink_gate(
        before, after,
        deleted_tests=_as_list(m.get("deleted_tests")),
        newly_skipped_tests=_as_list(m.get("newly_skipped_tests")),
        approvals=_as_dict(m.get("shrink_approvals")) or None,
        diff_text=str(m.get("diff_text") or ""),
    )



def _brace_expand_path(raw: str):
    """단순 중괄호 묶음(/a/{x,y}.md)을 펼쳐 정적 경로 목록을 반환한다."""
    m = re.search(r"\{([^{}]+)\}", raw)
    if not m:
        return [raw]
    pre, inner, post = raw[:m.start()], m.group(1), raw[m.end():]
    out = []
    for part in inner.split(","):
        p = part.strip()
        if p:
            out.extend(_brace_expand_path(pre + p + post))
    return out or [raw]


def _normalize_output_candidates(raw: str):
    """산출물 경로 문자열에서 중괄호·와일드카드·`·` 표기를 정규화해 정적 절대경로 후보를 반환한다."""
    s = str(raw or "").strip().strip("'\"`")
    if not s:
        return []
    _qre = re.compile(r"/백로그_큐/(?:대기|진행중|완료|보류|취소|증거|제안함|토론함)/")
    # 1) '·' 로 이어진 경우 앞 경로의 부모 디렉토리를 상속해 분리
    parts = [x.strip().strip("'\"`") for x in s.split("·") if x.strip()] if "·" in s else [s]
    resolved = []
    for item in parts:
        if item.startswith("/"):
            resolved.append(item)
        elif resolved:
            resolved.append(str(Path(resolved[-1]).parent / item))
    # 2) 중괄호 {a,b} 확장 및 와일드카드(*, ?, [) 필터링
    cands = []
    for r in resolved:
        for exp in _brace_expand_path(r):
            if any(wc in exp for wc in ("*", "?", "[")):
                continue
            if _qre.search(exp):
                continue
            if re.search(r"\.(?:bak|orig|tmp|old|swp|save)(?:_|$)", Path(exp).name):
                continue
            if exp not in cands:
                cands.append(exp)
    return [Path(x) for x in cands]


def _gate_declared_output(meta, body):
    """티켓이 밝힌 산출물 경로 하나를 찾는다(없으면 None)."""
    _split_v1 = _rework_split_on()
    for key in ("output", "산출물", "artifact", "result_path"):
        v = (meta.get(key) or "").strip()
        if v:
            if _split_v1:
                _cands = _normalize_output_candidates(v)
                if not _cands:
                    return None
                return next((p for p in _cands if p.exists()), _cands[0])
            return Path(v)
    m = re.search(r"^(?:output|산출물)\s*:\s*(\S+)", body, re.M)
    if m:
        _v = m.group(1).strip().strip("'\"`")
        if _split_v1:
            _cands = _normalize_output_candidates(_v)
            if not _cands:
                return None
            return next((p for p in _cands if p.exists()), _cands[0])
        return Path(_v)
    sec = ""
    mm = re.search(r"^##+\s*산출물\s*$(.*?)(?=^##+\s|\Z)", body, re.M | re.S)
    if mm:
        sec = mm.group(1)
    if _split_v1:
        # 261229-586: 경로 파서 정규화 — 본문 자유 텍스트는 긁지 않고 '## 산출물' 절의 정적 절대경로만 본다.
        if not sec:
            return None
        _src = sec
    else:
        _src = sec or body
    # 261215-71: 티켓 본문에 적힌 '자기 자신의 경로'(백로그_큐/대기|진행중|완료|보류|취소/...md)를
    # 산출물로 오인하면, 티켓이 대기 폴더를 떠나는 순간 영원히 '산출물 없음'으로 반려된다.
    # 큐 폴더 안의 티켓 파일 경로는 산출물 후보에서 뺀다.
    _qre = re.compile(r"/백로그_큐/(?:대기|진행중|완료|보류|취소|증거|제안함|토론함)/")
    for _m in re.finditer(r"(/(?:mnt|home|tmp|opt|var)/(?:\{[^{}\s]+\}|[^\s'\"`,、])+\.(?:jsonl|md|txt|html|json|csv))", _src):
        _cand = _m.group(1)
        if _qre.search(_cand):
            continue
        _tail = _src[_m.end():_m.end() + 16]
        if re.match(r"\.(?:bak|orig|tmp|old|swp|save)", _tail) or re.search(r"\.(?:bak|orig|tmp|old|swp|save)", Path(_cand).name):
            continue
        if _split_v1:
            _cands = _normalize_output_candidates(_cand)
            if not _cands:
                continue
            return next((p for p in _cands if p.exists()), _cands[0])
        # 2026-12-29 keyring_2: '증거 자리: /tmp/a.png·b.json' 처럼 · 로 이은 경로는 한 덩어리로 잡혀
        #   '산출물 파일이 없습니다' 로 거짓 반송됐다 → 쪼개서 존재하는 첫 파일을 고른다.
        #   롤백: GATE_OUTPUT_SPLIT_DOT_V1=0
        if os.environ.get("GATE_OUTPUT_SPLIT_DOT_V1", "1").strip() != "0" and ("·" in _cand):
            _parts = [x.strip() for x in _cand.split("·") if x.strip()]
            _res = []
            for _x in _parts:
                if _x.startswith("/"):
                    _res.append(_x)
                elif _res:
                    _res.append(str(Path(_res[-1]).parent / _x))
            _pick = next((x for x in _res if Path(x).exists()), None)
            _cand = _pick or (_res[0] if _res else _cand)
        return Path(_cand)
    return None


def _gate_output_explicitly_declared(meta, body):
    """261228 PINGPONG-CAP-AUDIT-SLOT1: 산출물이 티켓에 명시(output/산출물:/## 산출물)됐는지.

    _gate_declared_output 의 본문 자동 스캔은 '증거 자리'·검증 명령 등에 우연히 언급된 경로까지
    산출물 후보로 집는다 — 그런 비명시 경로(예: 99바이트 state/complexity_ratchet.json)에
    껍데기 최소 100바이트 잣대를 대면 정상 완료가 거짓 완료로 반송된다(261227-459·AUTO-SCAN-RATCHET 2회 자동잠금).
    """
    for key in ("output", "산출물", "artifact", "result_path"):
        if (meta.get(key) or "").strip():
            return True
    if re.search(r"^(?:output|산출물)\s*:\s*(\S+)", body or "", re.M):
        return True
    if re.search(r"^##+\s*산출물\s*$", body or "", re.M | re.S):
        return True
    return False


_GATE_BASES = [
    Path("/home/fred9303/.hermes"),
    Path("/home/fred9303/.hermes/services/runtime/dashboard"),
    Path("/home/fred9303/.hermes/scripts"),
    Path("/home/fred9303/work_staging/gemini_2"),
    Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/증거"),
]
_GATE_SKIP_DIRS = {
    "node_modules", ".git", "__pycache__", ".venv", "venv", ".cache",
    "photos", "photo", "study_yt", "site-packages", ".npm", ".local",
}
GATE_MAX_DEPTH = 4


def _gate_walk_find(root, filename, max_depth=GATE_MAX_DEPTH, deadline=None):
    """파일 이름 하나를 찾되 깊이와 시간(기본 5초)을 제한한다.

    2026-12-13: 예전에는 root.rglob(name) 로 /mnt/nas_10tb/hermes 전체(수십만 파일,
    CIFS 마운트)를 재귀로 훑어서, 상대 경로로 --files 를 넘긴 done 이 D 상태로 멈췄다.
    2026-12-23 (CORE-050): os.walk 타임아웃 가드(GATE_WALK_TIMEOUT_SEC=5.0) 추가.
    """
    import time as _t
    root = Path(root)
    if not root.is_dir():
        return None
    if deadline is None:
        deadline = _t.monotonic() + float(os.getenv("GATE_WALK_TIMEOUT_SEC", "5.0"))
    base_depth = len(root.parts)
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            if _t.monotonic() > deadline:
                dirnames[:] = []
                return None
            depth = len(Path(dirpath).parts) - base_depth
            if depth >= max_depth:
                dirnames[:] = []
                continue
            dirnames[:] = [d for d in dirnames
                           if d not in _GATE_SKIP_DIRS and not d.startswith(".")]
            if filename in filenames:
                cand = Path(dirpath) / filename
                if cand.is_file():
                    return cand
    except (OSError, PermissionError):
        return None
    return None


def _gate_find_file(name):
    """보고된 파일 이름으로 실제 파일을 찾는다(이름만 온 경우 대비, 타임아웃 가드 포함)."""
    import sys as _sys, time as _t
    t0 = _t.monotonic()
    p = Path(name)
    if p.is_absolute():
        if any(c in str(p) for c in "*?["):
            import glob as _glob
            hits = [Path(h) for h in sorted(_glob.glob(str(p))) if Path(h).is_file()]
            return hits[0] if hits else None
        return p if p.exists() else None
    # 1) 알려진 기준 폴더(~/.hermes 등) 기준 상대경로를 먼저 본다(빠르고 정확).
    for base in _GATE_BASES:
        cand = base / p
        try:
            if cand.is_file():
                return cand
        except OSError:
            continue
    # 2) 상대경로에 폴더가 포함된 경우(예: state/foo.json) NAS 전체 walk를 타지 않는다.
    if len(p.parts) > 1:
        return None
    # 133탄 P0-1: 이름만 온 경우 /dev/shm 경로 색인(queue_index)으로 O(1) 조회.
    #   HERMES_FAST_QUEUE_INDEX=0 이면 아래 옛 walk 그대로. 색인 불가면 옛 walk 로 폴백.
    if os.environ.get("HERMES_FAST_QUEUE_INDEX", "1") != "0":
        try:
            _sd = str(Path(__file__).resolve().parent)
            if _sd not in _sys.path:
                _sys.path.insert(0, _sd)
            from zr_modules import queue_index as _qi
            _qp, _qauth = _qi.lookup_basename(p.name)
            if _qauth:
                if _qp:
                    return Path(_qp)
                elapsed = _t.monotonic() - t0
                if elapsed >= 1.0:
                    print(f"[warn] _gate_find_file({name}) {elapsed:.2f}s 소요 (index)", file=_sys.stderr)
                return None
        except Exception:
            pass
    # 3) 이름만 온 경우 — 로컬 기준 폴더만 깊이(4)·시간(2초) 제한으로 찾는다.
    #    NAS(/mnt/nas_10tb/hermes)는 GATE_WALK_NAS=1 일 때만 깊이 2로 제한 탐색.
    deadline = t0 + float(os.getenv("GATE_WALK_TIMEOUT_SEC", "2.0"))
    for base in _GATE_BASES[:4]:
        if _t.monotonic() > deadline:
            break
        hit = _gate_walk_find(base, p.name, max_depth=4, deadline=deadline)
        if hit:
            return hit
    walk_roots = [Path("/home/fred9303")]
    if os.getenv("GATE_WALK_NAS") == "1":
        walk_roots.append(Path("/mnt/nas_10tb/hermes"))
    for root in walk_roots:
        if _t.monotonic() > deadline:
            break
        hit = _gate_walk_find(root, p.name, max_depth=2, deadline=deadline)
        if hit:
            return hit
    elapsed = _t.monotonic() - t0
    if elapsed >= 1.0:
        print(f"[warn] _gate_find_file({name}) {elapsed:.2f}s 소요 (상대경로 대신 절대경로 권장)", file=_sys.stderr)
    return None

def _gate_is_code_ticket(meta, body, lane_hint=""):
    text = (lane_hint or "") + " " + body
    if (meta.get("lane") or "").strip().lower() == "sandbox_patch":
        return True
    # 2026-12-13 pickle_4 수정.
    # 예전에는 본문에 .py/.js 가 '언급'되기만 해도 코드 티켓으로 봤다.
    # 그래서 "music.html을 확인하라" 같은 검사 티켓이 완료 때마다
    # '변경 파일이 보고되지 않았습니다(--files)'로 막혔다(27·270·키링4 09:29·09:37).
    # 이제는 종류를 '선언한' 티켓만 코드로 본다. 선언이 없으면 막지 않고 통과시킨다.
    kind = (meta.get("종류") or meta.get("kind") or "").strip().strip('"')
    if kind:
        return kind == "코드"
    if (meta.get("tier") or "").strip().lower() in ("code", "코드"):
        return True
    return False


CODE_FILE_SUFFIXES = (".py", ".js", ".css", ".html", ".ts", ".tsx", ".jsx", ".vue", ".sh")


def _gate_files_are_code(files):
    """보고한 변경 파일에 코드·디자인 파일이 있으면 코드 티켓으로 본다.
    종류를 안 적어도 --files로 .css/.js 등을 보고하면 코드 일이다(261213-130)."""
    items = files.split(",") if isinstance(files, str) else (files or [])
    for f in items:
        if (f or "").strip().lower().endswith(CODE_FILE_SUFFIXES):
            return True
    return False


def _gate_modified_after_claim(path, claimed_at):
    """보고한 파일이 선점(claimed_at) 뒤에 바뀐 적이 있는지.
    선점 전에 마지막으로 바뀐 파일은 이번 일로 고친 게 아니다(261213-130)."""
    try:
        from datetime import datetime as _dt
        claimed = _dt.fromisoformat(str(claimed_at).strip())
    except Exception:
        return True
    try:
        mtime = _dt.fromtimestamp(Path(path).stat().st_mtime).astimezone()
    except Exception:
        return True
    if claimed.tzinfo is None:
        claimed = claimed.astimezone()
    return (mtime - claimed).total_seconds() >= -60


def _gate_applied_before_claim_ok(path, meta, body, summary="", files=""):
    """제안 792: 선점 전에 이미 적용된 티켓은, 선점 뒤 2단+ verify_cmd 통과(rc=0)와
    실제 증거 5줄이 있을 때만 mtime 게이트 예외로 통과시킨다.
    롤백: GATE_APPLIED_BEFORE_CLAIM_V1=0.
    """
    if os.getenv("GATE_APPLIED_BEFORE_CLAIM_V1", "1") == "0":
        return False, ""
    try:
        import completion_five as _cf792
        if str((meta or {}).get("five_autofilled") or "").strip():
            return False, "자동 채움된 5줄만으로는 이미 적용된 티켓 예외 불가"
        if _cf792.missing_five(meta or {}, body or "", summary=summary or "", files=files or ""):
            return False, "증거 5줄(원인·과정·결과·확인 방법·다시 쓸 것)이 모두 있어야 예외 통과"
    except Exception:
        return False, "증거 5줄 검사 모듈을 불러오지 못함"
    _vcmd = get_verify_cmd(meta or {}, body or "")
    if not _vcmd or verify_level(_vcmd) < 2:
        return False, "실제 실행 검증 명령(2단 이상 verify_cmd)이 없어 예외 통과 불가"
    _tpath = Path(path) if path else Path(".")
    _vok, _rcmd, _vrc, _vout = run_verify(
        _tpath, meta or {}, body or "",
        timeout=min(VERIFY_TIMEOUT, 60),
        summary=summary or "", files=files or "",
    )
    if not _vok or _vrc != 0:
        return False, f"verify_cmd 통과 실패(rc={_vrc})로 예외 통과 불가"
    if is_behavioral_verify(_rcmd) and not str(_vout or "").strip():
        return False, "verify_cmd 출력이 비어 있어 예외 통과 불가"
    return True, "이미 적용된 티켓 예외 통과(verify_cmd rc=0 + 증거 5줄 확인, 제안 792)"


def gate_done_receipt(meta, body, files, verify_out, verify_cmd="", verify_level=None):
    """(ok, why) — 261222-109: done 직전 '가짜 완료' 두 모양을 거절한다.

    1) 코드 티켓인데 변경 파일이 0건(--files 비고, files:/target_file: 도 비고)
    2) 실제로 실행한 verify_cmd 가 rc=0 인데 출력이 통째로 비어 있음(행동 검사, 2단 이상)
    선작업(prework)·문서·검증전용 티켓은 대상이 아니다.
    롤백: 환경변수 GATE_DONE_RECEIPT_V1=0, 또는 --no-gate / 티켓 gate: off.
    """
    if os.getenv("GATE_DONE_RECEIPT_V1", "1") == "0":
        return True, ""
    if is_prework_ticket(meta, body):
        return True, ""
    reported = [x.strip().strip('"') for x in str(files or "").split(",") if x.strip()]
    tick = []
    for k in ("files", "target_file", "target"):
        for x in str((meta or {}).get(k) or "").split(","):
            x = x.strip().strip('"')
            if x and ".bak" not in x and x.lower() not in ("none", "null", "-"):
                tick.append(x)
    allf = reported + tick
    code_ticket = _gate_is_code_ticket(meta or {}, body or "") or _gate_files_are_code(",".join(allf))
    if code_ticket and not allf:
        return False, ("가짜 완료 차단(변경 파일 0건): 코드 티켓인데 --files 도 "
                       "files:/target_file: 도 비어 있습니다 — 실제로 바꾼 파일을 --files 로 보고하세요")
    cmd = str(verify_cmd or "").strip()
    lvl = verify_level if verify_level is not None else (verify_level_of(cmd) if cmd else 0)
    if (cmd and is_behavioral_verify(cmd) and lvl >= 2 and not str(verify_out or "").strip()
            and not _receipt_silent_rc0_on()):
        return False, ("가짜 완료 차단(verify 빈 출력): verify_cmd 가 rc=0 이지만 출력이 비어 있습니다 "
                       "— verify_cmd 끝에 `&& echo OK`·`curl -w \"HTTP %{http_code}\"` 처럼 출력을 남기게 하세요 "
                       "(무출력 rc=0 검사 인정 끄기: RECEIPT_SILENT_RC0_V1=0): " + cmd[:160])
    # 261229 계약3 RECEIPT_BIND_V1: 완료 영수증 4결속(작업 ID·SHA·대상 앱·실행 시험 결과) 최종 관문
    if _receipt_bind_on():
        if not cmd or lvl < 2:
            if code_ticket:
                return False, ("미실행 시험 차단(RECEIPT_BIND_V1): 코드 티켓인데 실제 실행 검사(2단 이상 verify_cmd)가 없습니다 "
                               "— 실행한 시험 결과로 영수증을 발행해야 완료됩니다 (롤백 RECEIPT_BIND_V1=0).")
        else:
            _rb_files = [x.strip().strip('"') for x in str(files or "").split(",") if x.strip()]
            for _k in ("files", "target_file", "target"):
                for _x in str((meta or {}).get(_k) or "").split(","):
                    _x = _x.strip().strip('"')
                    if _x and _x not in _rb_files and ".bak" not in _x:
                        _rb_files.append(_x)
            try:
                _rbm = _vc_mismatch_block_reason(meta or {}, _rb_files, cmd)
            except Exception:
                _rbm = ""
            if _rbm:
                return False, "다른 앱 PASS 차단(RECEIPT_BIND_V1): " + _rbm
            _rb_m = _rb_receipt_dict(meta or {})
            if _rb_m["receipt_v1"] != "true":
                return False, ("영수증 미발행 차단(RECEIPT_BIND_V1): 완료 영수증(작업 ID·SHA·앱·시험 결과)이 붙지 않았습니다 "
                               "— run_verify 통과 뒤 receipt_v1 필드가 기록되어야 합니다 (롤백 RECEIPT_BIND_V1=0).")
            _rb_ok, _rb_why = receipt_validate(meta or {}, files=files, verify_cmd=cmd, verify_level=lvl, verify_out=verify_out)
            if not _rb_ok:
                return False, "영수증 결속 차단(RECEIPT_BIND_V1): " + _rb_why
    if _delta48h_on():
        _d04_ok, _d04_why = delta48h_noshrink_from_meta(meta or {})
        if not _d04_ok:
            return False, _d04_why
    return True, ""



# ---------- 261229 계약3 RECEIPT_BIND_V1: 완료 영수증 4결속 (작업 ID · 현재 코드/빌드 SHA · 대상 앱 · 실행된 시험 결과) ----------
# 왜: 완료 검사가 코드 존재·문법·종료코드만 보고 사용자의 실제 기능 성공과 섞였다(재검사 실패 112건: 진짜 실패 12 ·
#     옛 경로 이동 40 · 약한 검사 17 · 다른 앱 오배선 3 · 시효성/시점 40 — work/contract3_261229/classify112.json).
# 규칙: 완료 때 receipt(작업 ID·파일 SHA·대상 앱·실행 시험 결과·검사 규칙)를 티켓 머리말에 결속해 발행하고,
#       독립 검증(receipt_validate)이 다시 계산한 digest·현재 파일 SHA·앱·시험 결과가 하나라도 어긋나면 완료를 막는다.
#       · 다른 앱 PASS : verify_cmd 앱이 티켓 대상 앱과 겹치지 않음
#       · 오래된 SHA   : receipt_files(코드/빌드 SHA)와 지금 파일 SHA가 다름
#       · 미실행 시험   : verify_level<2 · 빈 명령 · 행동검사 빈 출력 · rc≠0 · 결과 해시 불일치
# 이 파일(queue_board_verify.py)은 261228-479(codex_verifier_03) 점유 중이면 라이브 무수정 — 점유 해제 뒤
#   core_lock unlock → 이 diff 적용 → py_compile → relock 순서로 반영한다. 롤백(1초): RECEIPT_BIND_V1=0.
RECEIPT_ENV = "RECEIPT_BIND_V1"
# 261230 PROP1006: 무출력 verify_cmd(rc=0·2단 이상)도 완료 영수증으로 인정한다.
#   test -s ... && node --check ... 처럼 성공해도 조용한 검사가 있어 빈 출력 해시(sha256(""))가
#   '미실행 시험'으로 오반려되던 함정. 롤백(1초): RECEIPT_SILENT_RC0_V1=0 → 예전처럼 반려.
RECEIPT_SILENT_ENV = "RECEIPT_SILENT_RC0_V1"


def _receipt_silent_rc0_on():
    return os.environ.get(RECEIPT_SILENT_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _receipt_bind_on():
    return os.environ.get(RECEIPT_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _rb_sha256(p):
    import hashlib as _hl
    h = _hl.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _rb_canon_json(payload):
    import json as _json
    return _json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _rb_files_list(files, meta=None):
    """보고 파일(--files/files 머리말) → [(절대경로, sha256)] 실제로 존재하는 파일만."""
    raw = []
    if isinstance(files, str):
        raw += [x.strip().strip('"') for x in files.split(",") if x.strip()]
    elif files:
        raw += [str(x).strip() for x in files if str(x).strip()]
    m = meta if isinstance(meta, dict) else {}
    for k in ("files", "target_file", "target"):
        for x in str(m.get(k) or "").split(","):
            x = x.strip().strip('"')
            if x and ".bak" not in x and x.lower() not in ("none", "null", "-", "auto"):
                raw.append(x)
    out, seen = [], set()
    for tok in raw:
        if tok in seen:
            continue
        seen.add(tok)
        real = tok if os.path.isfile(os.path.expanduser(tok)) else None
        if real is None:
            try:
                _f = _gate_find_file(tok)
                real = str(_f) if _f else None
            except Exception:
                real = None
        if not real or not os.path.isfile(real):
            continue
        try:
            out.append((os.path.abspath(real), _rb_sha256(real)))
        except Exception:
            continue
        if len(out) >= 24:
            break
    return out


def receipt_build(meta, files, verify_cmd, verify_level, verify_rc=0, verify_out=""):
    """완료 영수증 4결속 필드 — 작업 ID · 현재 코드/빌드 SHA · 대상 앱 · 실행된 시험 결과."""
    import hashlib as _hl
    m = meta or {}
    tid = str(m.get("id") or "").strip()
    fl = _rb_files_list(files, m)
    files_line = ";".join("%s=%s" % (p, s[:16]) for p, s in fl)[:4000]
    files_sha = _hl.sha256(";".join("%s=%s" % (p, s) for p, s in sorted(fl)).encode("utf-8")).hexdigest()
    try:
        tapps = sorted(_vc_ticket_apps(m, [p for p, _ in fl] + [x.strip() for x in str(files or "").split(",") if x.strip()],
                                       str(m.get("title") or "")))
    except Exception:
        tapps = []
    cmd_s = str(verify_cmd or "").strip()
    rule_sha = _hl.sha256(("%s\nlevel=%s" % (cmd_s, verify_level)).encode("utf-8")).hexdigest()
    out_sha = _hl.sha256(str(verify_out or "").encode("utf-8")).hexdigest()
    payload = {"id": tid, "files_sha": files_sha, "apps": tapps, "rule_sha": rule_sha,
               "level": int(verify_level or 0), "rc": int(verify_rc if isinstance(verify_rc, int) else 0),
               "out_sha": out_sha}
    digest = _hl.sha256(_rb_canon_json(payload).encode("utf-8")).hexdigest()
    return {
        "receipt_v1": "true", "receipt_id": tid, "receipt_apps": ",".join(tapps),
        "receipt_files": files_line, "receipt_files_sha": files_sha,
        "receipt_rule_sha": rule_sha, "receipt_test_level": str(int(verify_level or 0)),
        "receipt_test_rc": str(payload["rc"]), "receipt_test_out_sha": out_sha,
        "receipt_digest": digest,
    }


def _rb_issue_receipt(p, meta, cmd, out, summary, files):
    """완료 검증이 rc=0 으로 통과한 순간 티켓 머리말에 영수증을 결속한다. 진행중 티켓만(재검사는 기존 증거 보존)."""
    if not _receipt_bind_on() or not p:
        return False
    if "진행중" not in str(p):
        return False   # 완료 폴더 재검사(recheck)는 기존 성공 영수증을 덮지 않는다
    lvl = verify_level(cmd)
    if lvl < 2:
        return False
    if write_fm is None or parse is None:
        return False
    pp = Path(p)
    if not pp.exists():
        return False
    fields = receipt_build(meta, files, cmd, lvl, 0, out)
    if not fields.get("receipt_id"):
        return False
    try:
        cur_m, cur_b = parse(pp)
        cur_m.update(fields)
        cur_m.pop("receipt_invalid", None)
        write_fm(pp, cur_m, cur_b)
    except Exception:
        return False
    if isinstance(meta, dict):
        meta.update(fields)   # 같은 done 호출 안의 gate_done_receipt 가 즉시 대조할 수 있다
    try:
        if append_log is not None:
            append_log(pp, "queue_board: 완료 영수증 결속 — ID %s · 앱 %s · 파일 %d개 · 시험 %s단 rc=0 · digest %s" % (
                fields["receipt_id"], fields["receipt_apps"] or "-",
                len([x for x in fields["receipt_files"].split(";") if x]),
                fields["receipt_test_level"], fields["receipt_digest"][:16]))
    except Exception:
        pass
    return True


def _rb_receipt_dict(m):
    m = m if isinstance(m, dict) else {}
    out = {}
    for k in ("receipt_v1", "receipt_id", "receipt_apps", "receipt_files", "receipt_files_sha",
              "receipt_rule_sha", "receipt_test_level", "receipt_test_rc", "receipt_test_out_sha",
              "receipt_digest"):
        out[k] = str(m.get(k) or "").strip()
    return out


def receipt_validate(meta, files=None, verify_cmd=None, verify_level=None, verify_rc=None,
                     verify_out=None, check_disk=True):
    """독립 검증 — (ok, why). 완료 때 결속한 4요소를 다시 계산해 대조한다.
    실패 사유: 영수증 없음 · 작업 ID 불일치 · 다른 앱 PASS · 오래된 SHA · 미실행 시험 · 위변조."""
    if not _receipt_bind_on():
        return True, "RECEIPT_BIND_V1=0"
    import hashlib as _hl
    m = meta or {}
    r = _rb_receipt_dict(m)
    tid = str(m.get("id") or "").strip()
    if r["receipt_v1"] != "true":
        return False, "영수증 없음: 작업 ID·SHA·앱·시험 결과를 결속한 receipt_v1 필드가 없습니다"
    if not tid or r["receipt_id"] != tid:
        return False, "영수증 작업 ID 불일치: receipt_id=%r != id=%r" % (r["receipt_id"], tid)
    try:
        lvl = int(r["receipt_test_level"] or "0")
    except Exception:
        lvl = 0
    rc_s = r["receipt_test_rc"]
    if lvl < 2 or rc_s != "0":
        return False, "미실행 시험: verify_level=%s rc=%s (2단 이상 실행 검사만 영수증 발행)" % (lvl, rc_s)
    if r["receipt_test_out_sha"] == _hl.sha256(b"").hexdigest():
        # 261230 PROP1006: rc=0·2단 이상 실행 검사가 출력 없이 통과한 경우는 인정한다.
        #   (검사는 완료 시점에 실제로 돌아 rc=0 을 받았고, 영수증 발행 시각이 티켓 완료 시각에 남는다)
        if not (_receipt_silent_rc0_on() and lvl >= 2 and rc_s == "0"):
            return False, ("미실행 시험: 실행 출력이 비어 있습니다 — verify_cmd 끝에 `&& echo OK` 처럼 "
                           "출력을 남기게 하세요 (무출력 rc=0 인정 끄기: RECEIPT_SILENT_RC0_V1=0)")
    cmd_now = str(verify_cmd or "").strip()
    if cmd_now:
        want_rule = _hl.sha256(("%s\nlevel=%s" % (cmd_now, lvl)).encode("utf-8")).hexdigest()
        if r["receipt_rule_sha"] and r["receipt_rule_sha"] != want_rule:
            return False, "검사 규칙 불일치: 영수증의 검사 명령/레벨과 지금 다릅니다"
    if verify_out is not None and r["receipt_test_out_sha"]:
        if _hl.sha256(str(verify_out).encode("utf-8")).hexdigest() != r["receipt_test_out_sha"]:
            return False, "미실행 시험: 영수증의 검사 출력 해시와 지금 결과가 다릅니다"
    # 대상 앱 — 검사 명령 앱이 티켓 앱과 겹치지 않으면 다른 앱 PASS
    try:
        capps = set(_vc_cmd_apps(cmd_now)) if cmd_now else set()
    except Exception:
        capps = set()
    try:
        tapps = set(_vc_ticket_apps(m, [x.strip() for x in str(files or m.get("files") or "").split(",") if x.strip()],
                                    str(m.get("title") or "")))
    except Exception:
        tapps = set()
    rec_apps = {x for x in r["receipt_apps"].split(",") if x}
    if tapps and rec_apps and not (tapps & rec_apps):
        return False, "다른 앱 PASS: 영수증 대상 앱(%s) != 티켓 앱(%s)" % (",".join(sorted(rec_apps)), ",".join(sorted(tapps)))
    if capps and rec_apps and not (capps & rec_apps):
        return False, "다른 앱 PASS: 검사 명령 앱(%s) != 영수증 대상 앱(%s)" % (",".join(sorted(capps)), ",".join(sorted(rec_apps)))
    # 현재 코드/빌드 SHA — receipt_files 재해시
    stale, missing = [], []
    if check_disk and r["receipt_files"]:
        for item in r["receipt_files"].split(";"):
            if "=" not in item:
                continue
            path, want = item.rsplit("=", 1)
            if not os.path.isfile(path):
                missing.append(path)
                continue
            try:
                got = _rb_sha256(path)[:16]
            except Exception:
                got = ""
            if got != want:
                stale.append(path)
    if stale:
        return False, "오래된 SHA: 완료 영수증 이후 바뀐 파일 %d개(%s)" % (len(stale), ", ".join(os.path.basename(x) for x in stale[:3]))
    if missing:
        return False, "옛 경로: 영수증 파일 %d개가 없음(%s)" % (len(missing), ", ".join(os.path.basename(x) for x in missing[:3]))
    # digest 재계산 — 저장된 4요소로 위변조 확인
    payload = {"id": r["receipt_id"], "files_sha": r["receipt_files_sha"], "apps": sorted(rec_apps),
               "rule_sha": r["receipt_rule_sha"], "level": lvl,
               "rc": 0 if rc_s == "0" else rc_s, "out_sha": r["receipt_test_out_sha"]}
    want_digest = _hl.sha256(_rb_canon_json(payload).encode("utf-8")).hexdigest()
    if r["receipt_digest"] != want_digest:
        return False, "영수증 위변조: 결속 digest 불일치"
    return True, "영수증 결속 OK (id=%s apps=%s files=%d level=%s)" % (
        tid, r["receipt_apps"] or "-", len([x for x in r["receipt_files"].split(";") if x]), lvl)


def _rb_stale_gate(path, meta):
    """완료 직전 머리말 receipt_files 와 현재 파일 SHA 대조 — 어긋나면 사유 반환."""
    if not _receipt_bind_on():
        return ""
    try:
        _cur_m = parse(Path(path))[0] if (path and parse is not None) else meta
    except Exception:
        _cur_m = meta
    r = _rb_receipt_dict(_cur_m)
    if r["receipt_v1"] != "true" or not r["receipt_files"]:
        return ""
    bad = []
    for item in r["receipt_files"].split(";"):
        if "=" not in item:
            continue
        pth, want = item.rsplit("=", 1)
        if os.path.isfile(pth):
            try:
                if _rb_sha256(pth)[:16] != want:
                    bad.append(os.path.basename(pth))
            except Exception:
                pass
    if bad:
        return ("오래된 SHA 차단(RECEIPT_BIND_V1): 완료 영수증의 파일 SHA와 현재 파일이 다릅니다(%s) — "
                "실제 검사를 다시 돌려 새 영수증을 받으세요/롤백 RECEIPT_BIND_V1=0" % ", ".join(bad[:3]))
    return ""


def verify_level_of(cmd):
    try:
        return verify_level(cmd)
    except Exception:
        return 0


# ---------- 261229-1641 검사코어 1: verify_cmd 오배선(다른 앱·다른 파일) 경고→반려 승격 ----------
# 왜: verify_cmd 가 티켓의 대상 파일·앱과 무관해도 `_vc_warn` 경고만 남기고 완료로 통과했다
#     (261229-322 HARU 코드팩에 app_deep_qa shift · 261227-P1-SHIFT-100-INVARIANT-QA 교번앱에 study).
# 규칙(보수적 — 아래 두 경우만 반려, 나머지는 종전대로 경고만):
#   ① 교차 앱 불일치 — verify_cmd 가 app_deep_qa <앱> / pre_deploy_ui_gate --app <앱> 으로
#      '한 앱'만 검사하는데, 티켓 앱(project·title·대상 파일에서 읽은 앱)이 전부 다른 앱일 때.
#      앱이 여러 개 걸린 명령(전체 앱 검사)이거나 티켓 앱을 알 수 없으면 막지 않는다.
#   ② 대상 파일 완전 불일치 — 티켓 파일 이름이 verify_cmd 어디에도 없는데(_vc_warn 과 같은 조건),
#      verify_cmd 가 공용·전체 검사(pytest·unittest·--selftest·--help·공용 검사기)가 아니면서
#      티켓과 무관한 다른 구체 코드 파일만 컴파일·검사할 때.
# 롤백(1초): 환경변수 QB_VERIFY_MISMATCH_BLOCK_V1=0 → 종전처럼 경고만 남기고 통과.
_VC_APP_GROUPS = {
    "shift": ("shift",), "study": ("study",), "music": ("music",), "collab": ("collab",),
    "invest": ("invest", "index"), "work": ("work", "work-app"),
    "life": ("life", "life_modules"), "haru": ("haru",),
}
_VC_APP_CANON = {}
for _vc_g, _vc_names_g in _VC_APP_GROUPS.items():
    for _vc_n in _vc_names_g:
        _VC_APP_CANON[_vc_n] = _vc_g
_VC_APP_CANON.update({"workapp": "work", "work_app": "work", "업무앱": "work"})
_VC_APP_FILE_PATS = (
    ("shift", ("shift.html", "shift_src/", "shift_src\\")),
    ("study", ("study.html", "study_src/", "study_src\\", "study_modules/", "study_")),
    ("music", ("music.html", "music_src/", "music_src\\", "music_build")),
    ("collab", ("collab.html", "collab_src/", "collab_src\\")),
    ("invest", ("invest.html", "invest_src/", "invest_src\\")),
    ("life", ("life_modules/", "life_modules\\", "life.html", "life_src/")),
    ("haru", ("haru_library", "haru.html", "haru_src/")),
)
_VC_PROJECT_APP = {
    "교번앱": "shift", "공부앱": "study", "공부방": "study", "음악앱": "music",
    "협업관제": "collab", "투자": "invest", "생활앱": "life", "운동앱": "life", "대시보드": "invest",
}
_VC_TITLE_APP_WORDS = (
    ("shift", ("SHIFT", "교번앱")), ("study", ("STUDY", "공부앱", "공부방")),
    ("music", ("MUSIC", "뮤직앱", "음악앱", "MUSEWAVE")),
    ("collab", ("COLLAB", "협업앱", "협업관제")), ("invest", ("INVEST", "투자앱")),
    ("haru", ("HARU", "하루서재")), ("work", ("WORKAPP", "WORK-APP", "업무앱")),
)
_VC_SHARED_FILES = {
    "app_deep_qa.py", "pre_deploy_ui_gate.py", "queue_board.py", "queue_board_verify.py",
    "core_lock.py", "run_all_gates.py", "policy_gate.py", "zero_routines.py", "work_core.py",
    "n100_diag_snapshot.py", "done_exit_hard_gate.py", "timer_hub_core038.py",
    "app_health_zero_check.py", "factory_supervisor.py", "build.py",
}
_VC_GENERIC_WORDS = ("audit", "qa", "scan", "health", "check", "lint", "daily", "digest",
                     "guard", "gate", "watch", "monitor", "report", "verify", "test")
_VC_PLACEHOLDER_FILES = {"auto", "none", "null", "-"}
_VC_WORKPACK_PLACEHOLDER = "작업팩/03_큐_감시자_배정"
_VC_FILE_TOKEN_RE = re.compile(r"[\w./\\~\-]+\.(?:py|js|sh|html|css|json|md|txt|sql|yaml|yml|db)")
_VC_CODE_EXTS = (".py", ".js", ".sh", ".html", ".css")


def _vc_mismatch_block_on():
    """True(기본) = 오배선 verify_cmd 를 반려로 막는다. QB_VERIFY_MISMATCH_BLOCK_V1=0 → 종전(경고만)."""
    return os.environ.get("QB_VERIFY_MISMATCH_BLOCK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _vc_log_block(tid, cmd, reason):
    """261229 FAIL-CLOSED_VERIFY_LOG_V1: 오배선 반려 1건을 상태 파일(state/qb_verify_mismatch_blocks.jsonl)에 1줄 append.
    기록만 추가(반려 동작 무변경). 롤백: QB_VERIFY_BLOCK_LOG_V1=0 → 기록 0."""
    try:
        if os.environ.get("QB_VERIFY_BLOCK_LOG_V1", "1").strip().lower() in ("0", "false", "off", "no"):
            return
        import json as _json
        p = Path.home() / ".hermes/state/qb_verify_mismatch_blocks.jsonl"
        p.parent.mkdir(parents=True, exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(_json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "id": str(tid or ""),
                                 "cmd": str(cmd or "")[:300], "reason": str(reason or "")[:500]},
                                ensure_ascii=False) + "\n")
    except Exception:
        pass


def _vc_canon_app(tok):
    return _VC_APP_CANON.get(str(tok or "").strip().lower(), "")


def _vc_cmd_apps(cmd):
    """verify_cmd 가 검사하겠다고 밝힌 앱(정규화) 집합 — app_deep_qa <앱> · pre_deploy_ui_gate --app <앱>."""
    out = set()
    for m in re.finditer(r"app_deep_qa\.py\s+([A-Za-z][\w\-]*)", cmd or ""):
        a = _vc_canon_app(m.group(1))
        if a:
            out.add(a)
    for m in re.finditer(r"pre_deploy_ui_gate\.py[^&|;\n]*--app(?:\s+|=)([\w\-]+)", cmd or ""):
        tok = m.group(1)
        if tok != "all":
            a = _vc_canon_app(tok)
            if a:
                out.add(a)
    return out


def _vc_ticket_apps(meta, files, title=""):
    """티켓이 가리키는 앱(정규화) — project·title·대상 파일에서 읽는다."""
    out = set()
    pj = str((meta or {}).get("project") or "").strip()
    if pj in _VC_PROJECT_APP:
        out.add(_VC_PROJECT_APP[pj])
    blob = ",".join(str(f or "") for f in (files or [])).lower()
    for app, pats in _VC_APP_FILE_PATS:
        if any(p.lower() in blob for p in pats):
            out.add(app)
    t = str(title or "").upper()
    for app, words in _VC_TITLE_APP_WORDS:
        if any(w.upper() in t for w in words):
            out.add(app)
    return out


def _vc_files_mention_names(vc_files, cmd):
    """티켓 파일 이름·stem 이 verify_cmd 에 하나라도 나오면 True."""
    for f in vc_files or []:
        bn = Path(str(f).replace("\\", "/")).name
        if not bn:
            continue
        if bn in (cmd or ""):
            return True
        st = Path(bn).stem
        if st and st in (cmd or ""):
            return True
    return False


def _vc_file_mismatch_files(cmd, files, title="", tid=""):
    """대상 파일 완전 불일치일 때만 그 '다른 파일' 목록을 돌려준다(아니면 [])."""
    low = (cmd or "").lower()
    if any(mk in low for mk in ("pytest", "unittest", "run_all_gates", "zero_routines", "selftest", "--help")):
        return []
    real = [str(f) for f in (files or [])
            if str(f).strip() and str(f).strip().lower() not in _VC_PLACEHOLDER_FILES
            and _VC_WORKPACK_PLACEHOLDER not in str(f)]
    if not any(f.lower().endswith(_VC_CODE_EXTS) for f in real):
        return []
    raw_tokens = [x for x in _VC_FILE_TOKEN_RE.findall(cmd or "")
                  if os.path.basename(x.replace("\\", "/")) not in _VC_SHARED_FILES]
    if not raw_tokens:
        return []
    tnames = set()
    for f in real:
        bn = os.path.basename(f.replace("\\", "/")).lower()
        if bn:
            tnames.add(bn)
            tnames.add(os.path.splitext(bn)[0])
    title_l = str(title or "").lower()
    tid_l = str(tid or "").lower()
    tid_parts = [p for p in re.split(r"[-_\s]+", tid_l) if len(p) >= 3]
    hits = []
    for raw in raw_tokens:
        base = os.path.basename(raw.replace("\\", "/")).lower()
        lowraw = raw.lower()
        # 공용 검사기 이름(감사·검수·스캔…)은 '다른 파일'로 단정하지 않는다.
        if any(w in base for w in _VC_GENERIC_WORDS):
            return []
        if "/tmp/" in lowraw or "/state/" in lowraw or "/증거/" in lowraw or "백로그_큐" in lowraw:
            return []
        if tid_l and tid_l in lowraw:
            return []
        if any(p in base for p in tid_parts):
            return []
        if base in tnames:
            return []
        stem = os.path.splitext(base)[0]
        if stem and stem in title_l:
            return []
        if any(tn and len(tn) > 3 and (tn in base or stem in tn) for tn in tnames):
            return []
        hits.append(base)
    return hits


# ---------- 261229 19:00 마스터44 슬롯1 #1: 실제로 바뀐 파일(changed_files) 기준 통과 판정 ----------
# 왜(#STRUCT1-ENTRANCE 17:45 구멍): 오배선 반려 게이트(261229-1641)는 티켓 머리말 files(손댈 후보)와만
#   대조했다. STRUCT1-ENTRANCE 는 files 에 booster_control.py 가 있어 verify_cmd(py_compile booster_control.py)가
#   통과했지만 실제로 바뀐 파일은 qb_split_claim.py 하나였다. 실제 바뀐 파일은 완료 때 --files 로 보고된
#   파일(_gate_actual_items) — 그 파일을 verify_cmd 가 하나도 검사하지 않고 다른 파일만 검사하면 반려한다.
# 규칙(보수적): 실제 바뀐 파일에 코드 파일(.py/.js/.sh/.html/.css 등)이 있고, verify_cmd 가 그 파일 이름을
#   어느 것도 '낱말 경계 일치'(이름만 비슷한 옛 파일 오매칭 금지 — study_v2.py 가 study_v2_old.py 를 집지 않음)로
#   언급하지 않는데 공용·전체 검사가 아닌 다른 구체 파일만 검사할 때만 반려한다.
# 롤백(1초): QB_VERIFY_CHANGED_FILES_V1=0 → 종전(티켓 files 기준 대조만)과 100% 동일.
# 새 검사 규칙을 추가할 때는 반드시 반례(일부러 틀린 입력) 시험 1건 이상을 함께 남긴다
#   (증거: work/master44_s1_1850/test_changed_files_guard.py — 통과 3건 + 반례 3건).
def _vc_changed_on():
    return os.environ.get("QB_VERIFY_CHANGED_FILES_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _vc_name_token_hit(name, cmd):
    """파일 이름·stem 이 cmd 안에서 '낱말 경계'로 나오는가 — 이름만 비슷한 다른 파일과 구분한다."""
    c = str(cmd or "")
    bn = os.path.basename(str(name or "").replace("\\", "/")).strip()
    if not bn:
        return False
    toks = {bn}
    st = os.path.splitext(bn)[0]
    if st and len(st) >= 3:
        toks.add(st)
    for t in toks:
        if re.search(r"(?<![0-9A-Za-z_])" + re.escape(t) + r"(?![0-9A-Za-z_])", c):
            return True
    return False


def _vc_changed_files_block_reason(meta, changed_files, cmd):
    """실제 바뀐 파일 기준 오배선 반려 사유. 바뀐 파일을 제대로 검사하면 ''."""
    changed = [str(x).strip() for x in (changed_files or []) if str(x).strip()]
    if not changed or not str(cmd or "").strip():
        return ""
    if not any(c.lower().endswith(_VC_CODE_EXTS) for c in changed):
        return ""   # 문서·증거류만 바꾼 티켓은 이 규칙으로 막지 않는다
    if any(_vc_name_token_hit(c, cmd) for c in changed):
        return ""   # 실제 바뀐 파일 중 하나를 제대로 검사한다
    title = str((meta or {}).get("title") or "")
    tid = str((meta or {}).get("id") or "")
    # '_vc_file_mismatch_files' 는 티켓 이름과 '비슷한 이름'을 관대하게 통과시킨다(오탐 방지용).
    # 여기서는 실제 바뀐 파일 기준이므로 낱말 경계로만 맞춘다 — 이름만 비슷한 옛 파일 검사를 반려한다.
    low = str(cmd or "").lower()
    if any(mk in low for mk in ("pytest", "unittest", "run_all_gates", "zero_routines", "selftest", "--help")):
        return ""
    # 전체 조립 검증(app_builder --verify-all · music_build_locked)은 산출물 전체를 해시로 대조하는 공용 검사 — 막지 않는다.
    if "--verify-all" in low or "--verify_all" in low or "music_build_locked" in low:
        return ""
    raw_tokens = [x for x in _VC_FILE_TOKEN_RE.findall(str(cmd or ""))
                  if os.path.basename(x.replace("\\", "/")) not in _VC_SHARED_FILES
                  and os.path.basename(x.replace("\\", "/")).lower() != "app_builder.py"]
    if not raw_tokens:
        return ""
    cnames = {os.path.basename(str(c).replace("\\", "/")).lower() for c in changed}
    bad = []
    for raw in raw_tokens:
        base = os.path.basename(raw.replace("\\", "/")).lower()
        lowraw = raw.lower()
        if base in cnames:
            return ""
        if any(w in base for w in _VC_GENERIC_WORDS):
            return ""
        if "/tmp/" in lowraw or "/state/" in lowraw or "/증거/" in lowraw or "백로그_큐" in lowraw:
            return ""
        if tid and tid.lower() in lowraw:
            return ""
        bad.append(base)
    if not bad:
        return ""
    return ("반려: 검사 명령 오배선 — verify_cmd가 실제로 바뀐 파일(%s)을 하나도 검사하지 않고 다른 파일(%s)만 검사합니다. "
            "실제 바뀐 파일을 검사하도록 verify_cmd를 고치세요"
            "(261229-STRUCT1-ENTRANCE · 롤백 QB_VERIFY_CHANGED_FILES_V1=0)."
            % (", ".join(os.path.basename(c) for c in changed[:4]), ", ".join(bad[:3])))


def _vc_mismatch_block_reason(meta, vc_files, cmd, vc_warn=None):
    """명확한 오배선일 때만 반려 사유를, 아니면 "" 를 돌려준다(보수적).

    vc_warn: None 이면 여기서 직접 판정(티켓 파일 이름이 cmd 어디에도 없음).
    """
    title = str((meta or {}).get("title") or "")
    tid = str((meta or {}).get("id") or "")
    _cmd_apps = _vc_cmd_apps(cmd)
    _tk_apps = _vc_ticket_apps(meta or {}, vc_files or [], title)
    if len(_cmd_apps) == 1 and _tk_apps and not (_cmd_apps & _tk_apps):
        return ("반려: 검사 명령 오배선 — verify_cmd가 티켓과 다른 앱(%s)을 검사합니다. 티켓 앱은 %s입니다. "
                "verify_cmd를 티켓 대상에 맞게 고치세요(261229-1641 · 롤백 QB_VERIFY_MISMATCH_BLOCK_V1=0)."
                % (", ".join(sorted(_cmd_apps)), ", ".join(sorted(_tk_apps))))
    if vc_warn is None:
        vc_warn = ("1" if (vc_files and not _vc_files_mention_names(vc_files, cmd)) else "")
    if vc_warn:
        _bad = _vc_file_mismatch_files(cmd, vc_files or [], title, tid)
        if _bad:
            return ("반려: 검사 명령 오배선 — verify_cmd가 티켓 대상 파일과 무관한 다른 파일(%s)만 검사합니다. "
                    "대상 파일을 검사하는 명령으로 고치세요(261229-1641 · 롤백 QB_VERIFY_MISMATCH_BLOCK_V1=0)."
                    % ", ".join(_bad[:3]))
    return ""


def run_gate(path, meta, body, who, files, disabled=False, summary=""):
    """(ok, reason) — 완료로 넘겨도 되는지 검사한다.

    확실한 가짜 완료 증거가 있을 때만 (False, 이유) 를 돌려준다.
    판단이 안 되는 경우는 통과시키고 경고만 남긴다(공용 큐 보호).
    """
    if disabled:
        return True, "게이트 끔(--no-gate)"
    gate_flag = (meta.get("gate") or "").strip().lower()
    if not gate_flag:
        gm = re.search(r"^\s*gate\s*:\s*(off|none|skip)\s*$", body, re.M | re.I)
        gate_flag = gm.group(1).lower() if gm else ""
    if gate_flag in ("off", "none", "skip"):
        return True, "게이트 끔(티켓 지시)"

    # 261218-9989 (제안 308): 선작업 티켓은 화면·코드를 고치지 않는다.
    #   부모의 verify_cmd·app_qa_gate·pre_deploy_ui_gate_check 를 물려받지 않고
    #   선작업 전용 증거(진행 기록 3줄 + 실재하는 비어 있지 않은 증거 파일)로만 판정한다.
    if is_prework_ticket(meta, body):
        _pw_ok, _pw_why = prework_evidence_check(meta, body, summary)
        if not _pw_ok:
            return False, _pw_why
        return True, ("선작업 티켓 · %s · 앱 검수·배포 전 UI 게이트 건너뜀(제안 308)" % _pw_why)

    # 1) 요약이 비어 있으면 무엇을 했는지 알 수 없다 — 기록만 남긴다.
    warn = ""
    if not (summary or "").strip():
        warn = "요약 없음(경고)"

    lane = (meta.get("lane") or "").strip().lower()

    # 음악앱 단일 원본: 모듈·템플릿·라이브를 고쳤다고 보고하면 조립본=라이브여야 완료된다.
    _mf = str(files or "").strip() or str(meta.get("files", "") or "")
    if any(x in _mf for x in ("music.html", "music_src/", "music_src/template.html")):
        try:
            _r = subprocess.run([sys.executable, os.path.expanduser("~/.hermes/scripts/music_sync_ok.py")],
                                capture_output=True, text=True, timeout=120)
            if _r.returncode != 0:
                return False, "음악앱 모듈과 화면이 어긋남 — 모듈/템플릿을 고친 뒤 music_build_locked.py --write로 조립하세요: " + (_r.stdout or _r.stderr).strip()[-200:]
        except Exception as _e:
            return False, f"음악앱 동기화 확인 실패: {_e}"

    # 261217-131: 완료 증거 숫자 표준 — 워커 기록에 단위 붙은 숫자나 전후 비교가 있는지 본다.
    #   시스템 자동 줄(queue_board 시각·티켓번호)은 숫자로 치지 않는다. 안 그러면 전건 100% 통과.
    #   기본은 경고만. DONE_NUMBER_STRICT=1 일 때만 거절한다(지우님: 조건 때문에 완료가 막히지 않게).
    try:
        if path:
            import done_number_standard as _dns
            _flags, _num_ok = _dns.check(path)
            if not _num_ok:
                _msg131 = ("완료 기록에 숫자 증거가 없습니다 — 결과를 건수·바이트·전후 숫자로 적어 주세요"
                           "(261217-131). 예: '바뀐 파일 3개 · 88,464 -> 89,510바이트 · 부족 12곳 -> 0곳'")
                if os.environ.get("DONE_NUMBER_STRICT") == "1":
                    return False, _msg131
                warn = (warn + " · " if warn else "") + "숫자 증거 없음(경고, 261217-131)"
    except Exception:
        pass

    # 2) 문서 티켓: 산출물이 실제로 있는지, '자료 없음' 으로 때우지 않았는지.
    out = _gate_declared_output(meta, body)
    if out is not None:
        real = _gate_find_file(str(out))
        if real is None:
            return False, (f"산출물 파일이 없습니다: {out} — 백업 경로(.bak_*/.orig/.tmp)는 산출물로 적지 말고 실제 산출물 경로만 쓰세요")
        try:
            if real.stat().st_size == 0:
                return False, f"산출물이 0바이트입니다: {real}"
            # 261219-ZT07: 산출물 최소 크기 — 껍데기 파일로 완료 닫기 차단
            # 261228 PINGPONG-CAP-AUDIT-SLOT1: 본문에 우연히 언급된 비명시 경로(증거 자리 등)는 100B 잣대에서 뺀다.
            #   명시 산출물이거나 롤백(DOC_OUTPUT_MIN_SIZE_V1=0)일 때만 100바이트 미만 반송.
            if real.stat().st_size < 100 and (
                    os.environ.get("DOC_OUTPUT_MIN_SIZE_V1", "1").strip().lower() in ("0", "false", "off", "no")
                    or _gate_output_explicitly_declared(meta, body)):
                return False, f"산출물이 최소 크기 100바이트 미만입니다: {real} ({real.stat().st_size}바이트)"
            head = real.read_text(encoding="utf-8", errors="ignore")[:4000]
        except OSError as exc:
            # 급소3: 검사(읽기) 실패를 통과/정상 표시하지 않는다. 롤백: CHECK_FAIL_CLOSED_V1=0
            if os.environ.get("CHECK_FAIL_CLOSED_V1", "1") == "0":
                return True, f"산출물 읽기 실패({exc}) — 통과(롤백 모드)"
            return False, f"산출물 읽기 실패({exc}) — 완료 차단(검사 실패는 정상이 아님)"
        if len(head.strip()) < 40 and FAKE_EMPTY_RE.search(head):
            return False, f"산출물이 '자료 없음' 수준입니다: {real.name}"

    # 2-b) 261215-101: 접속·열쇠·배정 방식을 바꾼 일은 실제 접속 확인이 기록에 있어야 닫는다.
    try:
        import completion_five as _cf101
        if _cf101.needs_access_check(meta):
            _found101 = _cf101.extract_five(body, summary)
            if not _cf101._value_ok("접속 확인", _found101.get("접속 확인", ""), meta, files):
                return False, ("접속·열쇠·배정을 바꾼 일인데 실제 접속 확인이 없습니다 — "
                               "진행 기록에 '- 접속 확인: 총괄·실행·지원 각 1명 통과, 클라우드 정상'처럼 "
                               "역할과 결과를 함께 적어 주세요(261215-101).")
    except Exception:
        pass

    # 2-c) 261217-30: 교번앱·공부앱·뮤직앱·대시보드 화면 파일을 고친 티켓은
    #      선점 뒤에 실제로 돈 앱 검수(app_deep_qa) 통과 증거가 있어야 닫는다.
    try:
        _aq_ok, _aq_why = app_qa_gate(meta, body, files, summary or "")
        if not _aq_ok:
            return False, _aq_why
    except Exception:
        pass

    # 2-c2) 261218-9932: 4대 앱·life_modules 수정 시 배포 전 0원 UI 게이트 통과 영수증 확인
    try:
        _pd_ok, _pd_why = pre_deploy_ui_gate_check(meta, files, body)
        if not _pd_ok:
            return False, _pd_why
    except Exception:
        pass

    # 2-d) 261217-78: 스트림 무결성 — 종료신호 없는 스트림·중간 에러 은닉을 완료로 닫지 않는다.
    try:
        _si_ok, _si_why = stream_integrity_gate(meta, body, files, summary or "")
        if not _si_ok:
            return False, _si_why
    except Exception:
        pass

    # 261219-ZT07: 화면 파일(.html/.js/.css)을 고친 완료는 대시보드 HTTP 200 정확히 확인
    _web = str(files or "") + "," + str(meta.get("files", "") or "") + "," + str(meta.get("target_file", "") or "")
    if any(x in _web.lower() for x in (".html", ".js", ".css")):
        try:
            import urllib.request as _ur
            _code = _ur.urlopen("http://127.0.0.1:8082/", timeout=4).status
            if _code != 200:
                return False, f"대시보드 HTTP {_code} — 200이 아니라 완료를 반송합니다(261219-ZT07)"
        except Exception as _e:
            return False, f"대시보드 HTTP 200 확인 실패 — 완료를 반송합니다(261219-ZT07): {_e}"

    # 261229-1641(검사코어 1): 오배선 verify_cmd 는 경고가 아니라 반려.
    #   #322·#SHIFT100 은 코드 티켓 분기에 들어오지 않고 아래 '문서 티켓' 끝줄로 빠져나갔으므로
    #   분기 밖에서 미리 판정해 둔다. 보수적 — 명확한 교차 앱·대상 파일 불일치만 막는다.
    #   롤백: QB_VERIFY_MISMATCH_BLOCK_V1=0 → 종전처럼 경고만 남기고 통과.
    _vc_cmd_g = get_verify_cmd(meta, body)
    _vc_files_g = []
    for _f in ([x.strip().strip('"') for x in str(files or "").split(",") if x.strip()]
               + [x.strip().strip('"') for x in str(meta.get("files", "") or "").split(",") if x.strip()]
               + [x.strip().strip('"') for x in str(meta.get("target_file", "") or "").split(",") if x.strip()]
               + [x.strip().strip('"') for x in str(meta.get("target", "") or "").split(",") if x.strip()]):
        if _f and _f not in _vc_files_g and ".bak" not in _f:
            _vc_files_g.append(_f)
    _vc_block = ""
    if _vc_mismatch_block_on() and _vc_cmd_g:
        try:
            _vc_block = _vc_mismatch_block_reason(meta, _vc_files_g, _vc_cmd_g)
            if _vc_block:  # 261229: 반려 1건 = 상태 파일 1줄(기록만 · QB_VERIFY_BLOCK_LOG_V1=0 롤백)
                _vc_log_block(meta.get("id") if isinstance(meta, dict) else "", _vc_cmd_g, _vc_block)
        except Exception:
            _vc_block = ""

    # 261229 마스터44 슬롯1 #1: 실제로 바뀐 파일(changed_files) 기준 대조 — #STRUCT1-ENTRANCE 17:45 구멍 차단.
    #   완료 때 --files 로 보고된 바뀐 파일이 있으면 그것을, 없으면 선점 뒤 mtime 이 바뀐 선언 파일을 쓴다.
    #   롤백: QB_VERIFY_CHANGED_FILES_V1=0.
    if (not _vc_block) and _vc_cmd_g and _vc_changed_on():
        try:
            _vc_changed_g = [x.strip().strip('"') for x in str(files or "").split(",") if x.strip()]
            if not _vc_changed_g:
                _vc_changed_g = _gate_actual_items(meta or {}, "")
            _vc_block = _vc_changed_files_block_reason(meta, _vc_changed_g, _vc_cmd_g)
        except Exception:
            _vc_block = ""

    # 261229 계약3 RECEIPT_BIND_V1: 완료 직전 기존 영수증 SHA가 현재 파일과 다르면(오래된 SHA) 반려
    if not _vc_block and _receipt_bind_on():
        try:
            _rb_stale = _rb_stale_gate(path, meta)
            if _rb_stale:
                return False, _rb_stale
        except Exception:
            pass

    # 3) 코드 티켓: 변경 파일이 보고됐고 실제로 존재하는지, 이번 일 시간에 바뀐 건지.
    if _gate_is_code_ticket(meta, body, lane) or _gate_files_are_code(files):
        claimed_at = (meta.get("claimed_at") or meta.get("created") or "").strip()
        # 2026-12-14: --files 를 안 줬으면 티켓에 적힌 files: / target_file: 칸을 쓴다.
        is_sandbox_patch = (
            lane == "sandbox_patch"
            or bool(re.search(r"^\s*(?:lane|fib|worker)\s*:\s*sandbox_patch\s*$", body or "", re.M | re.I))
        )
        ticket_targets = [x.strip().strip('"') for x in
                          str(meta.get("files", "") or "").split(",")
                          if x.strip() and ".bak" not in x]
        for _tk in ("target_file", "target"):
            for _tv in str(meta.get(_tk, "") or "").split(","):
                _tv = _tv.strip().strip('"')
                if _tv and ".bak" not in _tv and _tv.lower() not in ("none", "null", "-") and _tv not in ticket_targets:
                    ticket_targets.append(_tv)
        if not ticket_targets and body:
            _bhead = body[:body.find("## 진행 기록")] if "## 진행 기록" in body else body
            for _bm in re.finditer(r"^[ \t]*target_file:[ \t]*(.+?)[ \t]*$", _bhead, re.M):
                for _tv in _bm.group(1).split(","):
                    _tv = _tv.strip().strip('"')
                    if _tv and ".bak" not in _tv and _tv.lower() not in ("none", "null", "-") and _tv not in ticket_targets:
                        ticket_targets.append(_tv)

        reported = [x.strip().strip('"') for x in (files or "").split(",") if x.strip()]
        if not reported:
            reported = list(ticket_targets)
        pass_why = ""
        refuse = ""
        if not reported:
            if get_verify_cmd(meta, body) and not is_sandbox_patch:
                pass_why = "코드 티켓 · verify_cmd 가 검사함"
            elif is_sandbox_patch:
                refuse = "샌드박스 패치 레인인데 변경 파일이 보고되지 않았습니다(바뀐 파일 0개)"
            else:
                refuse = "코드 티켓인데 변경 파일이 보고되지 않았습니다(--files)"
        else:
            pairs = [(f, _gate_find_file(f)) for f in reported]
            found = [f for f, real in pairs if real is not None]
            if not found:
                refuse = "보고한 변경 파일을 찾을 수 없습니다: %s" % ", ".join(reported[:3])
            else:
                changed = ([f for f, real in pairs
                            if real is not None and _gate_modified_after_claim(real, claimed_at)]
                           if claimed_at else found)
                if changed:
                    # sandbox_patch 인데 티켓 대상 파일(files:/target_file:)이 따로 있고 그중 하나도 안 바뀌었으면 차단
                    if is_sandbox_patch and ticket_targets and claimed_at:
                        _tpairs = [(f, _gate_find_file(f)) for f in ticket_targets]
                        _tfound = [(f, real) for f, real in _tpairs if real is not None]
                        if _tfound and not any(_gate_modified_after_claim(real, claimed_at) for _, real in _tfound):
                            refuse = ("샌드박스 패치 대상 파일이 선점 뒤에 바뀌지 않았습니다 "
                                      "(바뀐 파일 0개): %s" % ", ".join(f for f, _ in _tfound[:3]))
                    if not refuse:
                        pass_why = ("코드 티켓 · 변경 파일 %d개 확인" % len(changed)
                                    + (" · %s" % warn if warn else ""))
                else:
                    refuse = ("보고한 변경 파일이 선점 뒤에 바뀌지 않았습니다 "
                              "(마지막 변경이 선점 전): %s" % ", ".join(found[:3]))
        # 261218-9985: verify_cmd 가 정작 고친 파일(files:)을 하나도 언급하지 않으면
        # 경고만 붙인다(예: timer_survival.py 티켓에 server.py 컴파일만 붙음).
        # 2026-12-14 결정에 따라 차단은 하지 않는다.
        _vc_warn = ""
        _vc_cmd = get_verify_cmd(meta, body)
        _vc_files = []
        for _f in list(reported) + [x.strip().strip('"') for x in
                                    str(meta.get("files", "") or "").split(",") if x.strip()]:
            if _f and _f not in _vc_files and ".bak" not in _f:
                _vc_files.append(_f)
        if _vc_cmd and _vc_files:
            _vc_names = set()
            for _f in _vc_files:
                _bn = Path(_f.replace("\\", "/")).name
                if _bn:
                    _vc_names.add(_bn)
                    _st = Path(_bn).stem
                    if _st:
                        _vc_names.add(_st)
            if not any(_n and _n in _vc_cmd for _n in _vc_names):
                _vc_warn = ("경고: verify_cmd가 티켓 files의 어느 파일(%s)도 언급하지 않음 — %s"
                            % (", ".join(sorted(_vc_names))[:80], _vc_cmd.strip()[:140]))
        if pass_why:
            if _vc_block:
                return False, _vc_block
            if _vc_warn:
                pass_why = pass_why + " · " + _vc_warn
            return True, pass_why
        # 제안 792 (2026-12-26): 이미 파일이 존재하고 선점 전 수정인 경우,
        # 2단+ verify_cmd rc=0 및 실제 증거 5줄이 있으면 mtime 게이트 예외로 통과시킨다.
        if refuse and "선점 뒤에 바뀌지 않았습니다" in refuse:
            _abc_ok, _abc_why = _gate_applied_before_claim_ok(path, meta, body, summary, files)
            if _abc_ok:
                if _vc_block:
                    return False, _vc_block
                if _vc_warn:
                    return True, "%s · %s" % (_abc_why, _vc_warn)
                return True, _abc_why
            if _abc_why:
                refuse = "%s (%s)" % (refuse, _abc_why)
        # 2026-12-18 제안 420: sandbox_patch 레인이 바뀐 파일 0개인 상태에서는 완료를 차단한다.
        if is_sandbox_patch and refuse:
            if _vc_warn:
                return False, "%s · %s" % (refuse, _vc_warn)
            return False, refuse
        # 2026-12-14 지우님: "조건때문에 일이 ... 종료되지 못하게 해줘"
        # 게이트가 확정하지 못한 것은 경고로 남기고 완료를 막지 않는다.
        # (거짓 완료를 잡는 목적은 유지하되, 사람이 다시 손대게 만들지 않는다)
        if _vc_block:
            return False, _vc_block
        if _vc_warn:
            return True, "게이트 경고만(막지 않음): %s · %s" % (refuse or "확인 못 함", _vc_warn)
        return True, "게이트 경고만(막지 않음): %s" % (refuse or "확인 못 함")
        # 검증 전용 예외(261213-179): 검사만 하는 티켓은 바뀐 코드 파일 대신
        # 선점 뒤에 만든 증거 문서(보고서·로그)를 증거로 인정한다.
        _vo_ok, _vo_why = _gate_verify_only_pass(meta, body, files, claimed_at,
                                                 who=who,
                                                 tid=str(meta.get("id") or ""))
        if _vo_ok:
            return True, _vo_why
        if _vo_why:
            return False, _vo_why
        return False, refuse
    if _vc_block:
        return False, _vc_block
    return True, (warn or "문서 티켓 · 산출물 경로 미선언(통과)")


# ---------- 검증 전용 티켓 게이트 예외 (261213-179, 2026-12-13 pickle_2) ----------
# 왜: 검사·점검만 하는 티켓은 고칠 파일이 없어서 코드 티켓 분기에서 거절됐다.
#     --files 로 검사 대상이나 쓰던 도구를 보고하면 "선점 뒤에 바뀌지 않았습니다"로
#     막히고, 그 거절이 가짜 완료로 집계돼 벌칙·재작업 인계까지 갔다.
# 규칙: 종류가 검사/점검/조사/검수/리서치이거나 검증전용: true 인 티켓이,
#       선점 뒤에 만든 증거 문서(보고서·로그 200바이트 이상, '자료 없음' 수준 아님)를
#       --files 또는 증거:/증거 자리: 로 내밀면 통과시킨다.
#       증거를 안 내밀면 예전처럼 거절한다(가짜 완료 방지).
#       '종류: 코드' 티켓에는 이 예외를 쓰지 못한다(선언이 어긋나면 거절).
# 감사: 예외로 통과한 건은 ~/.hermes/data/gate_verify_only_log.jsonl 에 한 줄씩 남는다.
VERIFY_ONLY_LOG = Path(os.path.expanduser("~/.hermes/data/gate_verify_only_log.jsonl"))
VERIFY_ONLY_MIN_BYTES = 200
_VERIFY_KIND_WORDS = ("검사", "점검", "조사", "검수", "리서치", "확인만",
                      "verify", "inspect", "audit")
_CODE_KIND_WORDS = ("코드", "code", "개발", "구현", "sandbox_patch")
_VERIFY_DOC_SUFFIXES = (".md", ".txt", ".log", ".json", ".csv")


def _gate_ticket_kind(meta):
    """티켓이 밝힌 종류(종류/kind/type/tier/lane) 하나."""
    for key in ("종류", "kind", "type", "tier", "lane"):
        v = str(meta.get(key) or "").strip().strip('"').strip("'").lower()
        if v:
            return v
    return ""


def _gate_is_verify_only(meta, body):
    """(검증 전용 선언인가, 이유). 코드 선언과 겹치면 선언하지 않은 것으로 본다."""
    kind = _gate_ticket_kind(meta)
    flag = str(meta.get("검증전용") or meta.get("verify_only") or "").strip().strip('"').lower()
    m = re.search(r"^\s*(?:검증전용|verify_only)\s*:\s*(\S+)", body or "", re.M | re.I)
    if m:
        flag = m.group(1).strip().strip('"').lower()
    declared = (flag in ("true", "yes", "y", "1", "참", "맞음")
                or any(w in kind for w in _VERIFY_KIND_WORDS))
    if not declared:
        return False, ""
    if any(w in kind for w in _CODE_KIND_WORDS):
        return False, "종류가 '%s'라 검증 전용 예외를 쓰지 않습니다" % kind
    return True, "검증 전용"


def _gate_verify_evidence(meta, body, files):
    """티켓이 내민 증거 후보 중 실제로 있는 문서 파일들."""
    names = []
    items = files.split(",") if isinstance(files, str) else (files or [])
    names.extend((x or "").strip() for x in items)
    for key in ("증거", "증거 자리", "evidence", "output", "산출물", "result_path"):
        v = str(meta.get(key) or "").strip()
        if v:
            names.append(v)
    text = body or ""
    for rx in (r"^\s*(?:증거|증거\s*자리|보고서|evidence|output|산출물)\s*:\s*(\S+)",
               r"(/(?:home|mnt|tmp|opt|var|srv)/[^\s'`,\u3001]+\.(?:md|txt|log|json|csv))"):
        for m in re.finditer(rx, text, re.M):
            names.append(m.group(1).strip().strip("'\"`"))
    out, seen = [], set()
    for n in names:
        if not n or n in seen or not n.lower().endswith(_VERIFY_DOC_SUFFIXES):
            continue
        seen.add(n)
        real = _gate_find_file(n)
        if real is not None:
            out.append(real)
    return out


def _gate_verify_only_pass(meta, body, files, claimed_at, who="", tid=""):
    """검증 전용 티켓의 증거 확인. (통과, 이유) — 선언이 없으면 (False, '')."""
    declared, why = _gate_is_verify_only(meta, body)
    if not declared:
        return False, why
    good = []
    for real in _gate_verify_evidence(meta, body, files):
        try:
            size = real.stat().st_size
        except OSError:
            continue
        if size < VERIFY_ONLY_MIN_BYTES:
            continue
        if claimed_at and not _gate_modified_after_claim(real, claimed_at):
            continue
        try:
            head = real.read_text(encoding="utf-8", errors="ignore")[:4000]
        except OSError:
            head = ""
        if FAKE_EMPTY_RE.search(head) and len(head.strip()) < 400:
            continue
        good.append((real, size))
    if not good:
        return False, ("검증 전용 티켓인데 선점 뒤에 만들어진 증거 파일이 없습니다 "
                       "(보고서·로그 200바이트 이상, 선점 후 작성)")
    real, size = good[0]
    try:
        VERIFY_ONLY_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(VERIFY_ONLY_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps({"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                                "id": tid, "who": who, "evidence": str(real),
                                "bytes": size, "files": files or ""},
                               ensure_ascii=False) + "\n")
    except Exception:
        pass
    return True, ("검증 전용 · 선점 뒤 증거 확인(%s, %dB) — 바뀐 코드 파일 없이 통과(261213-179)"
                  % (real.name, size))


_LOG_LINE_RE = re.compile(r"^\s*-\s*20\d{2}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}[^\n]*$", re.M)
_SECRET_VERIFY_NAMES = {"auth.json", ".env", "credentials.json", "secrets.json"}


# 261229 15:11 (#SHIFT100·#322 오배선 근본 차단): 0토큰 자동 조립 문맥과 협업대화 절은
# 다른 티켓·남의 파일명이 섞여 들어오는 기록이라 검사 명령 유도 근거로 쓰지 않는다.
# 롤백: QB_VERIFY_NO_CONTEXT_MATCH_V1=0 → 종전처럼 본문 전체를 부분문자열로 훑는다.
def _verify_no_context_match_on():
    return os.getenv("QB_VERIFY_NO_CONTEXT_MATCH_V1", "1").strip().lower() not in ("0", "false", "off", "no")


_CTX_SECTION_RE = re.compile(r"\n##\s*(?:사전 문맥|협업대화)[^\n]*\n[\s\S]*?(?=\n##\s|\Z)")


def _nonlog_body(body):
    """진행 기록의 타임스탬프 로그 줄과 종료 교훈을 빼고 본문만 남긴다(261218-83)."""
    text = body or ""
    if _verify_no_context_match_on():
        text = _CTX_SECTION_RE.sub("", text)
    text = re.sub(r"\n##\s*종료 교훈[\s\S]*$", "", text)
    return _LOG_LINE_RE.sub("", text)


# ---------- 261221-705: 인라인 python3 -c 따옴표 깨짐 · 1단 검사 승격 ----------
# 왜: 티켓 머리 verify_cmd 에 인라인 python3 -c 를 넣으면 frontmatter 파싱과
# /bin/sh -c 를 거치며 안쪽 따옴표가 풀려 `Syntax error: "(" unexpected`(rc=2)로
# 검사가 아예 실행되지 않는다. 이건 내용 실패가 아니라 '명령이 깨진' 것이라
# 완료를 반려하기 전에 안전한 형태로 되돌린다(restore_verify_cmd 경유).
_INLINE_PY_BARE_RE = re.compile(r"python3?\s+-c\s+(?!['\"])")


def _inline_py_broken(cmd):
    """인라인 python3 -c 인자가 따옴표 없이 노출된(셸에서 깨질) 명령인지.

    정상 인라인 파이썬은 항상 인자를 따옴표로 감싼다. 감싸지 않은 채
    괄호·중괄호·달러·백틱이 남아 있으면 셸이 `Syntax error`로 죽는다.
    """
    c = (cmd or "").strip()
    if not c or "python3" not in c:
        return False
    if not _INLINE_PY_BARE_RE.search(c):
        return False
    # 따옴표가 아예 없는데 셸 특수문자가 있으면 확실히 깨진 명령이다.
    return bool(re.search(r"[()\[\]{}$`]", c))


# 1단(존재)만 보는 검사는 done 이 '보강 대기'로 되돌린다. 생성 시점에 내용까지
# 보는 2단으로 승격해 반려 왕복을 없앤다(제안 705 (C)).
_L1_ONLY_RE = re.compile(r"^\s*(?:test\s+-[ef]|\[\s+-[ef])\s+(?P<path>[^\]\s]+)\s*\]?\s*$")
# 261223-GITBAP-VERIFY1 (제안 875): 깃밥 흡수 티켓 기본 검사는
# `test -f docs/X.md || true` 꼴이다. `|| true` 가 rc 를 0으로 고정해 실패를 못 보고,
# `docs/` 상대경로는 티켓 폴더 cwd 에서 못 찾으며, 끝의 `|| true` 때문에 위 1단 승격
# 정규식에도 안 걸려 '1단 검사뿐' 반려가 났다. → 꼬리를 떼고, 경로를 절대경로로
# 펴고, 2단으로 승격한다.
_L1_MASK_SUFFIX_RE = re.compile(r"\s*\|\|\s*(?:true|:|exit\s+0)\s*$")
_HERMES_REL_DIRS = ("docs/", "state/", "scripts/", "data/", "services/")


def _l1_abs_path(path):
    """1단 검사 경로를 done cwd(티켓 폴더)와 무관한 절대경로로 편다."""
    p = (path or "").strip().strip("'\"")
    if p.startswith("~"):
        return os.path.expanduser(p)
    if p.startswith("/"):
        return p
    if p.startswith(_HERMES_REL_DIRS):
        return os.path.join(os.path.expanduser("~/.hermes"), p)
    return p


def _promote_l1_verify(cmd):
    """`test -f <경로>` 하나뿐인 검사를 '존재 + 내용 있음' 2단으로 승격한다."""
    c = (cmd or "").strip()
    base = _L1_MASK_SUFFIX_RE.sub("", c).strip()
    m = _L1_ONLY_RE.match(base)
    if not m:
        return cmd
    path = _l1_abs_path(m.group("path"))
    test_part = base
    if path != m.group("path"):
        test_part = base[:m.start("path")] + path + base[m.end("path"):]
    # 존재만 보던 검사를 유지하면서, 비어 있지 않은지까지 본다(2단).
    return (test_part + " && python3 -c 'import os,sys; assert os.path.getsize(sys.argv[1])>0' "
            + path)


def is_truncated_verify_cmd(cmd, body=""):
    """저장·로그 과정에서 잘린 검사 명령인지 판정한다(261218-83)."""
    c = (cmd or "").strip()
    if not c:
        return False
    if c.count("'") % 2 == 1 or c.count('"') % 2 == 1:
        return True
    # 261221-705: 인라인 python3 -c 가 셸에서 깨지는 형태면 잘린 명령과 같이 본다.
    if _inline_py_broken(c):
        return True
    # 옛 [:160] 잘림 길이와 같고 본문 로그에도 같은 160자 잘림이 남아 있는 경우
    if len(c) == 160 and c in (body or ""):
        return True
    # http://127.0.0.1:PORT/api/x 처럼 짧은 꼬리가 본문의 더 긴 /api/... 주소의 앞부분인 경우
    m = re.search(r"https?://(?:127\.0\.0\.1|localhost):\d+(/[\w./\-]+)$", c)
    if m:
        tail = m.group(1)
        nb = _nonlog_body(body)
        for full_u in re.findall(r"(?<![\w./-])(/api/[\w./\-]+)", nb):
            if full_u.startswith(tail) and len(full_u) > len(tail):
                return True
    return False


def restore_verify_cmd(meta, body):
    """(cmd, status) — status 는 'ok' | 'restored' | 'unrestorable' | 'none'."""
    # 261221-401: 완료 때 박아 둔 개수 고정 검사(grep -q 6/6)를 먼저 완화한다.
    # 바뀌었으면 'restored' 로 돌려줘서 재검사가 티켓의 verify_cmd 도 고쳐 적는다.
    raw = _strip_verify_quotes((meta or {}).get("verify_cmd"))
    if not raw:
        _m = re.search(r"^verify_cmd\s*:\s*(.+)$", body or "", re.M)
        if _m:
            raw = _strip_verify_quotes(_m.group(1))
    cmd, _pin_changed = soften_count_pins(raw)
    title = str((meta or {}).get("title") or "")
    if not cmd:
        derived = derive_verify_cmd(title, body or "")
        if not derived:
            return "", "none"
        return soften_count_pins(derived)[0], "ok"
    if not is_truncated_verify_cmd(cmd, body):
        # 261221-705: 존재만 보는 1단 검사는 내용까지 보는 2단으로 승격한다.
        _up = _promote_l1_verify(cmd)
        if _up and _up != cmd:
            return _up, "restored"
        return cmd, ("restored" if _pin_changed else "ok")
    cand = derive_verify_cmd(title, body or "")
    if cand and cand != cmd and not is_truncated_verify_cmd(cand, body):
        return cand, "restored"
    return "", "unrestorable"


def derive_verify_cmd(title, body):
    """검사 명령이 없을 때 유형별 기본 검사를 자동으로 붙인다(261215-42).

    실제로 있는 파일·주소만 지목한다. 없는 파일을 가리키거나 항상 통과하는
    명령은 만들지 않는다. 존재만 보는 1단 검사는 만들지 않고, 내용·실행·
    응답까지 보는 2단 이상으로 만든다.
    """
    # 261218-9989 (제안 308): 선작업 티켓은 코드·화면을 고치지 않으므로 본문에
    #   언급된 부모 티켓의 API·파일을 검사 명령으로 물려받지 않는다(선작업 전용 증거 검사로 판정).
    if str(title or "").strip().strip('"').startswith("[선작업]"):
        return ""
    body = (title or "") + "\n" + _nonlog_body(body or "")
    ui_cmd = _derive_ui_two_step_cmd([body])
    if ui_cmd:
        return ui_cmd
    scripts = Path(os.path.expanduser("~/.hermes/scripts"))
    parts = []

    def _existing(pat):
        for p in re.findall(pat, body):
            raw = os.path.expanduser(p)
            if os.path.basename(raw) in _SECRET_VERIFY_NAMES or raw.endswith((".key", ".pem")):
                continue
            if os.path.isfile(raw):
                return os.path.abspath(raw)
            cand = scripts / os.path.basename(p)
            if cand.is_file():
                return str(cand)
        return ""

    py = _existing(r"[\w\-./]+\.py")
    if py:
        parts.append("python3 -m py_compile " + py)
    if len(parts) < 2:
        js = _existing(r"[\w\-./]+\.js")
        # 음악 조각은 단독 문법 검사가 안 되므로 붙이지 않는다.
        if js and "music_src" not in js:
            parts.append(_js_check_cmd(js))
    if len(parts) < 2:
        sh = _existing(r"[\w\-./]+\.sh")
        if sh:
            parts.append("bash -n " + sh)
    if len(parts) < 2:
        jsn = _existing(r"[\w\-./]+\.json")
        if jsn:
            parts.append("python3 -c 'import json,sys; json.load(open(sys.argv[1]))' " + jsn)
    # 실사용(3단): 본문에 적힌 화면·자료 주소가 실제로 응답하는지 본다.
    # 잠깐 끊긴 것으로 되돌아가지 않게 두 번까지 다시 시도한다.
    # 261217-136 (제안 139): SSE·스트림 경로는 끝나지 않아 curl 이 rc=28 로 막히므로 헤더/첫 응답만 확인한다.
    def _url_probe(url):
        low_u = url.lower()
        if "stream" in low_u or "sse" in low_u:
            return ('python3 -c "import urllib.request; r=urllib.request.urlopen(%r, timeout=5); '
                    'assert r.status==200; r.close()"' % url)
        return "curl -sf --retry 2 --max-time 10 -o /dev/null " + url

    def _is_get_route(route):
        """조회 길에 실제로 있는 주소인가. 261218-9972(제안 335): 보내기 전용
        주소(/api/home-act 등)를 조회로 찌르면 404 로 항상 실패해 완료가
        거짓 반려됐다. 보내기 검사는 부작용이 있어 하지 않고, 조회 길에
        확인되는 주소만 조회 검사로 쓴다."""
        route = route.split("?")[0].rstrip("/")
        if not route.startswith("/api/"):
            return True
        dash = Path(os.path.expanduser("~/.hermes/services/runtime/dashboard"))
        get_rx = re.compile(r"(?<!post_)\bpath\s*==\s*[\"']" + re.escape(route) + r"[\"']")
        pre_rx = re.compile(r"(?<!post_)\bpath\.startswith\(\s*[\"']([^\"']+)[\"']")
        try:
            files = [dash / "server.py"] + sorted((dash / "routes").glob("*.py"))
            for f in files:
                try:
                    src = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                if get_rx.search(src):
                    return True
                for pm in pre_rx.finditer(src):
                    pre = pm.group(1)
                    # "/api/" 처럼 넓은 접두는 모든 주소를 조회로 만들어 버린다.
                    if len([x for x in pre.split("/") if x]) >= 2 and route.startswith(pre.rstrip("/")):
                        return True
        except OSError:
            return False
        return False

    if len(parts) < 2:
        m = re.search(r"https?://(?:127\.0\.0\.1|localhost)(:\d+)(/[\w./\-?=&%]*)", body)
        if m and _is_get_route(m.group(2)):
            parts.append(_url_probe("http://127.0.0.1" + m.group(1) + m.group(2)))
        elif not m:
            # 보내기 전용 주소가 먼저 나와도 뒤의 조회 주소를 찾아 쓴다.
            for cand in re.finditer(r"(?<![\w./-])(/api/[\w./\-]+)(\?[^\s\"')\]]*)?", body):
                route = cand.group(1).rstrip(".")
                # 쿼리가 붙어야 하는 주소는 맨 주소로 찌르면 404 오탐이다.
                if cand.group(2):
                    continue
                if _is_get_route(route):
                    parts.append(_url_probe("http://127.0.0.1:8082" + route))
                    break
    # 화면·문서: 존재만이 아니라 비어 있지 않고 내용이 있는지까지 본다(2단).
    if not parts:
        html = _existing(r"[\w\-./]+\.html")
        if html:
            parts.append("test -s " + html + " && grep -q '<' " + html)
    if not parts:
        doc = _existing(r"[\w\-./]+\.(?:md|txt)")
        if doc:
            parts.append("test -s " + doc + " && grep -q . " + doc)
    return " && ".join(parts[:2])


# ---------- 완료 요약 증거 검사 (261214-28, 2026-12-14 지우님 지시) ----------
# 왜: 검증한 완료 20건 중 17건이 "했다"는 서술뿐이었고, 확인할 파일도 화면 주소도 없었다.
# 규칙: done 요약(--summary)이나 --files 에 (1) 실제로 있는 파일 경로, 또는
#       (2) 확인 가능한 화면 주소(http/https)가 하나도 없으면 완료로 옮기지 않고 사유를 알린다.
#       문서·조사·정리 티켓은 --no-evidence "<사유>" 로 통과한다(사유가 비면 거절).
#       --no-gate 는 긴급용으로 이 검사도 건너뛴다(화면에 남긴다).
#       기존 완료 535건은 건드리지 않는다(이 검사는 앞으로의 done 에만 돈다).
_EVID_PATH_RE = re.compile(
    r"(/(?:home|mnt|tmp|opt|var|srv)/[^\s'\"`,;)\]]+"
    r"|[\w가-힣./~-]+\.(?:py|js|css|html|md|json|txt|log|csv|sh|png|jpg|pdf)\b)")
_EVID_URL_RE = re.compile(r"https?://[^\s'\"`<>\]]+")
_EVID_DOC_KIND_WORDS = ("문서", "조사", "정리", "검사", "점검", "검수", "리서치", "보고")
_EVID_PLACEHOLDER = {"", "-", "--", "없음", "없었음", "해당없음", "해당 없음",
                     "n/a", "na", "tbd", "미정", "모름", "x", "o", "."}


def _evidence_kind_is_doc(meta, body):
    """문서·조사·정리 쪽 일인가(코드 선언이면 아니다)."""
    kind = ""
    for key in ("종류", "kind", "type", "tier", "lane"):
        v = str((meta or {}).get(key) or "").strip().strip('"').strip("'").lower()
        if v:
            kind = v
            break
    if not kind:
        m = re.search(r"^\s*(?:종류|kind)\s*:\s*(\S+)", body or "", re.M | re.I)
        if m:
            kind = m.group(1).strip().strip('"').strip("'").lower()
    if kind and any(w in kind for w in ("코드", "code", "개발", "구현")):
        return False
    if kind and any(w in kind for w in _EVID_DOC_KIND_WORDS):
        return True
    title = str((meta or {}).get("title") or "")
    return any(w in title for w in _EVID_DOC_KIND_WORDS)


def _evidence_hits(text, check_files=True):
    """글 안에서 '실제로 있는 파일 경로'와 '화면 주소'를 찾는다. (paths, urls)"""
    text = str(text or "")
    urls = [u.rstrip(".,;:)") for u in _EVID_URL_RE.findall(text)]
    paths = []
    for raw in _EVID_PATH_RE.findall(text):
        cand = raw.strip().strip("'\"`.,;:)")
        if not cand:
            continue
        if cand.startswith("~"):
            cand = str(Path(cand).expanduser())
        elif cand.startswith("./"):
            cand = cand[2:]
        try:
            if Path(cand).is_file():
                paths.append(cand)
                continue
        except OSError:
            pass
        if check_files and _gate_find_file(cand) is not None:
            paths.append(cand)
    return paths, urls


def _declared_done_files_changed(meta):
    """티켓 files: 경로를 완료 증거로 인정할 때 실제로 이번 작업 뒤 바뀌었는지 확인한다."""
    claimed_at = (meta.get("claimed_at") or meta.get("created") or "").strip()
    changed = []
    for raw in str(meta.get("files", "") or "").split(","):
        name = raw.strip().strip('"')
        if not name or ".bak" in name:
            continue
        real = _gate_find_file(name)
        if real is not None and _gate_modified_after_claim(real, claimed_at):
            changed.append(name)
    return changed


# 261217-70: 완료 기록에 잠금 숫자 같은 비밀값이 섞였는지 '모양'만 본다. 값은 절대 출력하지 않는다.
_SECRET_KW = ("pin", "비밀번호", "비밀 숫자", "잠금 숫자", "잠금숫자", "암호", "패스코드", "passcode")
_SECRET_NUM = re.compile(r"(?<![\d\-.x×])[0-9]{4,6}(?![\d\-.x×]|px)")


def _secret_shape_hits(text):
    """비밀값 모양이 있는 줄 번호와 개수만 돌려준다(값은 담지 않는다)."""
    hits = []
    for i, ln in enumerate((text or "").splitlines(), 1):
        if "값은 적지" in ln:
            continue
        low = ln.lower()
        if not any(k in low for k in _SECRET_KW):
            continue
        if re.search(r"\d+\s*[x×]\s*\d+", ln):
            continue  # 화면 해상도(1280x800) 같은 수치는 비밀이 아니다
        # 파일 경로 안의 숫자(fred9303, 2026-12-17 등)는 비밀이 아니다 — 경로를 지우고 본다
        _stripped = re.sub(r"(?:~|/[\w가-힣._\-]+)+", " ", ln)
        toks = [t for t in _SECRET_NUM.findall(_stripped)
                if not re.fullmatch(r"(?:19|20)\d{2}", t) and not re.fullmatch(r"26\d{4}", t)]
        if toks:
            hits.append((i, len(toks)))
    return hits



def _done_number_text(body):
    """본문 '진행 기록'·'완료 다섯 줄' 절만 모은다 — 줄어든 전후 숫자 근거로도 본다(261221)."""
    out, keep = [], False
    for ln in str(body or "").splitlines():
        if ln.startswith("##"):
            keep = any(k in ln for k in ("완료 다섯 줄", "진행 기록", "완료 기록", "결과"))
            continue
        if keep:
            out.append(ln)
    return "\n".join(out)


def _structure_reduction_ok(meta, text):
    """AA054 + 261223-CORE-040: intent_type + policy_matrix.json 우선 판정(제목 키워드 추측 오탐 제거)."""
    import json as _json
    import os as _os
    import re as _re
    from pathlib import Path as _Path
    title = str((meta or {}).get("title") or "")
    # 자동 생성 진단 티켓([구조기록] 병목 확인)은 줄어든 숫자를 원리상 만들 수 없다 — 건너뛴다 (261221)
    if title.lstrip().startswith("[구조기록]") or "구조 업데이트 기록 자동 집계" in str((meta or {}).get("source") or ""):
        return True
    if _os.getenv("ARCH_5Y_34_V1", "1") != "0":
        intent = str((meta or {}).get("intent_type") or "").strip().lower()
        pm_path = _Path("/home/fred9303/.hermes/config/policy_matrix.json")
        if intent and pm_path.is_file():
            try:
                pm = _json.loads(pm_path.read_text(encoding="utf-8")).get("intents") or {}
                if intent in pm:
                    if not pm[intent].get("require_structure_reduction", False):
                        return True
            except Exception:
                pass
        # 레거시 제목 키워드 fallback: '정본' 단독 오탐 제거
        kws = ("구조", "단순화", "게이트", "큐구조", "메타개선", "규칙 통합", "규칙통합")
    else:
        kws = ("구조", "단순화", "게이트", "큐구조", "메타개선", "정본", "규칙 통합", "규칙통합")
    if not any(k in title for k in kws):
        return True
    s = str(text or "")
    if any(k in s for k in ("안전", "보안", "가짜완료", "가짜 완료")) and "기존 게이트" in s:
        return True
    for m in _re.finditer(r"(규칙|파일|단계|숫자)[^0-9]{0,12}(\d+)\s*(?:→|->|에서)\s*(\d+)", s):
        if int(m.group(3)) < int(m.group(2)):
            return True
    return False

def _unchecked_checklist(body):
    """미체크 체크리스트 항목 (인수인계·후속·예시 절은 제외). 20261221 갈래D"""
    items, section = [], ""
    for ln in str(body or "").splitlines():
        if ln.startswith("##"):
            section = ln.strip()
            continue
        m = re.match(r"^\s*- \[ \] (.+)$", ln)
        if m and not any(k in section for k in ("인수인계", "후속", "예시", "다음 개선")):
            items.append(m.group(1).strip()[:80])
    return items

def _check_evidence_for_done(a):
    """True/False — 요약·변경 파일에 확인 가능한 증거가 있는지 본다."""
    if getattr(a, "no_gate", False):
        # 261222-EVID-GATE1 (1/4): --no-gate 는 사유가 있어야 한다. 사유가 없으면 완료를 거부한다.
        _p_ng, _m_ng = find_ticket(a.root, a.id)
        _b_ng = parse(_p_ng)[1] if _p_ng else ""
        _why_ng = str(getattr(a, "no_gate_reason", "") or "").strip()
        if not _why_ng:
            # 머리말(meta) → 본문 순서로 찾는다(사유는 보통 frontmatter 에 적힌다).
            _why_ng = str((_m_ng or {}).get("no_gate_reason") or "").strip().strip('"').strip()
        if not _why_ng:
            _mm = re.search(r"^\s*no_gate_reason\s*:\s*(.+)$", _b_ng or "", re.M)
            _why_ng = (_mm.group(1).strip().strip('"').strip() if _mm else "")
        if not _why_ng or _why_ng.lower() in _EVID_PLACEHOLDER:
            say("[증거 검사] --no-gate 는 사유가 있어야 합니다 — 티켓 머리말에 "
                "'no_gate_reason: <왜 게이트를 껐는지>' 한 줄을 적어 주세요(사유 없으면 완료 거부).")
            try:
                append_log(_p_ng, "%s: --no-gate 사유 없음 → 완료 거부"
                           % (getattr(a, "who", "") or "keyring"))
            except Exception:
                pass
            return False
        try:
            _m_ng["no_gate_reason"] = _why_ng[:300]
            _m_ng["no_gate_used_at"] = __import__("datetime").datetime.now().astimezone() \
                .replace(microsecond=0).isoformat()
            write_fm(_p_ng, _m_ng, _b_ng)
            append_log(_p_ng, "%s: --no-gate 사용(사유 기록) — %s"
                       % (getattr(a, "who", "") or "keyring", _why_ng[:200]))
        except Exception:
            pass
        say("[증거 검사] --no-gate(사유 기록됨) — 증거 검사는 건너뜀: %s" % _why_ng[:120])
        return True
    p, meta = find_ticket(a.root, a.id)
    body = parse(p)[1] if p else ""
    text = " ".join(str(getattr(a, k, "") or "") for k in ("summary", "files"))
    # 20261221 갈래D: 체크리스트 미완료 완료 재발 차단 (3건 재발 실측).
    # 후속으로 분리했다고 요약에 명시하거나 --no-evidence 사유가 있으면 통과시킨다.
    _un = _unchecked_checklist(body)
    if _un and "후속 분리" not in text and not str(getattr(a, "no_evidence", "") or "").strip():
        say(f"[체크리스트 게이트] 미체크 {len(_un)}건이 남아 완료를 막습니다: {_un[:3]}")
        say("  → 항목을 체크하거나, 남은 일을 후속 티켓으로 분리하고 요약에 '후속 분리'를 적어 주세요.")
        try:
            append_log(p, "%s: 체크리스트 미체크 %d건으로 완료 차단" % (getattr(a, "who", "") or "keyring", len(_un)))
        except Exception:
            pass
        return False
    if not _structure_reduction_ok(meta, text + " " + str(getattr(a, "note", "") or "") + "\n" + _done_number_text(body)):
        say("[구조 축소 게이트] 구조 티켓은 줄어든 규칙/파일/단계/숫자 전후 숫자가 있어야 닫힙니다. 예: 파일 3→2 (예외: 안전·보안·가짜완료 차단을 기존 게이트에 합친 경우 그 문구 명시)")
        return False
    paths, urls = _evidence_hits(text)
    _sec = _secret_shape_hits(text + "\n" + (body or ""))
    if _sec:
        say("[증거 검사] ⚠ 비밀값 모양이 기록에 있습니다 — 자리 %d곳(값은 표시하지 않음). "
            "'잠금 숫자(값은 적지 않음)'처럼 바꿔 주세요." % len(_sec))
        try:
            append_log(p, "%s: 완료 기록에 비밀값 모양 %d곳(줄 %s) — 값은 기록하지 않음"
                       % (getattr(a, "who", "") or "keyring", len(_sec),
                          ",".join(str(i) for i, _ in _sec[:6])))
        except Exception:
            pass
    if paths or urls:
        say("[증거 검사] 통과 — 파일 %d개 · 화면 주소 %d개" % (len(paths), len(urls)))
        return True
    no_ev = str(getattr(a, "no_evidence", "") or "").strip()
    if no_ev and no_ev.lower() not in _EVID_PLACEHOLDER:
        if _evidence_kind_is_doc(meta, body):
            say("[증거 검사] 예외 통과 — 문서·조사 티켓 사유: %s" % no_ev[:120])
            try:
                append_log(p, "%s: 증거 없는 완료 예외(--no-evidence) — %s"
                           % (getattr(a, "who", "") or "keyring", no_ev[:160]))
            except Exception:
                pass
            return True
        say("[증거 검사] --no-evidence 는 문서·조사·정리 티켓에만 쓸 수 있습니다.")
    # files:는 작업 대상 선언이지, 파일이 원래 존재한다는 사실만으로 결과 증거가 되지는 않는다.
    # 261214-45에서 대상 파일의 기존 존재만으로 완료가 통과한 오판을 막는다.
    _declared_ok = _declared_done_files_changed(meta)
    if _declared_ok:
        say("[증거 검사] 통과 — 티켓의 대상 중 이번 작업 뒤 바뀐 파일 %d개(%s)"
            % (len(_declared_ok), ", ".join(_declared_ok[:3])))
        try:
            append_log(p, "%s: 선점 뒤 변경된 files 증거 자동 인정 — %s"
                       % (getattr(a, "who", "") or "keyring", ", ".join(_declared_ok[:5])))
        except Exception:
            pass
        return True
    # 20261221 갈래D: 실재 증거 없는 완료 111건(4.8%) — 검사 명령도 없으면 막는다.
    # verify_cmd가 있으면 뒤 단계에서 실제로 돌므로 그 결과가 증거가 된다.
    _has_verify = bool(str((meta or {}).get("verify_cmd") or "").strip()) or "verify_cmd" in (body or "")
    if not _has_verify:
        say("[증거 검사] 실재 증거(파일 경로·화면 주소)도 검사 명령도 없어 완료를 막습니다.")
        say("  → --summary/--files 에 바뀐 파일 경로나 확인한 주소를 적거나, 문서·조사면 --no-evidence 사유를 적어 주세요. 증거 보관처 정본은 백로그_큐/증거/ 입니다.")
        try:
            append_log(p, "%s: 증거·검사 모두 없어 완료 차단(갈래D)" % (getattr(a, "who", "") or "keyring"))
        except Exception:
            pass
        return False
    say("[증거 검사] ⚠ 증거 경로는 없지만 검사 명령이 있어 그 결과로 판정합니다(표시 남김)")
    try:
        append_log(p, "%s: 증거 미기재 상태로 완료(막지 않음)"
                   % (getattr(a, "who", "") or "keyring"))
        meta["evidence_missing"] = "완료 시 증거 미기재"
        try:
            write_fm(p, meta, body)
        except Exception:
            pass
    except Exception:
        pass
    return True   # 2026-12-14: 증거 미기재는 경고일 뿐, 완료를 막지 않는다


def _check_syntax_gate_for_done(a):
    import re as _re, subprocess as _sp, pathlib as _pl
    paths = []
    for attr in ("files", "summary", "note"):
        val = str(getattr(a, attr, "") or "")
        paths += _re.findall(r"(/home/fred9303/[^\s\"'\)\],]+\.(?:py|js))", val)
    seen = set()
    for pstr in paths[:6]:
        if pstr in seen: continue
        seen.add(pstr)
        p = _pl.Path(pstr)
        if not p.exists(): continue
        if pstr.endswith(".py"):
            r = _sp.run(["python3", "-m", "py_compile", pstr], capture_output=True, text=True, timeout=10)
            if r.returncode != 0:
                say(f"[error] 문법 오류로 완료를 차단했습니다: {pstr}\n{r.stderr[:200]}")
                return False
        elif pstr.endswith(".js"):
            # music_src/modules/*.js 는 인라인 script 를 자른 '조각'이라 단독 문법검사가 불가능하다.
            # 조각이면 build.py 되붙이기 검사(body_md5 일치)로 본다. (261214-19 반복 반송 방지)
            _slice = "music_src" in p.parts and "modules" in p.parts
            if _slice:
                try:
                    _h = p.read_text(encoding="utf-8", errors="replace")[:4000]
                except Exception:
                    _h = ""
                if "--- 원문 " in _h and "행:" in _h:
                    _dash = None
                    for _par in p.parents:
                        if (_par / "build.py").exists() and (_par / "manifest.json").exists():
                            _dash = _par
                            break
                    if _dash is None:
                        continue
                    _br = _sp.run(["python3", str(_dash / "build.py")], capture_output=True,
                                  text=True, timeout=120, cwd=str(_dash))
                    _out = _br.stdout or ""
                    _ok = _br.returncode == 0 and ('"body_identical": true' in _out
                                                   or _body_matches_dist_asset(_dash, _out))
                    if not _ok:
                        say(f"[error] 조각 파일 되붙이기 검사 실패: {pstr}")
                        return False
                    continue
            r = _sp.run(["node", "--check", pstr], capture_output=True, text=True, timeout=10)
            if r.returncode != 0:
                say(f"[error] JS 문법 오류로 완료를 차단했습니다: {pstr}\n{r.stderr[:200]}")
                return False
    return True

def _body_matches_dist_asset(dash, out):
    """261218-개선2-slicefix: 라이브가 외부화된 뒤 body_identical 은 항상 false 다.
    재조립 본문 md5 가 dist/mw-app-*.js 자산 md5 와 같으면 통과로 본다."""
    import hashlib as _h
    import json as _j
    try:
        i = out.index("{")
        res = _j.loads(out[i:])
    except Exception:
        return False
    want = res.get("body_md5_rebuilt") or ""
    if not want:
        return False
    import pathlib as _pl2
    try:
        files = sorted((_pl2.Path(dash) / "dist").glob("mw-app-*.js"))
    except Exception:
        return False
    for f in files:
        try:
            if _h.md5(f.read_text(encoding="utf-8").encode("utf-8")).hexdigest() == want:
                return True
        except Exception:
            continue
    return False


def _suggest_next_ticket_after_done(root):
    import pathlib as _pl
    wait_dir = _pl.Path(root) / "대기"
    if not wait_dir.exists(): return
    cands = []
    for f in sorted(wait_dir.glob("*.md")):
        try:
            t = f.read_text(encoding="utf-8", errors="ignore")[:1800]
        except OSError:
            continue  # 261219-1137: glob 뒤 다른 작업자가 옮긴 파일은 건너뛴다
        if 'owner: "any"' in t or "owner: any" in t:
            score = 0 if "scout_ready: true" in t else 1
            title = ""
            for ln in t.splitlines():
                if ln.startswith("title:"):
                    title = ln.split(":", 1)[1].strip().strip('"\'')[:45]
                    break
            cands.append((score, f.name.split("_")[0], title or f.name[:35]))
    if cands:
        cands.sort(key=lambda x: x[0])
        _, tid, ttitle = cands[0]
        say(f"💡 [다음 추천] {tid} — {ttitle} (설계서 준비됨)" if cands[0][0] == 0 else f"💡 [다음 추천] {tid} — {ttitle}")


# ---------- 앱 수정 완료 게이트: 자동 렌더·클릭 검수 연동 (261217-30) ----------
# 왜: 화면 파일(music.html·study.html·shift.html·collab.html·대시보드)을 고친 티켓이
#     검수를 안 돌리고 "고쳤다"만 남겨도 완료됐다. deep_qa_pass_cache 의 통과 기록은
#     선점 뒤에 실제로 돈 검수만 남는다(강제 실행 시 code_mtime 갱신).
# 규칙: 보고한 파일이 앱 화면 코드면, 그 앱의 검수가 선점 뒤·코드 수정 뒤에 통과한
#       기록이 캐시에 있어야 한다. 또는 진행 기록에 '- 앱 검수: <앱> 통과 ...' 한 줄.
#       증거가 없으면 (False, 사유). 앱과 무관한 파일만 보고하면 검사하지 않는다.
APP_QA_CACHE = Path(os.path.expanduser("~/.hermes/state/deep_qa_pass_cache.json"))
APP_QA_RULES = (
    # (파일 이름 조각, 캐시 키, 검수 프리셋, 사람이 부르는 이름)
    (("music.html", "music_src/", "music_src\\", "music_build"), "/music-app", "music", "뮤직앱"),
    (("study.html", "study_src/", "study_src\\"), "/study-app", "study", "공부앱"),
    (("shift.html", "shift_src/", "shift_src\\"), "/shift-app", "shift", "교번앱"),
    (("collab.html", "collab_src/", "collab_src\\"), "/collab", "collab", "협업앱"),
    (("index.html", "dashboard/server.py", "routes/investment.py", "invest.html"),
     "/", "invest", "대시보드"),
)
_APP_QA_PASS_WORDS = ("통과", "pass", "성공", "정상", "0건", "오류 없음")


def _gate_actual_items(meta, files):
    """이번 회차에 실제로 바뀐 파일만. 261221-406.

    files: 머리말은 '손댈 수 있는 대상 후보'이지 '이번에 바꾼 파일'이 아니다.
    --files 선언이 있으면 그것을 쓰고, 없으면 선점 뒤 mtime이 바뀐 선언 파일만 쓴다.
    선점 시각이 없으면 후보 전체를 실제 변경으로 오인하지 않는다(빈 목록).
    """
    items = [x.strip() for x in str(files or "").split(",") if x.strip()]
    if items:
        return items
    claimed = str((meta or {}).get("claimed_at") or "").strip()
    if not claimed:
        return []
    try:
        from datetime import datetime as _dt
        _dt.fromisoformat(claimed)
    except Exception:
        return []
    return _declared_done_files_changed(meta or {})


def _app_qa_routes(files, meta=None):
    """보고한 파일이 어느 앱 화면 코드인지 → [(캐시키, 프리셋, 표시이름)]."""
    items = _gate_actual_items(meta, files) if meta is not None else [x.strip() for x in str(files or "").split(",") if x.strip()]
    out, seen = [], set()
    for rule in APP_QA_RULES:
        pats, key, preset, label = rule
        if any(p in it for it in items for p in pats):
            if key not in seen:
                seen.add(key)
                out.append((key, preset, label))
    return out


def _app_qa_cache_ok(key, preset, claimed_at, files, pats=None):
    """캐시에 선점 뒤·코드 수정 뒤 통과 기록이 있는지.

    코드 mtime 은 그 앱의 화면 파일(patterns 에 걸린 것)만 본다 — 같은 티켓이
    같이 고친 백엔드 라우트(routes/*.py)까지 최신으로 세면 검수기가 추적하지 않는
    파일 때문에 '검수를 다시 안 돌렸다' 로 잘못 반려된다(2026-12-17 실측).
    """
    if not APP_QA_CACHE.exists():
        return False, "검수 캐시 없음"
    try:
        cache = json.loads(APP_QA_CACHE.read_text(encoding="utf-8"))
    except Exception:
        return False, "검수 캐시를 읽지 못함"
    ent = cache.get(key) or cache.get(preset)
    if not isinstance(ent, dict):
        return False, "검수 통과 기록 없음"
    try:
        from datetime import datetime as _dt
        claimed = _dt.fromisoformat(str(claimed_at).strip()).timestamp()
    except Exception:
        claimed = 0.0
    ts = float(ent.get("ts") or 0)
    code_mt = float(ent.get("code_mtime") or 0)
    newest = 0.0
    for f in str(files or "").split(","):
        f = f.strip()
        if not f:
            continue
        if pats and not any(p in f for p in pats):
            continue
        try:
            newest = max(newest, Path(f).stat().st_mtime)
        except Exception:
            continue
    _st_note = "PIN 잠금으로 클릭 검수 불가(사람 확인 필요)" if ent.get("status") == "BLOCKED_BY_PIN" else "검수 통과"
    if newest and code_mt:
        # 코드를 마지막으로 고친 뒤에 돈 검수인가 — 이게 핵심이다(재선점 뒤에도 이 기준은 그대로 유효).
        if code_mt < newest - 2:
            return False, "코드를 고친 뒤로 검수를 다시 돌리지 않음"
        return True, "%s %s" % (_st_note, ent.get("ts_str") or "")
    if ts and ts < claimed - 60:
        return False, "검수 기록이 선점(%s)보다 앞섬" % str(claimed_at)[:19]
    return True, "%s %s" % (_st_note, ent.get("ts_str") or "")


def app_qa_gate(meta, body, files, summary=""):
    """(ok, why). 앱 화면 코드를 고친 티켓이면 검수 통과 증거를 요구한다."""
    # 261218-9989 (제안 308): 선작업 티켓은 화면 코드를 고치지 않는다 → 앱 검수 게이트 건너뜀.
    if is_prework_ticket(meta, body):
        return True, "선작업 티켓 — 앱 검수 게이트 건너뜀(제안 308)"
    routes = _app_qa_routes(files, meta)
    if not routes:
        return True, ""
    text = (body or "") + "\n" + (summary or "")
    claimed = str((meta or {}).get("claimed_at") or "").strip()
    missing = []
    for key, preset, label in routes:
        pats = next((r[0] for r in APP_QA_RULES if r[1] == key), None)
        ok, why = _app_qa_cache_ok(key, preset, claimed, files, pats)
        if ok:
            continue
        # 사람이 기록한 증거 한 줄도 인정한다: '- 앱 검수: 뮤직앱 통과 (클릭 7, 오류 0)'
        named = False
        for line in text.splitlines():
            if "앱 검수" not in line:
                continue
            if label not in line and preset not in line and key not in line:
                continue
            low = line.lower()
            if any(w in low for w in _APP_QA_PASS_WORDS):
                named = True
                break
        if named:
            continue
        missing.append("%s(%s) — %s" % (label, preset, why))
    if not missing:
        return True, ""
    return False, ("화면 코드를 고친 티켓인데 자동 렌더·클릭 검수 통과 증거가 없습니다: "
                   + "; ".join(missing)
                   + " — 선점 뒤 `/home/fred9303/.hermes/venvs/ui-check/bin/python /home/fred9303/.hermes/scripts/app_deep_qa.py "
                   "<music|study|shift|collab|invest> --force && /home/fred9303/.hermes/venvs/ui-check/bin/python "
                   "/home/fred9303/.hermes/scripts/pre_deploy_ui_gate.py --app <music|study|shift|collab|index>` "
                   "두 검수를 순서대로 돌려 PASS 를 받고, "
                   "진행 기록에 '- 앱 검수: <앱> 통과 (클릭 N, 오류 0)' 를 적어 주세요(261217-30·제안714).")


PRE_DEPLOY_GATE_RULES = (
    (("music.html", "music_src/", "music_src\\", "music_build"), "music", "MuseWave"),
    (("study.html", "study_src/", "study_src\\"), "study", "공부앱"),
    (("shift.html", "shift_src/", "shift_src\\"), "shift", "교번앱"),
    (("collab.html", "collab_src/", "collab_src\\"), "collab", "협업관제"),
    (("life_modules/", "life_modules\\"), "life_modules", "생활모듈"),
)


def pre_deploy_ui_gate_check(meta, files, body=""):
    """(ok, why). 4대 앱·life_modules 수정 시 pre_deploy_ui_gate 합격 영수증을 요구한다(261218-9932)."""
    # 261218-9989 (제안 308): 선작업 티켓은 화면을 배포하지 않는다 → 배포 전 UI 게이트 건너뜀.
    if is_prework_ticket(meta, body):
        return True, "선작업 티켓 — 배포 전 UI 게이트 건너뜀(제안 308)"
    items = _gate_actual_items(meta, files)  # 261221-406: 후보 메타 전체가 아닌 실제 변경만
    targets = []
    seen = set()
    for pats, app_key, label in PRE_DEPLOY_GATE_RULES:
        if any(p in it for it in items for p in pats) and app_key not in seen:
            seen.add(app_key)
            targets.append((app_key, label))
    if not targets:
        return True, ""
    try:
        import pre_deploy_ui_gate as _pdug
    except Exception as _pdug_exc:
        # 급소3: 게이트 검사기를 못 불러오면 통과/정상 표시하지 않는다. 롤백: CHECK_FAIL_CLOSED_V1=0
        if os.environ.get("CHECK_FAIL_CLOSED_V1", "1") == "0":
            return True, ""
        return False, ("배포 전 UI 게이트 검사기 불러오기 실패(%s: %s) — 완료 차단(검사 실패는 정상이 아님)"
                       % (type(_pdug_exc).__name__, str(_pdug_exc)[:120]))
    missing = []
    _rerun = []
    _PY = "/home/fred9303/.hermes/venvs/ui-check/bin/python"
    _GATE = "/home/fred9303/.hermes/scripts/pre_deploy_ui_gate.py"
    _QA = "/home/fred9303/.hermes/scripts/app_deep_qa.py"
    for app_key, label in targets:
        ok, why, _ = _pdug.verify_receipt(app_key)
        if not ok:
            _why_short = str(why or "").split(" | 재실행:")[0]
            missing.append(f"{label}({app_key}): {_why_short}")
            if "게이트 통과 후 앱 정본 파일이 수정됨" in str(why or ""):
                _rerun.append(f"{_PY} {_GATE} --app {app_key}")
            else:
                _rerun.append(f"{_PY} {_QA} {app_key} --force && {_PY} {_GATE} --app {app_key}")
    if not missing:
        return True, ""
    return False, ("배포 전 0원 UI 게이트 통과 영수증이 없습니다: "
                   + "; ".join(missing)
                   + " — 두 검수를 순서대로 실행해 PASS 를 받으세요(261218-9932·제안714)."
                   + " | 재실행: " + " ; ".join(_rerun))


# ---------- 스트림 무결성 게이트 (261217-78, connect-ai v0.5.7 '생성 멈춤 6원인' 흡수) ----------
# 왜: 모델 스트림이 종료 신호([DONE]/완료 finish_reason) 없이 끊겼는데 정상 완료로 넘어가면
#     반쪽 답이 그대로 저장된다. 기존 가짜완료 게이트(run_gate)에 합쳐, 증거 파일에 끊긴
#     스트림 흔적이 있으면 완료를 반려한다. 확실한 증거(종료신호 없음·error 이벤트)가 있을 때만 막는다.
# 261219-G919: 순수 데이터 .json(문항/설정) 오탐 제외 — .json 은 *stream*.json/*events*.json 만 검사
_STREAM_EVID_SUFFIXES = (".log", ".jsonl", ".txt", ".out", ".sse")


def _is_stream_json_name(low_path):
    base = os.path.basename(low_path)
    return base.endswith(".json") and ("stream" in base or "events" in base)


def _stream_evidence_files(files, meta=None):
    """보고한 파일 중 스트림 산출물일 수 있는 것만 추린다."""
    items = [x.strip() for x in str(files or "").split(",") if x.strip()]
    items += [x.strip() for x in str((meta or {}).get("files") or "").split(",") if x.strip()]
    out = []
    for f in items:
        if ".bak" in f:
            continue
        low = f.lower()
        if (low.endswith(_STREAM_EVID_SUFFIXES) or _is_stream_json_name(low)) and os.path.isfile(f):
            if f not in out:
                out.append(f)
    return out[:20]


def stream_integrity_gate(meta, body, files, summary=""):
    """(ok, why). 증거 파일에 종료신호 없는 스트림/중간 에러가 있으면 완료를 막는다."""
    try:
        import stream_integrity as _si
    except Exception:
        _si = None
    targets = _stream_evidence_files(files, meta)
    if not targets or _si is None:
        return True, ""
    bad = []
    for f in targets:
        try:
            r = _si.inspect_file(f)
        except Exception:
            continue
        if r.get("verdict") == "error":
            bad.append("%s: %s" % (os.path.basename(f), (r.get("reasons") or ["?"])[0]))
    if not bad:
        return True, ""
    return False, ("스트림 무결성: 증거 파일에 종료신호 없는 스트림 또는 중간 에러가 있습니다 — "
                   "끊긴 스트림은 완료가 아니라 에러로 드러내야 합니다(261217-78). "
                   + "; ".join(bad[:3]))


# ---------- MK-04 자체시험(261230): format_fail vs work_fail 반례 ----------
def _mk04_selftest():
    new_markers = ("CONTENT_ABSORB_EVIDENCE_MISSING", "selftest_fake_reply", "형식뿐인 답장")
    old = os.environ.get("QBV_FORMAT_MARKERS_EXTRA_V1")
    fails = []
    try:
        os.environ.pop("QBV_FORMAT_MARKERS_EXTRA_V1", None)
        for m in new_markers:
            if classify_gate_failure("done gate: " + m + " — 산출물 재확인 필요") != "format_fail":
                fails.append("on:" + m)
        if classify_gate_failure("산출물 파일이 없습니다: /tmp/x.md") != "work_fail":
            fails.append("on:work_missing")
        if classify_gate_failure("산출물이 0바이트입니다: /tmp/x.md") != "work_fail":
            fails.append("on:work_zero")
        if classify_gate_failure("교훈 누락/미달") != "format_fail":
            fails.append("on:old_marker")
        os.environ["QBV_FORMAT_MARKERS_EXTRA_V1"] = "0"
        for m in new_markers:
            if classify_gate_failure("done gate: " + m) != "work_fail":
                fails.append("off:" + m)
        if classify_gate_failure("교훈 누락/미달") != "format_fail":
            fails.append("off:old_marker")
    finally:
        if old is None:
            os.environ.pop("QBV_FORMAT_MARKERS_EXTRA_V1", None)
        else:
            os.environ["QBV_FORMAT_MARKERS_EXTRA_V1"] = old
    if fails:
        print("SELFTEST_FAIL MK-04", fails)
        return 1
    print("SELFTEST_PASS MK-04 format_markers_extra checks=9")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(_mk04_selftest())
    print("usage: queue_board_verify.py --selftest")
