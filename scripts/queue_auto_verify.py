#!/usr/bin/env python3
"""queue_auto_verify.py — 완료/ 티켓 자동 검증 워커 (261212-103, 261213-41)

완료/ 폴더의 티켓 본문·메타에 적힌 산출물·보고서·서버 경로를 실제로 검증한다.
  *.py          → python3 -m py_compile
  *.js          → node --check (조각(music_src/modules, `--- 원문` 머리표)은 되붙이기 검사로 대체)
  *.sh          → bash -n
  *.json        → json.load
  meta.files    → 명시된 변경 파일 존재·비어있지 않음·문법 통과
  보고서        → 03_보고서_리서치/*.md 명시 시 존재·비어있지 않음
  /study-app 등 → http://127.0.0.1:8082 HTTP 200 (대시보드 응답 가능 시)

통과하면 frontmatter 에 status: "최종완료", verified_at, verify_summary 를 적는다.
실패하면 verify_status: "검증실패" 와 사유를 남기고, --bounce-fake 시 대기/ 로 되돌리고 피클(/events)에게 알린다.

다섯 가지(2026-12-13 결정): 적용 시각 뒤에 완료된 일은 결과, 확인 방법,
다시 쓸 것, 실패 모양, 증거 자리 중 하나라도 빠지면 대기로 되돌린다.
손으로 완료 폴더에 옮긴 일도 여기서 잡힌다. 옛 완료는 되돌리지 않는다.
검사 일은 보고서 자리가 증거면 되고, 코드 일은 바뀐 파일 자리가 증거여야 한다.
"""
import argparse
import json
import os
import re
import shutil
import sqlite3
import glob as _glob
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)

# 261213-1003 (keyring_3): 이 파일도 티켓을 폴더 사이로 직접 옮긴다(가짜 완료·다섯 가지 미비로 대기 복귀).
# 옮긴 사실이 저장소에 안 남아 'md vs 저장소' 어긋남이 생기므로, 이동 뒤에는 반드시
# queue_board 의 저장소 입구(_store_sync)를 거친다. 실패해도 md 이동은 되돌리지 않는다.
def _store_after_move(tid, state, title=""):
    try:
        import queue_board as _qb
        return bool(_qb._store_sync(tid, state, "queue_auto_verify", "자동검증 이동", title or ""))
    except Exception as exc:
        print(f"  · 저장소 미러 실패({str(exc)[:60]}) — md 이동은 그대로", file=sys.stderr)
        return False
try:
    import completion_five as _five
except Exception:
    _five = None

# 261228 SLOT2 (구조개선-14 보강): QAV 증거 귀속 분리 + 댓글 범위 가드 어댑터.
#   정본 자리(zr_modules/qa_ratchet_guards.py)가 다른 일꾼 점유 중이라 비충돌 어댑터로 분리 배치했고,
#   이 파일이 그 호출부다. 판정 로직은 어댑터의 순수 함수에만 있고 이 진입점의 라이브 동작은 바꾸지 않는다.
#   · 1초 롤백: QAV_ATTRIBUTION_V1=0 (어댑터 안전정지 HOLD) · 하위: COMMENT_SCOPE_GUARD_V1=0
#   · 상세 시험: tests/test_qav_scope_guards_v1_261228.py
try:
    from zr_modules import qav_scope_guards_v1 as _qav_scope_v1
except Exception:  # 어댑터가 없어도 기존 검증은 그대로 동작한다
    _qav_scope_v1 = None

ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS_LOG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
DASH = "http://127.0.0.1:8082"
FORBIDDEN = ("/mnt/nas_10tb/인우", "인우/", "/flag", "flag/")

PATH_RE = re.compile(r"(/(?:home|opt|mnt|srv|var|tmp)/[^\s\"'`,;:()\[\]<>]+\.(?:py|js|sh|json|html|md|css|yaml|yml|txt))")
HTTP_RE = re.compile(
    r"(?<![A-Za-z0-9_.\-/])/"
    r"(study-app|music-app|collab\.html|health|status|api/[A-Za-z0-9_\-]+(?:/[A-Za-z0-9_\-]+)*)"
)
ROUTE_EXISTS_CODES = {"400", "401", "403", "405", "422"}
# 261213-72 후속: GET 으로 확인할 수 없는 쓰기 라우트. 404 여도 실패로 보지 않는다.
WRITE_ROUTE_RE = re.compile(r"/(delete|save|upload|trigger|start|stop|set|reset|add|remove|send|update|create)(/|$)")
NO_CHECK_HTTP = os.environ.get("QAV_NO_HTTP_CHECK") == "1"

# 261213-178: 티켓 본문에서 긁은 /api/... 주소 가운데 대시보드에 실제로 없는 주소는
# 검사 대상에서 뺀다. 없는 주소를 404로 실패 처리하면 진짜 끝낸 일도 반려된다(261213-27).
DASH_APP = Path(os.path.expanduser("~/.hermes/services/runtime/dashboard"))
_ROUTE_CACHE = {}
ROUTE_LITERAL_RE = re.compile(
    r'"(/(?:api|study-app|music-app|collab\.html|healthz?|status)[A-Za-z0-9_\-/\.]*)"'
)
POST_SET_RE = re.compile(r"allowed_paths\s*=\s*\{(.*?)\}", re.S)


def _dash_sources():
    files = []
    try:
        files.extend(sorted((DASH_APP / "routes").glob("*.py")))
    except OSError:
        pass
    files.append(DASH_APP / "server.py")
    for f in files:
        try:
            yield f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue


def known_routes():
    """대시보드 코드에 문자열로 등장하는 라우트 경로 집합(없는 주소를 가려내는 기준)."""
    if "routes" in _ROUTE_CACHE:
        return _ROUTE_CACHE["routes"]
    routes = set()
    for src_text in _dash_sources():
        for m in ROUTE_LITERAL_RE.finditer(src_text):
            routes.add(m.group(1))
    _ROUTE_CACHE["routes"] = routes
    return routes


def post_only_routes():
    """GET 으로는 답하지 않는 쓰기 라우트(POST 허용 목록). 404 여도 실패로 보지 않는다."""
    if "post" in _ROUTE_CACHE:
        return _ROUTE_CACHE["post"]
    out = set()
    get_routes = set()
    post_cmp = re.compile(r'post_path\s*==\s*"(/(?:api)[A-Za-z0-9_\-/\.]*)"')
    get_cmp = re.compile(r'(?<!post_)\bpath\s*==\s*"(/(?:api)[A-Za-z0-9_\-/\.]*)"')
    for src_text in _dash_sources():
        for block in POST_SET_RE.findall(src_text):
            for m in ROUTE_LITERAL_RE.finditer(block):
                out.add(m.group(1))
        # 261214-59: route_collab_post_debates 처럼 post_path == 로만 갈리는
        # 보내기 전용 길(/api/events/reply 등)은 allowed_paths 에 없어
        # 조회 검사에서 없는 주소로 반려됐다. 조회 길(path ==)과 겹치는
        # 주소는 빼고 보내기 전용으로 인정한다.
        out.update(post_cmp.findall(src_text))
        get_routes.update(get_cmp.findall(src_text))
    out -= get_routes
    _ROUTE_CACHE["post"] = out
    return out


def _dash_sources_all():
    """대시보드 하위 모든 .py(백업·캐시 제외). 라우트 문자열이 routes/ 밖
    모듈(study_audio/ 등)에 있는 경우를 잡기 위한 넓은 스캔. 읽기만 한다."""
    try:
        for f in sorted(DASH_APP.rglob("*.py")):
            s = str(f)
            if "/backups/" in s or "__pycache__" in s:
                continue
            try:
                yield f.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    except OSError:
        return


def route_needs_query(route):
    """대시보드에서 쿼리 파라미터와 함께 쓰이는 GET 라우트인가.
    261213-24 사례: /api/study/file 은 ?path= 가 없으면 404 를 낸다.
    맨 주소로 찔러 404 가 나와도 실제 라우트는 살아 있으므로 실패로 보지 않는다."""
    if "qroute" in _ROUTE_CACHE:
        return _ROUTE_CACHE["qroute"]
    out = set()
    # 261216-175: 화면 JS 는 작은따옴표·백틱·href="..." 모양으로 쿼리를 붙인다
    # (예: `/api/nas/file?path=${...}`, '/api/media?path='+...). 파이썬 큰따옴표만
    # 훑으면 이 라우트들을 못 알아봐 맨 주소 404 오탐으로 완료가 반려됐다.
    rx = re.compile(r"""["'`](/(?:api|study-app|music-app|collab\.html|healthz?|status)[A-Za-z0-9_\-/\.]*)\?""")
    # 261214: routes/·server.py 밖(예: study_audio/http_api.py)에 있는 라우트도 본다.
    for src_text in _dash_sources_all():
        for m in rx.finditer(src_text):
            out.add(m.group(1))
    for src_text in _dash_sources():
        for m in rx.finditer(src_text):
            out.add(m.group(1))
    # 화면 쪽(.js/.html) 사용처도 함께 본다. 백업·캐시 폴더는 뺀다.
    try:
        for pat in ("*.js", "*.html"):
            for f in sorted(DASH_APP.rglob(pat)):
                fp = str(f)
                if "/backups/" in fp or "__pycache__" in fp or ".bak" in fp:
                    continue
                try:
                    src_text = f.read_text(encoding="utf-8", errors="replace")
                except OSError:
                    continue
                for m in rx.finditer(src_text):
                    out.add(m.group(1))
    except OSError:
        pass
    _ROUTE_CACHE["qroute"] = out
    return out


def route_registered(route):
    """이 주소가 대시보드 라우트 표에 있는가. 접두 라우트는 하위 경로까지 인정한다.
    261215-58: `/api/` 처럼 너무 넓은 접두는 어떤 주소든 '등록됨'으로 만들어
    없는 주소를 가려내지 못한다. 뜻이 있는 깊이의 접두만 인정한다."""
    r = route.rstrip("/")
    for known in known_routes():
        k = known.rstrip("/")
        if k == r:
            return True
        if not known.endswith("/"):
            continue
        # 접두로 인정하려면 최소 두 마디 이상이어야 한다(/api/ 같은 한 마디는 제외).
        segs = [x for x in k.split("/") if x]
        if len(segs) < 2:
            continue
        if r.startswith(k + "/"):
            return True
    return False


def route_get_unsupported(route):
    """등록은 됐지만 GET 으로는 답하지 않는 쓰기 라우트인가."""
    r = route.rstrip("/")
    if WRITE_ROUTE_RE.search(route):
        return True
    for known in post_only_routes():
        if known.rstrip("/") == r:
            return True
    return False


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def parse(path):
    text = path.read_text(encoding="utf-8", errors="replace")
    if not text.startswith("---"):
        return {}, text
    # 261217-05: 머리말이 여러 번 겹쳐 쌓인 티켓이 있다(감독관 재배정·write_fm 반복).
    # 첫 블록만 읽으면 id·created·title 이 통째로 사라져, 증거 나이 기준이 재배정마다
    # 갱신되는 claimed_at 으로 떨어지고 '옛 증거' 오탐 반송 고리가 돈다(261216-25).
    # '---' 로 시작하는 줄을 경계로 보고, 모든 줄이 key: value 인 조각만 머리말로 이어 읽는다.
    # 앞 조각 값이 우선이고, 뒤 조각은 빈 칸만 채운다. 머리말이 아닌 조각부터 본문.
    # 경계 줄에 본문이 붙은 경우(예: '---output: /mnt/...')도 그 줄 나머지를 본문으로 넘긴다.
    raw = text.splitlines(keepends=True)
    _key_re = re.compile(r"^[A-Za-z0-9_.\-가-힣]+\s*:")
    marks = [i for i, l in enumerate(raw) if l.startswith("---")]
    meta = {}
    for j, bi in enumerate(marks):
        end_i = marks[j + 1] if j + 1 < len(marks) else len(raw)
        rem = raw[bi][3:]
        seg = []
        if rem.strip():
            seg.append(rem if rem.endswith("\n") else rem + "\n")
        seg.extend(raw[bi + 1:end_i])
        nonempty = [l for l in seg if l.strip()]
        if nonempty and all(_key_re.match(l) for l in nonempty):
            for l in seg:
                if ":" in l:
                    k, v = l.split(":", 1)
                    k = k.strip()
                    if k and k not in meta:
                        meta[k] = v.strip().strip('"').strip("'")
            continue
        # 여기서부터 본문
        return meta, (rem if rem.strip() else "") + "".join(raw[bi + 1:])
    return meta, ""


def write_meta(path, meta, body):
    lines = []
    for k, v in meta.items():
        if k in ("priority", "prio", "fake_bounce_count") or str(v).isdigit():
            lines.append(f"{k}: {v}")
        else:
            sv = str(v).replace('"', '\\"')
            lines.append(f'{k}: "{sv}"')
    text = "---\n" + "\n".join(lines) + "\n---" + body
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".v_", suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)


def is_forbidden(p):
    s = str(p)
    return any(tok in s for tok in FORBIDDEN)


def post_fake_alert(tid, title, reason, events_url=None, events_log=EVENTS_LOG):
    ev = {
        "ts": now_iso(),
        "source": "queue_auto_verify",
        "to": "pickle",
        "status": "failed",
        "task": f"[{tid}] 가짜 완료 감지 → 대기/ 복귀",
        "summary": f"{title}: {reason[:400]}",
    }
    try:
        # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
        from queue_board_notify import post_event
        if post_event(ev, quiet=True) is not None:
            return True
    except Exception:
        pass
    try:
        events_log.parent.mkdir(parents=True, exist_ok=True)
        with open(events_log, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


def post_five_alert(tid, title, missing, events_url=None, events_log=EVENTS_LOG):
    ev = {
        "ts": now_iso(),
        "source": "queue_auto_verify",
        "to": "pickle",
        "status": "failed",
        "task": f"[{tid}] 다섯 가지 빠짐으로 대기 복귀",
        "summary": f"{title}: 빠진 것 {', '.join(missing)} — 진행 기록에 다섯 줄을 채우고 다시 완료해 주세요.",
    }
    try:
        # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
        from queue_board_notify import post_event
        if post_event(ev, quiet=True) is not None:
            return True
    except Exception:
        pass
    try:
        events_log.parent.mkdir(parents=True, exist_ok=True)
        with open(events_log, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False



def _is_mw_slice(p):
    """music_src 모듈 파일이 조각(원문 행 구간)인지."""
    try:
        head = p.read_text(encoding="utf-8", errors="replace")[:4000]
    except Exception:
        return False
    return "--- 원문 " in head and "행:" in head


_MW_BUILD_CACHE = {}


def _body_matches_dist_asset(dash, out):
    """build.py --check 출력의 body_md5_rebuilt 가 dist/mw-app-*.js 자산 md5 와 같은가."""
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
    try:
        files = sorted((dash / "dist").glob("mw-app-*.js"))
    except Exception:
        return False
    for f in files:
        try:
            if _h.md5(f.read_text(encoding="utf-8").encode("utf-8")).hexdigest() == want:
                return True
        except Exception:
            continue
    return False


def _check_mw_slice(p):
    """조각 파일은 build.py 되붙이기 검사로 확인한다(단독 문법검사는 원래 불가)."""
    dash = None
    for parent in p.parents:
        if (parent / "build.py").exists() and (parent / "manifest.json").exists():
            dash = parent
            break
    if dash is None:
        return True, "조각 파일(단독 문법검사 제외)"
    key = str(dash)
    if key not in _MW_BUILD_CACHE:
        try:
            r = subprocess.run([sys.executable, str(dash / "build.py")],
                               capture_output=True, text=True, timeout=120, cwd=str(dash))
            _MW_BUILD_CACHE[key] = (r.returncode, (r.stdout or "")[-2000:])
        except Exception as exc:
            _MW_BUILD_CACHE[key] = (99, str(exc)[:200])
    rc, out = _MW_BUILD_CACHE[key]
    if rc == 0 and '"body_identical": true' in out:
        return True, "조각 파일 — build.py 되붙이기 md5 일치"
    # 261218-개선2-slicefix: 라이브가 외부화된 뒤로 body_identical 은 절대 true 가 될 수 없다
    # (라이브의 첫 인라인 script 는 작은 배너). 대신 재조립 본문 md5 == dist 자산 md5 로 본다.
    if rc == 0 and _body_matches_dist_asset(dash, out):
        return True, "조각 파일 — 재조립 본문이 dist 자산(mw-app-*.js)과 md5 일치"
    return False, f"build.py 되붙이기 실패 rc={rc}"


def _check_py_syntax(p):
    # 261227-SLOT1-QA-WIRE: py_compile 전에 AST 사전검사(자유변수·__main__ 이후 오손) — 새 오손만(기준선 래칫).
    #   롤백: QA_RATCHET_WIRE_V1=0 → 예전 그대로. 모드: QA_RATCHET_MODE=WARN(기본·기록/경고만) | ENFORCE(차단).
    _pre_note = ""
    if os.environ.get("QA_RATCHET_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
        try:
            from zr_modules import qa_ratchet_guards as _qrg
            _pre = _qrg.precheck_file(p)
            _new = _pre.get("new_hits") or []
            if _new:
                _first = _new[0]
                _pre_note = "AST_PRE %d건 %s:%s %s(%s)" % (
                    len(_new), _first.get("file"), _first.get("line"),
                    _first.get("qualname"), _first.get("name"))
                if _qrg.mode() == "ENFORCE" and any(h.get("severity") != "warn" for h in _new):
                    return False, _pre_note
        except Exception:
            _pre_note = ""
    r = subprocess.run([sys.executable, "-m", "py_compile", str(p)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        return True, ("py_compile OK [" + _pre_note + "]") if _pre_note else "py_compile OK"
    return False, f"py_compile rc={r.returncode}"


def _check_node_syntax(p, ok_label="node --check"):
    r = subprocess.run(["node", "--check", str(p)],
                       capture_output=True, text=True, timeout=60)
    return (r.returncode == 0,
            f"{ok_label} OK" if r.returncode == 0 else f"node --check rc={r.returncode}")


def _check_bash_syntax(p):
    r = subprocess.run(["bash", "-n", str(p)],
                       capture_output=True, text=True, timeout=30)
    return r.returncode == 0, "bash -n OK" if r.returncode == 0 else f"bash -n rc={r.returncode}"


def check_file(p):
    ext = p.suffix.lower()
    try:
        if ext == ".py":
            return _check_py_syntax(p)
        if ext == ".js":
            # music_src/modules/*.js 는 music.html 인라인 script 를 기능 구역으로 자른 '조각'이다.
            # 조각만 떼면 if/else 중간에서 시작해 단독으로는 절대 문법을 만족하지 못한다.
            # 그래서 node --check 대신, 조각을 원래 순서로 되붙이는 build.py 검사로 본다
            # (body_md5 일치 = 라이브와 같은 내용). 261214-19/가사티켓 반복 반송 방지.
            if "music_src" in p.parts and "modules" in p.parts and _is_mw_slice(p):
                return _check_mw_slice(p)
            # 261220-2399: 조각 첫 줄이 <script> 면 단독 node --check 는 항상 실패한다.
            # 태그를 벗겨 검사한다(진짜 문법 오류는 그대로 잡힘).
            _txt = p.read_text(encoding="utf-8", errors="replace")
            if _txt.lstrip().lower().startswith("<script"):
                import re as _re
                import tempfile as _tf
                _fd, _tp = _tf.mkstemp(prefix="kr5tagcheck_", suffix=".js")
                try:
                    with open(_fd, "w", encoding="utf-8") as _fh:
                        _fh.write(_re.sub(r"</?script[^>]*>", "", _txt, flags=_re.I))
                    return _check_node_syntax(_tp, "node --check(script 태그 제거)")
                finally:
                    try:
                        os.unlink(_tp)
                    except OSError:
                        pass
            return _check_node_syntax(p)
        if ext == ".sh":
            return _check_bash_syntax(p)
        if ext == ".json":
            json.loads(p.read_text(encoding="utf-8"))
            return True, "json OK"
        ok = p.stat().st_size > 0
        return ok, "존재" if ok else "빈 파일(0B)"
    except FileNotFoundError:
        return None, "검사도구 없음(건너뜀)"
    except subprocess.TimeoutExpired:
        return False, "시간 초과"
    except Exception as exc:
        return False, f"{type(exc).__name__}"


_qav_check_file_base = check_file


def check_file(p):
    if qav_incremental_skip(p):
        return True, "증분검증: 내용 동일(지난 통과 해시) — 문법검사 생략"
    ok, note = _qav_check_file_base(p)
    if ok:
        qav_incremental_mark(p, True)
    return ok, note


def _qav_urllib_enabled():
    """QAV_URLLIB_V1=0 이면 기존 curl 서브프로세스 경로 그대로(즉시 롤백)."""
    return os.environ.get("QAV_URLLIB_V1", "1").strip() != "0"


def _qav_curl(args, timeout=15):
    """롤백 전용(QAV_URLLIB_V1=0): 기존 curl 서브프로세스 1회 호출."""
    r = subprocess.run(["curl"] + list(args), capture_output=True, text=True, timeout=timeout)
    return r.stdout or ""


_QAV_OPENER = None


def _qav_opener():
    """curl 처럼 리다이렉트를 따라가지 않는 opener(3xx 는 코드로 돌려준다)."""
    global _QAV_OPENER
    if _QAV_OPENER is None:
        class _NoRedirect(urllib.request.HTTPRedirectHandler):
            def redirect_request(self, req, fp, code, msg, headers, newurl):
                return None
        _QAV_OPENER = urllib.request.build_opener(_NoRedirect())
    return _QAV_OPENER


def _qav_net_error(exc):
    """연결 실패·타임아웃은 curl 의 http_code 000 과 같게 취급한다."""
    return isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError, OSError))


def _qav_http(url, method="GET", timeout=8, subproc_timeout=15, want_body=False):
    """curl -s -o /dev/null -w '%{http_code}' (또는 -w '\\n%{http_code}') 와 같은 (code, body).
    QAV_URLLIB_V1(기본 ON)이면 urllib.request 로, =0 이면 기존 curl 로 같은 결과를 만든다."""
    if not _qav_urllib_enabled():
        if want_body:
            args = ["-s", "-w", "\n%{http_code}", "-m", str(int(timeout))]
        else:
            args = ["-s", "-o", "/dev/null", "-w", "%{http_code}", "-m", str(int(timeout))]
            if method == "POST":
                args += ["-X", "POST", "-H", "Content-Type: application/json", "-d", "{}"]
        args.append(url)
        out = _qav_curl(args, timeout=subproc_timeout)
        if want_body:
            body, _, code = out.rpartition("\n")
            return code.strip(), body
        return (out or "").strip(), ""
    data = b"{}" if method == "POST" else None
    headers = {"Content-Type": "application/json"} if method == "POST" else {}
    try:
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with _qav_opener().open(req, timeout=timeout) as resp:
                code = str(getattr(resp, "status", None) or resp.getcode() or "")
                body = resp.read().decode("utf-8", "replace") if want_body else ""
                return code, body
        except urllib.error.HTTPError as e:
            code = str(e.code)
            body = ""
            if want_body:
                try:
                    body = e.read().decode("utf-8", "replace")
                except Exception:
                    pass
            try:
                e.close()
            except Exception:
                pass
            return code, body
    except Exception as exc:
        if _qav_net_error(exc):
            return "000", ""
        raise


def dash_alive():
    try:
        code, _ = _qav_http(DASH + "/", timeout=3, subproc_timeout=5)
        return code not in ("", "000")
    except Exception:
        return False


# 261215-58: 자동으로 호출하면 안 되는 부작용 라우트(삭제·발송·결제).
DANGEROUS_ROUTE_RE = re.compile(r"/(delete|remove|drop|send|publish|pay|order|deploy)(/|$)")

# POST 로 확인해도 되는 안전한 쓰기 라우트(상태를 만들지 않는 조회성 쓰기 포함).
# 261215-199: /api/agent-task 는 GET 404·POST 전용 쓰기 라우트다. 빈 본문 {} POST 는
#   same-origin 검사에서 403 으로 거절돼 부작용 없이 라우트 존재만 확인된다.
POST_PROBE_SAFE_RE = re.compile(
    r"/(save|upload|trigger|start|stop|set|reset|add|update|create|agent-task)(/|$)")


def _post_probe(route):
    """GET 404 인 쓰기 라우트를 POST 로 한 번만 확인한다.
    부작용이 큰 라우트는 호출하지 않고 사람 확인으로 남긴다(261215-58)."""
    if DANGEROUS_ROUTE_RE.search(route):
        return False, f"{route} POST 확인 생략(부작용 라우트·사람 확인 필요)"
    if not POST_PROBE_SAFE_RE.search(route):
        return False, f"{route} POST 확인 대상 아님(사람 확인 필요)"
    try:
        code, _ = _qav_http(DASH + route, method="POST", timeout=8, subproc_timeout=15)
        # 400/401/403/422 는 라우트가 살아 있다는 뜻이다(요청 내용만 문제).
        # 2xx 는 실제로 처리됐다는 뜻. 둘 다 '라우트 확인됨'으로 본다.
        if code == "200" or code in ROUTE_EXISTS_CODES or (code and code[0] == "2"):
            return True, f"{route} POST {code}(쓰기 라우트 실제 응답)"
        return False, f"{route} POST {code or '응답없음'}(쓰기 라우트 확인 실패)"
    except Exception as exc:
        return False, f"{route} POST {type(exc).__name__}"


def _query_probe(route):
    """쿼리 파라미터가 필요한 GET 라우트를 대표 파라미터로 한 번 더 확인한다.
    261216-175: 파일 라우트(/api/nas/file·/api/media)는 없는 경로를 주면
    핸들러가 살아 있어도 404 를 낸다. 다만 그때 본문은 JSON 오류이고,
    라우트 자체가 없으면 기본 HTML 404 라서 본문 모양으로 가른다."""
    try:
        code, body = _qav_http(DASH + route.rstrip("/") + "?path=/tmp",
                               timeout=8, subproc_timeout=15, want_body=True)
        if code == "200" or code in ROUTE_EXISTS_CODES:
            return True, f"{route}?path=… {code}(쿼리 라우트 확인)"
        if code == "404" and body.strip().startswith("{"):
            return True, f"{route}?path=… 404 JSON(핸들러 응답 — 쿼리 라우트 살아 있음)"
        return False, f"{route} 404(쿼리 붙여도 404 — 확인 필요)"
    except Exception as exc:
        return False, f"{route} 쿼리확인 {type(exc).__name__}"


def check_http(route):
    try:
        code, _ = _qav_http(DASH + route, timeout=8, subproc_timeout=15)
        if code == "200":
            return True, f"{route} 200"
        if code in ROUTE_EXISTS_CODES:
            return True, f"{route} {code}(라우트 존재)"
        if code == "404":
            # 261215-58: 404 를 '통과'로 도장 찍던 세 갈래를 없앴다.
            # 검사 생략과 통과는 다르다. 실제로 확인되기 전에는 통과시키지 않는다.
            if DANGEROUS_ROUTE_RE.search(route):
                # 삭제·발송처럼 자동 호출하면 안 되는 라우트는 사람이 확인해야 한다.
                return False, f"{route} 404(부작용 라우트 — 자동 확인 안 함·사람 확인 필요)"
            if WRITE_ROUTE_RE.search(route) or route_get_unsupported(route):
                ok_post, note_post = _post_probe(route)
                if ok_post:
                    return True, note_post
                return False, note_post
            if not route_registered(route):
                # 티켓 글이 없는 주소를 지목한 것이다. 통과가 아니라 검증 불가로 되돌린다.
                return False, f"{route} 404(대시보드에 없는 주소 — 검증 불가)"
            if route.rstrip("/") in route_needs_query(route):
                ok_q, note_q = _query_probe(route)
                if ok_q:
                    return True, note_q
                return False, note_q
            return False, f"{route} 404(등록된 주소인데 GET 404 — 확인 필요)"
        return False, f"{route} {code}"
    except Exception as exc:
        return False, f"{route} {type(exc).__name__}"


def _parse_declared_files(meta):
    raw = str(meta.get("files") or meta.get("changed_files") or "").strip()
    if not raw or raw in ("[]", "none", "없음"):
        return []
    raw = raw.strip("[]")
    out = []
    for tok in raw.split(","):
        t = tok.strip().strip('"').strip("'")
        if t.startswith("/") and ".bak" not in t:
            out.append(Path(t))
    return out


# 증거 네 자리(일꾼별 검증 기록)를 한곳에서 본다. 읽기만 한다.
_EVIDENCE_CACHE = None

def evidence_index():
    global _EVIDENCE_CACHE
    if _EVIDENCE_CACHE is not None:
        return _EVIDENCE_CACHE
    changed, passed, failed, stores = set(), 0, 0, 0
    for db in sorted(_glob.glob(os.path.expanduser("~/.hermes/profiles/*/verification_evidence.db"))):
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
            stores += 1
            for (raw,) in con.execute("select changed_paths_json from verification_state"):
                try:
                    for item in json.loads(raw or "[]"):
                        if isinstance(item, str) and not is_forbidden(item):
                            changed.add(item)
                except Exception:
                    pass
            for status, n in con.execute(
                    "select status, count(*) from verification_events group by status"):
                if status == "passed":
                    passed += n
                elif status == "failed":
                    failed += n
            con.close()
        except Exception:
            continue
    _EVIDENCE_CACHE = {"changed": changed, "passed": passed,
                       "failed": failed, "stores": stores}
    return _EVIDENCE_CACHE

def _is_inspection(meta, body):
    blob = " ".join(str(meta.get(k, "")) for k in ("kind", "type", "title")) + " " + body[:400]
    return bool(re.search(r"검사|점검|조사|리서치|보고서|확인만|읽기만", blob))

def _output_is_newer_than_claim(path, meta, tolerance_sec=120):
    """Existing artifact is not proof this ticket produced it.

    2026-12-15 수리: 기준을 created(티켓 생성 시각) 우선으로 둔다.
    claimed_at 은 재배정마다 갱신돼, 이미 끝난 작업의 산출물을 '재선점보다 오래됨'으로
    오탐해 완료→대기 반송 루프를 만들었다. created 는 재배정해도 안 바뀌므로 그 오탐이 없다.
    """
    # 261220-904: 폴백을 claimed_at 앞에 completed_at 으로 둔다.
    # claimed_at 은 재배정마다 갱신돼(261217-140: 완료 12-17 16:49 → 재선점 12-18 06:54)
    # 이미 통과한 산출물을 '선점보다 오래됨'으로 오탐한다. 완료 시각은 안 움직인다.
    raw = meta.get("created") or meta.get("completed_at") or meta.get("claimed_at")
    if not raw:
        return None
    try:
        stamp = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
        return path.stat().st_mtime >= stamp.timestamp() - tolerance_sec
    except (OSError, ValueError, TypeError):
        return None


def _has_pass_with_observation(meta, tid, body=""):
    """261217-05: verify_result 가 '통과' 이고 조사기록 저장소에 그 티켓의
    완료·관찰 기록이 함께 있으면 True.

    증거 파일이 선점 시각보다 오래됐다는 한 가지 이유만으로 이미 끝난 일을
    대기로 되돌리면, 같은 티켓을 여러 사람이 계속 다시 잡는 고리가 돈다
    (261216-25: 적용 후 2시간3분·감시 60회·실패 0회 관찰까지 있었는데 반송).
    관찰 기록이 없으면 예전처럼 옛 증거를 인정하지 않는다.
    """
    try:
        if str(meta.get("verify_result") or "").strip() != "통과":
            return False
    except Exception:
        return False
    try:
        import research_db as _rdb
        con = _rdb.connect()
        try:
            if _rdb.has_completion_record(con, tid):
                return True
            cands = [str(x) for x in _parse_declared_files(meta)]
            for line in (body or "").splitlines():
                for raw in PATH_RE.findall(line):
                    cands.append(raw.rstrip(".,)"))
            seen = set()
            for c in cands:
                if c in seen or is_forbidden(c):
                    continue
                seen.add(c)
                key = str(Path(c).resolve()) if Path(c).exists() else c
                try:
                    if _rdb.recent_confirmed(con, key, days=30):
                        return True
                except Exception:
                    continue
        finally:
            con.close()
    except Exception:
        pass
    return False

def _elapsed_sec(meta):
    # completed_at 이 선점보다 앞서면(이전 완료 기록이 남아 있는 티켓) 계산하지 않는다.
    # 그런 값을 그대로 쓰면 '1분 안 완료'로 잘못 판정해 진짜 작업을 반송한다.
    try:
        a = datetime.fromisoformat(str(meta.get("claimed_at")).replace("Z", "+00:00"))
        b = datetime.fromisoformat(str(meta.get("completed_at")).replace("Z", "+00:00"))
        delta = (b - a).total_seconds()
        if delta < 0:
            return None
        return delta
    except Exception:
        return None


def _prefilter_finalized(files):
    """261220-904: status 가 '최종완료' 인 티켓을 검사 후보에서 먼저 뺀다.

    verify_ticket() 이 어차피 같은 판정으로 skip 하므로 결과는 같고, 읽는 양만 줄어든다.
    앞머리(--- ~ ---)만 잘라 보므로 CIFS 본문 전체 읽기를 피한다.
    """
    keep = []
    for p in files:
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                head = fh.read(1500)
        except OSError:
            keep.append(p)
            continue
        if 'status: "최종완료"' in head or "status: '최종완료'" in head or "status: 최종완료" in head:
            continue
        keep.append(p)
    return keep



# === 270101-454 흡수 4항목 (2027-01-02 keyring_2) ===
# 1) 검증실패 사유를 담당자에게 반환(자동 재작업)   롤백 VERIFY_FAIL_REWORK_V1=0
# 2) 검증예산 상한: 작은 일 1회 · 중요(P0/P1·heavy) 2회   롤백 VERIFY_BUDGET_CAP_V1=0
# 3) 증분검증 기본값: 내용 해시가 그대로면 문법검사 생략   롤백 QAV_INCREMENTAL_V1=0
# 4) 무토큰 모듈 교체 표준: 입출력 재생 일치율 100% 함수 qav_replay_equivalence()
_QAV_STATE_DIR = os.path.join(str(Path.home()), ".hermes", "state")
_QAV_BUDGET_FILE = os.path.join(_QAV_STATE_DIR, "verify_budget.json")
_QAV_INC_FILE = os.path.join(_QAV_STATE_DIR, "qav_incremental_cache.json")


def _qav_flag(name, default="1"):
    v = os.environ.get(name, default)
    return str(v).strip().lower() not in ("0", "false", "off", "no", "")


def _qav_load_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:
        return {}


def _qav_save_json(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False)
        os.replace(tmp, path)
    except Exception:
        pass


def qav_budget_key(meta, tid):
    return "%s#e%s" % (tid, str(meta.get("lease_epoch") or "0").strip())


def qav_budget_cap(meta):
    pr = str(meta.get("priority") or "").strip()
    tier = str(meta.get("tier") or "").strip().lower()
    return 2 if (pr in ("0", "1") or tier == "heavy") else 1


def qav_budget_check(meta, tid):
    """(allowed, used, cap) — 같은 선점(lease_epoch) 안에서 재검증 횟수를 센다."""
    cap = qav_budget_cap(meta)
    st = _qav_load_json(_QAV_BUDGET_FILE)
    used = int(st.get(qav_budget_key(meta, tid), 0) or 0)
    return (used < cap), used, cap


def qav_budget_bump(meta, tid):
    st = _qav_load_json(_QAV_BUDGET_FILE)
    k = qav_budget_key(meta, tid)
    st[k] = int(st.get(k, 0) or 0) + 1
    _qav_save_json(_QAV_BUDGET_FILE, st)
    return st[k]


def _qav_file_sha(p):
    try:
        import hashlib
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()[:32]
    except Exception:
        return ""


def qav_incremental_skip(p):
    """증분검증: 지난번 통과 때와 내용 해시가 같으면 문법검사 생략(기본값)."""
    if not _qav_flag("QAV_INCREMENTAL_V1"):
        return False
    c = _qav_load_json(_QAV_INC_FILE)
    rec = c.get(str(p)) or {}
    return bool(rec.get("ok")) and rec.get("sha") and rec.get("sha") == _qav_file_sha(p)


def qav_incremental_mark(p, ok):
    if not _qav_flag("QAV_INCREMENTAL_V1"):
        return
    c = _qav_load_json(_QAV_INC_FILE)
    c[str(p)] = {"sha": _qav_file_sha(p), "ok": bool(ok), "at": now_iso()}
    if len(c) > 4000:
        c = dict(list(c.items())[-3000:])
    _qav_save_json(_QAV_INC_FILE, c)


def qav_replay_equivalence(old_path, new_path, cases, loader=None):
    """무토큰 모듈 교체 표준: 같은 입력으로 옛/새 모듈을 재생해 출력 일치율을 잰다.
    cases: [(args, kwargs), ...] 또는 [callable(module), ...]; 100% 일치여야 교체 완료."""
    import importlib.util as _ilu

    def _load(path, name):
        spec = _ilu.spec_from_file_location(name, path)
        mod = _ilu.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod

    a = _load(old_path, "qav_old_mod")
    b = _load(new_path, "qav_new_mod")
    fn = loader or "run"
    match, total, diffs = 0, 0, []
    for c in cases or []:
        total += 1
        try:
            if callable(c):
                oa, ob = c(a), c(b)
            else:
                args, kwargs = c
                oa = getattr(a, fn)(*args, **kwargs)
                ob = getattr(b, fn)(*args, **kwargs)
            same = json.dumps(oa, sort_keys=True, default=str) == json.dumps(ob, sort_keys=True, default=str)
        except Exception as e:
            same = False
            oa, ob = "exc:" + type(e).__name__, ""
        if same:
            match += 1
        else:
            diffs.append({"case": total, "old": str(oa)[:120], "new": str(ob)[:120]})
    return {"match": match, "total": total, "ratio": (match / total if total else 0.0),
            "ok": total > 0 and match == total, "diffs": diffs[:5]}


def verify_ticket(path, dry_run=False, bounce_fake=False, root=ROOT,
                  events_url=None, events_log=EVENTS_LOG):
    meta, body = parse(path)
    tid = meta.get("id", path.stem)
    if meta.get("status") == "최종완료":
        return {"id": tid, "state": "skip", "note": "이미 최종완료"}
    if _qav_flag("VERIFY_BUDGET_CAP_V1"):
        _b_ok, _b_used, _b_cap = qav_budget_check(meta, tid)
        if not _b_ok:
            return {"id": tid, "state": "skip",
                    "note": f"검증예산 소진({_b_used}/{_b_cap}) — 같은 선점에서 재검증 생략"}

    # 선점 전에 이미 있던 산출물은 새 작업의 증거로 취급하지 않는다.
    _stale_outputs = False
    # 2026-12-15 수리: 기준 시각은 created 우선(재배정해도 안 바뀜). 없을 때만 claim/completed.
    _raw_claim = meta.get("created") or meta.get("claimed_at") or meta.get("completed_at")
    if _raw_claim:
        try:
            _claim_ts = datetime.fromisoformat(str(_raw_claim).replace("Z", "+00:00")).timestamp()
            _expected = _parse_declared_files(meta)
            for _line in body.splitlines():
                _m = re.search(r"(?:증거\s*자리|산출물)\s*[:：]?(.*)$", _line)
                if _m:
                    for _raw in PATH_RE.findall(_m.group(1)):
                        _candidate = Path(_raw.rstrip(".,)"))
                        if not is_forbidden(_candidate) and _candidate not in _expected:
                            _expected.append(_candidate)
            if _is_inspection(meta, body):
                _expected = [x for x in _expected if x not in _parse_declared_files(meta)]
            _stale_outputs = any(
                x.is_file() and x.stat().st_mtime < _claim_ts - 120
                for x in _expected[:25]
            )
            # 261217-05: 통과 검사+관찰 기록이 있으면 옛 산출물을 '가짜'로 보지 않는다.
            if _stale_outputs and _has_pass_with_observation(meta, tid, body):
                _stale_outputs = False
        except (OSError, ValueError, TypeError):
            _stale_outputs = False

    if str(meta.get("gate", "")).lower() == "off":
        return {"id": tid, "state": "skip", "note": "gate=off"}

    checks, ok_all, missing = [], True, 0

    # 261224-5YR-WHY1: 자동 채움 표시(five_autofilled) 또는 다섯 줄 누락 시 완료로 통과시키지 않고 거절
    if _five is not None and _five.completed_after_cutoff(meta, path):
        _declared = ",".join(str(x) for x in _parse_declared_files(meta)
                             if not is_forbidden(x))
        _missing = _five.missing_five(meta, body, files=_declared)
        _autofilled = str(meta.get("five_autofilled") or "").strip()
        if _autofilled:
            ok_all = False
            checks.append(f"자동 채움 표시(five_autofilled={_autofilled}) — 실증거 기록 필요")
        elif _missing and not _stale_outputs:
            ok_all = False
            checks.append(f"다섯 줄 기록 누락({', '.join(_missing)}) — 자동 채움 통과 차단")

    # 1. 명시된 변경 파일(files) 엄격 확인
    declared = [p for p in _parse_declared_files(meta) if not is_forbidden(p)]
    declared_set = {str(p) for p in declared}
    _db_only_declared = bool(declared) and all(
        p.name == "queue.db" or p.suffix.lower() in (".db", ".sqlite", ".sqlite3")
        for p in declared
    )
    if _db_only_declared:
        checks.append("queue.db(상태 DB)만 변경됨 — 실코드/검증 증거 필요")
        ok_all = False
    for p in declared[:25]:
        if not p.exists():
            checks.append(f"{p.name}: 파일 없음")
            ok_all = False
            continue
        ok, note = check_file(p)
        if ok is None:
            continue
        checks.append(f"{p.name}: {note}")
        if not ok:
            ok_all = False

    # 2. 본문/메타 경로 확인(보고서 경로 등)
    blob = body + "\n" + " ".join(str(v) for v in meta.values())
    paths, seen = [], set()
    for m in PATH_RE.findall(blob):
        m = m.rstrip(".,)")
        if m in seen or ".bak" in m or m in declared_set:
            continue
        seen.add(m)
        paths.append(Path(m))

    targets = [p for p in paths if not is_forbidden(p)]
    skipped = len(paths) - len(targets)

    for p in targets[:25]:
        if not p.exists():
            # 보고서 폴더(.md) 경로가 본문/결과에 명시됐는데 없으면 실패 처리
            if "03_보고서_리서치" in str(p) and p.suffix.lower() == ".md":
                checks.append(f"{p.name}: 보고서 없음")
                ok_all = False
            else:
                missing += 1
            continue
        ok, note = check_file(p)
        if ok is None:
            continue
        checks.append(f"{p.name}: {note}")
        if not ok:
            ok_all = False

    # 3. HTTP 라우트 확인 (대시보드가 살아있을 때만)
    routes = []
    # 부정 시험 예시로 적힌 주소는 주장으로 보지 않는다(261215-58 반송 2회).
    neg_markers = ("False", "사람 확인", "부작용", "검증 불가", "확인 대상 아님",
                   "없는 주소", "자동 확인 안 함", "실패")
    for line in blob.splitlines():
        if any(k in line for k in neg_markers):
            continue
        for m in HTTP_RE.finditer(line):
            rt = m.group(0).rstrip(".")
            if "..." in rt or rt.endswith("/") or rt in ("/health", "/status"):
                continue
            if rt not in routes:
                routes.append(rt)
    routes = routes[:3]
    if routes and not NO_CHECK_HTTP and dash_alive():
        for rt in routes:
            ok, note = check_http(rt)
            checks.append(note)
            if not ok:
                ok_all = False

    # 3-b. 261215-194: 완료된 일의 확인 사실이 조사기록 저장소에 남았는지 본다.
    # 남기지 않았으면 여기서 자동으로 남기고, 남길 대상이 없으면 검사 일로 본다.
    if not _is_inspection(meta, body) and ok_all:
        try:
            import sys as _sys
            if str(Path(__file__).resolve().parent) not in _sys.path:
                _sys.path.insert(0, str(Path(__file__).resolve().parent))
            import research_db as _rdb
            _con = _rdb.connect()
            if not _rdb.has_completion_record(_con, tid):
                _files = [str(x) for x in (declared + targets)[:10]] or [
                    str(x) for x in _parse_declared_files(meta)]
                _added = _rdb.record_completion_fact(
                    _con, tid, meta.get("title") or "", _files,
                    agent="auto_verify")
                if _added:
                    checks.append(f"조사기록 자동 보완 {_added}건")
                elif _files:
                    # 같은 주장이 이미 다른 티켓으로 기록돼 있으면 중복 차단이 걸린 것 —
                    # 기록이 없는 게 아니므로 막지 않는다. 정말 아무 기록도 없을 때만 막는다.
                    _known = 0
                    try:
                        for _f in _files[:10]:
                            _k = str(Path(_f).resolve()) if Path(_f).exists() else _f
                            if _rdb.recent_confirmed(_con, _k, days=30):
                                _known += 1
                    except Exception:
                        _known = 1
                    if _known:
                        checks.append(f"조사기록 이미 있음(인용 {_known}건)")
                    else:
                        ok_all = False
                        checks.append("조사기록 누락: 완료 사실이 저장소에 없음")
            _con.close()
        except Exception:
            pass

    # 4. 증거 네 자리를 함께 본다.
    ev = evidence_index()
    checked_paths = {str(p) for p in declared} | {str(p) for p in targets}
    ev_hits = checked_paths & ev["changed"]
    if not ok_all and ev_hits and ev["passed"]:
        # 일감에 적힌 자리가 틀렸어도 증거 자리에 실제 변경과 통과 기록이 있으면 잘못 막지 않는다.
        only_missing = all(("파일 없음" in c or "보고서 없음" in c or "OK" in c or "존재" in c)
                           for c in checks)
        if only_missing:
            ok_all = True
            checks.append(f"증거 자리에서 확인 {len(ev_hits)}건")
    if ok_all and checks and not ev_hits:
        # 기존 산출물의 단순 존재를 이번 티켓의 증거로 인정하지 않는다.
        expected_outputs = list(declared)
        for line in body.splitlines():
            _m = re.search(r"(?:증거\s*자리|산출물)\s*[:：]?(.*)$", line)
            if _m:
                for raw_path in PATH_RE.findall(_m.group(1)):
                    candidate = Path(raw_path.rstrip(".,)"))
                    if not is_forbidden(candidate) and candidate not in expected_outputs:
                        expected_outputs.append(candidate)
        # 검사/조사는 입력 파일을 바꾸지 않으므로 결과 증거만 확인한다.
        if _is_inspection(meta, body):
            expected_outputs = [p for p in expected_outputs if p not in declared]
        # 261217-05: 통과 검사 + 관찰 기록이 함께 있으면, 증거 파일 나이 하나로는
        # 되돌리지 않는다. 관찰 기록이 없으면 예전 규칙 그대로 본다.
        _trust_old = _has_pass_with_observation(meta, tid, body)
        for output in expected_outputs[:25]:
            try:
                if not output.is_file():
                    continue
                fresh_for_ticket = _output_is_newer_than_claim(output, meta)
                if fresh_for_ticket is False:
                    if _trust_old:
                        checks.append(f"{output.name}: 옛 파일이지만 통과 검사+관찰 기록 있어 유지")
                    else:
                        ok_all = False
                        checks.append(f"{output.name}: 선점/완료 시각보다 오래된 파일(기존 파일은 증거 아님)")
            except OSError:
                pass

        # 파일이 있기만 해서 통과하던 경우: 1분 안에 끝났고 증거도 없고
        # 손댄 흔적(최근 수정)도 없으면 가짜로 본다. 검사 일은 막지 않는다.
        elapsed = _elapsed_sec(meta)
        fresh = False
        for p in list(declared) + list(targets):
            try:
                if p.exists() and (datetime.now().timestamp() - p.stat().st_mtime) < 86400:
                    fresh = True
            except OSError:
                pass
        if elapsed is not None and elapsed < 60 and not fresh and not _is_inspection(meta, body):
            ok_all = False
            checks.append("1분 안 완료인데 증거와 최근 수정 흔적 없음")

    if not checks:
        if _is_inspection(meta, body):
            # 검사 일은 변경 파일이 없어도 막지 않는다. 보고서 글 자체가 증거다.
            if not dry_run:
                upd = {"verify_status": "통과", "verified_at": now_iso(),
                       "verify_summary": "검사 일이라 변경 파일 없이 통과", "status": "최종완료"}
                meta.update(upd)
                write_meta(path, meta, body)
            return {"id": tid, "state": "pass", "note": "검사 일이라 변경 파일 없이 통과"}
        return {"id": tid, "state": "skip", "note": f"검증할 산출물 없음(경로 {len(paths)}건)"}

    summary = "; ".join(checks[:6])
    if skipped:
        summary += f" (금지경로 {skipped}건 건너뜀)"
    if missing:
        summary += f" (미존재 경로 {missing}건)"

    if not dry_run:
        upd = {"verify_status": "통과" if ok_all else "검증실패",
               "verified_at": now_iso(), "verify_summary": summary[:300]}
        if ok_all:
            upd["status"] = "최종완료"
            meta.update(upd)
            write_meta(path, meta, body)
        else:
            if bounce_fake:
                cnt = int(meta.get("fake_bounce_count") or 0) + 1
                upd["status"] = "대기"
                upd["fake_bounce_count"] = str(cnt)
                # 261218-9985: 같은 티켓이 두 번 넘게 거짓 완료로 반송되면 잠근다.
                # ready:false + no_reclaim(거짓 완료한 일꾼) → 결정자가 풀 때까지 다시 안 잡힌다.
                lock_note = ""
                if cnt >= 2:
                    upd["ready"] = "false"
                    _faker = str(meta.get("claimed_by") or meta.get("completed_by") or "").strip()
                    if not str(meta.get("no_reclaim") or "").strip() and _faker:
                        upd["no_reclaim"] = _faker
                    _nr = str(upd.get("no_reclaim") or meta.get("no_reclaim") or "").strip()
                    lock_note = (" · 잠금: ready=false" + (f", no_reclaim={_nr}" if _nr else "")
                                 + " — 결정자가 풀 때까지 자동 재선점·재배정 중단")
                if _qav_flag("VERIFY_FAIL_REWORK_V1"):
                    _rw_who = str(meta.get("claimed_by") or meta.get("completed_by") or "").strip()
                    if _rw_who and cnt < 2:
                        try:
                            _rw_n = int(meta.get("rework_count") or 0) + 1
                        except Exception:
                            _rw_n = 1
                        upd["rework_from"] = _rw_who
                        upd["rework_at"] = now_iso()
                        upd["rework_count"] = str(_rw_n)
                        upd["rework_reason"] = summary[:200]
                        upd["owner"] = _rw_who
                        lock_note += f" · 재작업 반환: {_rw_who} 에게 사유 반환"
                meta.update(upd)
                new_body = (body.rstrip()
                            + f"\n\n- [{now_iso()}] [자동검증] 가짜 완료 감지 → 대기/ 복귀: {summary[:200]}{lock_note}\n")
                write_meta(path, meta, new_body)
                wait_dir = Path(root) / "대기"
                wait_dir.mkdir(parents=True, exist_ok=True)
                shutil.move(str(path), str(wait_dir / path.name))
                _store_after_move(tid, "대기", meta.get("title") or path.stem)
                post_fake_alert(tid, path.stem, summary + lock_note,
                                events_url=events_url, events_log=events_log)
                # 261227-SLOT1-QA-WIRE: 검증 실패 반사 사례를 오답노트 래치에 자동 편입(롤백: QA_RATCHET_WIRE_V1=0).
                if os.environ.get("QA_RATCHET_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no", ""):
                    try:
                        from zr_modules import qa_ratchet_guards as _qrg
                        _qrg.latch_regression({"ticket_id": tid, "source": "queue_auto_verify",
                                               "reason": "verify_fail", "guard": "queue_auto_verify",
                                               "detail": summary[:300], "verdict": "hold"})
                    except Exception:
                        pass
            else:
                meta.update(upd)
                write_meta(path, meta, body)

    if not dry_run and _qav_flag("VERIFY_BUDGET_CAP_V1"):
        qav_budget_bump(meta, tid)
    return {"id": tid, "state": "pass" if ok_all else "fail", "note": summary}


def main():
    ap = argparse.ArgumentParser(description="완료/ 티켓 자동 검증")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--bounce-fake", action="store_true", help="검증 실패 티켓을 대기/로 되돌리고 피클에게 알림")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--id", default="")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    done = Path(a.root) / "완료"
    if not done.exists():
        print(f"[error] 완료/ 폴더 없음: {done}", file=sys.stderr)
        return 2

    files = sorted([p for p in done.glob("*.md") if p.is_file() and ".bak" not in p.name],
                   key=lambda p: p.stat().st_mtime, reverse=True)
    if a.id:
        files = [p for p in files if parse(p)[0].get("id") == a.id]
    # 261220-904: 최근 30건 중 29건이 '이미 최종완료'라 매 5분마다 같은 파일만 다시 읽고
    # 실제로는 1건만 검사됐다. 끝난 티켓을 먼저 걸러 내고 남은 것부터 limit 만큼 본다.
    if not a.id:
        files = _prefilter_finalized(files)
    if a.limit:
        files = files[: a.limit]

    res = [verify_ticket(p, dry_run=a.dry_run, bounce_fake=a.bounce_fake, root=Path(a.root)) for p in files]
    # 261215-42 4단: 새 일정을 만들지 않고 이 회차에 하루 뒤 다시 보기를 얹는다.
    try:
        import queue_board as _qb
        from types import SimpleNamespace as _NS
        # 261220-904: 다시 보기는 없어도 되는 단계다. 다른 일꾼이 큐를 잡고 있으면
        # 60초를 버리지 않고 3초만 시도한 뒤 건너뛴다(5분마다 60초 헛바퀴 제거).
        # 261230 BOARD_FINE_LOCK_ALL_V1: '하루 뒤 다시 보기'(최대 5건 검사 명령 실행, 실측 최장 보유 99.8s)를
        #   전역 board.lock 으로 통째로 감싸던 것을 뺀다. 그동안 claim/next/release 가 전역 락을 기다렸다.
        #   cmd_recheck 는 티켓마다 _opt_lock("recheck", timeout=3) 로 상태전이만 짧게 잠근다(쓰기 구간).
        #   롤백(=0): 예전처럼 전역 락 안에서 다시 보기.
        if os.environ.get("BOARD_FINE_LOCK_ALL_V1", "1").strip() == "0":
            with _qb._board_lock("recheck", timeout=3):
                _qb.cmd_recheck(_NS(root=Path(a.root), limit=5, dry_run=a.dry_run,
                                    no_event=False, verify_timeout=180))
        else:
            _qb.cmd_recheck(_NS(root=Path(a.root), limit=5, dry_run=a.dry_run,
                                no_event=False, verify_timeout=180))
    except Exception as _e:
        print(f"  · 하루 뒤 다시 보기 건너뜀: {str(_e)[:80]}", file=sys.stderr)
    passed = [r for r in res if r["state"] == "pass"]
    failed = [r for r in res if r["state"] == "fail"]
    skipped = [r for r in res if r["state"] == "skip"]

    if a.json:
        print(json.dumps({"total": len(res), "pass": len(passed), "fail": len(failed),
                          "skip": len(skipped), "results": res}, ensure_ascii=False))
        return 0 if not failed else 1

    for r in passed:
        print(f"[최종완료] {r['id']} — {r['note'][:120]}")
    for r in failed:
        tag = "[가짜완료→대기]" if a.bounce_fake and not a.dry_run else "[검증실패]"
        print(f"{tag} {r['id']} — {r['note'][:160]}")
    print(f"\n검사 {len(res)}건 · 통과 {len(passed)} · 실패 {len(failed)} · 건너뜀 {len(skipped)}"
          + ("  (dry-run: 파일 변경 없음)" if a.dry_run else ""))
    return 0 if not failed else 1




def _record_last_success(key, ok=True):
    """261215-94: 루프 생존 1단계 — 마지막 성공 시각을 state 폴더 한 파일에 남긴다."""
    try:
        import json as _json
        from datetime import datetime as _dt
        from pathlib import Path as _P
        p = _P("/home/fred9303/.hermes/state/loop_heartbeat.json")
        data = {}
        if p.exists():
            try:
                data = _json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                data = {}
        data[key] = _dt.now().astimezone().isoformat(timespec="seconds")
        data[key + "_rc"] = 0 if ok else 1
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(".tmp")
        tmp.write_text(_json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(p)
    except Exception:
        pass

if __name__ == "__main__":
    _rc = main()
    _record_last_success("queue_auto_verify", _rc == 0)
    sys.exit(_rc)
