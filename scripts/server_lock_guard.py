#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""server_lock_guard.py — server.py 444 잠금 감시 + 부하 10 이상 무거운 작업 신규 시작 연기 (261215-53).

규칙:
1) server.py 가 쓰기 가능(444 아님) 상태로 10분(600초)을 넘으면
   메타루프 확정 고장으로 티켓(중복 방지) + 팀 알림을 1회 발행한다.
   사람에게 재잠금 요청을 반복하지 않는다.
2) 1분 평균 부하가 10.0 이상이면 무거운 검사·NAS 스캔의 '신규 시작'만 미룬다.
   이미 실행 중인 프로세스는 건드리지 않는다.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.request
from pathlib import Path

SERVER_PY = Path("/home/fred9303/.hermes/services/runtime/dashboard/server.py")
UNLOCK_STAMP = Path("/tmp/.server_py_unlocked_since")
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
SIG = "server_py_unlock_gt10m"
MARKER = f"meta-loop-qa:{SIG}"
UNLOCK_LIMIT_SEC = 600
try:  # 20261221 갈래D 임계값 정본
    import load_thresholds as _lt
    HEAVY_LOAD_THRESHOLD = float(_lt.HEAVY_MIN)
except Exception:
    HEAVY_LOAD_THRESHOLD = 10.0


def should_defer_heavy_job(job_name: str, threshold: float = HEAVY_LOAD_THRESHOLD) -> tuple[bool, float]:
    """부하 1분 평균이 threshold(기본 10.0) 이상이면 True와 현재 부하를 돌려준다."""
    try:
        l1 = os.getloadavg()[1]  # 261224 GATEFIX: load5
    except OSError:
        return True, -1.0  # fail-open 금지: 못 읽으면 연기 (20261221 갈래D)
    if l1 >= threshold:
        return True, round(l1, 2)
    return False, round(l1, 2)


def _ticket_exists(queue_dir: Path = QUEUE) -> bool:
    for sub in ("대기", "진행중", "보류"):
        root = queue_dir / sub
        if not root.exists():
            continue
        for f in root.rglob("*.md"):
            if SIG in f.name or "srv444" in f.name:
                return True
            try:
                if MARKER in f.read_text(encoding="utf-8", errors="ignore")[:2000]:
                    return True
            except OSError:
                pass
    return False


def _post_event(summary: str) -> bool:
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from hermes_secrets import read as hs_read
        token = hs_read("factory_supervisor")
    except Exception:
        return False
    body = json.dumps({
        "source": "meta_loop_qa",
        "status": "doing",
        "to": "any",
        "task": "메타루프 확정 고장 (server.py 잠금 해제 초과)",
        "summary": summary,
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        "http://127.0.0.1:8090/events",
        data=body,
        method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Content-Type": "application/json; charset=utf-8",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as r:
            return r.status in (200, 201)
    except Exception:
        return False


def _push_ntfy(title: str, msg: str) -> bool:
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8093/n100-health",
            data=msg.encode("utf-8"),
            headers={
                "Title": title.encode("ascii", "ignore").decode() or "N100 meta-loop alert",
                "Priority": "high",
                "Tags": "rotating_light",
            },
            method="POST",
        )
        urllib.request.urlopen(req, timeout=5).read()
        return True
    except Exception:
        return False


def _create_ticket(mode_str: str, unlocked_sec: int, queue_dir: Path = QUEUE) -> str:
    tid = f"QA-{time.strftime('%y%m%d')}-srv444"
    fname = f"auto_{tid}_메타루프확정고장_server_py_잠금해제10분초과.md"
    mins = unlocked_sec // 60
    body = f"""---
id: {tid}
owner: "any"
prio: 1
status: 대기
ready: true
project: 협업관제_큐구조
title: "[메타루프 확정 고장] server.py 쓰기 가능 상태 {mins}분 초과 (현재 {mode_str})"
---

# [메타루프 확정 고장] server.py 쓰기 가능 상태 10분 초과

{MARKER}

## 발견 내용
- 대상: `/home/fred9303/.hermes/services/runtime/dashboard/server.py`
- 현재 권한: `{mode_str}` (정상: `444`)
- 잠금 해제 지속 시간: {unlocked_sec}초 ({mins}분) — 기준 600초(10분) 초과
- 판정: 메타루프 확정 고장 (261215-53 기준). 사람에게 재잠금 요청을 반복하지 않고 자동 티켓+알림으로 전환합니다.

## 조치 방법
- 수정이 끝났으면 `~/.hermes/scripts/dashboard_restart.sh`를 실행해 444 자동 재잠금과 200 응답을 확인하세요.
- 수정 중이었다면 작업을 마치고 재시작 창구로 닫으세요.
"""
    dest = queue_dir / "대기" / fname
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(body, encoding="utf-8")
    return tid


def check_server_lock(
    server_py: Path = SERVER_PY,
    stamp_path: Path = UNLOCK_STAMP,
    queue_dir: Path = QUEUE,
    limit_sec: int = UNLOCK_LIMIT_SEC,
    dry_run: bool = False,
) -> dict:
    """server.py 권한을 점검하고 10분 초과 쓰기 가능 상태면 확정 고장 티켓+알림을 발행한다."""
    if not server_py.exists():
        return {"ok": False, "error": "missing", "locked": False, "unlocked_sec": 0}

    st = server_py.stat()
    mode_bits = st.st_mode & 0o777
    mode_str = oct(mode_bits)[2:]
    writable = bool(mode_bits & 0o222)
    now = time.time()

    if not writable:
        try:
            stamp_path.unlink(missing_ok=True)
        except OSError:
            pass
        return {"ok": True, "locked": True, "mode": mode_str, "unlocked_sec": 0, "confirmed_failure": False}

    # 쓰기 가능 상태: 최초 감지 시각 기록
    first_seen = now
    if stamp_path.exists():
        try:
            val = float(stamp_path.read_text(encoding="utf-8").strip())
            if 0 < val <= now:
                first_seen = val
        except Exception:
            pass
    else:
        try:
            stamp_path.write_text(str(int(now)), encoding="utf-8")
        except OSError:
            pass

    unlocked_sec = int(now - first_seen)
    res = {
        "ok": True,
        "locked": False,
        "mode": mode_str,
        "unlocked_sec": unlocked_sec,
        "confirmed_failure": unlocked_sec > limit_sec,
        "ticket": None,
        "alerted": False,
    }

    if unlocked_sec > limit_sec:
        if _ticket_exists(queue_dir):
            res["deduped"] = True
        elif not dry_run:
            tid = _create_ticket(mode_str, unlocked_sec, queue_dir)
            msg = (
                f"총괄팀: [메타루프 확정 고장] server.py 잠금 해제 {unlocked_sec // 60}분 초과 "
                f"(권한 {mode_str}, 티켓 {tid}). dashboard_restart.sh 로 444 재잠금하세요."
            )
            ev_ok = _post_event(msg)
            nt_ok = _push_ntfy("Meta-Loop Alert: server.py unlocked >10m", msg)
            res["ticket"] = tid
            res["alerted"] = bool(ev_ok or nt_ok)
    return res


if __name__ == "__main__":
    _args = sys.argv[1:]
    _usage = "사용법: server_lock_guard.py [--dry-run]  (무인자=실제 검사, --dry-run 단독=미리보기)"
    if _args in (["-h"], ["--help"]):
        print(_usage); sys.exit(0)
    if _args not in ([], ["--dry-run"]):
        print(_usage, file=sys.stderr); sys.exit(2)
    print(json.dumps(check_server_lock(dry_run=_args == ["--dry-run"]), ensure_ascii=False))
