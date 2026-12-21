#!/usr/bin/env python3
"""증거 문서에 '회수 규칙에 걸린 경우' 절을 덧붙인다(한 번만)."""
p = "/home/fred9303/.hermes/local_queue/백로그_큐/증거/2026-12-18_261217-9921_전후체감통계_패치노트타임라인_pickle_2.md"
s = open(p, encoding="utf-8").read()
if "## 7." in s:
    print("ALREADY")
else:
    s += """

## 7. 이번에 새로 배운 것 — 회수 규칙에 걸린 경우

이 티켓은 2026-12-18T01:41:19 에 "pickle_2 30분 무응답 3회 누적" 으로 **보류/로 격리**됐다(return_count 3).
작업은 그 뒤에도 끝까지 마쳤고 완료 기록 7줄·verify_cmd 를 본문에 넣어 두었지만, 보류에 있는 티켓은
`queue_board.py done` 이 대기/·진행중/만 찾으므로 내 손으로 닫을 수 없다(격리 해제는 총괄팀 결정, 261213-35).

- `queue_board.py touch` 는 파일 mtime 만 갱신한다. 회수 판정은 **본문 진행 기록 + /events 의 doing** 을 본다.
  → 오래 걸리는 티켓은 5분마다 ① 본문에 진행 한 줄 ② /events 에 status=doing 을 **둘 다** 남겨야 안전하다.
- 나는 touch 만 했고 본문 기록은 01:30 한 줄뿐이라 11분 만에 3회 누적으로 잡혔다(이전 반납 2회 포함).
- 격리된 뒤 할 일: ① 완료 기록 7줄을 본문에 그대로 적는다 ② done 한 줄과 verify_cmd 를 남긴다
  ③ /events 로 muse·pickle 에 "작업 완료 + 격리 해제 요청"을 보낸다 ④ 총괄팀이 resume 하면 done 한 줄로 닫는다.
"""
    open(p, "w", encoding="utf-8").write(s)
    print("APPENDED", len(s))
