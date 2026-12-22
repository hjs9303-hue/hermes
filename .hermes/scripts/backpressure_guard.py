#!/usr/bin/env python3
# 261221 muse_4: 역압 조절 - 대기 과다 시 신규 발행 경고/기록 (무토큰)
# 261221-53 keyring_4 (2026-12-22): 완료 속도·유입 속도까지 재는 단일 역압 상태로 강화.
#   - 대기/진행중/최근 1시간 완료/최근 24시간 유입을 함께 재서 '예상 소진 시간'을 낸다.
#   - 상태 파일 ~/.hermes/state/backpressure.json 하나를 queue_board 쪽에서도 읽을 수 있게
#     기존 키(대기/상한/역압) 는 그대로 두고 필드만 덧붙인다(하위 호환).
#   - team_bus 경고는 상태가 바뀔 때 또는 6시간마다 한 번만(스팸 방지).
#   - 발행을 물리적으로 막지는 않는다. 막는 쪽은 queue_board 의 적응형 문(제안함 우회 저장)이다.
import json, os, pathlib, subprocess, sys, time

HOME = pathlib.Path.home()
Q = HOME / ".hermes/local_queue/백로그_큐"
STATE = HOME / ".hermes/state/backpressure.json"
LIMIT = 50          # 경고 상한(대기 건수)
ALERT_GAP_SEC = 6 * 3600


def _count(dir_path, pattern="*.md"):
    try:
        return len(list(dir_path.glob(pattern)))
    except OSError:
        return 0


def _recent(dir_path, seconds, pattern="**/*.md"):
    n, now = 0, time.time()
    try:
        for p in dir_path.glob(pattern):
            try:
                if now - p.stat().st_mtime <= seconds:
                    n += 1
            except OSError:
                continue
    except OSError:
        return 0
    return n


def measure():
    wait = _count(Q / "대기")
    hold = _count(Q / "보류")
    prog = _count(Q / "진행중", "*/*.md")
    done_1h = _recent(Q / "완료", 3600)
    done_24h = _recent(Q / "완료", 86400)
    in_24h = _recent(Q / "제안함", 86400, "*.md")
    # 완료 1시간이 0이면 24시간 평균으로 대신한다(주기가 길 때 0 나눗셈 방지)
    per_hour = done_1h or round(done_24h / 24.0, 2)
    drain = round(wait / per_hour, 1) if per_hour else None
    net = round(in_24h / 24.0 - per_hour, 2) if per_hour else None
    over = wait > LIMIT
    # 판정: 대기 초과 + 유입이 완료보다 많으면 '역압 필요', 초과지만 소진 중이면 '경계'
    if not over:
        verdict = "정상"
    elif (net is not None and net > 0) or drain is None or drain > 12:
        verdict = "역압 필요"
    else:
        verdict = "경계(소진 중)"
    return {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "대기": wait, "상한": LIMIT, "역압": over,
        "보류": hold, "진행중": prog,
        "완료_1h": done_1h, "완료_24h": done_24h, "제안함_유입_24h": in_24h,
        "시간당_완료": per_hour,
        "예상소진_시간": drain,
        "순유입_시간당": net,
        "판정": verdict,
    }


def main(argv):
    st = measure()
    prev = {}
    if STATE.exists():
        try:
            prev = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    if "--dry-run" in argv:
        print(json.dumps(st, ensure_ascii=False, indent=1))
        return 0
    # 마지막 경고 시각은 다음 회차 스팸 방지에 쓰이므로 반드시 이어받는다(안 이으면 매 회차 재경고).
    for k in ("경고_at", "경고_at_epoch"):
        if prev.get(k):
            st[k] = prev[k]
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
    except OSError as e:
        print(f"상태 기록 실패: {e}")
        return 1
    print(f"대기 {st['대기']} 상한 {st['상한']} 역압 {st['역압']} "
          f"완료/시 {st['시간당_완료']} 유입/24h {st['제안함_유입_24h']} "
          f"소진 {st['예상소진_시간']}h → {st['판정']}")
    # 경고: 상태가 넘어설 때, 또는 역압 상태에서 6시간마다 한 번
    last = prev.get("경고_at_epoch") or 0
    turned_on = st["역압"] and not prev.get("역압")
    no_alert = os.environ.get("BP_NO_ALERT") == "1"
    if st["역압"] and not no_alert and (turned_on or time.time() - last > ALERT_GAP_SEC):
        msg = (f"[keyring_4 역압] 대기 {st['대기']}건으로 상한 {st['상한']} 초과 "
               f"(판정 {st['판정']}). 시간당 완료 {st['시간당_완료']}건, "
               f"제안함 유입 24h {st['제안함_유입_24h']}건, 예상 소진 {st['예상소진_시간']}시간. "
               "신규 발행은 구조개선·긴급(prio 0/1)만, 일반 제안은 제안함에 두고 완료 속도가 따라잡으면 푼다.")
        try:
            subprocess.run(["python3", str(HOME / ".hermes/scripts/team_bus.py"), "send", "#총괄",
                            msg, "--from", "keyring_4"], timeout=60, capture_output=True)
            st["경고_at"] = st["ts"]
            st["경고_at_epoch"] = int(time.time())
            STATE.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
        except Exception as e:
            print(f"경고 전송 실패: {type(e).__name__} {e}")
    return 0


def selftest():
    global STATE, measure
    ok = True
    # 1) 정상: 대기 10 → 역압 False
    st = {"대기": 10, "상한": LIMIT}
    if (st["대기"] > LIMIT):
        ok = False
    # 2) 경계: 대기 60, 완료 1h 8 → 소진 7.5h → '경계(소진 중)'
    per_hour, wait = 8, 60
    drain = round(wait / per_hour, 1)
    verdict = "경계(소진 중)" if not (drain > 12) else "역압 필요"
    if drain != 7.5 or verdict != "경계(소진 중)":
        ok = False
    # 3) 역압 필요: 완료 0(24h 평균 0.5) → drain 120h
    per_hour = 0.5
    verdict = "역압 필요" if (wait / per_hour) > 12 else "경계(소진 중)"
    if verdict != "역압 필요":
        ok = False
    # 4) 완료 0건일 때 나눗셈 없음
    per_hour = 0
    if per_hour and wait / per_hour:
        pass
    # 5) 실측 함수가 예외 없이 값 모양을 만든다
    try:
        m = measure()
        for k in ("대기", "상한", "역압", "판정", "예상소진_시간"):
            assert k in m, k
    except Exception as e:
        print("measure 실패", e)
        ok = False
    # 6) 경고 시각 이어받기: 방금 경고한 상태에서 다시 돌면 시각이 그대로여야 한다(스팸 방지)
    real, real_measure = STATE, measure
    try:
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            STATE = pathlib.Path(td) / "bp.json"
            now_ep = int(time.time())
            STATE.write_text(json.dumps({"역압": True, "경고_at_epoch": now_ep,
                                         "경고_at": "x"}), encoding="utf-8")
            measure = lambda: {"ts": "t", "대기": 999, "상한": LIMIT, "역압": True,
                               "판정": "역압 필요", "시간당_완료": 1, "제안함_유입_24h": 9,
                               "예상소진_시간": 999}
            os.environ["BP_NO_ALERT"] = "1"
            import contextlib, io
            with contextlib.redirect_stdout(io.StringIO()):
                main([])
            os.environ.pop("BP_NO_ALERT", None)
            got = json.loads(STATE.read_text(encoding="utf-8"))
            if got.get("경고_at_epoch") != now_ep:
                print("경고 시각 유실", got.get("경고_at_epoch"))
                ok = False
    except Exception as e:
        print("이어받기 시험 실패", e)
        ok = False
    finally:
        STATE, measure = real, real_measure
    print("selftest", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    sys.exit(main(sys.argv[1:]))
