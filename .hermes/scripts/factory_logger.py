#!/usr/bin/env python3
"""기가팩토리 표준 로거(factory_logger.py) — ① 단일 JSONL 이벤트 로그 ② 표준 에러코드
③ 앱별 DoD 게이트 ④ .bak 아카이브 TTL(3개 상한) ⑤ 컨텍스트 캡.

설계 정본: ~/.hermes/data/gemini_replies/
  REPLY_ASK_2026-12-22_N100_기가팩토리_전면표준화_무중단컨베이어_심층자문.md §2
티켓: CORE-001 (project 협업관제_큐구조)

역할
- `emit(ev, ticket, app, worker, code, ms, **extra)` → ~/.hermes/state/factory_events.jsonl 한 줄 append.
  필수 키: ts, ev, ticket, app, worker, code, ms (ev = stage_in|stage_ok|andon|rollback|gate|reap).
- `classify(msg)` → 자유 문자열 로그를 표준 에러코드 10종(E_*)으로 분류(0토큰 분기용).
- `dod_check(app, ctx)` → 앱별 완료 정의(DoD) 체크: study/invest/music/shift (결과 list[dict]).
- `rotate_baks(path)` → 같은 파일 `.bak_<ID>` 최신 3개만 남기고 초과분은 archive/bak_YYYY-MM/ 로 이동(삭제 0).
- `context_cap_ok(text)` → 컨텍스트 주입 6,000자·100줄 상한 검사.

안전장치
- `CONVEYOR_V1=0` 또는 `FACTORY_LOGGER_V1=0` 이면 emit 이 아무것도 쓰지 않는다(롤백).
- 로그 쓰기 실패는 예외를 밖으로 내지 않는다(공장을 멈추지 않음).
"""
import json
import os
import re
import shutil
import time

EVENTS_PATH = os.path.expanduser("~/.hermes/state/factory_events.jsonl")
ARCHIVE_ROOT = os.path.expanduser("~/.hermes/state/archive")

ERROR_CODES = (
    "E_LOAD_HIGH", "E_FILE_LOCK", "E_BUILD_FAIL", "E_QA_FAIL", "E_RATE_429",
    "E_AUTH_401", "E_CTX_OVER", "E_TIMEOUT", "E_ISO_VIOL", "E_UNKNOWN",
)

_CODE_PATTERNS = (
    ("E_LOAD_HIGH", re.compile(r"load[ _]?(1|avg|average)?\s*[>&=:]*\s*[6-9]\d?|부하(가)?\s*(높|초과|상한)|BOARD_BUSY|load_gate", re.I)),
    ("E_FILE_LOCK", re.compile(r"파일\s*충돌|FILE_LOCKED|file[\s_]*lock|동일 파일|already\s+locked", re.I)),
    ("E_BUILD_FAIL", re.compile(r"build\.py|py_compile|SyntaxError|빌드\s*실패|compile\s*fail|node --check", re.I)),
    ("E_QA_FAIL", re.compile(r"\bQA\b.*(fail|실패|반려)|app_deep_qa|gate.*reject|게이트.*(거절|반려)|verify.*FAIL", re.I)),
    ("E_RATE_429", re.compile(r"\b429\b|rate[\s_-]*limit|한도\s*초과|quota", re.I)),
    ("E_AUTH_401", re.compile(r"\b401\b|unauthori[sz]ed|invalid.*api.?key|로그인\s*(필요|실패)", re.I)),
    ("E_CTX_OVER", re.compile(r"context.*(length|over|exceed)|컨텍스트.*(초과|캡)|max_tokens|too\s+long", re.I)),
    ("E_TIMEOUT", re.compile(r"timeout|timed[\s_-]*out|empty after retries|시간\s*초과|504", re.I)),
    ("E_ISO_VIOL", re.compile(r"isolation|격리|quarantine|SLOT_LIMIT|owner\s*mismatch|OWNER_MISMATCH", re.I)),
)

_DOD_RULES = {
    "study": {"must": ("build.py --check", "HTTP 200"), "forbid": ("투자", "주문")},
    "invest": {"must": ("build.py --check", "HTTP 200"), "forbid": ("주문 버튼",)},
    "music": {"must": ("build.py --check", "ui_smoke_390"), "forbid": ()},
    "shift": {"must": ("build.py --check", "zero_shift_qa"), "forbid": ()},
}


def enabled() -> bool:
    return os.getenv("FACTORY_LOGGER_V1", "1") == "1" and os.getenv("CONVEYOR_V1", "1") == "1"


def kst_ts() -> str:
    t = time.time() + 9 * 3600
    return time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.gmtime(t))


def classify(msg: str) -> str:
    """자유 문자열 → 표준 에러코드. 못 고르면 E_UNKNOWN."""
    s = str(msg or "")
    for code, rx in _CODE_PATTERNS:
        if rx.search(s):
            return code
    return "E_UNKNOWN"


def emit(ev: str, ticket: str = "", app: str = "", worker: str = "", code: str = "OK",
         ms: int = 0, path: str = None, **extra) -> dict:
    """단일 JSONL 스키마로 한 줄 기록. 롤백 플래그면 {} 반환."""
    rec = {
        "ts": kst_ts(), "ev": str(ev), "ticket": str(ticket), "app": str(app),
        "worker": str(worker), "code": str(code), "ms": int(ms or 0),
    }
    if code and not str(code).startswith("OK") and code not in ERROR_CODES:
        rec["code"] = classify(code) if len(str(code)) > 24 else code
    for k, v in (extra or {}).items():
        if k not in rec:
            rec[k] = v
    if not enabled():
        return {}
    try:
        p = path or EVENTS_PATH
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "a", encoding="utf-8") as f:
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        return {}
    return rec


def read_events(path: str = None, limit: int = 200) -> list:
    p = path or EVENTS_PATH
    if not os.path.exists(p):
        return []
    out = []
    try:
        with open(p, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    out.append(json.loads(line))
                except Exception:
                    continue
    except Exception:
        return []
    return out[-limit:]


def summarize(events: list = None) -> dict:
    """0토큰 집계: 이벤트별·코드별 건수."""
    evs = events if events is not None else read_events()
    by_ev, by_code = {}, {}
    for e in evs:
        by_ev[e.get("ev", "?")] = by_ev.get(e.get("ev", "?"), 0) + 1
        by_code[e.get("code", "?")] = by_code.get(e.get("code", "?"), 0) + 1
    return {"total": len(evs), "by_ev": by_ev, "by_code": by_code}


def dod_check(app: str, ctx: dict) -> list:
    """앱별 DoD 게이트. ctx: {"checks": {"build.py --check": True, "HTTP 200": True}, "text": "..."}
    반환: [{"item":..., "ok":bool, "note":...}] — 모두 ok 이면 완료 가능."""
    rule = _DOD_RULES.get(str(app or "").lower())
    if not rule:
        return [{"item": "app", "ok": False, "note": f"DoD 미정의 앱: {app}"}]
    checks = (ctx or {}).get("checks") or {}
    text = str((ctx or {}).get("text") or "")
    out = []
    for need in rule["must"]:
        out.append({"item": need, "ok": bool(checks.get(need)), "note": "필수 검증"})
    for bad in rule["forbid"]:
        found = bad in text
        out.append({"item": f"금지:{bad}", "ok": not found,
                    "note": "금지 문구 발견" if found else "없음"})
    return out


def dod_pass(app: str, ctx: dict) -> bool:
    return all(x["ok"] for x in dod_check(app, ctx))


def rotate_baks(file_path: str, keep: int = 3, archive_root: str = None, now: str = None) -> dict:
    """같은 파일의 `.bak*` 중 최신 keep 개만 남기고 나머지는 archive/bak_YYYY-MM/ 로 이동(삭제 0)."""
    d = os.path.dirname(os.path.abspath(file_path))
    base = os.path.basename(file_path)
    if not os.path.isdir(d):
        return {"kept": [], "moved": []}
    cands = [f for f in os.listdir(d) if f.startswith(base + ".bak")]
    cands.sort(key=lambda f: os.path.getmtime(os.path.join(d, f)), reverse=True)
    kept, moved = cands[:keep], cands[keep:]
    ym = now or time.strftime("%Y-%m")
    dest_dir = os.path.join(archive_root or ARCHIVE_ROOT, f"bak_{ym}")
    moved_paths = []
    if moved:
        os.makedirs(dest_dir, exist_ok=True)
    for f in moved:
        src = os.path.join(d, f)
        dst = os.path.join(dest_dir, f)
        if os.path.exists(dst):
            dst = dst + "." + str(int(os.path.getmtime(src)))
        try:
            shutil.move(src, dst)
            moved_paths.append(dst)
        except Exception:
            pass
    return {"kept": kept, "moved": moved_paths}


def context_cap_ok(text: str, max_chars: int = 6000, max_lines: int = 100) -> dict:
    t = str(text or "")
    return {"ok": len(t) <= max_chars and t.count("\n") + 1 <= max_lines,
            "chars": len(t), "lines": t.count("\n") + 1,
            "max_chars": max_chars, "max_lines": max_lines}


def selftest() -> int:
    """합성 3건: ① emit→JSONL 스키마 왕복 ② classify 표준코드 ③ DoD·rotate·cap."""
    tmp = os.path.join("/tmp", "factory_logger_selftest_%d.jsonl" % os.getpid())
    if os.path.exists(tmp):
        os.remove(tmp)
    try:
        # 1) emit & read
        r1 = emit("stage_in", "T-1", "music", "keyring", "OK", 120, path=tmp)
        r2 = emit("stage_ok", "T-1", "music", "keyring", "OK", 300, path=tmp)
        evs = read_events(tmp)
        assert len(evs) == 2 and len(r1) >= 7 and len(r2) >= 7
        for k in ("ts", "ev", "ticket", "app", "worker", "code", "ms"):
            assert k in evs[0], k
        assert summary_ok(evs) if False else summarize(evs)["total"] == 2
        print("[1] emit+read ok", evs[0]["ts"])

        # 2) classify
        cases = {
            "BOARD_BUSY까지 대기 초과": "E_LOAD_HIGH",
            "FILE_LOCKED 동일 파일 충돌": "E_FILE_LOCK",
            "SyntaxError in build.py": "E_BUILD_FAIL",
            "verify FAIL 게이트 반려": "E_QA_FAIL",
            "HTTP 429 rate limit": "E_RATE_429",
            "401 Unauthorized invalid api key": "E_AUTH_401",
            "context length exceeded max_tokens": "E_CTX_OVER",
            "empty after retries / timeout": "E_TIMEOUT",
            "quarantine 격리": "E_ISO_VIOL",
            "알 수 없는 새 오류": "E_UNKNOWN",
        }
        for msg, want in cases.items():
            got = classify(msg)
            assert got == want, (msg, got, want)
        print("[2] classify 10 codes ok")

        # 3) DoD + rotate + cap
        ok_ctx = {"checks": {"build.py --check": True, "ui_smoke_390": True}, "text": "음악 화면 정상"}
        assert dod_pass("music", ok_ctx) is True
        bad_ctx = {"checks": {"build.py --check": True, "HTTP 200": True}, "text": "주문 버튼 있음"}
        assert dod_pass("invest", bad_ctx) is False
        assert dod_check("music", ok_ctx)[0]["ok"] is True
        assert dod_pass("unknownapp", ok_ctx) is False

        d = os.path.join("/tmp", "fl_rot_%d" % os.getpid())
        os.makedirs(d, exist_ok=True)
        target = os.path.join(d, "x.py")
        for i in range(5):
            b = target + ".bak_%d" % i
            open(b, "w").write("v%d" % i)
            os.utime(b, (time.time() - i * 10, time.time() - i * 10))
        arc = os.path.join(d, "arch")
        res = rotate_baks(target, keep=3, archive_root=arc)
        assert len(res["kept"]) == 3 and len(res["moved"]) == 2, res
        assert not any(os.path.exists(os.path.join(d, "x.py.bak_%d" % i)) for i in (3, 4))
        assert all(os.path.exists(p) for p in res["moved"])
        cap = context_cap_ok("a\nb")
        assert cap["ok"] and not context_cap_ok("x" * 7000)["ok"]
        assert not context_cap_ok("\n".join(["l"] * 150))["ok"]
        print("[3] DoD + rotate_baks + context_cap ok")

        # 롤백 플래그
        os.environ["FACTORY_LOGGER_V1"] = "0"
        try:
            assert emit("stage_in", "T-2", "music", "keyring", "OK", 1, path=tmp) == {}
            assert len(read_events(tmp)) == 2
        finally:
            os.environ.pop("FACTORY_LOGGER_V1", None)
        print("SELFTEST PASS")
        return 0
    finally:
        try:
            os.remove(tmp)
        except Exception:
            pass


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--summary" in sys.argv:
        print(json.dumps(summarize(), ensure_ascii=False))
        sys.exit(0)
    if "--classify" in sys.argv:
        i = sys.argv.index("--classify")
        print(classify(" ".join(sys.argv[i + 1:])))
        sys.exit(0)
    print("usage: factory_logger.py --selftest | --summary | --classify <msg>")
