#!/usr/bin/env python3
"""prework_gate.py — 선작업 대기가 있을 때만 헤르메스 워커를 깨운다.
종료코드 0 = 선작업 있음(실행), 1 = 없음(건너뜀, 실패 아님).
뮤즈1 2026-12-16: 10분마다 무조건 깨우던 것을 조건부로 바꿔 NAS·CPU 낭비를 줄인다.

261225-P0-FORCE-WIRE-CORE-KIT — 입구 규칙(선 부품 조회):
  작업 전 반드시 보유 부품·업무 매뉴얼을 먼저 확인한다.
    1) python3 ~/.hermes/scripts/zr_modules/core_kit.py --find "<키워드>"
       (core_kit.find_part("키워드") · state/parts_index.json 정적 인덱스 0토큰 <=5ms)
    2) 있으면 최우선 사용 — 직접 playwright/LLM HTTP/queue.db/load1 새로 짜지 않는다.
    3) 없을 때만 신규 작성 -> python3 zr_modules/core_kit.py --rebuild-index 로 도감 등록.
  롤백: HERMES_STRICT_ALL=0 이면 안내·--find 를 끈다.
"""
import glob
import os
import sys

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐/대기"
SCRIPTS = "/home/fred9303/.hermes/scripts"
PARTS_HINT = ("[입구 규칙] 작업 전 core_kit.find_part()로 보유 부품·업무 매뉴얼 먼저 확인 — "
              "있으면 최우선 재사용, 없을 때만 신규 작성 후 도감 등록: "
              "python3 ~/.hermes/scripts/zr_modules/core_kit.py --find \"<키워드>\"")
POLL_CAP_HINT = ("[폴링 상한] 같은 상태 폴링·재시도 최대 2회 — queue_board.py done 이 BOARD_BUSY/부하로 "
                 "2회 실패하면 즉시 보고 후 종료(state/pending_done_0tok.json 0토큰 자동 마감)."
                 " 롤백: WORKERS_RAIL_V1=0 / POLL_HARD_CUT_V1=0")

def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "--find":
        if os.getenv("HERMES_STRICT_ALL", "1") == "0":
            print("[parts] HERMES_STRICT_ALL=0 — 조회 꺼짐")
            return 0
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import core_kit
        print(core_kit.format_hits(core_kit.find_part(" ".join(argv[1:]))))
        return 0
    found = [f for f in glob.glob(QUEUE + "/*.md") if "ready: false" not in open(f, errors="ignore").read(400) and "ready: \"false\"" not in open(f, errors="ignore").read(400)] if os.getenv("PREWORK_ANY_V1", "1") != "0" else glob.glob(QUEUE + "/*선작업*.md")
    print(f"prework-gate 선작업 대기 {len(found)}건")
    print(POLL_CAP_HINT)
    if found and os.getenv("HERMES_STRICT_ALL", "1") != "0":
        print(PARTS_HINT)
    return 0 if found else 1

if __name__ == "__main__":
    sys.exit(main())
