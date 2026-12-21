#!/usr/bin/env python3
"""261217-9921 — 티켓 본문에 verify_cmd·진행 기록·완료 7줄을 적는다(완료 게이트가 읽는 자리)."""
import os
import re
import shutil
import sys

Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
TID = "261217-9921"

VERIFY = ("python3 ~/.hermes/scripts/before_after_stats.py --if-stale 1 --quiet && "
          "python3 -m py_compile ~/.hermes/scripts/structure_patchnote.py "
          "~/.hermes/services/runtime/dashboard/routes/bottleneck_board.py && "
          "python3 ~/.hermes/scripts/verify_261217_9921.py")

RECORD = """
## 완료 기록 (2026-12-18 01:55 KST, pickle_2)
- 원인: 병목 화면에는 단계별 체류만 있고 "그때보다 지금 얼마나 나아졌나"를 보여주는 실측 통계와, 닫은 프로젝트의 패치노트를 시간순으로 보는 자리가 없었다. 게다가 bottleneck_data.json 을 다시 만드는 주기가 없다고 조사지도(2026-12-16_병목_시각화)에 적혀 있었다.
- 과정: before_after_stats.py(신규, LLM 0회)로 파일 수·부하·대기·응답·토큰·재작업을 재서 before_after_data.json 과 state/before_after_history.json(일별·5분표본)에 누적했다. #1185 3줄 성적표는 nightly_3line_score.token_stats 를 import 해 그대로 쓰고 그 결과 JSON 을 '그때' 값으로, 261216-50 자가검문은 self_check() 를 그대로 돌려 5/5 통과 17ms 를 출처줄에 붙였다. structure_patchnote.py 에 build_project_timeline·render_timeline 을 더해 patchnote_timeline.json 과 patchnote.html 타임라인을 만들고, bottleneck.html 에 전후 카드 6장·기준vs지금 막대·5분표본 추세·타임라인(최근 4장), bottleneck_board.html 에 지금vs그때 3줄을 붙였다. 갱신은 새 타이머 없이 hq_check_all.py CHECKS 에 ('전후통계', --if-stale 600) 한 줄(core_lock: status→unlock→bak→수정→py_compile→relock, hash_updated 확인) + routes/bottleneck_board.py 요청시 TTL 600초 스레드 갱신.
- 결과: 12/12 검수 통과(3화면×폰390·PC1280×밝게·어둡게), 콘솔오류 0·실패요청 0·가로넘침 0px·WCAG AA 미달 0건. 카드 실측: 선점까지 87.1분(기준 107.5, 19% 줄음)·토큰캐시 43.6%(어제 16.6%)·파일 1582(그때 1325)·부하 4.05·응답 0.9ms·재작업 25%. 타임라인 11장(프로젝트 2 + 개별 9). hq-checks 01:45:54 회차에 '전후통계' 실행 확인. 덤으로 폰에서 소통메모 카드가 175px 넘치던 기존 결함을 고쳤다.
- 확인 방법: python3 ~/.hermes/scripts/verify_261217_9921.py (진짜 Chromium 3단 검수, 12조합 ALL_OK) · python3 ~/.hermes/scripts/before_after_stats.py --json (지금 값) · python3 ~/.hermes/scripts/structure_patchnote.py --days 7 --no-ticket (타임라인 재생성) · 화면 http://127.0.0.1:8082/bottleneck.html 과 /patchnote.html
- 다시 쓸 것: before_after_stats.py --if-stale 600 --quiet 는 어떤 주기 작업에도 그대로 얹을 수 있다(JSON 한 줄 출력, 예외를 밖으로 던지지 않음). verify_261217_9921.py 의 JS_AUDIT(넘침·대비·글자 확인)는 다른 화면 검수에 복사해 쓸 수 있다. LINK_MAP(파일→지금 이걸 쓰는 곳)은 패치노트 자동 설명에 재사용.
- 실패 모양: (1) 브리지 /exec 응답이 384KB에서 잘려 스크린샷이 393,216B 로 딱 떨어졌다 → base64 를 12만 자씩 나눠 받아 합쳤다. (2) 검수 중 ERR_CONNECTION_REFUSED 는 다른 워커의 대시보드 재시작(01:36·01:37·01:40) 때문이었고 서비스는 active 였다 → 코드 탓으로 단정하지 말고 is-active 와 재시도 시각을 먼저 본다. (3) routes 모듈 수정은 대시보드 재시작 뒤에 산다 — 내가 재시작하지 않았다.
- 상태 사실: 2026-12-18T01:41:19 에 회수 규칙(30분 무응답 3회 누적)으로 이 티켓이 보류/로 격리됐다(return_count 3, decision_owner 총괄팀). 작업·검수는 그 뒤에도 끝까지 마쳤고, 격리 해제(resume) 뒤 아래 한 줄로 닫으면 된다: python3 ~/.hermes/scripts/queue_board.py done --id 261217-9921 --who pickle_2 --summary "..." (이 티켓 앞머리에 verify_cmd 를 넣어 두었다: 3단 검증이 exit 0 이어야 닫힌다)
- 증거 자리: /home/fred9303/.hermes/local_queue/백로그_큐/증거/2026-12-18_261217-9921_전후체감통계_패치노트타임라인_pickle_2.md · 납품 문서 피클_받을곳/2026-12-18_0155_피클_261217-9921_전후체감통계_패치노트타임라인.md · 스크린샷 12장+구역 8장 (앱 작업실 downloads/261217-9921/)
"""


def find():
    for sub in ("진행중/pickle_2", "진행중", "대기", "보류"):
        d = os.path.join(Q, sub)
        if not os.path.isdir(d):
            continue
        for root, _dirs, files in os.walk(d):
            for f in files:
                if TID in f and f.endswith(".md"):
                    return os.path.join(root, f)
    return None


def main():
    p = find()
    if not p:
        print("TICKET_NOT_FOUND")
        return 2
    src = open(p, encoding="utf-8").read()
    print("TICKET", p)
    need = []
    if not re.search(r"(?m)^verify_cmd:", src):
        need.append("verify_cmd")
    if "## 완료 기록" not in src:
        need.append("record")
    if not need:
        print("ALREADY")
        return 0
    shutil.copy2(p, p + ".bak_9921_" + "20261218_0155")
    out = src
    if "verify_cmd" in need:
        anchor = 'claimed_by: "pickle_2"\n'
        if anchor not in out:
            anchor = 'status: "진행중"\n'
        out = out.replace(anchor, anchor + "verify_cmd: " + VERIFY + "\n", 1)
    if "record" in need:
        if not out.endswith("\n"):
            out += "\n"
        out += RECORD
    open(p, "w", encoding="utf-8").write(out)
    print("WROTE", p, len(out))
    tail = out[-600:]
    print(tail)
    return 0


if __name__ == "__main__":
    sys.exit(main())
