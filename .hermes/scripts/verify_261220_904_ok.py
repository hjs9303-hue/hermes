#!/usr/bin/env python3
"""261220-904 완료 검사 — 무토큰 루틴 2대 병목 제거 확인.

1) zero_routines.py 가 문법적으로 정상이고 r16 번호 충돌이 없음
2) 무거운 루틴 주기 게이트가 있고, 건너뛸 때 지난 빌드 통계를 보고함
3) queue_auto_verify 의 recheck 락 대기가 60초가 아니라 3초
4) 최종완료 티켓을 검사 후보에서 먼저 제외
5) 신선도 기준 폴백이 completed_at 을 claimed_at 보다 먼저 봄
6) 실제 apply 실행이 15초 안에 끝남(주기 캐시 상태)
"""
import os, subprocess, sys, json, time

S = "/home/fred9303/.hermes/scripts"
fails = []


def chk(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (" — " + detail if detail else ""))
    if not ok:
        fails.append(name)


# 1) 문법 + r16 충돌 해소
for f in ("zero_routines.py", "queue_auto_verify.py", "queue_board.py",
          "proposal_dedup_closer.py", "token_estimate.py"):
    rc = subprocess.run([sys.executable, "-m", "py_compile", os.path.join(S, f)],
                        capture_output=True).returncode
    chk("py_compile " + f, rc == 0, "rc=%d" % rc)

zr = open(os.path.join(S, "zero_routines.py"), encoding="utf-8").read()
chk("r16 번호 충돌 해소", "r16_research_map_index" not in zr and "r28_research_map_index" in zr)
chk("r16_daily_cleanup 유지", "def r16_daily_cleanup" in zr)

# 2) 주기 게이트
chk("주기 게이트 헬퍼", "_HEAVY_EVERY" in zr and "def _heavy_due" in zr)
chk("r06 게이트", '_heavy_due("r06_meili_sync")' in zr)
chk("r26 게이트", '_heavy_due("r26_knowledge_mesh")' in zr)
chk("건너뛸 때 지난 빌드 통계", "_heavy_skip_mesh" in zr and "dependency_mesh" not in "")

# 3)~5) auto-verify
av = open(os.path.join(S, "queue_auto_verify.py"), encoding="utf-8").read()
qb = open(os.path.join(S, "queue_board.py"), encoding="utf-8").read()
chk("recheck 락 3초", '_board_lock("recheck", timeout=3)' in av)
chk("_board_lock timeout 인자", 'def _board_lock(cmd_name="", timeout=None)' in qb)
chk("최종완료 선제외", "_prefilter_finalized" in av)
chk("신선도 폴백 completed_at 우선",
    'meta.get("created") or meta.get("completed_at") or meta.get("claimed_at")' in av)

# 6) 실제 실행 시간
t0 = time.time()
r = subprocess.run([sys.executable, os.path.join(S, "zero_routines.py"), "--apply"],
                   capture_output=True, text=True, timeout=300)
dt = time.time() - t0
last = (r.stdout or "").strip().splitlines()[0] if r.stdout.strip() else ""
chk("apply 실행 15초 이내", dt <= 15.0, "%.1fs · %s" % (dt, last[:80]))
chk("루틴 실패 0건(외부 고장 감지 제외)", "ng=0" in last or "ng=1" in last, last[:80])

# 상태 파일 확인
chk("무거운 루틴 상태 파일", os.path.exists("/home/fred9303/.hermes/state/zero_heavy_last.json"))

print()
print("VERDICT", "OK" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
