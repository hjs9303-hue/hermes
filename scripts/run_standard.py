#!/usr/bin/env python3
"""반복 작업 표준 실행기 (261220-993 복구 · 261220-912 원클릭 5종 추가).

261220-910 티켓이 번호 겹침으로 다른 일로 닫혀 이 파일이 실제로 없었고,
선행으로 묶인 261220-911·916이 없는 파일을 기다렸다. 여기서 최소 표준
명령만 0토큰으로 제공한다. 서버 재기동·삭제는 하지 않는다.

261220-912(keyring_4): 대시보드 원클릭 운영 5종용 서브커맨드 3종 추가
  clean-all  : 0원 청소 점검(미리보기, 삭제 없음) — zero_routines r16 --json
  qa-all     : 4대 앱 HTTP 200 + JS 문법 검사 — app_health_zero_check.py
  news-check : 뉴스 변화 감지 24시간 통계(읽기만) — news_change_brief.py --stats
"""
import argparse
import ast
import hashlib
import json
import os
import py_compile
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

HOME = Path.home()
# 261220-HQ665 1단계 + 261220-1101: 경로·포트 상수는 config/system_ssot.json 한 곳에서만 읽는다.
# 파일이 없거나 깨지면 빈 값으로 성공인 척하지 않고 _SSOT_ERROR에 남겨 ssot-check/queue-health가 실패로 낸다.
SSOT_PATH = HOME / ".hermes/config/system_ssot.json"
SSOT_REQUIRED = ("queue_root", "shared_root", "events_file", "dashboard_dir", "scripts_dir", "dashboard_port")


def _load_ssot(path=SSOT_PATH):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001 - 실패를 숨기지 않고 그대로 돌려준다
        return {}, f"{type(exc).__name__}: {exc}"
    if not isinstance(data, dict) or not data:
        return {}, "system_ssot.json이 비었거나 객체가 아닙니다"
    return data, ""


def _validate_ssot(data):
    """(문제 목록) — 필수 키 누락·빈 값·없는 경로·포트 이상을 모두 문제로 센다."""
    problems = []
    for key in SSOT_REQUIRED:
        val = data.get(key)
        if val is None or val == "":
            problems.append(f"{key} 없음/빈 값")
    for key in ("queue_root", "shared_root", "dashboard_dir", "scripts_dir"):
        val = data.get(key)
        if val and not Path(val).exists():
            problems.append(f"{key} 경로 없음: {val}")
    port = data.get("dashboard_port")
    if port is not None and not (isinstance(port, int) and 1 <= port <= 65535):
        problems.append(f"dashboard_port 이상: {port!r}")
    return problems


_SSOT, _SSOT_ERROR = _load_ssot()
QUEUE_ROOT = Path(_SSOT["queue_root"]) if _SSOT.get("queue_root") else None
DASHBOARD = Path(_SSOT.get("dashboard_dir") or HOME / ".hermes/services/runtime/dashboard")
SCRIPTS = Path(_SSOT.get("scripts_dir") or HOME / ".hermes/scripts")
DASHBOARD_PORT = _SSOT.get("dashboard_port")

COMMANDS = [
    ("list", "표준 명령 목록"),
    ("queue-health", "큐 폴더 건수와 부하"),
    ("deploy-check", "대시보드 서버 문법검사 + 로컬 HTTP 확인 (재기동 없음, --quick은 문법만)"),
    ("clean-all", "0원 청소 점검(미리보기, 삭제 없음): /tmp·.bak 정리 대상 수"),
    ("qa-all", "4대 앱 로컬·공개 HTTP 200 + JS 문법 검사 (0원)"),
    ("news-check", "뉴스 변화 감지 최근 24시간 통계 (읽기만)"),
    ("split-verify", "원본 파일 심볼이 분할 모듈에 다 있는지 대조"),
    ("ticket-lint", "대기 티켓 머리말 누락·중복 번호 점검"),
    ("ssot-check", "system_ssot.json 필수 키·경로·포트 검증 (문제 있으면 실패)"),
    ("giant-files", "거대 파일 실측 순서표 (조립 결과물 표시, 읽기만)"),
    ("packet-check", "작업패킷 JSON이 소형 배치 스키마(target 1~2개·10분 컷)를 지키는지 검증"),
    ("map-tags", "조사지도 파일명을 P1~P8 프로젝트로 0원 자동 태깅해 건수 보고 (읽기만)"),
    ("bak-scan", "스킬 폴더 .bak/backups dry-run 스캔·매핑 생성 (이동·삭제 없음)"),
    ("conveyor", "0원 선처리 2단 컨베이어: 표준 레시피 티켓 verify_cmd 자동 실행, 실패·custom만 LLM 인계 (--apply)"),
    ("prep-pack", "토큰 최적화 3종: PREP_PACK 100줄 컷 + 출력 80줄 상한 + sha1 무변화 스킵"),
]



# ---------- 261221-PREP1: 토큰 최적화 3종 (PREP_PACK 100줄 컷 · 출력 80줄 상한 · sha1 스킵) ----------
# 플래그: TOKEN_OPT_V1=0 이면 예전 동작(자르지 않음·스킵 없음)으로 즉시 복귀.
TOKEN_OPT_V1 = os.getenv("TOKEN_OPT_V1", "1") == "1"
PREP_CTX_MAX_LINES = 100     # 주입 컨텍스트 최대 줄 수
PREP_CTX_MAX_CHARS = 6000    # 이중 하드캡(무료 모델 length_cut 차단)
PREP_HEAD_LINES = 40         # 컨텍스트 앞에서 살리는 줄 수
PREP_OUT_MAX_LINES = 80      # LLM 출력 상한
PREP_STATE = HOME / ".hermes/state/prep_pack_sha.json"


def _prep_state_load():
    try:
        data = json.loads(PREP_STATE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:  # noqa: BLE001 - 상태 파일이 없거나 깨지면 빈 장부로 시작
        return {}


def _prep_prev_sha(key=""):
    return str(_prep_state_load().get(key or "") or "")


def _prep_save_sha(key, sha):
    """다음 회차 무변화 판정용으로 sha1 을 남긴다. 실패는 숨기지 않고 문자열로 돌려준다."""
    try:
        data = _prep_state_load()
        data[key or ""] = sha
        PREP_STATE.parent.mkdir(parents=True, exist_ok=True)
        PREP_STATE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        return ""
    except Exception as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}"


def build_prep_pack(lines, prev_sha="", max_ctx_lines=PREP_CTX_MAX_LINES, max_out_lines=PREP_OUT_MAX_LINES):
    """컨텍스트를 100줄/6,000자로 자르고, 직전과 입력이 같으면 LLM 호출 자체를 생략한다."""
    lines = [str(x) for x in lines]
    body = "\n".join(lines)
    cur_sha = hashlib.sha1(body.encode("utf-8")).hexdigest()[:12]
    if TOKEN_OPT_V1 and prev_sha and cur_sha == prev_sha:
        return {"skip": True, "reason": "SKIP_NO_DELTA", "sha": cur_sha, "output_max_lines": max_out_lines}
    kept, trimmed = lines, 0
    if TOKEN_OPT_V1 and len(kept) > max_ctx_lines:
        trimmed = len(kept) - max_ctx_lines + 1
        head = kept[:PREP_HEAD_LINES]
        tail = kept[-(max_ctx_lines - PREP_HEAD_LINES - 1):]
        kept = head + [f"... ({trimmed} lines trimmed by PREP_PACK) ..."] + tail
    text = "\n".join(kept)
    chars_cut = 0
    if TOKEN_OPT_V1 and len(text) > PREP_CTX_MAX_CHARS:
        chars_cut = len(text) - PREP_CTX_MAX_CHARS
        text = text[:PREP_CTX_MAX_CHARS]
    return {
        "skip": False,
        "sha": cur_sha,
        "lines_in": len(lines),
        "lines_out": len(kept),
        "trimmed": trimmed,
        "chars_cut": chars_cut,
        "context": text,
        "output_max_lines": max_out_lines,
        "output_rule": f"응답은 핵심 결론·패치 위주로 최대 {max_out_lines}줄 이내로 작성",
    }


def cap_output(text, max_out_lines=PREP_OUT_MAX_LINES):
    """LLM 출력이 상한을 넘으면 자르고, 몇 줄 잘렸는지 한 줄 남긴다."""
    if not TOKEN_OPT_V1:
        return text
    lines = str(text).split("\n")
    if len(lines) <= max_out_lines:
        return text
    return "\n".join(lines[:max_out_lines]) + f"\n... (출력 {max_out_lines}줄 상한, {len(lines) - max_out_lines}줄 잘림)"


def cmd_prep_pack(a):
    """파일(또는 stdin) 한 덩이를 작업팩으로 조립한다. --apply 면 sha1 장부에 기록."""
    if a.file:
        try:
            raw = Path(a.file).read_text(encoding="utf-8", errors="replace")
        except Exception as exc:  # noqa: BLE001
            print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
            return 1
    else:
        raw = sys.stdin.read()
    lines = raw.split("\n")
    key = a.key or (a.file or "stdin")
    prev = a.prev_sha if a.prev_sha is not None else ("" if a.no_state else _prep_prev_sha(key))
    pack = build_prep_pack(lines, prev_sha=prev, max_ctx_lines=a.max_lines, max_out_lines=a.max_out)
    if not pack.get("skip") and a.apply:
        err = _prep_save_sha(key, pack["sha"])
        pack["state_error"] = err
    print(json.dumps(pack, ensure_ascii=False))
    return 0


def cmd_list(_a):
    for name, desc in COMMANDS:
        print(f"{name}: {desc}")
    return 0


def cmd_queue_health(a):
    if not a.root and QUEUE_ROOT is None:
        print(f"queue-health FAIL: system_ssot.json에서 queue_root를 못 읽음 ({_SSOT_ERROR or '키 없음'})")
        return 1
    root = Path(a.root) if a.root else QUEUE_ROOT
    total = 0
    for sub in ("대기", "진행중", "보류", "완료", "제안함"):
        d = root / sub
        n = len(list(d.rglob("*.md"))) if d.exists() else 0
        total += n
        print(f"{sub}: {n}")
    print(f"합계: {total}")
    try:
        print("loadavg: " + " ".join(f"{x:.2f}" for x in __import__("load_gate").raw_loads()))
    except OSError:
        pass
    return 0

SNAPSHOT_DIR = Path("/dev/shm/last_good_dashboard")  # 261220-916: 직전 정상본 1개만(재기동 시 자동 폐기)


def _snapshot_refresh(files):
    """검사에 통과한 현재 서버 파일을 '마지막 정상본'으로 1벌만 저장한다."""
    try:
        tmp = SNAPSHOT_DIR.with_name("last_good_dashboard.new")
        if tmp.exists():
            shutil.rmtree(tmp)
        tmp.mkdir(parents=True)
        for f in files:
            rel = Path(f).relative_to(DASHBOARD)
            dest = tmp / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(f, dest)
        (tmp / "manifest.json").write_text(
            json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "count": len(files)}, ensure_ascii=False),
            encoding="utf-8")
        if SNAPSHOT_DIR.exists():
            shutil.rmtree(SNAPSHOT_DIR)
        tmp.rename(SNAPSHOT_DIR)
        return True
    except Exception as exc:  # noqa: BLE001 - 스냅샷 실패로 검사를 막지 않는다
        print(f"스냅샷 갱신 실패(계속): {type(exc).__name__}: {exc}")
        return False


def _snapshot_restore():
    """마지막 정상본을 대시보드로 되돌리고 재기동한다. 되돌린 파일 수(없으면 0)."""
    if not SNAPSHOT_DIR.is_dir():
        print("자동 원복 불가: 정상본 스냅샷이 없습니다")
        return 0
    n = 0
    for src in SNAPSHOT_DIR.rglob("*"):
        if not src.is_file() or src.name == "manifest.json":
            continue
        rel = src.relative_to(SNAPSHOT_DIR)
        dest = DASHBOARD / rel
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
            n += 1
        except Exception as exc:  # noqa: BLE001
            print(f"원복 실패 {rel}: {exc}")
    script = SCRIPTS / "dashboard_restart.sh"
    if n and script.exists():
        try:
            subprocess.run([str(script), "deploy-check-rollback"], timeout=60,
                           stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            print("자동 원복 완료: 정상본 복원 + 대시보드 재기동 요청")
        except Exception as exc:  # noqa: BLE001
            print(f"자동 원복 재기동 실패: {exc}")
    return n


def cmd_deploy_check(a):
    files = []
    server = DASHBOARD / "server.py"
    if server.exists():
        files.append(server)
    routes = DASHBOARD / "routes"
    if routes.is_dir():
        files += sorted(routes.glob("*.py"))
    if not files:
        print("deploy-check FAIL: 검사할 서버 파일이 없습니다")
        return 1
    bad = []
    for f in files:
        try:
            py_compile.compile(str(f), doraise=True)
        except Exception as exc:  # noqa: BLE001 - 검사 결과를 그대로 보고
            bad.append(f"{f.name}: {exc}")
    print(f"문법검사: {len(files) - len(bad)}/{len(files)} 통과")
    for b in bad:
        print("FAIL " + b)
    if bad:
        _snapshot_restore()
        return 1
    if a.quick:
        print("deploy-check OK (quick, HTTP 생략)")
        return 0
    url = a.url or (f"http://127.0.0.1:{DASHBOARD_PORT}/" if DASHBOARD_PORT else "")
    if not url:
        print("deploy-check FAIL: system_ssot.json에 dashboard_port가 없어 HTTP 확인 주소를 모릅니다")
        return 1
    try:
        with urllib.request.urlopen(url, timeout=3) as resp:
            ok_http = resp.status < 400
            print(f"HTTP {resp.status} {url}")
    except Exception as exc:  # noqa: BLE001
        print(f"deploy-check FAIL: HTTP 확인 실패 {exc}")
        ok_http = False
    if ok_http:
        _snapshot_refresh(files)  # 통과한 지금 상태를 다음 실패 때 되돌릴 정상본으로
        return 0
    if not getattr(a, "no_rollback", False):
        _snapshot_restore()
    return 1


def cmd_clean_all(_a):
    """0원 청소 점검 — 미리보기만. 파일을 지우지 않는다."""
    if not (SCRIPTS / "zero_routines.py").exists():
        print("clean-all FAIL: zero_routines.py 없음")
        return 1
    try:
        cp = subprocess.run(
            [sys.executable, str(SCRIPTS / "zero_routines.py"), "--only=r16", "--json"],
            capture_output=True, text=True, timeout=45,
        )
        d = json.loads((cp.stdout or "").strip() or "{}")
        res = (d.get("results") or [{}])[0]
        print("청소 점검(미리보기, 삭제 없음): " + str(res.get("summary", ""))[:200])
        print("이번 호출 적용 여부: " + ("적용" if d.get("apply") else "미리보기 — 파일 삭제 0"))
        print("실제 정리는 기존 일일 루틴(r16 --apply)이 맡는다")
        return 0 if res.get("ok") else 1
    except Exception as exc:  # noqa: BLE001
        print(f"clean-all FAIL: {str(exc)[:160]}")
        return 1


def cmd_qa_all(_a):
    """4대 앱 건강검진(0원) — app_health_zero_check.py."""
    script = SCRIPTS / "app_health_zero_check.py"
    if not script.exists():
        print("qa-all FAIL: app_health_zero_check.py 없음")
        return 1
    try:
        cp = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, timeout=60)
        lines = [ln for ln in (cp.stdout or "").splitlines() if ln.strip()]
        last = lines[-1] if lines else "(출력 없음)"
        print("앱 건강검진: " + last[:200])
        print("판정: " + ("통과" if cp.returncode == 0 else "확인 필요"))
        bad = [ln for ln in lines[:-1] if "FAIL" in ln or "NG" in ln][:1]
        print("참고: " + (bad[0][:160] if bad else "실패 줄 없음"))
        return 0 if cp.returncode == 0 else 1
    except Exception as exc:  # noqa: BLE001
        print(f"qa-all FAIL: {str(exc)[:160]}")
        return 1


def cmd_news_check(_a):
    """뉴스 변화 감지 24시간 통계 — 읽기만(--stats)."""
    script = SCRIPTS / "news_change_brief.py"
    if not script.exists():
        print("news-check FAIL: news_change_brief.py 없음")
        return 1
    try:
        cp = subprocess.run([sys.executable, str(script), "--stats"], capture_output=True, text=True, timeout=60)
        lines = [ln for ln in (cp.stdout or "").splitlines() if ln.strip()]
        for ln in lines[:3]:
            print(ln[:220])
        if not lines:
            print("news-check: 출력 없음 (rc=%s)" % cp.returncode)
        return 0 if cp.returncode == 0 else 1
    except Exception as exc:  # noqa: BLE001
        print(f"news-check FAIL: {str(exc)[:160]}")
        return 1


def _symbols(path):
    tree = ast.parse(Path(path).read_text(encoding="utf-8", errors="replace"))
    return {n.name for n in tree.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}


def cmd_split_verify(a):
    orig = _symbols(a.original)
    have = set()
    for m in a.modules:
        have |= _symbols(m)
    missing = sorted(orig - have)
    print(f"원본 심볼 {len(orig)}개, 분할 모듈 심볼 {len(have)}개, 누락 {len(missing)}개")
    for name in missing:
        print("MISSING " + name)
    return 1 if missing else 0


def cmd_ticket_lint(a):
    root = Path(a.root) if a.root else QUEUE_ROOT
    wait = root / "대기"
    files = sorted(wait.glob("*.md")) if wait.exists() else []
    ids = []
    missing = 0
    for p in files[: a.limit] if a.limit else files:
        head = p.read_text(encoding="utf-8", errors="replace")[:3000]
        m = re.search(r'^id:\s*"?([^"\n]+)', head, re.M)
        if not m or not re.search(r"^title:", head, re.M):
            missing += 1
            print(f"머리말 누락: {p.name}")
        if m:
            ids.append(m.group(1).strip())
    dup = [k for k, v in Counter(ids).items() if v > 1]
    print(f"대기 검사 {len(files)}건, 머리말 누락 {missing}건, 중복 번호 {len(dup)}건")
    for d in dup:
        print("DUP " + d)
    return 0


def cmd_ssot_check(_a):
    if _SSOT_ERROR:
        print(f"ssot-check FAIL: {SSOT_PATH} 읽기 실패 {_SSOT_ERROR}")
        return 1
    problems = _validate_ssot(_SSOT)
    if problems:
        for p in problems:
            print("FAIL " + p)
        print(f"ssot-check FAIL: 문제 {len(problems)}건")
        return 1
    print(f"ssot-check OK: 필수 {len(SSOT_REQUIRED)}키·경로 존재·포트 {DASHBOARD_PORT}")
    return 0


def _giant_files(roots, min_lines=1000):
    """(줄수, 바이트, 경로, 조립결과물여부) 목록. 못 읽은 파일은 세지 않고, 빈 결과는 호출 쪽에서 실패로 낸다."""
    rows = []
    for base, patterns in roots:
        base = Path(base)
        if not base.is_dir():
            continue
        for pat in patterns:
            for p in base.glob(pat):
                if ".bak" in p.name or p.name.startswith("."):
                    continue
                try:
                    data = p.read_bytes()
                except OSError:
                    continue
                lines = data.count(b"\n") + 1
                if lines < min_lines:
                    continue
                assembled = (p.parent / f"{p.stem}_src" / "build.py").exists()
                rows.append((lines, len(data), str(p), assembled))
    return sorted(rows, reverse=True)


def cmd_giant_files(a):
    rows = _giant_files([(SCRIPTS, ("*.py",)), (DASHBOARD, ("*.py", "*.html"))],
                        min_lines=a.min_lines)
    if not rows:
        print(f"giant-files FAIL: {a.min_lines}줄 이상 파일을 하나도 못 찾음 (경로 확인 필요)")
        return 1
    for lines, size, path, assembled in rows[:a.limit]:
        mark = "조립결과물(조각만 수정)" if assembled else "직접 파일"
        print(f"{lines:6d}줄 {size:7d}B {mark} {path}")
    print(f"giant-files OK: {min(a.limit, len(rows))}/{len(rows)}건 표시")
    return 0


PACKET_SCHEMA = HOME / ".hermes/config/work_packet_schema.json"
PACKET_REQUIRED = ("id", "title", "target_files", "minutes", "purpose", "verify")


def _validate_packet(data):
    """소형 배치 작업패킷 문제 목록. 빈 값·우산(target 3개 이상)·10분 초과를 모두 문제로 센다."""
    if not isinstance(data, dict) or not data:
        return ["패킷이 비었거나 객체가 아닙니다"]
    problems = []
    for key in PACKET_REQUIRED:
        if data.get(key) in (None, "", []):
            problems.append(f"{key} 없음/빈 값")
    files = data.get("target_files")
    if isinstance(files, list):
        if not 1 <= len(files) <= 2:
            problems.append(f"target_files {len(files)}개 (1~2개만 허용, 3개 이상은 우산이라 분할 필요)")
        if any(not isinstance(f, str) or not f.strip() for f in files):
            problems.append("target_files에 빈 항목")
    elif files is not None:
        problems.append("target_files는 목록이어야 합니다")
    minutes = data.get("minutes")
    if minutes is not None and not (isinstance(minutes, int) and 1 <= minutes <= 10):
        problems.append(f"minutes 이상: {minutes!r} (1~10분 컷만 허용)")
    return problems


def cmd_packet_check(a):
    try:
        schema = json.loads(PACKET_SCHEMA.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"packet-check FAIL: 스키마 읽기 실패 {exc}")
        return 1
    if schema.get("required") != list(PACKET_REQUIRED):
        print("packet-check FAIL: 스키마 required가 검증기와 어긋납니다")
        return 1
    try:
        data = json.loads(Path(a.file).read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        print(f"packet-check FAIL: 패킷 읽기 실패 {exc}")
        return 1
    problems = _validate_packet(data)
    if problems:
        for p in problems:
            print("FAIL " + p)
        print(f"packet-check FAIL: 문제 {len(problems)}건")
        return 1
    print(f"packet-check OK: {data['id']} target {len(data['target_files'])}개·{data['minutes']}분 컷")
    return 0


MAP_TAGS = HOME / ".hermes/config/research_map_tags.json"


def _classify_map_name(name, rules):
    """(주태그, 부태그 목록, 미매칭여부). 복수 매칭이면 낮은 번호가 주태그, 미매칭은 P8."""
    low = name.lower()
    hits = [r["project"] for r in rules
            if any(k.lower() in low for k in r.get("keywords", []))]
    if not hits:
        return "P8", [], True
    return hits[0], hits[1:], False


def cmd_map_tags(a):
    try:
        rules = json.loads(MAP_TAGS.read_text(encoding="utf-8"))["rules"]
    except Exception as exc:  # noqa: BLE001
        print(f"map-tags FAIL: 룰셋 읽기 실패 {exc}")
        return 1
    if len(rules) != 8:
        print(f"map-tags FAIL: 룰이 8개가 아님 ({len(rules)}개)")
        return 1
    shared = Path(_SSOT.get("shared_root") or "")
    folder = Path(a.dir) if a.dir else shared / "조사지도"
    if not folder.is_dir():
        print(f"map-tags FAIL: 조사지도 폴더 없음 {folder}")
        return 1
    names = sorted(p.name for p in folder.iterdir() if p.is_file() and p.suffix == ".md")
    if not names:
        print("map-tags FAIL: 조사지도 md 파일이 0건 (빈 결과 성공 아님)")
        return 1
    counts = Counter(); unmatched = 0; samples = []
    for name in names:
        primary, _sub, miss = _classify_map_name(name, rules)
        counts[primary] += 1
        unmatched += 1 if miss else 0
        if miss and len(samples) < a.limit:
            samples.append(name)
    names_by = {r["project"]: r["name"] for r in rules}
    for proj in sorted(counts):
        print(f"{proj} {names_by.get(proj, '')}: {counts[proj]}건")
    print(f"합계 {len(names)}건 · 미매칭 P8 {unmatched}건")
    for s in samples:
        print("미매칭 예: " + s)
    return 0


BAK_SKIP_DIRS = {"인우", "flag", "private", ".git", "__pycache__"}


def _bak_scan(root):
    """읽기 전용 스캔. (전체, bak, backups안, SKILL.md, 후보 상대경로 목록)"""
    root = Path(root)
    total = bak = in_backups = skillmd = 0
    candidates = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in BAK_SKIP_DIRS]
        rel_dir = Path(dirpath).relative_to(root)
        for fn in filenames:
            total += 1
            is_bak = ".bak" in fn
            is_backup = "backups" in rel_dir.parts
            bak += 1 if is_bak else 0
            in_backups += 1 if is_backup else 0
            skillmd += 1 if fn == "SKILL.md" else 0
            if is_bak or is_backup:
                candidates.append(str(rel_dir / fn))
    return total, bak, in_backups, skillmd, sorted(candidates)


def cmd_bak_scan(a):
    shared = Path(_SSOT.get("shared_root") or "")
    roots = [Path(a.root)] if a.root else [shared / "스킬", HOME / ".hermes/skills"]
    mapping = []
    for root in roots:
        if not root.is_dir():
            print(f"bak-scan FAIL: 폴더 없음 {root}")
            return 1
        total, bak, in_backups, skillmd, candidates = _bak_scan(root)
        if total == 0:
            print(f"bak-scan FAIL: 파일 0건 {root} (빈 결과 성공 아님)")
            return 1
        print(f"{root}: 전체 {total} · .bak {bak} · backups안 {in_backups} · SKILL.md {skillmd} · 이동후보 {len(candidates)}")
        # 이동 매핑은 설계팩 대상인 공유/스킬만. 다른 루트는 건수 보고만 한다.
        if shared and str(root).startswith(str(shared)):
            for rel in candidates:
                mapping.append({"source": str(root / rel),
                                "target": str(shared / "archive/skills_261220/backups" / rel)})
    if a.mapping_out:
        out = Path(a.mapping_out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps({"dry_run": True, "delete_count": 0, "count": len(mapping),
                                   "note": "이동은 승인 뒤에만. 롤백은 매핑 역순 원복.",
                                   "mapping": mapping}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"dry-run 매핑 {len(mapping)}건 -> {out} (이동·삭제 0건)")
    return 0



# ---------- 261220-1182: 0원 선처리 2단 컨베이어 ----------
CONVEYOR_LOG = HOME / ".hermes" / "state" / "run_standard_conveyor.jsonl"
CONVEYOR_HANDOFF = HOME / ".hermes" / "state" / "run_standard_handoff.jsonl"


def _conveyor_meta(path):
    """티켓 머리말(--- ... ---)만 얕게 읽는다."""
    meta = {}
    try:
        head = Path(path).read_text(encoding="utf-8", errors="ignore")[:4000]
    except Exception:
        return meta
    if not head.startswith("---"):
        return meta
    end = head.find("\n---", 3)
    block = head[3:end] if end > 0 else head
    for line in block.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        k = k.strip()
        if k and re.match(r"^[A-Za-z_][\w-]*$", k):
            meta[k] = v.strip().strip('"').strip("'")
    return meta


def _conveyor_is_standard(meta):
    """표준 레시피(1~10) 또는 단순 정리·점검·색인 낱말이면 0원 처리 후보."""
    r = str(meta.get("recipe") or "").strip()
    if r in [str(i) for i in range(1, 11)]:
        return True, "recipe:" + r
    if r and r != "custom":
        return False, "recipe_unknown:" + r
    title = str(meta.get("title") or "")
    for w in ("정리", "점검", "검문", "색인", "인덱스", "문법", "help", "오타"):
        if w in title:
            return True, "title:" + w
    return False, "custom"


def _conveyor_run_verify(cmd, timeout=60):
    try:
        # 261227 GITHUB_72 #6: verify_cmd 파이프·';' 마스킹 가드 — queue_board_verify 와 같은 실행기.
        try:
            from queue_board_verify import verify_cmd_shell_argv as _vargv
            _argv = _vargv(cmd)
        except Exception:
            _argv = ["/bin/sh", "-c", cmd]
        p = subprocess.run(_argv, cwd=str(HOME / ".hermes" / "scripts"),
                           capture_output=True, text=True, timeout=timeout)
        _out = p.stdout or ""
        if p.returncode == 0:
            # 261229 C3 #62/#489 흡수: grep 마커 부분일치(PASS 10 ⊂ PASS 100) 거짓 통과 차단 · 롤백 VERIFY_RC_REVIEW_V1=0
            try:
                from queue_board_verify import verify_marker_false_pass as _vmfp
                _bad, _why = _vmfp(cmd, _out)
                if _bad:
                    return 2, _out[-400:], ("verify_cmd 마커 경계 위반(%s) — 거짓 통과 차단" % _why)
            except Exception:
                pass
        return p.returncode, _out[-400:], (p.stderr or "")[-400:]
    except subprocess.TimeoutExpired:
        return 124, "", "timeout"
    except Exception as exc:  # noqa: BLE001
        return 125, "", str(exc)


def _conveyor_log(path, row):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception:
        pass


def cmd_conveyor(a):
    """0원 선처리 2단: 표준 레시피 티켓은 verify_cmd 로 먼저 판정한다.

    통과하고 --apply 면 queue_board claim→done 으로 키링(LLM) 호출 없이 닫는다.
    실패·custom·claim 차단은 실패 로그와 함께 handoff(2단)로 넘긴다.
    """
    root = Path(a.root) if a.root else QUEUE_ROOT
    if root is None:
        print("conveyor FAIL: queue_root 없음 (%s)" % _SSOT_ERROR)
        return 1
    wait = root / "대기"
    tickets = sorted(wait.glob("*.md")) if wait.exists() else []
    stats = {"seen": 0, "standard_ok": 0, "handoff_fail": 0, "handoff_custom": 0,
             "done": 0, "dry": not a.apply, "skipped": 0}
    for p in tickets:
        if stats["seen"] >= a.limit:
            break
        if ".bak" in p.name:
            continue
        meta = _conveyor_meta(p)
        if not meta.get("id") or str(meta.get("status") or "") != "대기":
            continue
        if meta.get("ready") == "false":
            # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 차단으로 보지 않는다
            _rv_false_blocked = (bool(str(meta.get("not_ready_reason") or "").strip())
                                 or str(meta.get("depends_on") or "").strip() not in ("", "[]", "none", "null")
                                 or str(meta.get("status") or "").strip().lower() == "split"
                                 or any(str(meta.get(k) or "").strip() not in ("", "[]", "none", "null")
                                        for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by",
                                                  "decision_owner", "resume_after", "fail_reason"))
                                 or str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y")
                                 or str(meta.get("no_reclaim") or "").strip().lower() not in ("", "0", "false", "no", "n"))
            if _rv_false_blocked:
                stats["skipped"] += 1
                continue
        if meta.get("decision_owner") or meta.get("blocked_reason"):
            stats["skipped"] += 1
            continue
        std, why = _conveyor_is_standard(meta)
        if not std:
            stats["handoff_custom"] += 1
            _conveyor_log(CONVEYOR_HANDOFF, {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": meta["id"],
                                             "why": why, "title": meta.get("title", "")[:80]})
            continue
        stats["seen"] += 1
        vc = str(meta.get("verify_cmd") or "").strip()
        if not vc:
            stats["handoff_fail"] += 1
            _conveyor_log(CONVEYOR_HANDOFF, {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": meta["id"],
                                             "why": "no_verify_cmd", "title": meta.get("title", "")[:80]})
            continue
        rc, out, err = _conveyor_run_verify(vc, timeout=a.timeout)
        if rc != 0:
            stats["handoff_fail"] += 1
            _conveyor_log(CONVEYOR_HANDOFF, {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": meta["id"],
                                             "why": "verify_rc_%s" % rc, "verify_cmd": vc,
                                             "err": (err or out)[-200:]})
            continue
        stats["standard_ok"] += 1
        if not a.apply:
            continue
        qb = str(SCRIPTS / "queue_board.py")
        who = a.who
        c1 = subprocess.run([sys.executable, qb, "claim", "--id", meta["id"], "--who", who],
                            capture_output=True, text=True, timeout=90)
        if c1.returncode != 0:
            stats["handoff_fail"] += 1
            _conveyor_log(CONVEYOR_HANDOFF, {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": meta["id"],
                                             "why": "claim_failed", "out": (c1.stdout or "")[-200:]})
            continue
        files = str(meta.get("files") or "").replace(",", ",")
        d1 = subprocess.run([sys.executable, qb, "done", "--id", meta["id"], "--who", who,
                             "--summary", "0원 선처리(conveyor) 검증 통과: %s" % vc[:120],
                             "--files", files] if files else
                            [sys.executable, qb, "done", "--id", meta["id"], "--who", who,
                             "--summary", "0원 선처리(conveyor) 검증 통과: %s" % vc[:120]],
                            capture_output=True, text=True, timeout=180)
        if d1.returncode == 0:
            stats["done"] += 1
            _conveyor_log(CONVEYOR_LOG, {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": meta["id"],
                                         "why": why, "verify_cmd": vc, "result": "done"})
        else:
            stats["handoff_fail"] += 1
            _conveyor_log(CONVEYOR_HANDOFF, {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "id": meta["id"],
                                             "why": "done_failed", "out": (d1.stdout or "")[-200:]})
    _conveyor_log(CONVEYOR_LOG, {"at": time.strftime("%Y-%m-%dT%H:%M:%S"), "stats": stats})
    total_done = 0
    try:
        for line in CONVEYOR_LOG.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except Exception:
                continue
            if row.get("result") == "done":
                total_done += 1
    except Exception:
        pass
    stats["total_done_log"] = total_done
    print(json.dumps({"conveyor": stats}, ensure_ascii=False))
    return 0

def main(argv=None):
    parser = argparse.ArgumentParser(prog="run_standard.py", description="반복 작업 표준 실행기")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="표준 명령 목록")
    p = sub.add_parser("queue-health", help="큐 폴더 건수와 부하")
    p.add_argument("--root", default="")
    p = sub.add_parser("deploy-check", help="서버 문법검사 + 로컬 HTTP 확인")
    p.add_argument("--quick", action="store_true", help="문법검사만")
    p.add_argument("--url", default="", help="비우면 system_ssot.json의 dashboard_port 사용")
    p.add_argument("--no-rollback", action="store_true", help="실패해도 자동 원복하지 않음")
    sub.add_parser("clean-all", help="0원 청소 점검(미리보기, 삭제 없음)")
    sub.add_parser("qa-all", help="4대 앱 HTTP 200 + JS 문법 검사")
    sub.add_parser("news-check", help="뉴스 변화 감지 24시간 통계")
    p = sub.add_parser("split-verify", help="원본 심볼 누락 대조")
    p.add_argument("original")
    p.add_argument("modules", nargs="+")
    sub.add_parser("ssot-check", help="system_ssot.json 필수 키·경로·포트 검증")
    p = sub.add_parser("giant-files", help="거대 파일 실측 순서표 (읽기만)")
    p.add_argument("--limit", type=int, default=10)
    p.add_argument("--min-lines", type=int, default=1000)
    p = sub.add_parser("packet-check", help="작업패킷 JSON 소형 배치 스키마 검증")
    p.add_argument("file")
    p = sub.add_parser("map-tags", help="조사지도 P1~P8 자동 태깅 건수 (읽기만)")
    p.add_argument("--dir", default="")
    p.add_argument("--limit", type=int, default=5)
    p = sub.add_parser("bak-scan", help="스킬 .bak/backups dry-run 스캔 (이동·삭제 없음)")
    p.add_argument("--root", default="")
    p.add_argument("--mapping-out", default="")
    p = sub.add_parser("ticket-lint", help="대기 티켓 머리말·중복 번호 점검")
    p.add_argument("--root", default="")
    p.add_argument("--limit", type=int, default=0)
    p = sub.add_parser("conveyor", help="0원 선처리 2단 컨베이어: 표준 레시피 검증→done, 실패·custom 인계")
    p.add_argument("--root", default="")
    p.add_argument("--limit", type=int, default=5)
    p.add_argument("--timeout", type=int, default=60)
    p.add_argument("--who", default="zero_conveyor")
    p.add_argument("--apply", action="store_true", help="통과 건을 실제 claim→done (없으면 미리보기)")
    p = sub.add_parser("prep-pack", help="토큰 최적화 3종: 100줄 컷·80줄 상한·sha1 스킵")
    p.add_argument("file", nargs="?", default="", help="컨텍스트 파일 (없으면 stdin)")
    p.add_argument("--key", default="", help="sha1 장부 키 (기본: 파일 경로)")
    p.add_argument("--prev-sha", default=None, help="직전 sha1 직접 지정")
    p.add_argument("--no-state", action="store_true", help="장부를 읽지 않음(스킵 판정 안 함)")
    p.add_argument("--apply", action="store_true", help="계산한 sha1 을 장부에 기록")
    p.add_argument("--max-lines", type=int, default=PREP_CTX_MAX_LINES, help="컨텍스트 최대 줄 수")
    p.add_argument("--max-out", type=int, default=PREP_OUT_MAX_LINES, help="출력 상한 줄 수")
    a = parser.parse_args(argv)
    fn = {"list": cmd_list, "queue-health": cmd_queue_health,
          "deploy-check": cmd_deploy_check, "clean-all": cmd_clean_all,
          "qa-all": cmd_qa_all, "news-check": cmd_news_check,
          "split-verify": cmd_split_verify, "ticket-lint": cmd_ticket_lint,
          "ssot-check": cmd_ssot_check, "giant-files": cmd_giant_files, "packet-check": cmd_packet_check, "map-tags": cmd_map_tags, "bak-scan": cmd_bak_scan, "conveyor": cmd_conveyor,
          "prep-pack": cmd_prep_pack}[a.cmd]
    return fn(a)


if __name__ == "__main__":
    raise SystemExit(main())
