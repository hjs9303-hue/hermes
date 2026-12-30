"""앱별 검수 오류 키워드 정본 (261219-1194).

여태 사용자 캡처·검수에서 실제로 새어 나온 문구를 앱별로 모아 둔다.
새 오류를 발견하면 해당 앱 목록에 더하기만 하고, 정상 문구 오탐이 없는지
--selftest 의 정상 예시에 함께 넣어 확인한다.
"""
import os
import re
import sys

# 모든 앱 공통: 화면에 보이면 그 자체로 오류인 문구
COMMON = [
    "undefined", "NaN", "[object Object]", "불러오기 실패", "로딩 실패",
    "가수확인필요", "오프라인 보관", "같은 자료", "같은자료", "내부 라벨", "Invalid Date", "127.0.0.1", "localhost",
]
COMMON_REGEX = [
    ("이벤트번호 노출", r"\bev_[0-9a-f]{8,}\b"),
    ("내부 파일명 노출", r"\b[\w\-가-힣]+\.(?:md|py|json|html|js|sh|db)\b"),
    ("티켓코드 노출", r"\b\d{6}-[A-Z][A-Z0-9]*(?:-[A-Z0-9]+)+\b|\b[A-Z]{2,}-\d{6}-[0-9a-f]{4,}\b"),
    ("파일경로 노출", r"(?:~/|\.hermes/|scripts/|services/runtime/)[\w./-]*"),
    ("제안 메타 노출", r"제안\s*메타|proposal[_-]?meta"),
]

APP_PATTERNS = {
    "음악앱": ["수트댄스", "Suit Dance", "Performance", "퍼포먼스", "예매 관심",
               "관심 속", "케이팝 트렌드", "KPOP Trend", "하이라이트", "한도초과",
               "직캠", "Fancam", "티저", "Teaser", "클린버전", "곡 준비 중입니다", "【", "】",
               "속보", "화제", "근황", "실시간 검색", "검색어 순위", "모아보기", "몰아보기",
               "됐다며", "비주얼 쇼크", "관심도", "Official Video", "Official Music Video"],
    "공부방": ["코레일", "D-day", "마일스톤", "정답 없음", "해설 없음", "보기 없음", "목표일", "디데이", "기계기사"],
    "투자앱": ["오래된 가격", "가격 갱신 필요", "가격 갱신 실패", "자료가 오래됐", "매수 추천", "매도 추천", "수익 보장"],
    "교번앱": ["생활 체크", "기념일", "놓침 목록", "누르면 원본 사진", "사진 대신 노선 그림이 먼저"],  # 261230-172 원본 먼저 회귀
    "협업관제": ["undefined%", "직통 지시", "오늘 배운 것", "외부 도구", "화면이 멈춘 것일 수 있어요", "작업 데이터 연결 실패", "상태 연결 실패", "스크롤이 안 돼", "스크롤 안됨", "화면이 안 움직"],  # 먹통(2026-12-20): 무변경 재그리기·연결 실패 배너
    "뉴스앱": ["오늘 배운 것", "외부 도구"],
    "업무앱": ["코레일"],
    "앱테크": [],
    "생활앱": [],
}
APP_REGEX = {
    "음악앱": [("제목 출처 코드", r"\b(?:MBC|KBS2?|SBS|Mnet|JTBC|tvN|EBS)\d{6}\b")],
}
# 협업관제는 운영 화면이라 티켓·파일 이름이 실시간 기록에 그대로 보이는 게 정상이다
# (QA-261220-6df102: 정적 조각에는 manifest 외 파일명이 없고, 노출은 운영 기록에서 옴).
# 다른 앱에서는 내부 파일명 노출을 계속 오류로 잡는다.
APP_REGEX_EXEMPT = {"협업관제": {"내부 파일명 노출", "티켓코드 노출", "파일경로 노출", "제안 메타 노출"}}
ALIASES = {"music": "음악앱", "study": "공부방", "invest": "투자앱", "shift": "교번앱",
           "collab": "협업관제", "news": "뉴스앱", "work": "업무앱", "work-app": "업무앱",
           "aptech": "앱테크", "life": "생활앱"}


# 글자 키워드로 못 잡는 유형: 다른 검수기가 봐야 하는 체크 목록 (261219-1194)
LAYOUT_CHECK_PATTERNS = [
    ("세로 한 글자 깨짐", "study_layout_check"), ("가로 스크롤·넘침", "meta_loop overflow"), ("모바일 자식요소 가로넘침 390px", "meta_loop overflow_child"),
    ("글자·탭 잘림", "music_qa_wide"), ("요소 겹침", "눈검수"),
    ("어두운 배경 어두운 글씨·밝은 화면 밝은 글씨", "zero_contrast_qa"),
    ("버튼 눌러도 안 됨", "app_deep_qa 클릭"), ("중복 버튼·숫자", "meta_loop 숫자불일치"),
    ("팝업 안 사라짐", "music_qa_wide"), ("중복 문항", "study_field_quiz"),
    ("선행 완료인데 게이트 막힘", "queue_board"),
    ("보류 폴더 재유입·막힘 이유 없음(두 상태 위반)", "zero_hold_reentry_check"), ("완료 숫자 섞임", "AA061 숫자 정본"),
    ("도식 겹침·작은 글자", "diagram_check"), ("표 가로 스크롤", "study_layout_check"), ("교번표 원본 먼저·메인 구역 라벨", "shift 원본먼저 검수: 시트/전체근무표/확대 첫 화면 원본 img 표시+그림 토글, 홈 다음 일정·이번 달 라벨"),
    ("--help인데 실제 실행됨", "인자 안전장치 검수"), ("모르는 인자에도 성공 종료", "인자 안전장치 검수"),
    ("검사 안 했는데 OK 보고", "행동시험 검수"), ("조립 때 표시 사라짐", "원본·조립본 대조"),
    ("완료인데 대기 중복 사본 잔류", "queue_board 중복 id"), ("선행 완료 하위폴더 게이트 막힘", "queue_board"),
    ("터치 스크롤 막힘", "모바일 터치 드래그 scrollTop 실측"),
    ("라이브 직접수정·조립본 어긋남", "modular_freeze_check"),
    # 갈래A (2026-12-21) 구조 누수 재발 방지
    ("동기화 rc 위장($(date) 뒤 $?)", "five_year_structure_check 동기화rc캡처"),
    ("rclone 원격 소실 무알림", "gemini_box_sync #긴급비상 + five_year 제미나이원격"),
    (".md.md 복제본 분모 오염", "five_year mdmd복제없음 + artifact_registry 제외"),
    ("지표 버전·시각 없음/낡음 무경고", "metrics_canon check --alert"),
    ("설계 적용률 분모 이원화", "metrics_canon DESIGN_RATE_BASIS 정본 인용"),
    ("BOOT 주입 절단(앞부분만)", "five_year BOOT주입전체 + zero_routines r32"),
    ("공용스킬 목록·사용기록 정지", "five_year 공용스킬목록정합/스킬사용기록장치"),
    ("boot_ack 미확인 방치", "boot_ack_followup.py #총괄·#실행·#지원 공지+3회째 wake"),
    ("boot_ack 공지가 미확인자 토픽에 안 감", "boot_ack_followup topics 실측"),
    ("좀비 점유(재선점·touch만 반복, 진척 없음)", "zombie_claim_reclaimer --selftest + hq_check_all 좀비점유"),
    ("좀비 회수 뒤 같은 담당 재선점", "queue_board zombie_ban 선점 게이트"),
    # 갈래D (2026-12-21) 구조 누수 재발 방지
    ("제안함 하위포함 총수를 실질로 보고", "proposal_cycle 분리 표시"),
    ("제안 메타 없이 채택·중복 진입", "proposal_judge_loop 입구 검증"),
    ("체크리스트 미체크·증거 없이 완료", "queue_board_verify 게이트"),
    ("결정 동결 한 곳만 보고 판정", "decision_design_metrics 3원 확인"),
    ("배포 라이브폴백·낡은스테이징 PASS", "pre_deploy weak_pass"),
    ("부하 임계값 불일치·발동기록 없음", "load_thresholds+load_gate_events"),
    ("BOARD_BUSY 대기시간 미측정", "board_lock_events"),
    ("priority P0·owner 누락 표기", "queue_board normalize"),
    # 후속C (2026-12-21) 전 앱 실사용 검수
    ("주요 탭 클릭 실측 0건·자산차단 빈 화면", "full_app_qa 매일 06:35 + APP_QA_PATTERN.md"),
    # 담당C (2026-12-21) 티켓 분류 단순화 재발 방지
    ("priority 3단계(1/2/5) 밖 표기 P0·0·9·빈값", "ticket_class_check check 어긋남0 + queue_board add 기본2·write_fm 관문·normalize 첫머리말 접기"),
    ("stage/tier 빈값 방치로 단계·등급 판정 불가", "ticket_class_check audit 빈값0"),
    ("owner any/빈값을 배정으로 보고", "claimed_by 기준 보고 + ticket_class_check audit"),
    # 대시보드 문제10 (2026-12-22, 스크롤 제외 실측)
    ("대비 2.2 미만 글자·빈 src 이미지·확대 잠금·11px 미만 글자 다수·작은 터치 판정 없음", "full_app_qa lowContrastText/emptySrcImgs/zoomLocked/smallText11/smallTargets"),
    # 대시보드 홈 문제 5종 (2026-12-22)
    ("재연결 중 상시 표시", "full_app_qa connStale"),
    ("팀 대화 버튼이 카드 가림", "full_app_qa fabCover"),
    ("바로가기 카드 빈 공간/설명 없음", "full_app_qa shortcutEmpty"),
    ("뉴스 요약 날짜 뒤짐", "full_app_qa newsStaleDate"),
    ("티켓코드·파일경로·제안 메타 노출", "full_app_qa internalHits 확장 + qa_keyword_patterns COMMON_REGEX"),
    # 단순화B (2026-12-21) cron·지표·아침보고 재발 방지
    ("매분 cron 재발(* * * * *)", "cron_and_config_linter 단순화B 검사"),
    ("시간당 지표 5중 개별 cron 재발", "metrics_hourly 단일 러너 + cron_and_config_linter"),
    ("아침 보고 개별 발송 재발(09:30 요약과 중복)", "--no-send/--no-alert + cron_and_config_linter"),
    # 261227-486 (2026-12-29) 음악·교번·독서 3앱 공통 세대 토큰 경합 차단
    ("비동기 옛 응답이 새 화면 덮음(음악·교번·독서)", "세대토큰(generation ID): 요청 시작 시 generation 캡처→응답 반영 전 현재 generation과 비교→다르면 폐기 / 통과=옛 응답 폐기·최신만 표시, 실패=늦은 응답이 최신 상태 덮음"),
]

# 매수·매도 추천 같은 '권유 금지' 문구는 면책 안내에서도 나온다.
# 앞뒤에 부정 표현이 붙어 있으면 오류가 아니므로 건너뛴다 (261220 QA-ed7022).
ADVICE_WORDS = {"매수 추천", "매도 추천", "수익 보장"}
NEGATION_HINTS = ("하지 않", "않아요", "않습니다", "않는다", "제공하지", "금지", "안 해요", "안해요",
                  "아니에요", "아닙니다", "하지 않아", "불가")


def _all_negated(txt, word):
    """그 낱말이 나온 모든 자리가 부정 문맥이면 True(=오류 아님). 한 번도 안 나오면 True."""
    low = txt.lower()
    w = word.lower()
    start = 0
    while True:
        i = low.find(w, start)
        if i < 0:
            return True
        ctx = txt[max(0, i - 40): i + len(word) + 40]
        if not any(n in ctx for n in NEGATION_HINTS):
            return False
        start = i + 1


def find_patterns(app, text):
    """화면 글자에서 앱별 오류 패턴을 찾아 [{label, match}] 로 돌려준다."""
    name = ALIASES.get(str(app or "").strip(), str(app or "").strip())
    txt = str(text or "")
    low = txt.lower()
    hits = []
    for w in COMMON + APP_PATTERNS.get(name, []):
        if w.lower() in low:
            if w in ADVICE_WORDS and _all_negated(txt, w):
                continue
            hits.append({"label": w, "match": w})
    for label, pat in COMMON_REGEX + APP_REGEX.get(name, []):
        if label in APP_REGEX_EXEMPT.get(name, set()):
            continue
        m = re.search(pat, txt, re.I)
        if m:
            hits.append({"label": label, "match": m.group(0)})
    # 같은 문구가 공통·앱 양쪽에 있어도 한 번만
    seen, out = set(), []
    for h in hits:
        if h["match"].lower() not in seen:
            seen.add(h["match"].lower())
            out.append(h)
    return out


def _selftest():
    bad = [
        ("음악앱", "바로 듣기 수트댄스 무대"), ("음악앱", "곡명 MBC231216"),
        ("공부방", "코레일 운전직 D-day"), ("투자앱", "오래된 가격입니다"),
        ("교번앱", "생활 체크 기념일"), ("협업관제", "실행 이력 undefined%"),
        ("뉴스앱", "오늘 배운 것"), ("업무앱", "코레일 교범"),
        ("음악앱", "가수확인필요"), ("공부방", "같은 자료 ev_12345678"),
        ("음악앱", "속보 화제 근황 모아보기"), ("음악앱", "곡명 Official Music Video"),
        ("협업관제", "화면이 8초 안에 답을 받지 못했어요 — 화면이 멈춘 것일 수 있어요"),
        ("투자앱", "이 종목은 매도 추천합니다"), ("공부방", "출처 study_notes.md"),
        ("뉴스앱", "261222-SHIFT-PROP5 제안 메타 없음 ~/.hermes/scripts/full_app_qa.py"),
    ]
    good = [
        ("음악앱", "바로 듣기 Girls Never Die"), ("공부방", "부산교통공사 운전직 기계일반"),
        ("투자앱", "값 미확인으로 표시합니다"), ("교번앱", "출근 08:18 퇴근 17:33"),
        ("협업관제", "대기 46건 진행중 13건"), ("뉴스앱", "오늘의 주요 뉴스"),
        ("업무앱", "부산교통공사 운전교범"), ("생활앱", "기념일 알림"),
        ("음악앱", "바로 듣기 Supernova"), ("뉴스앱", "속보 오늘의 주요 뉴스"),
        ("투자앱", "이 앱은 계산만 해요. 매수·매도 추천, 자동매매는 하지 않아요."),
        ("투자앱", "특정 종목 매수·매도 추천이나 자동 주문 기능은 제공하지 않아요."),
        ("협업관제", "queue_board.py 티켓 기록"),
        ("협업관제", "261222-SHIFT-PROP5 티켓 기록"),
        ("뉴스앱", "2026-12-22 · 주요 5건"),
    ]
    fails = []
    for app, txt in bad:
        if not find_patterns(app, txt):
            fails.append(f"검출 실패 {app}: {txt}")
    for app, txt in good:
        hits = find_patterns(app, txt)
        if hits:
            fails.append(f"오탐 {app}: {txt} -> {hits}")
    if os.environ.get("QA_GEN_TOKEN_V1", "1") != "0" and not any("세대토큰" in how for _, how in LAYOUT_CHECK_PATTERNS):  # 롤백 QA_GEN_TOKEN_V1=0
        fails.append("세대토큰 체크리스트 항목 없음(261227-486)")
    total = sum(len(v) for v in APP_PATTERNS.values()) + len(COMMON)
    if fails:
        print("FAIL", *fails, sep="\n")
        return 1
    print(f"OK patterns={total} bad={len(bad)}/{len(bad)} good={len(good)}/{len(good)} 오탐0")
    return 0


USAGE = "사용법: qa_keyword_patterns.py [--selftest]\n  인자 없이 실행하면 아무것도 하지 않고 끝납니다(다른 검사가 import해 씁니다).\n  --selftest: 검수 키워드 패턴 자체검사를 돌립니다.\n  -h/--help: 이 도움말만 보여줍니다."


def _main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if args == []:
        return 0
    if args == ["--selftest"]:
        return _selftest()
    print(USAGE, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(_main())
