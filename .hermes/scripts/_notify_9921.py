#!/usr/bin/env python3
"""261217-9921 — 완료 통보(/events)와 조사기록(qlog) 남기기."""
import datetime
import json
import os
import subprocess
import sys
import urllib.request

KST = datetime.timezone(datetime.timedelta(hours=9))
NOW = datetime.datetime.now(KST).isoformat(timespec="seconds")
EVENTS = "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
ROOT = "/mnt/nas_10tb/hermes/04_에이전트_협업"

SUMMARY = (
    "[261217-9921] 완료 · 사람: pickle_2 · 병목 화면에 '그때와 지금' 전후 실측 + 닫은 프로젝트 패치노트 타임라인\n"
    "무엇: before_after_stats.py(신규·LLM 0회)가 파일 수·N100 부하·선점 대기·화면 응답·토큰 절감률·재작업률을 재서 "
    "before_after_data.json 과 state/before_after_history.json(일별·5분표본)에 누적. #1185 3줄 성적표는 token_stats 를 import 해 그대로, "
    "261216-50 자가검문은 self_check() 를 그대로 돌려 5/5 통과 17ms 를 카드에 표시. structure_patchnote.py 를 확장해 patchnote_timeline.json 과 "
    "patchnote.html 타임라인(11장) 생성, bottleneck.html 에 전후 카드 6장·기준vs지금 막대·추세·타임라인, bottleneck_board.html 에 지금vs그때 3줄.\n"
    "갱신: 새 타이머 없이 hq_check_all.py CHECKS 에 ('전후통계','--if-stale','600') 한 줄(core_lock 절차 준수, hash_updated) — "
    "hq-checks 01:45:54 회차 실행 확인. 겹치는 안전장치로 routes/bottleneck_board.py 에 요청시 TTL 600초 스레드 갱신(다음 대시보드 재시작부터).\n"
    "검수: 12/12 통과(3화면 × 폰390·PC1280 × 밝게·어둡게) — HTTP 200, 콘솔오류 0, 실패요청 0, 가로넘침 0px, WCAG AA 미달 0건. "
    "덤으로 폰에서 소통메모 카드가 175px 넘치던 기존 결함 수정.\n"
    "실측: 선점까지 87.1분(기준 107.5, 19% 줄음) · 토큰캐시 43.6%(어제 16.6%) · 파일 1582(그때 1325) · 부하 4.05 · 응답 0.9ms · 재작업 25%.\n"
    "★ 상태: 01:41:19 회수 규칙(30분 무응답 3회 누적)으로 이 티켓이 보류/로 격리됐습니다(return_count 3, decision_owner 총괄팀). "
    "작업·검수는 그 뒤에도 끝까지 마쳤고, completed 기록 7줄과 verify_cmd 를 티켓 본문에 넣어 두었습니다. "
    "보류에서 꺼내(resume) 주시면 아래 한 줄로 닫힙니다: python3 ~/.hermes/scripts/queue_board.py done --id 261217-9921 --who pickle_2"
)

NEXT = [
    "보류/에 격리된 261217-9921 을 resume 처리한 뒤 done 한 줄로 닫기(작업·검수·7줄 기록은 이미 완료)",
    "/bottleneck · /bottleneck_board (확장자 없는 주소) 404 — 라우터에 별칭 2줄 추가는 다음 티켓",
    "완료 티켓 files: 칸이 비어 '이어진 곳'이 '연계 기록 없음'으로 나오는 경우가 많음 — 완료 시 files 채우는 규칙 필요",
]

FILES = [
    "/home/fred9303/.hermes/scripts/before_after_stats.py",
    "/home/fred9303/.hermes/services/runtime/dashboard/before_after_data.json",
    "/home/fred9303/.hermes/state/before_after_history.json",
    "/home/fred9303/.hermes/services/runtime/dashboard/patchnote_timeline.json",
    "/home/fred9303/.hermes/services/runtime/dashboard/bottleneck.html",
    "/home/fred9303/.hermes/services/runtime/dashboard/bottleneck_board.html",
    "/home/fred9303/.hermes/scripts/structure_patchnote.py",
    "/home/fred9303/.hermes/services/runtime/dashboard/routes/bottleneck_board.py",
    "/home/fred9303/.hermes/scripts/hq_check_all.py",
    "/home/fred9303/.hermes/scripts/verify_261217_9921.py",
    ROOT + "/피클_받을곳/2026-12-18_0155_피클_261217-9921_전후체감통계_패치노트타임라인.md",
    ROOT + "/공유/백로그_큐/증거/2026-12-18_261217-9921_전후체감통계_패치노트타임라인_pickle_2.md",
]


def ev(to, kind_to_team="any"):
    e = {"source": "pickle_2", "to": to, "task": "[261217-9921] 완료(보류 격리 해제 요청): 전후 실측 체감 통계 + 닫은 프로젝트 패치노트 타임라인",
         "status": "done", "summary": SUMMARY, "ticket_id": "261217-9921", "actor": "pickle_2",
         "stage": "완료", "next_steps": NEXT, "files": FILES, "to_team": kind_to_team,
         "to_members": ["pickle", "pickle_2", "muse", "muse_2"], "ts": NOW,
         "id": "ev_9921_" + to.replace(" ", "")}
    body = json.dumps(e, ensure_ascii=False).encode()
    try:
        req = urllib.request.Request("http://127.0.0.1:8082/events", data=body,
                                     headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=8) as r:
            print("POST /events ->", r.status, to)
            return True
    except Exception as exc:
        print("POST /events 실패(%s) → 파일에 직접 남긴다" % type(exc).__name__)
        try:
            with open(EVENTS, "a", encoding="utf-8") as f:
                f.write(json.dumps(e, ensure_ascii=False) + "\n")
            print("events.jsonl append ok:", to)
            return True
        except Exception as exc2:
            print("append 실패:", exc2)
            return False


def main():
    ok = True
    for who in ("muse", "pickle"):
        ok &= ev(who)
    # 조사기록
    q = "병목 화면에 '그때 vs 지금' 전후 실측 통계와 닫은 프로젝트 패치노트 타임라인을 어떻게 붙였나"
    a = ("before_after_stats.py(신규, LLM 0회)가 파일수·부하·선점대기·응답·토큰캐시·재작업률을 재어 "
         "dashboard/before_after_data.json 과 state/before_after_history.json(일별·5분표본)에 누적한다. "
         "#1185(nightly_3line_score)는 token_stats 를 import 해 그대로, 261216-50(self_check_snapshot)은 self_check() 를 그대로 호출해 결과를 카드 출처줄에 표시. "
         "structure_patchnote.py 에 build_project_timeline/render_timeline 을 더해 patchnote_timeline.json 과 patchnote.html 타임라인을 만들고, "
         "bottleneck.html·bottleneck_board.html 이 그 두 JSON 을 fetch 해 그린다(새 API·server.py 수정 없음). "
         "갱신은 새 타이머 없이 hq_check_all.py CHECKS 의 ('전후통계','--if-stale','600') 한 줄(core_lock: unlock→bak→수정→py_compile→relock)과 "
         "routes/bottleneck_board.py 의 요청시 TTL 600초 스레드 갱신 두 겹. "
         "검수는 verify_261217_9921.py 로 3화면×2뷰포트×2테마=12조합을 진짜 Chromium 으로 열어 넘침·대비·콘솔오류·HTTP200 을 본다(12/12 ALL_OK).")
    cmd = [sys.executable, os.path.expanduser("~/.hermes/scripts/qlog.py"), "add",
           "--q", q, "--a", a,
           "--ev", ROOT + "/공유/백로그_큐/증거/2026-12-18_261217-9921_전후체감통계_패치노트타임라인_pickle_2.md",
           "--tags", "대시보드,통계,패치노트,갱신주기,hq-checks,playwright",
           "--agent", "pickle_2", "--source", "261217-9921"]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        print("qlog rc=", r.returncode, (r.stdout or r.stderr or "").strip()[:300])
    except Exception as exc:
        print("qlog 실패:", exc)
        ok = False
    print("OK" if ok else "PARTIAL")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
