#!/usr/bin/env python3
"""261220-903: 완료 전·후 0원 실측 검문 게이트 (독립 플러그인)."""
from __future__ import annotations

import json
import os
import re
import subprocess
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERMES = Path.home() / ".hermes"
DASH = HERMES / "services/runtime/dashboard"
QUEUE_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
KST = timezone(timedelta(hours=9))

_ROUTE_RE = re.compile(r"(?<![A-Za-z0-9_])(/api/[a-zA-Z0-9_/-]{2,60})")
_METHOD_ROUTE_RE = re.compile(r"\b(GET|POST|PUT|DELETE|PATCH)\s+(/api/[a-zA-Z0-9_/-]{2,60})")


def _find_target_by_name(name: str) -> Path | None:
    """상대경로가 바로 안 맞을 때 파일 이름으로 한두 단계 아래 폴더까지 찾는다.

    261221: target_file 이 scripts/tg_accuracy_ext.py 인데 실제 파일이
    scripts/investment/tg_accuracy_ext.py 여서 'target_file 미존재'로 오반려됐다.
    """
    name = (name or "").strip()
    if not name:
        return None
    for root in (HERMES / "scripts", DASH):
        for pat in (name, "*/" + name, "*/*/" + name):
            try:
                for hit in root.glob(pat):
                    if hit.is_file():
                        return hit
            except OSError:
                continue
    return None


def _resolve_target_paths(raw: str) -> list[Path]:
    out: list[Path] = []
    for part in re.split(r"[,;\n]+", raw or ""):
        s = part.strip().strip('"').strip("'").strip("`")
        if not s or s in ("없음", "none", "None") or "*" in s or "..." in s:
            continue
        p = Path(s)
        if p.is_absolute():
            if (not p.exists()
                    and os.environ.get("PATCH_VERIFY_MISS_FIX_V1", "1").strip() != "0"):
                try:
                    p.relative_to(HERMES)
                except ValueError:
                    pass
                else:
                    hit = _find_target_by_name(p.name)
                    if hit is not None:
                        p = hit
            out.append(p)
            continue
        for base in (HERMES, HERMES / "scripts", DASH):
            cand = base / s
            if cand.exists():
                out.append(cand)
                break
        else:
            guess = None
            if s.startswith(("scripts/", "services/", "skills/")):
                guess = HERMES / s
            elif s.endswith((".html", ".js", ".css")) or s.startswith(("routes/", "music_src/", "study_src/", "invest_src/", "static/")):
                guess = DASH / s
            if guess is not None and not guess.exists():
                hit = _find_target_by_name(Path(s).name)
                if hit is not None:
                    guess = hit
            elif guess is None:
                hit = _find_target_by_name(Path(s).name)
                if hit is not None:
                    guess = hit
            if guess is not None:
                out.append(guess)
    return out


def _extract_new_api_routes(txt: str) -> list[tuple[str, str]]:
    """티켓 본문(목적/수정내용/할일)에서 신규로 명시된 구체적 /api/... 라우트만 추출."""
    body = txt
    m_sec = re.search(r"^##\s*2\..*?(?=^##\s|\Z)", txt, re.M | re.S)
    if m_sec:
        body = m_sec.group(0)
    routes: dict[str, str] = {}
    for meth, r in _METHOD_ROUTE_RE.findall(body):
        r = r.rstrip(".,;:)`'\"")
        if "{" in r or "}" in r or "*" in r or r == "/api/" or r.endswith("/"):
            continue
        routes.setdefault(r, meth)
    for line in body.splitlines():
        if not any(k in line for k in ("신규", "추가", "라우트", "엔드포인트", "GET", "POST", "API")):
            continue
        for r in _ROUTE_RE.findall(line):
            r = r.rstrip(".,;:)`'\"")
            if "{" in r or "}" in r or "*" in r or r == "/api/" or r.endswith("/"):
                continue
            routes.setdefault(r, "GET")
    return list(routes.items())


def _route_defined_in_code(route: str) -> bool:
    targets = [DASH / "server.py"]
    rdir = DASH / "routes"
    if rdir.is_dir():
        targets.extend(sorted(rdir.glob("*.py")))
    for fp in targets:
        try:
            if route in fp.read_text(encoding="utf-8", errors="ignore"):
                return True
        except OSError:
            pass
    return False


def _http_route_status(route: str, method: str = "GET") -> int | None:
    url = f"http://127.0.0.1:8082{route}"
    try:
        req = urllib.request.Request(url, method="GET")
        with urllib.request.urlopen(req, timeout=2) as resp:
            return resp.status
    except urllib.error.HTTPError as e:
        if e.code == 405 and method == "POST":
            try:
                req2 = urllib.request.Request(
                    url, data=b"{}", method="POST",
                    headers={"Content-Type": "application/json"},
                )
                with urllib.request.urlopen(req2, timeout=2) as resp2:
                    return resp2.status
            except urllib.error.HTTPError as e2:
                return e2.code
            except Exception:
                return None
        return e.code
    except Exception:
        return None


def _dash_alive() -> bool:
    st = _http_route_status("/healthz", "GET")
    if st is not None:
        return True
    st2 = _http_route_status("/", "GET")
    return st2 is not None


def _is_needs_restart(meta: dict | None, txt: str = "") -> bool:
    """261222-KR4-GATE1: 라우트 추가형 티켓의 needs_restart: true 표시 여부."""
    val = str((meta or {}).get("needs_restart") or "").strip().strip('"').strip("'").lower()
    if val in ("true", "1", "yes", "on"):
        return True
    if txt:
        m = re.search(r"^needs_restart\s*:\s*([^\n]+)", txt[:2000], re.M)
        if m:
            v2 = m.group(1).strip().strip('"').strip("'").lower()
            if v2 in ("true", "1", "yes", "on"):
                return True
    return False


def check_before_done(ticket_path: Path | str, meta: dict | None = None) -> tuple[bool, list[str]]:
    """완료 전 0원 게이트: (통과여부, 실패사유 목록)."""
    p = Path(ticket_path)
    meta = meta or {}
    reasons: list[str] = []
    try:
        txt = p.read_text(encoding="utf-8", errors="ignore")
    except OSError as e:
        return False, [f"티켓 파일 읽기 실패: {e}"]

    title = str(meta.get("title") or p.name)
    is_readonly = any(k in title for k in ("검수", "조사", "정찰", "리서치", "점검", "확인만"))

    tf_raw = str(meta.get("target_file") or "")
    if not is_readonly and tf_raw:
        for tp in _resolve_target_paths(tf_raw):
            if not tp.exists():
                reasons.append(f"target_file 미존재: {tp}")

    routes = _extract_new_api_routes(txt)
    needs_restart = _is_needs_restart(meta, txt)
    if routes and not is_readonly:
        alive = _dash_alive()
        for route, meth in routes:
            if not _route_defined_in_code(route):
                reasons.append(f"신규 라우트 코드 미반영: {route} (server.py/routes/*.py에 없음)")
            elif alive:
                st = _http_route_status(route, meth)
                if st == 404 and not needs_restart:
                    reasons.append(f"신규 라우트 HTTP 404: {meth} {route}")

    if not reasons:
        reasons += _deploy_check_hook(meta, txt, p)

    return len(reasons) == 0, reasons



def _deploy_check_hook(meta: dict, txt: str, ticket_path: Path | None = None) -> list[str]:
    """261220-911: coding/대시보드·서버 수정 티켓 완료 직전 run_standard.py deploy-check 자동 검문.

    실패(rc!=0)면 완료를 막을 사유를 돌려주고, 티켓에 실패 로그를 남긴다.
    환경변수 KR_DEPLOY_HOOK=0 으로 끌 수 있다(긴급용).
    """
    if os.environ.get("KR_DEPLOY_HOOK") == "0":
        return []
    import sys as _sys
    role = str(meta.get("role_type") or "").strip().lower()
    tf = " ".join([str(meta.get("target_file") or ""), str(meta.get("files") or "")])
    dash_like = any(k in tf for k in ("dashboard/server.py", "routes/", "server.py", "dashboard/"))
    if role != "coding" and not dash_like:
        return []
    title = str(meta.get("title") or "")
    if any(k in title for k in ("검수", "조사", "정찰", "리서치", "점검", "확인만")):
        return []
    rs = HERMES / "scripts" / "run_standard.py"
    if not rs.is_file():
        return ["deploy-check 훅: run_standard.py 없음"]
    try:
        r = subprocess.run([_sys.executable, str(rs), "deploy-check"],
                           capture_output=True, text=True, timeout=60)
    except Exception as e:
        return [f"deploy-check 훅 실행 오류: {type(e).__name__}: {str(e)[:100]}"]
    if r.returncode == 0:
        return []
    tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-3:]
    msg = " | ".join(x.strip()[:160] for x in tail) or f"rc={r.returncode}"
    if ticket_path is not None:
        try:
            iso = datetime.now(KST).isoformat(timespec="seconds")
            with open(ticket_path, "a", encoding="utf-8") as fh:
                fh.write(f"\n- {iso} deploy-check 훅 차단(rc={r.returncode}): {msg[:300]}\n")
        except OSError:
            pass
    return [f"deploy-check 실패(rc={r.returncode}): {msg[:200]}"]

def _parse_ts(raw: str) -> float | None:
    s = (raw or "").strip().strip('"').strip("'")
    if not s:
        return None
    try:
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return None


def _open_recovery_ids() -> set[str]:
    ids: set[str] = set()
    for sub in ("대기", "진행중"):
        d = QUEUE_ROOT / sub
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            if "누락복구" in p.name:
                _fix = os.environ.get("PATCH_VERIFY_MISS_FIX_V1", "1").strip() != "0"
                m = re.search(r"auto_miss_(.+)_누락복구" if _fix else r"26\d{4}-\d+", p.name)
                if m:
                    ids.add(m.group(1) if _fix else m.group(0))
                try:
                    t = p.read_text(encoding="utf-8", errors="ignore")[:500]
                    for m2 in re.findall(
                            r"원본티켓:\s*([0-9A-Za-z][0-9A-Za-z_-]*)" if _fix
                            else r"원본티켓:\s*(26\d{4}-\d+)", t):
                        ids.add(m2)
                except OSError:
                    pass
    return ids


def audit_recent_done(apply: bool = False, hours: int = 24) -> dict:
    """사후 0원 누락 탐지기 (zero_routines.py r29 호출용)."""
    done_dir = QUEUE_ROOT / "완료"
    if not done_dir.is_dir():
        _fix = os.environ.get("PATCH_VERIFY_MISS_FIX_V1", "1").strip() != "0"
        return {"name": "r29_patch_verify_audit", "field": "자동화·검문",
                "ok": not _fix, "status": "NOT_SEEN" if _fix else "OK",
                "hits": 0, "scanned": 0,
                "summary": "완료 폴더 없음", "detail": []}

    cutoff = time.time() - hours * 3600
    alive = _dash_alive()
    already_open = _open_recovery_ids()
    findings: list[tuple[str, str, list[str]]] = []
    scanned = 0

    for p in sorted(done_dir.glob("*.md")):
        try:
            st = p.stat()
        except OSError:
            continue
        if st.st_mtime < cutoff:
            continue
        if "누락복구" in p.name:
            continue
        scanned += 1
        txt = p.read_text(encoding="utf-8", errors="ignore")
        head = txt[:1500]
        m_id = re.search(r"^id:\s*[\x22\x27]?([^\x22\x27\s\n]+)", head, re.M)
        tid = m_id.group(1) if m_id else p.stem.split("_", 1)[0]
        m_title = re.search(r"^title:\s*[\x22\x27]?([^\x22\x27\n]+)", head, re.M)
        title = m_title.group(1) if m_title else p.name
        if any(k in title for k in ("검수", "조사", "정찰", "리서치", "점검", "확인만", "취소", "중복")):
            continue

        m_st = re.search(r"^status:\s*[\x22\x27]?([^\x22\x27\n]+)", head, re.M)
        st_val = (m_st.group(1) if m_st else "").strip()
        skip_404 = _is_needs_restart(None, head) or st_val == "재시작 대기"

        misses: list[str] = []
        if not skip_404:
            for route, meth in _extract_new_api_routes(txt):
                if alive and _http_route_status(route, meth) == 404:
                    misses.append(f"HTTP 404: {meth} {route}")

        m_tf = re.search(r"^target_file:\s*[\x22\x27]?([^\x22\x27\n]+)", head, re.M)
        m_cr = re.search(r"^created_at:\s*[\x22\x27]?([^\x22\x27\n]+)", head, re.M)
        created_ts = _parse_ts(m_cr.group(1)) if m_cr else None
        if m_tf and created_ts:
            _declared = m_tf.group(1).strip().strip('"').strip("'")
            for tp in _resolve_target_paths(m_tf.group(1)):
                if tp.exists():
                    _moved = (Path(_declared).is_absolute()
                              and str(tp) != _declared
                              and os.environ.get("PATCH_VERIFY_MISS_FIX_V1", "1").strip() != "0")
                    try:
                        if not _moved and tp.stat().st_mtime < created_ts - 5:
                            misses.append(f"target_file 미갱신({tp.name} mtime < created_at)")
                    except OSError:
                        pass
                else:
                    misses.append(f"target_file 없음({tp})")

        if misses:
            findings.append((tid, title, misses))

    created = 0
    if apply and findings:
        wait_dir = QUEUE_ROOT / "대기"
        now_iso = datetime.now(KST).isoformat(timespec="seconds")
        for tid, title, misses in findings:
            if tid in already_open:
                continue
            slug = re.sub(r"[^0-9A-Za-z가-힣_-]+", "_", tid)
            fn = f"auto_miss_{slug}_누락복구.md"
            fp = wait_dir / fn
            if not fp.exists():
                content = (
                    f"---\n"
                    f"id: \"miss-{tid}\"\n"
                    f"title: \"[누락복구] {tid} 완료 후 코드·라우트 누락 복구\"\n"
                    f"priority: P0\n"
                    f"owner: \"any\"\n"
                    f"status: \"대기\"\n"
                    f"created_at: \"{now_iso}\"\n"
                    # 2026-12-26 kr2_1: 입구 가드(INTAKE_GUARD_V1)가 '서명 없는 직접 파일'로 격리하지 않게
                    # 생성기 서명을 남긴다. 없으면 만든 티켓이 스스로 격리돼 아무도 못 잡는다.
                    f"source: \"patch_verify_gate\"\n"
                    f"intake_sig: \"patch_verify_gate\"\n"
                    f"source_entry: patch_verify_gate\n"
                    f"---\n\n"
                    f"원본티켓: {tid} ({title})\n\n"
                    f"## 탐지된 누락\n" + "\n".join(f"- {m}" for m in misses) + "\n"
                )
                fp.write_text(content, encoding="utf-8")
                created += 1
        if created:
            try:
                subprocess.run([
                    "python3", str(HERMES / "scripts/team_bus.py"),
                    "publish", "총괄팀",
                    f"[누락복구] 최근 24h 완료 티켓 {scanned}건 점검 중 누락 {len(findings)}건 발견, P0 복구 티켓 {created}건 대기 등록했습니다.",
                    "zero_routines"
                ], capture_output=True, text=True, timeout=10)
            except Exception:
                pass

    _fix = os.environ.get("PATCH_VERIFY_MISS_FIX_V1", "1").strip() != "0"
    return {
        "name": "r29_patch_verify_audit",
        "field": "자동화·검문",
        "ok": (not findings) if _fix else True,
        "status": ("HITS" if findings else "OK") if _fix else "OK",
        "hits": len(findings),
        "scanned": scanned,
        "summary": f"최근24h 완료 {scanned}건 점검 · 누락의심 {len(findings)}건 · 복구발행 {created}건",
        "detail": [f"{tid}: {', '.join(ms)}" for tid, _, ms in findings[:5]],
    }


def _selftest() -> int:
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        # 1. 정상: 존재하는 target_file + 코드/서버 반영된 라우트(또는 라우트 없음)
        ok_p = tdir / "ok.md"
        ok_p.write_text("## 2. 대상·경로·수정 내용\n- 기존 파일 수정\n", encoding="utf-8")
        ok1, r1 = check_before_done(ok_p, {"target_file": "scripts/zero_routines.py", "title": "정상"})
        assert ok1, r1

        # 2. 막힘: 존재하지 않는 신규 라우트
        bad_route = tdir / "bad_route.md"
        bad_route.write_text("## 2. 대상·경로·수정 내용\n- 신규 GET /api/__nonexistent_903_test__ 추가\n", encoding="utf-8")
        ok2, r2 = check_before_done(bad_route, {"target_file": "scripts/zero_routines.py", "title": "라우트누락"})
        assert not ok2 and any("__nonexistent_903_test__" in x for x in r2), (ok2, r2)

        # 3. 낡음/미존재: 없는 target_file
        bad_file = tdir / "bad_file.md"
        bad_file.write_text("## 2. 대상·경로·수정 내용\n", encoding="utf-8")
        ok3, r3 = check_before_done(bad_file, {"target_file": "scripts/__missing_903_file__.py", "title": "파일없음"})
        assert not ok3 and any("미존재" in x for x in r3), (ok3, r3)

        # 4. 이동된 절대경로: 선언 위치엔 없지만 이름으로 찾으면 통과
        moved_p = tdir / "moved.md"
        moved_p.write_text("## 2. 대상\n", encoding="utf-8")
        ok4, r4 = check_before_done(moved_p, {
            "target_file": str(HERMES / "scripts" / "zr_modules" / "zero_routines.py"),
            "title": "이동파일"})
        assert ok4, r4

        # 5. 진짜 없는 절대경로는 여전히 막힘
        ok5, r5 = check_before_done(moved_p, {
            "target_file": str(HERMES / "scripts" / "__missing_903_abs__.py"),
            "title": "없는파일"})
        assert not ok5 and any("미존재" in x for x in r5), (ok5, r5)

    print("SELFTEST_903_OK: 5/5 (정상/막힘/미존재/이동절대경로/없는절대경로)")
    return 0


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        raise SystemExit(_selftest())
    _r = audit_recent_done(apply="--apply" in sys.argv)
    print(json.dumps(_r, ensure_ascii=False, indent=2))
    if os.environ.get("PATCH_VERIFY_MISS_FIX_V1", "1").strip() != "0":
        raise SystemExit(2 if _r.get("status") == "NOT_SEEN" else (1 if _r.get("hits") else 0))
