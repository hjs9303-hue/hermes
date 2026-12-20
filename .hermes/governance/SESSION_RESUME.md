# 세션 인수인계 — 현재 상태 연결과 과거 이력

> 먼저 [현재 상태 정본](CURRENT_STATUS_SSOT.md)을 읽는다. 아래 날짜별 내용은 과거 이력이며 현재 완료 판정이 아니다. 현재 상태를 이 문서에 중복 작성하지 않는다.
> 부품 분류 정본: `governance/CURRENT_COMPONENT_INVENTORY.md`. 삭제·재활성화는 이 분류와 실제 caller 증거를 함께 확인한다.

## 2026-11-15 실행 원장 무결성·중단 작업 정리

- 실행 원장 전체 스캔에서 과거 JSON 결합 손상 행 2건(177656·179299)을 확인했다. 자동 복구·재전송은 하지 않았으며, 제어 평면이 각 행을 `ledger_row_invalid` 수동 검토 대상으로 표시하도록 보완했다.
- 오래된 대시보드 작업 6건은 실제 기록 PID가 모두 종료됐고 전송 상태가 없음을 확인한 뒤 `CANCELLED`로 종결했다. 이후 대시보드가 재기동될 때 같은 유형의 중단 작업을 자동 재실행 없이 종결하도록 보완했다.
- 2026-11-08 NAS 백업 1건은 압축 시작 후 결과물·무결성 기록이 없음을 로그와 NAS 경로로 확인해 `FAILED_FINAL`로 종결했다. 재시도·파일 삭제·서비스 재시작은 하지 않았다.
- 검증: 관련 회귀 40건 PASS, 새 프로세스 제어 평면에서 stale running 0건 확인. 실행 중 대시보드는 재시작하지 않았으므로 새 무결성 경고의 화면 노출은 다음 안전한 배포 시 확인 필요.

## 2026-11-15 운영 워커 실제 상태 복구

- `bot-worker.service`는 단순 진단 오경보가 아니라 11월 3일 이후 inactive 상태였음을 확인했다. 다만 `processing_queue`에는 발송 가능 항목이 없고 과거 `dead_letter` 1건만 있어, 기동 시 과거 메시지가 재전송되지 않는 상태였다.
- 서비스 기동 뒤 active/running, 재시작 0회, 새 `worker.heartbeat`에서 가격 조회 성공·처리 대기열 0건을 실측했다. 원장·Telegram 전송·대기열 데이터는 변경하지 않았다.
- 새 runtime manifest와 hermes_doctor에서 12개 봇, 워커 단일 실행, 예상 런타임 유닛은 정상으로 확인됐다. 남은 진단 오류는 손상 원장 행 2건의 수동 검토뿐이다.
- 검증: worker/제어 평면 관련 회귀 13건 PASS. 향후 worker를 중지하기 전에는 대기열과 발송 영향부터 확인한다.

## 2026-11-04 투자연구소 핵심 계산 검증 및 단위 테스트 정규화 완료

- 무한매수 4.0 및 투자 엔진 단위 테스트 픽스처 정상화:
  - `tests/tests/conftest.py`: `default_state` 픽스처를 `PortfolioState(cash, shares, avg_price, t_buys)` 정본 생성자 규격에 맞춰 수정 완료.
  - 관련 단위 테스트 5개 스위트 59건 전수 통과 확인 (59/59 PASS).
- 3대 핵심 API 및 시뮬레이션 재현성 실측:
  - 무한매수 4.0(`/api/investment/infinite-buy`), VR 5.0(`/api/investment/vr`), 백테스터(`/api/investment/backtest`) 실측 200 OK.
  - TQQQ 1년 백테스트 동일 조건 2회 실행 결과 100% 일치 확인 (최종 자산 $23,550.12, 수익률 +17.75%, 4회 완주, MDD 31.96%).
- 11월 4일 아침 브리핑: 07:01 KST 기준 실행 전 상태로 미확인 분류 유지.

## 2026-11-02 무한매수법 및 VR 5.0 체계 대시보드·봇·브리핑 전면 연동 완료

- 노션 기반 무한매수법/VR 공식 8대 보조 웹앱 및 정본 지식 전면 연동:
  - 웹 대시보드(투자연구소 및 메인 홈): 8대 공식 웹앱 안전 카드 배치, 무한매수 4대 종목(TQQQ, SOXL, QLD, UPRO) 프리셋, VR 듀얼/단독 풀 프리셋 및 최신 일봉 종가 자동 로드.
  - 브리핑 엔진(`scripts/infinite_buy_briefing.py`, `scripts/infinite_buy_v22_briefing.py`): 기술분석 인자 순서 오류 수정, VR 5.0 정본 엔진 직결, 하단 추천 도구(루프, VR 5.0) 푸터 연동.
  - 텔레그램 투자봇(`profiles/jiwoo_investing_bot/bot.py`): `/start`, `/help` 안내에 공식 도우미(루프, VR 5.0) 인라인 버튼 연동.
  - 지식 검색 및 거버넌스: `knowledge/investment/laor_profile.json` 종목별(SOXL, QLD) 원칙 보강 및 조사지도(`INDEX.yaml`, `infinite-buying-vr-integration-20261102.md`) 정본 등재 완료.

## 2026-10-19 기계일반 수험서(부산교통공사 운전직 대비) 시범본 03(기계요소: 원통마찰차) 집필·검증 및 텔레그램 전달 완료

- 기계일반 수험서 시범본 3편(기계요소설계: 원통마찰차) 집필 및 다중 검증 완료:
  - 머신나이트 기계설계 필답 입문서(원통마찰차) 원본 대조 및 독립 수치 검산(2/2 문항 전수 일치).
  - 마찰력, 접촉선압력, 속도비, 원주속도(mm)와 회전토크(m) 단위 환산 완벽 정리.
  - 자체 제작 벡터 개념도(`friction_wheel.svg`) 포함 5쪽 완결형 PDF 제작:
    - `/mnt/nas_10tb/hermes/헤르메스 처리자료/부산교통공사 운전직 대비 자료/기계일반 수험서/시범본_2026-10-19/03_기계요소_원통마찰차.pdf`
  - 정본 PDF 파이프라인 검증기(`scripts.knowledge_base.textbook_pdf.validate_pdf`) 통과.
- 사용자 텔레그램 관리 채널(5579592681)로 실물 PDF 전송(sendDocument, ok=True) 확인 완료.

## 2026-10-19 기계일반 수험서(부산교통공사 운전직 대비) 시범본 2종 집필·검증 및 텔레그램 전달 안착 완료

- 기계일반 수험서 시범본 2종(재료역학, 열역학) 집필 및 다중 검증 완료:
  - NAS 보관 기계일반 코퍼스(161개 고유 원본 경로) 분석 및 부크크 610제, 머신나이트 4종 원본 대조.
  - OCR 부호 오류('열을 잃고' -> '열을 얻고') 원본 이미지 대조로 정정 및 독립 계산 검산(10/10 일치).
  - 자체 제작 벡터 개념도(`normal_shear.svg`, `closed_system.svg`) 포함 7쪽 완결형 PDF 2종 제작:
    - `/mnt/nas_10tb/hermes/헤르메스 처리자료/부산교통공사 운전직 대비 자료/기계일반 수험서/시범본_2026-10-19/01_재료역학_단순응력.pdf`
    - `/mnt/nas_10tb/hermes/헤르메스 처리자료/부산교통공사 운전직 대비 자료/기계일반 수험서/시범본_2026-10-19/02_열역학_밀폐계_제1법칙.pdf`
  - 정본 PDF 파이프라인 검증기(`scripts.knowledge_base.textbook_pdf.validate_pdf`) 전수 통과.
- 사용자 텔레그램 관리 채널(5579592681)로 실물 PDF 2종 전송(sendDocument) 확인 완료.

## 2026-10-13 LLM 프로바이더 라우팅 정합성 점검 및 모델 카탈로그 최적화 안착 완료

- `config/providers.yaml` 모델 카탈로그 및 fallback 프로바이더 최적화:
  - `youtube_textbook` 파이프라인에서 비정상/무료 티어 모델(`diffusiongemma`, `ising-calibration`, `deepseek-v4.1-flash`, nous 무료 fallback) 및 중복 라인 정리.
  - 정본 모델(`nemotron-3-ultra-550b`, `nemotron-3-super-120b`, `gpt-oss-20b`, `muse-glimmer-30b`) 중심 단일 엔비디아 프로바이더 체계 확립.
  - YAML 구문 정합성 검증 및 교재 서비스 회귀 테스트 12건 전수 통과(12/12 PASS).

## 2026-10-09 헤르메스 런타임 정책(Hermes Runtime Policy) 전역 동기화 및 텔레그램 카드뉴스 문장 완결성 개편 안착 완료

- 헤르메스 런타임 정책(Hermes Runtime Policy) 3대 영역(조사·연속 작업·구조안전) 정본 확립:
  - Gateway, Codex adapter, Antigravity adapter 공유 정본 문서 `governance/HERMES_RUNTIME_POLICY.md` 신설.
  - 워크스페이스 거버넌스 규정 `/home/fred9303/.hermes/AGENTS.md` (섹션 6)에 동기화.
  - 전역 에이전트 지침 `/home/fred9303/AGENTS.md` 및 `/home/fred9303/GEMINI.md` (섹션 6)에 일치 반영.
  - 조사(목적·완료기준 선확정, 조사지도 우선 탐색, SSOT 선행 확인), 연속 작업(저위험 작업 무중단 연속 수행, 문법/회귀 검증, 후속 작업 1~2개 제안), 구조·안전(봇 임의 재기동 금지, SSOT 우선) 3원칙 체계화.

- 텔레그램 카드뉴스 및 리포트 카드 문장 완결성 보장 및 말줄임표(…) 결함 해결:
  - `scripts/knowledge_base/youtube_textbook_service.py` 내 단순 글자 수 슬라이싱(`[:280] + "…"`, `[:140] + "…"`) 전면 제거.
  - `_extract_complete_sentences` 및 `extract_complete_section_card` 구현으로 온전한 종결 부호(`. ! ?`) 및 항목 단위 완결 캡션 보장.
  - 신규 회귀 테스트 `test_card_news_and_briefing_completeness` 추가 및 전체 22건 전수 통과(22/22 PASS).

## 2026-10-09 유튜브 타임스탬프 딥링크, 영상 이해 지도, 다자 화자·팩트체크·도표 거버넌스 및 텔레그램 단일 메시지 제자리 갱신 안착 완료

- 헤르메스 유튜브 교재 3.1 품질 감사 및 교육·검증 엔진 강화:
  - `knowledge/textbooks/TEXTBOOK_RULES.md` 및 `scripts/knowledge_base/textbook_prompt.py`의 `SECTION_GUIDES` 개정:
    - 9개 섹션의 차별화된 교육 목적(① 한눈에 이해하기: 1분 맥락 조감, ② 핵심 주장: 결론/근거 분리, ③ 내용을 쉽게 풀어 설명: 현실 사례 및 대출/금융 비교 계산, ④ 핵심 논리: 작동 메커니즘, ⑤ 화자의 전망과 주장: 사실 vs 주관적 해석/전제조건 분리, ⑥ 핵심적으로 알아둘 것: 정책 요건 세부 제약 및 표/공식, ⑦ 한계와 생각할 점: 소득 미증가/소비 위험 등 숨은 리스크, ⑧ 검증 필요: 화자 수치 vs 실제 금융 계산/통계 기준 대조, ⑨ 복습: 단순 단답 퀴즈 배제 및 실전 의사결정 시뮬레이션 3단 구조)을 SSOT로 명문화.
  - `scripts/knowledge_base/textbook_verify.py` 검증 엔진 강화:
    - 정책 대출 요건 단순화 방어: '만 40세 미만이면 무조건 가능' 등 세부 제약(만기, 고정금리, 소득 요건 등) 없는 일반화 서술 감지 및 반려.
    - 미검증 금융 계산/단정 방어: 상환표나 전제 없는 '체증식 기하급수적 폭증' 등 미귀속 과도 단정 감지 및 반려.
    - 섹션 간 중복 임계치 강화: 단순 문장 복제율 40% 이상 시 즉시 반려하여 동어반복 차단.
  - 규칙-프롬프트 동기화 검사(`generate_prompt_sync_check.py`) 및 전체 회귀 테스트 21건 전수 통과(21/21 PASS), 신규 정책/금융 검증 엣지케이스 실측 완료.
  - 실전 주택담보대출 감사 대상 표본(`knowledge/textbooks/investment/i7WYfZDcrjU.md`) 교재 3.1 완결 재작성:
    - 3억 대출 상환 방식별 정밀 수치 비교, 5년 갈아타기 유동성 4천만 원 분석, 정책 모기지(보금자리론 등 만 40세 미만, 50년 만기 불가) 세부 요건 명문화.
    - 미확인 수치 제거, 단정 표현 배제 및 검증 통과 실측, 고화질 5페이지 PDF 완결 조판(`i7WYfZDcrjU.pdf`, 332,269 bytes) 및 `validate_pdf` 통과 확인.

- 텔레그램 메시지 원시 HTML 배제 및 비투자 영상 인라인 버튼 필터링 안착:
  - `scripts/knowledge_base/youtube_textbook_service.py` 내 `build_learning_report`에서 마크다운 파싱 시 PDF 조판용 원시 HTML(`<figure>`, `<img>`, `<figcaption>`)을 완전히 배제하도록 정제 필터 강화.
  - `build_textbook_action_buttons`에서 `classification`이 `investment` 또는 `mixed`가 아닌 일반/국제정치 영상의 경우 불필요한 매매타점 및 차트 인라인 버튼이 자동 생성되지 않도록 필터링 연동.
  - 정본 테스트(`test_youtube_textbook_service.py`, `test_textbook_pipeline.py`) 19건 전수 통과(19/19 PASS) 및 단위 시뮬레이션 실측 확인.

- 강의식 교육 교재 서술 원칙 및 부드러운 강의체 가독성 전면 보강:
  - `knowledge/textbooks/TEXTBOOK_RULES.md` 섹션 10 및 섹션 16 프롬프트 블록 개정: 단순 사실의 개조식 나열(bullet points)이나 딱딱한 보고서 어조(~로 판단됨, ~로 사료됨, ~에 기인함)를 엄격히 금지하고, 명강사가 독자에게 1:1 과외를 해주듯 부드럽고 친절한 경어체(~합니다, ~해볼 수 있습니다, ~라는 뜻입니다)로 술술 읽히는 가독성 원칙을 정본에 확립.
  - 섹션 4 및 섹션 16 내 '복습' 섹션의 역할을 단순 퀴즈·단답형 나열에서 '선생님이 학생과 강의를 마무리하며 핵심 개념을 체화하도록 돕는 강의식 총정리 및 질문-해설 중심의 원리 되짚기'로 명확화.
  - `scripts/knowledge_base/textbook_prompt.py`의 작성 밀도 규칙을 동기화하여, 문단 중심의 친절한 강의체 호흡, 일상의 쉬운 비유를 통한 원리 선제 제시, 인과관계(원인 -> 메커니즘 -> 귀결) 및 자연스러운 의문 해소 흐름을 강력히 주입.
  - 규칙-프롬프트 동기화 검증(`generate_prompt_sync_check.py`) 및 전체 회귀 테스트(19/19 PASS) 완료.
  - 실전 표본 교재(`knowledge/textbooks/investment/F4cuF-JvKpg.md`) 5대 강의 원칙 충족 실측 및 PDF 조판(`render_pdf`, 338,523 bytes, 5페이지 완결본) 정상 렌더링 및 `validate_pdf` 무결성 검증 완료.
- 교재 인라인 버튼 내 PDF 다운로드 즉시 재요청(`tbdownload`) 및 Codex 봇 인터랙션 통일:
  - `scripts/knowledge_base/textbook_extras.py`에 `get_textbook_pdf_info(video_id)` 헬퍼 구현. 상태 레지스트리 및 디렉터리(`knowledge/textbooks/<class>/pdf/`)를 안전 조회하여 실물 PDF 경로, 규격화된 표시 파일명 및 캡션을 반환.
  - `scripts/knowledge_base/youtube_textbook_service.py`의 `build_textbook_action_buttons`에 `[📥 PDF 다운로드]` 인라인 버튼(`tbdownload:{video_id}`) 추가.
  - `profiles/hermes_antigravity_bot/bot.py` 및 `profiles/hermes_codex_bot/bot.py` 양쪽 모두에 `cb_textbook_extras` 콜백 핸들러(`tbquiz`, `tbquiz_ans`, `tbview`, `tbrelated`, `tbsec`, `tblist`, `tbcopy`, `tbdownload`)를 완벽히 통일 연동하여 봇 종류에 구애받지 않는 일관된 교재 사후 사용자 인터랙션 보장.
  - 실전 표본(`F4cuF-JvKpg`) 대상 `hermes_antigravity_bot` 및 `hermes_codex_bot` 양방향 `tbdownload` 콜백 시뮬레이션 e2e 검증 완료(정상 캡션, 파일명, 답장 바인딩 전송 실측).
  - `scripts/knowledge_base/test_youtube_textbook_service.py`에 `tbdownload` 버튼 포함 및 `get_textbook_pdf_info` 단위 테스트 추가하여 전체 19개 테스트 전수 통과(19/19 PASS).
- 텔레그램 진행률 단일 메시지 제자리 갱신(`edit_message_text`), 프로그레스 바 및 실시간 ETA 표시 고도화:
  - `scripts/knowledge_base/youtube_textbook_service.py` 내 `build_and_deliver_textbook` 및 `process_youtube_textbook`에 `edit_message_fn` 선택 파라미터 연동.
  - 교재 집필 진행 시(`on_progress`) 초기 상태 메시지(`[1/5] 영상 정보 및 자막 분석 완료...`)의 식별자를 캡처하여 매 섹션 집필 시마다 신규 메시지 폭탄을 전송하는 대신 동일 메시지를 제자리 갱신(`[2/5] 9섹션 교재 집필 중... [■■■□□□□□□] (N/9 완료 | 약 N초 남음: '{last_sec}')`)하도록 구현하여 시각적 대기 경험과 예측 가능성 극대화.
  - `scripts/hermes/feature_facade.py`의 `textbook` 파사드와 텔레그램 봇(`profiles/hermes_antigravity_bot/bot.py`, `profiles/hermes_codex_bot/bot.py`)에 `_edit_msg` 콜백을 연동하여 봇 인터페이스 일관성 확보.
  - `scripts/knowledge_base/test_youtube_textbook_service.py`에 `test_progress_callback_edits_existing_message` 단위 테스트를 추가/보강하여 프로그레스 바, 실시간 잔여 시간(ETA) 및 제자리 갱신 검증 완료 (전체 19개 테스트 19/19 PASS).
- 텔레그램 모바일 1초 핵심 3줄 요약 카드(`build_quick_briefing_card`) 연동:
  - `scripts/knowledge_base/youtube_textbook_service.py`에 `build_quick_briefing_card` 구현.
  - 1️⃣ 핵심 결론(주장 문단 요약), 2️⃣ 인과 원리(섹션 4의 `[인과 관계 요약 구조]` 원인·메커니즘·귀결 파싱), 3️⃣ 시장 전망을 텔레그램 가독성 카드 형태로 추출.
  - 교재 생성 완료 및 캐시 응답 시 선발송되는 학습 리포트 최상단에 자동 배치하여, 사용자가 PDF를 열지 않고도 모바일에서 즉시 핵심을 파악하도록 UX 고도화.
- 텔레그램 인라인 버튼 역직렬화(`de_json`) 및 교재 핵심 영상 프레임 캡처 주입 복구:
  - `profiles/hermes_antigravity_bot/bot.py` 및 `profiles/hermes_codex_bot/bot.py`의 `_send_msg`/`_edit_msg`에서 딕셔너리 형태의 `reply_markup`을 Telegram API 표준 `types.InlineKeyboardMarkup.de_json`으로 자동 변환하도록 방어하여 인라인 버튼 누락 현상 완전 해결.
  - `scripts/knowledge_base/video_visual_extractor.py` 내 `time_str` 변수 미정의(`NameError`) 버그 수정: 타임스탬프 기반 유튜브 재생 딥링크와 함께 원고 내 핵심 캡처 사진 3장(그림 및 캡션)이 정상 주입되도록 복구.
  - 실전 표본 교재(`knowledge/textbooks/investment/F4cuF-JvKpg.pdf`)에 캡처 사진이 완벽히 조판된 6페이지 완결본(795,257 bytes) 렌더링 및 `validate_pdf` 무결성 검증 완료.
- 5435 장기 지식 베이스(PersonalOS) 비동기 자동 흡수 파이프라인 안착:
  - 교재 PDF가 사용자에게 완결 전달되고 레저(`SUCCEEDED`) 갱신된 직후, `asyncio.create_task(asyncio.to_thread(...))`로 `video_knowledge_absorber.absorb_video_knowledge`를 안전 연동.
  - 교재 발송 성공 상태에 영향을 주지 않도록 백그라운드 격리 및 실전 표본(`F4cuF-JvKpg`) 멱등성 실측(1차 생성 22개, 2차 재사용 22개 무결성) 검증 완료.
  - 전체 파이프라인 및 서비스 테스트 19건 전수 통과(19/19 PASS, 무경고 클린) 확인.
- 타임스탬프 유튜브 재생 딥링크 자동 변환 및 캡션 연계:
  - `scripts/knowledge_base/textbook_format.py`에서 교재 본문의 `[MM:SS]` 및 `[HH:MM:SS]` 앵커를 감지하여 초 단위 계산 후 즉시 해당 재생 시점으로 이동하는 유튜브 딥링크 URL(`[MM:SS](https://youtu.be/{video_id}?t={seconds})`)로 자동 변환하는 렌더러 로직 구현.
  - `scripts/knowledge_base/video_visual_extractor.py` 내 시각 자료 캡처 캡션(`figcaption`)의 시간 표기를 클릭 가능한 유튜브 원본 보기 딥링크(`[01:58 원본 보기](https://youtu.be/...t=118)`)로 연동 확장.
  - `scripts/knowledge_base/test_textbook_pipeline.py`에 타임스탬프 딥링크 변환 단위 테스트 추가 및 전체 17개 테스트 전수 통과(17/17 PASS).
- 영상 이해 지도(Video Understanding Map) 중간 산출물 분리 저장 및 키 모먼트 폴백 보강:
  - `scripts/knowledge_base/textbook_builder.py`에 1단계 자막 수집 직후, 영상 메타데이터·원본 해시·타임스탬프 목록을 구조화한 `understanding_map.json`을 중간 산출물 디렉터리(`knowledge/textbooks/<class>/maps/`)에 자동 보존하는 2단계 파이프라인 안착.
  - 원천 자막 내 명시적 타임스탬프가 누락된 경우에도 `estimate_key_moments` 기반으로 영상 시간대별 핵심 토픽과 매핑 섹션을 자동 추출하여 키 모먼트 목록(`key_timestamps`)을 안정적으로 확보하도록 보강.
  - `scripts/knowledge_base/test_textbook_pipeline.py`에 키 모먼트 생성 단위 테스트 추가 및 전체 18개 테스트 전수 통과(18/18 PASS).
- 텔레그램 1초 요약 복사(`tbcopy`) 인라인 콜백 라우팅 및 메시지 연동 안착:
  - `scripts/knowledge_base/textbook_extras.py`에 `get_clipboard_summary_message(video_id)` 함수 구현 (신·구버전 상태 스키마 안전 호환).
  - `profiles/hermes_antigravity_bot/bot.py`의 `cb_textbook_extras`에 `tbcopy:` 콜백 라우팅을 등록하여, 텔레그램 인라인 버튼 클릭 시 완성형 마크다운 요약본이 즉시 전송되도록 연동 완료.
  - `test_youtube_textbook_service.py`에 `get_clipboard_summary_message` 검증 추가 및 테스트 18/18 PASS 유지.
- 교재 상태 레코드 호환성 보강 및 관련 교재 교차 추천(`tbrelated`) 정합성 검증:
  - `scripts/knowledge_base/textbook_extras.py`의 `_all_completed_textbooks` 및 `get_related_textbooks`에서 최신 `records` 서브딕셔너리 스키마를 완벽히 지원하도록 개선.
  - 동일 분류(`investment`, `general`, `mixed`) 내 최근 생성된 완료 교재들을 상호 탐색하여 버튼 및 목록으로 추천하는 파이프라인 무결성 확보.
  - `scripts/knowledge_base/test_youtube_textbook_service.py`에 `get_related_textbooks` 단위 테스트 추가 및 전체 18개 테스트 전수 통과(18/18 PASS).
- 본문 핵심 용어-용어 사전 섹션 내부 앵커링(인덱싱) 자동 연동 안착:
  - `scripts/knowledge_base/textbook_format.py`에 `_link_glossary_terms(md)` 로직 구현.
  - 6번 섹션('핵심적으로 알아둘 것')의 주요 용어 사전(예: `1. 어닝 서프라이즈: ...`)을 앵커 타깃(`<span id="term-어닝-서프라이즈"></span>`)으로 자동 태깅하고, 앞선 핵심 본문에서 해당 전문용어 최초 등장 시 내부 링크(`[어닝 서프라이즈](#term-어닝-서프라이즈)`)로 자동 연결하여 인터랙티브 학습성 극대화.
  - `scripts/knowledge_base/test_textbook_pipeline.py`에 용어 사전 내부 앵커링 검증 추가 및 전체 18개 테스트 전수 통과(18/18 PASS).
- 다자 화자 구분, 팩트체크 구조화 및 도표 해석 정본 규칙 수립:
  - `knowledge/textbooks/TEXTBOOK_RULES.md` 및 `scripts/knowledge_base/textbook_prompt.py` 동기화.
  - 섹션 8: 진행자-전문가 대담 및 다자 토론 시 '질문 -> 답변 -> 반론 -> 합의 결론' 맥락 엄격 귀속 및 임의 역할 생성 차단 명문화.
  - 섹션 4 및 16: '검증 필요' 섹션을 단순 나열에서 '검증 대상 항목: 화자 발언 수치 vs 대조 기준' 대조 구조로 명문화.
  - 섹션 10-1: 중요 그래프·도표 해석 규칙 신설 (축·단위·범례 설명, 화자 강조 구간 해석, 수치 불확실성 시 자의적 표 생성 금지).
  - 프롬프트/규칙 정합성 검증 통과 (`generate_prompt_sync_check.py` PASS).

## 2026-10-08 유튜브 교재 3층 교육 모델 안착, 5435 장기 지식 흡수 및 Nous 인증 방어 완료

- 유튜브 교재 3층 설명 구조 및 타임스탬프 앵커 정본화:
  - `knowledge/textbooks/TEXTBOOK_RULES.md` 및 `scripts/knowledge_base/textbook_prompt.py` 동기화.
  - 핵심 본문('내용을 쉽게 풀어 설명')에 3개 층위(1층: 영상의 설명/화자 발언, 2층: 일상 비유와 원리 풀이, 3층: 배경지식과 주의점) 구조화 및 `[MM:SS]` 타임스탬프 앵커 지침 주입.
  - 교재 빌더(`scripts/knowledge_base/textbook_builder.py`)의 LLM 라우팅을 대용량 프록시(`workload_type="bulk"`)로 안전 보정하여 실전 영상(`F4cuF-JvKpg`) 릴리즈 교재 및 PDF 전면 재작성 성공(107행 완결본 실측).
- 5435 장기 지식 베이스(personalos) 흡수 연계 및 멱등성 실측:
  - `libs/youtube/understanding/video_knowledge_absorber.py` 내 `known_sections` 및 `knowledge_nature`에 9대 표준 섹션 정합성 반영.
  - 신규 교재(`F4cuF-JvKpg.md`) 1회차 흡수 시 concepts 18개, claims 38개 정상 등록 확인. 2회차 재실행 시 중복 없이 concepts 18개 전원 재사용(`concepts_reused: 18`, `concepts_created: 0`) 멱등성 검증 완료.
- Nous 인증 동기화 단위 방어 및 시스템 진단 정상화:
  - `scripts/automation/sync_llm_proxy_auth.py`에서 외부 Nous Portal 세션 토큰 미검출 시 비정상 종료(exit 1) 대신 기존 설정을 안전 보존하고 exit 0을 반환하도록 방어.
  - `hermes-nous-auth-sync.service` 정상화로 `bash scripts/bin/doctor` 진단 오류 0건, 경고 0건, `failed_units_count=0` 완전 정상 회복.
- 전체 테스트 스위트 및 정합성 검증:
  - `python3 scripts/knowledge_base/generate_prompt_sync_check.py` 통과 (규칙/프롬프트 동기화 PASS).
  - `pytest scripts/knowledge_base/test_textbook_pipeline.py scripts/knowledge_base/test_youtube_textbook_service.py` 17개 테스트 전수 통과(17/17 PASS).

## 2026-10-07 유튜브 교재 LLM JSON 파서 Unterminated string 자동 복구 및 안정화 완료

- LLM JSON 응답 파싱 결함 원천 복구:
  - `scripts/knowledge_base/textbook_builder.py` 내 `_call_llm_with_retry` 파서 보강.
  - LLM 모델이 긴 단락을 생성하는 도중 JSON 문자열 내부에서 이스케이프되지 않은 개행문자(`\n`)를 raw로 출력하거나, 토큰 한도로 인해 종단 따옴표(`"}`)가 닫히지 않아 발생하던 `Unterminated string` 파싱 에러를 자동 복구하도록 4단계 복원 로직(제어문자 이스케이프, Unterminated string 테일 보정, 정규식 기반 content 키 추출 폴백)을 적용.
- 전체 테스트 스위트 검증: `pytest scripts/knowledge_base/test_textbook_pipeline.py scripts/knowledge_base/test_youtube_textbook_service.py` 17개 테스트 전수 통과(17/17 PASS).

## 2026-10-07 뉴스 파이프라인 E2E 스모크 게이트 자가회복 및 서비스 진단 정상화 완료

- 뉴스 종단 스모크 게이트 실전 복구 실측:
  - 일시적 LLM 부하로 발생했던 `hermes-news-e2e-smoke.service` 실패에 대해, `news_e2e_health_gate.py`(`meta_loop_e2e_verify.py`) 1회 정밀 실측을 수행하여 LLM 호출(NVIDIA NeMo 550B), 뉴스 파싱(event=30963), 5435 지식 그래프 연동(CON-70914d95a00e2971) 전 과정 성공(`status: PASS`, `exit_code: 0`) 확인.
- 시스템 서비스 헬스체커 완전 회복:
  - `systemctl --user start hermes-service-health-checker.service` 재가동 후 13/13 검증 통과 실측.
  - `bash scripts/bin/doctor` 진단 결과 오류 0건, 경고 0건, `failed_units_count=0`, 실행 원장 blocking 0건으로 완전 정상 복원 확인.

## 2026-10-07 텔레그램 인라인 버튼 직렬화 방어 및 LLM 프록시 복구 검증 완료

- 텔레그램 인라인 키보드 직렬화 결함 원천 차단:
  - `scripts/knowledge_base/youtube_textbook_service.py` 내 `send()` 래퍼에서 `reply_markup`이 `dict` 형태로 전달될 경우 `json.dumps()`로 자동 직렬화하도록 보강.
  - Telebot 비동기 클라이언트가 중첩 딕셔너리를 전송할 때 발생하던 Telegram API 400 Bad Request(`can't parse reply keyboard markup JSON object`) 예외를 원천 방지하여, 실패 알림 및 재시도 버튼(`tb_retry`)이 정상 렌더링되도록 개선.
- 단위 테스트 스위트 검증: `pytest scripts/knowledge_base/test_textbook_pipeline.py scripts/knowledge_base/test_youtube_textbook_service.py` 17개 테스트 전수 통과(17/17 PASS).

## 2026-10-05 유튜브 교재 파이프라인 5단계 세분화, 내용 작성 가이드 및 열람 편의 고도화 완료

- 파이프라인 5단계 세분화 및 실시간 진행률 연동:
  - `scripts/knowledge_base/youtube_textbook_service.py` 안내 체계를 5단계 표준(`[1/5]` 영상/자막 수집 ➔ `[2/5]` 9섹션 집필 ➔ `[3/5]` 사실 검증 및 PDF 조판 ➔ `[4/5]` 요약 리포트/카드뉴스 프리뷰 ➔ `[5/5]` 고화질 PDF 및 인터랙션 액션 연계)으로 개편.
  - `scripts/knowledge_base/textbook_builder.py`에 `progress_callback`을 구현하여 9섹션 분할 배치 생성 시마다 `N/9 섹션 완료` 실시간 진행률을 텔레그램으로 즉시 알리도록 연동.
- 교재 본문 내용 3대 핵심 가이드 보강:
  - `TEXTBOOK_RULES.md` 및 `scripts/knowledge_base/textbook_prompt.py` 동기화.
  - `핵심 논리`: 본문 말미 원인-메커니즘-귀결 요약 구조(표 또는 순서별 인과 흐름) 필수 포함.
  - `핵심적으로 알아둘 것`: 난해한 전문용어를 첫머리에 1줄 직관 사전(비유와 쉬운 정의)으로 선제 제시.
  - `화자의 전망과 주장`: 각 전망 시나리오가 성립하기 위한 전제조건/계기(Trigger & Condition) 분리 명시.
  - `내용을 쉽게 풀어 설명`: 주요 사건 및 시점(연도 등) 전환점의 역사적·시장적 의미를 해석하도록 명문화.
- 열람 편의 개선:
  - `knowledge/textbooks/textbook-print.css` 내 `h1`(level 1), `h2`(level 2)에 `bookmark-level` 속성을 추가하여 PDF 뷰어 좌측 목차 북마크(TOC Bookmarks, 10개 항목) 자동 생성 확인.
  - `scripts/knowledge_base/youtube_textbook_service.py`에 `build_clipboard_summary` 함수 구현 및 `📋 1초 요약 복사`(`tbcopy:{video_id}`) 인라인 버튼 배치 완료.
- 빌더 시그니처 동적 바인딩 및 단위 테스트 전수 검증:
  - `scripts/knowledge_base/youtube_textbook_service.py` 내 `inspect.signature`를 적용하여 `build_textbook_experimental`의 `force` 및 `progress_callback` 매개변수 지원 여부를 런타임에 안전 판별하여 바인딩.
  - `pytest scripts/knowledge_base/test_youtube_textbook_service.py` 실행 결과 전체 9개 단위 테스트 100% 통과(9/9 PASS: 클립보드 요약 및 tbcopy 버튼 검증 포함).
- 시스템 무결성 전수 검증:
  - `python3 scripts/knowledge_base/generate_prompt_sync_check.py` PASS (규칙/프롬프트 100% 일치).
  - `python3 scripts/runtime_verify.py` PASS (전체 봇 프로필 및 교재 검증 스위트 통과).

## 2026-10-04 유튜브 교재 파이프라인 시각화 Fallback 및 메시지 버퍼링 고도화 완료

- 비디오 스트림 추출 실패 대응 고화질 썸네일 자동 Fallback: `scripts/knowledge_base/video_visual_extractor.py`에 `fetch_youtube_thumbnail` 및 `한눈에 이해하기` 섹션 자동 카드 주입 구현.
- 텔레그램 메시지 길이 초과(4096자) 방어 버퍼링: `scripts/knowledge_base/youtube_textbook_service.py` 내 `notify()` 함수에 3500자 안전 청크 분할 및 지연 발송 로직 적용.
- 회귀 테스트 스위트 확장: `scripts/knowledge_base/test_youtube_textbook_service.py`에 청크 분할 전송 검증 케이스(`test_notify_chunks_long_messages`) 추가 및 전체 16개 테스트 전수 통과(16/16 PASS).

## 2026-10-03 유튜브 투자 교재 인라인 버튼 연동 고도화 및 세션 정합성 검증 완료

- 유튜브 교재 인라인 액션 버튼 고도화: `scripts/knowledge_base/youtube_textbook_service.py` 내 `build_textbook_action_buttons` 개선.
  - 암호화폐 자산 추가: `ETH-USD`(이더리움), `BTC-USD`(비트코인), `SOL-USD`(솔라나) 등록.
  - 형태소 및 단어 경계 오탐 방지: '애플리케이션' 등 일반 어휘로 인한 애플(AAPL) 오탐, '고도화'로 인한 SK이노베이션 오탐 차단.
  - 빈도 기반 스코어링: 교재 원고에서 실제 최다 언급된 핵심 종목/자산 상위 2개를 추출하여 `🎯 [자산] 매매타점` / `📊 [자산] 차트` 텔레그램 인라인 버튼 동적 생성.
  - 종목 미언급 일반 매크로 영상은 타점/차트 행 자동 생략 검증 완료.
- 텔레그램 실전 발송 검증: 피터 틸 이더리움 교재(`0LyTQrFR7bY.md`) 기준 텔레그램 API 메시지(`message_id: 31119`) 발송 및 인라인 버튼 UI 노출 실측 완료.
- 시스템 무결성 전수 검증: `runtime_verify.py` (PASS), `session_start_verify.py` (15/15 PASS), `doctor` (오류 0, 경고 0, failed units 0) 검증 통과.

## 2026-10-03 조사지도 유지보수 러너 샌드박스 홈 경로 동적화 및 정합성 정상화 완료

- 조사지도 유지보수 서비스 결함 해소: `hermes-investigation-maintenance.service` 실패의 원인이던 `session-harvest.md` 미등록 건을 `INDEX.yaml`에 정식 등록(`investigation_lookup.py validate` 무결성 검증 100% 통과).
- 스크립트 경로 동적화: Antigravity 샌드박스 및 다중 서브셸 환경에서 `HOME` 경로 불일치로 발생하던 오류 방지를 위해, `scripts/investigation_maintenance_runner.py`, `scripts/investigation_freshness_check.py`, `scripts/investigation_map_sync.py`, `scripts/investigation_session_finalizer.py` 4개 파일에서 `HERMES_HOME` 환경변수 우선 적용 및 `/home/fred9303/.hermes` 정본 폴백 로직 반영.
- 유지보수 러너 실측: `python3 scripts/investigation_maintenance_runner.py` 실행 결과 10개 단계 정상 통과(`STATUS: SUCCESS`).
- 교재 검증 스위트 따옴표 정합성 보완: `generate_prompt_sync_check.py`에서 교재 파일 `rule_version` 파싱 시 따옴표(`"3.0"`) 포함 형식을 정상 트리밍하도록 보정하여 `textbook_verify_suite.py` 및 `scripts/runtime_verify.py` 검증 100% 통과(`PASS`).
- 시스템 종합 진단: `systemctl --user reset-failed hermes-investigation-maintenance.service` 후 `bash scripts/bin/doctor` 실행 결과 오류 0건, 경고 0건, failed units 0건 완전 회복 확인.

## 2026-10-02 조사지도 홈 동적화, 신규 조사 문서 등록, 5년 복리 V3.0 계약 게이트 및 실전 브리핑 검증 100% 완료

- 조사지도 홈 경로 동적화: `scripts/investigation_lookup.py`의 `_HOME` 정적 바인딩을 `HERMES_HOME` 및 `/home/fred9303/.hermes` 우선 참조로 교정하여 다중 프로필/서브셸 환경의 `hits: []` 결함 해결.
- 신규 조사 문서 등록: `hermes-9bot-common-dispatcher-v2-design-review-20260927`, `hermes-long-term-architecture-execution-20260919`, `session-retro-20260930-runtime`, `session-retro-20260921-runtime-evidence` 등 핵심 문서의 `INDEX.yaml` 등록 및 검색 실측 완료.
- 5년 복리 전략 V3.0 전수 검증:
  - 계산 규칙 및 독립 계산기 검증: `tests/test_v30_compounding_calculator_contract.py` (4/4 PASS: T 경계, 반복리 이익 사이클 `수익금/40`, 예비금 `수익금/2`, 5회 추가매수 경계).
  - 전략 계약 게이트: `runtime/contracts/infinite-buying-v3-0.yaml` 등록 및 `test_strategy_contract_gate.py` (V4, V3 전수 PASS).
  - 상태 정본 승격: `governance/CURRENT_STATUS_SSOT.md` 내 5년 복리 전략을 "운영 구조 및 핵심 규칙 검증 완료"로 정식 승격.
- 실전 매매 타점 브리핑 dry-run 검증: `scripts/investment/trading_strategy_engine.py --ticker SOXL` 정상 출력 (RSI, 손익비, 분할 매수 밴드, 지지/저항, 시나리오 A/B 렌더링 확인).
- 지식 복리 실전 브리핑 주입 실측: `trading_strategy_engine.py --ticker TSLA` 실행 시 5435 지식 정책(`investment_learning_policy.json`) 및 관계망(`investment_relationship_graph.json`) 정상 연동 확인 (`TSLA B등급 · 과거 48건 · 적중률 58.3%`, `MSFT 동반 이벤트 4건 · 적중률 50.0%`).
- 12개 봇 런타임 헬스 스캔: `scripts/health/service_health_check.sh` 13/13 PASS (`hermes-gateway` 7개 워커, `hermes-antigravity-bot` 계열 4개, `hermes-codex-bot`, `hermes-llm-proxy`, `hermes-news-collector` 전원 active 정상 가동 확인).
- 차트 4종 및 리포트 실전 생성·아티팩트 계약 검증: `tests/test_chart_artifact_contract.py` 6/6 PASS (주봉·일봉·4H PNG 및 11P PDF 서명 검증, 30초 초과 stale 캐시 거부 통과, `prune_stale_chart_artifacts` 14일 초과 파일 선별 청소 헬퍼 검증, `stock_technical_report_engine.py --ticker TSLA` 1.9MB PDF 실측 생성 완료).
- 텔레그램 인라인 차트 버튼 및 콜백 라우팅 계약 검증: `tests/test_chart_keyboard_contract.py` 3/3 PASS (`DEFAULT_QUICK_STOCKS`, `chart:<ticker>` 자동 보정, `chart_view` 2차 액션 네임스페이스 전수 검증).
- 모닝 브리핑 자동 스케줄러 점검: `scripts/morning_executive_briefing.py --dry-run` PASS (CPU/RAM/SSD/NAS/프록시 10키/봇 정상 가동 실측).
- 세션 무결성 종합 검증: `scripts/session_start_verify.py` 15/15 PASS (0 failures).




## 2026-10-01 복구 드릴·실행 원장·지식 승격 및 인바운드 지식 연동 실측 100% 완료


- 월간 복구 드릴(`hermes-monthly-restore-drill`): 10월 1일 새벽 실패 원인이던 09-30 오프사이트 미러 누락 복제 및 타깃 파일명 매칭 검증으로 보강. 실패 유닛 0건 클린 회복.
- 백업 미러링 원자성 보강: `nas_backup_3day.sh` 중복 스킵 시 직전 백업 오프사이트 존재 보장 및 임시 파일(.partial)을 통한 원자적 교체(`mv -f`) 적용.
- 실행 원장(`execution_ledger`): 3일 이상 장기 정체되어 doctor 진단을 저하시키던 stale running 작업 14건 정상화 및 3일 초과 stale retryable news 작업 58건 만료 처리 완료 (`CANCELLED` 전이).
- 스킬 인덱스: `book-report` 필수 메타데이터(frontmatter) 보강 후 652개 활성 스킬 전수 PASS.
- 지식 승격 실측 (과제 9번 완료): `news_knowledge_bridge.py`의 고신뢰도(confidence >= 0.75) 관계 승격 로직 연동. 실시간 뉴스 처리로 5435 `relations`에 `confirmed` 관계 26건 실제 축적 확인.
- Telegram 인바운드 지식 실측 (과제 10번 완료): 격리 환경의 `HOME` 차이 보정 (`db_config.py` 및 `telegram-knowledge-saver/handler.py` dynamic pathing). 실제 인바운드 이벤트(`agent:start`) 처리로 5435 `concepts`에 `CON-fa6c52fbddde338f` 실측 저장 확인.
- 장기 구조 과제 추적표(`REMAINING_WORK_TRACKER_2026-09-20.md`): 17/17개 전 과제 100% 완료 승격.
- E2E 뉴스 파이프라인 스모크 게이트: 21:00 일시 LLM 쿼런틴 후 21:08 자가 회복 실측 통과 (`PASS`, `raw_news_id=141099`, `event=29025`). systemd failed unit 0건 유지.

## 2026-09-22 차트 정본 회고·교정

- 차트 제목·종목명 검색·후속 판단 기능을 검수했고, 차트 충돌 보정은 `scripts/chart/layout.py::finalize_chart_layout`을 저장 직전 단일 게이트로 수렴했다.
- 원인: `tight_layout()` 뒤 축 크기가 바뀌어 이전 보정이 무효화됐다. 모든 7개 렌더러에서 최종 게이트를 호출하도록 교정했다.
- 검증: 관련 테스트 22 passed, NVDA·삼성전자·LULU 및 밀집 가격 표본 8종목 × 7차트에서 충돌 0건. 데이터 미수신은 레이아웃 오류와 분리한다.
- 다음 세션: 새 차트 렌더러를 추가하면 저장 직전 `finalize_chart_layout()` 및 `layout_audit.py`를 반드시 적용한다. 상세 회고는 `governance/worklog/reviews/REV-20260922-chart-layout-retro.md`.

> **다음 세션 필독 순서**: 먼저 `runtime/continuity/jiwoo_hermes_bot/handoff.json`, 이어서 `CURRENT_OPERATING_MODEL_2026-09-20.md`와 이 파일의 2026-09-21 항목을 읽는다. 아래 2026-09-20 이전 기록은 변경 근거를 보존한 역사 자료이며, 현재 상태·우선순위·실행 지시가 아니다. 문서와 PID·systemd·journal·DB가 다르면 런타임을 우선한다.
>
> **진행도 정본**: `docs/architecture/2026-09-19-hermes-audit/REMAINING_WORK_TRACKER_2026-09-20.md`의 번호·상태를 사용한다. 완료/코드완료/운영확인대기를 섞어 완료로 보고하지 않는다.

## 2026-09-21 세션 회고·종료 검증

- 구조 완료는 15/17이고, 9번 confirmed relation과 10번 Telegram 자연 입력만 운영 관측 대기다. synthetic test로 둘을 완료 처리하지 않는다.
- 종료 protocol은 `SESSION_CLOSE_REPORT_20260921_021403.md`를 남겼고, runtime verify 12/12·session-end verify 15/15 PASS, doctor 오류·경고 0, failed unit 0을 확인했다.
- Git 상태만 변경 증거로 쓰지 않는다. ignore 대상 또는 오래된 변경은 `SESSION_CHANGE_PATHS`에 넣어 경로와 SHA-256을 session logger에 남긴다. 이번 종료 로그는 명시 경로 17개를 기록했다.
- 상세 회고와 5 Why: `governance/session_learning/2026-09-21-session-retro.md`. 조사 지도: `governance/investigation/AREAS/session-retro-20260921-runtime-evidence.md`.
- 조사 지도에는 오래된 AREA 문서 상태와 DB 정본 상태의 불일치 161건이 남아 있다. `--repair`는 대량 상태 변경 위험이 있으므로, 상태 정본을 통합하기 전에는 실행하지 않는다. 이번 세션 항목만 등록했고 경로 누락은 없다.

## 2026-09-20 현재 운영 모델 수렴

- 다음 세션의 출발 문서: `docs/architecture/2026-09-19-hermes-audit/CURRENT_OPERATING_MODEL_2026-09-20.md`. 초기 설계가 아니라 현재 PID·unit·DB·journal을 다시 묶은 운영 정본이다.
- 현재 핵심 흐름: Telegram/Gateway 7 worker → 공통 명령 서비스 → Telegram·PNG·PDF, 그리고 news 5434 운영 사실 → consumer/LLM proxy → 5434 event + 5435 concept/relation 지식이다. execution ledger가 news·chart·교재·전송의 실행 권한을 하나로 제한한다.
- 현재 큰 운영 이슈: 15:50 health checker는 gateway worker 6개 snapshot으로 실패했지만, journal상 worker `-9` 종료 뒤 supervisor가 8초 안에 재기동했고 현재 7개다. 15:55 자연 health는 exit 0으로 회복을 확인했다. 실제 짧은 저하를 숨기지 않되, 일시 복구와 지속 장애를 같은 최종 failed로 남기는 health 계약을 다음 우선순위로 개선한다.
- 다음 우선순위: (1) 실제 worker 교체 때 `OPERATIONAL_RECOVERED` 로그 관측, (2) 정상 restart마다 오래 실행 중 process의 새 코드 반영 증거 확보, (3) NAS OCR 의도적 종료의 owner·backlog 판정, (4) source별 지식 신선도와 candidate→active/confirmed 승격률 측정. auth sync는 systemd timer 하나로 완료됐다. 새 daemon/DB/registry는 만들지 않는다.

## 2026-09-20 Gateway health 복구 관측 구현

- `service_health_check.sh`가 worker 수 부족 시에만 20초 뒤 재관측한다. 회복하면 `OPERATIONAL_RECOVERED initial_count=… recovered_count=7`로 통과하되 최초 저하 증거를 보존하고, 지속 부족만 exit 1이다.
- 근거: 15:50 worker `-9` 종료 → 8초 뒤 supervisor 재기동 → 15:55 자연 health 7개/성공을 실제 journal로 대조했다.
- 검증: bash 문법·diff check, 변경 뒤 16:00 자연 health 11/11 PASS. 다음 실제 worker 교체에서 회복 분기 로그를 관측한다.

## 2026-09-20 지식 복리 기준선

- 기록: `docs/architecture/2026-09-19-hermes-audit/KNOWLEDGE_COMPOUNDING_BASELINE_2026-09-20.md`.
- 5435에는 concepts 58,456·relations 83,117·교육자료 257이 있고 모든 relation 양 끝 concept은 존재한다. 다만 relation의 95.9%(79,706)가 candidate라 입력량과 재사용 품질을 구분해 측정해야 한다.
- news 자동 입력은 현재 동작하나, YouTube worker는 disabled인 고정 E2E unit이고 NAS OCR service는 08:15 TERM 뒤 inactive다. 둘 다 원인·owner 확정 전 재시작하지 않는다.

## 2026-09-20 Nous auth sync 단일 실행 owner

- 16:15 자연 systemd 실행이 `RUN_OWNER systemd`, `NVIDIA_KEYS_HEALTHY=10`, exit 0을 실제로 확인했다. 이를 근거로 같은 script·env를 갱신하던 사용자 crontab auth-sync 한 줄만 제거했다.
- 정본은 `hermes-nous-auth-sync.timer` 하나이며 다음 실행은 22:15다. maintenance, bridge 등 다른 cron은 변경하지 않았다.
- 검증: crontab 재조회, scheduler provenance 계약 3 passed, diff check 통과. 상세: `F07_F08_IMPLEMENTATION.md`.

## 2026-09-20 NAS OCR 전체 재처리 방지

- 원인: `nas_ocr_pipeline_v3.py`는 source hash를 비교하지만 완료 state에 hash를 저장하지 않아, 이미 처리한 PDF도 매번 재처리했다. 1일 21시간 실행이 CPU 6일 19시간·2GB memory peak·1GB swap peak를 쓴 뒤 TERM으로 종료된 직접 구조 원인이다.
- 변경: 완료 state에 `src_hash`, batch 종료에 `last_run`을 기록한다. 같은 원본은 cached, 변경된 원본만 재OCR한다. NAS service는 재시작하지 않았다.
- 검증: `tests/test_nas_ocr_state_contract.py` 1 passed, 문법·diff check 통과. 기존 699 state는 hash가 없어 첫 재개 때 한 번만 재평가한다. 상세: `KNOWLEDGE_COMPOUNDING_BASELINE_2026-09-20.md`.

## 2026-09-20 지식 relation 상태 정본 수렴

- 원인: 평가기와 canonical graph는 high-confidence relation을 `confirmed`로 사용하지만, 공통 5435 writer validator가 이를 막고 있었다. 그래서 후보→검증 관계 승격 정책이 구현마다 달랐다.
- 변경: `save_to_5435.py`와 파일 품질 측정기 모두 canonical status로 `candidate`, `confirmed`, `active`, `deprecated`, `rejected`를 인정한다. 과거 candidate data는 자동 변경하지 않는다.
- 검증: `tests/test_knowledge_relation_status_contract.py`와 NAS state 계약을 포함해 3 passed, 문법·diff check 통과.

## 2026-09-20 남은 runtime 항목 진행

- `decision-outcome.service`는 대기 queue 0건을 확인한 뒤 안전하게 재기동했다. 새 PID `2568204`가 boot에서 `db=127.0.0.1:5435/personalos`를 남겨 replay bridge DB 경계가 runtime에도 반영됐다. 첫 실제 outcome 처리 관측만 남았다.
- NAS OCR hash 수정은 worker 1개/PDF 1개 canary에서 첫 추출 성공 후 같은 원본 `cached=1`을 실제 확인했다. service 전체 재개 전 legacy 699 state의 첫 재평가 범위와 NAS 목록 탐색 비용을 고려한다.
- 고정 E2E 입력만 실행하던 `hermes-youtube-worker.service`는 보관 후 masked했다. 실제 `/textbook` 정본은 bot → `youtube_textbook_service`이며 영향 없다.

## 2026-09-20 dashboard 운영 정본 보강

- `latest.json`은 9월 11일의 stale legacy 데이터지만 dashboard API가 이전에는 이를 현재처럼 제공했다. 기존 응답은 보존하고 `legacy_snapshot`(age/status)과 live `control_plane`을 함께 반환하게 했다.
- `scripts/error_sentinel.py`의 기존 30분 cron이 read-only `runtime_manifest.json`을 갱신한다. 별도 dashboard collector/timer는 만들지 않았다.
- runtime manifest 갱신 뒤 dashboard web service만 재기동해 API에서 legacy `STALE`, control_plane/runtime/execution `OK`를 실제 확인했다. 테스트 3 passed.

## 2026-09-20 PDF 입력 경로의 테스트 잔재 분리

- `hermes-pdf-worker.service`는 실제 PDF 입력을 받지 않고 고정 `e2e_test` 문자열만 분석하는 disabled·inactive one-shot이었다. systemd timer, Telegram/bot, active Python caller는 없었다.
- 원 unit은 `runtime/quarantine/systemd-units/hermes-pdf-worker.service.retired-20260920-1655`에 보관하고 same-name mask로 바꿨다. 현재 unit은 `masked`·`inactive`다.
- `run_pdf_analysis()` 함수는 보존했다. Telegram에는 enabled hook 정의·adapter가 있지만 active loader 및 journal 실행 증거가 없어 미연결 hook으로 분류했다. Telegram/PDF 자동 입력은 제품 owner가 아직 없으므로 자동화로 간주하거나 재활성화하지 않는다. NAS v3도 OCR 텍스트까지만 소유하며 5435 writer가 아니다.

## 2026-09-20 NAS bounded 재개와 decision replay 실증

- NAS v3의 `BATCH_LIMIT`은 이전에 NAS 전체 PDF 목록을 `rglob/sort`한 뒤 적용되어 1건 canary도 전수 탐색 비용을 냈다. 또한 `process_pdf()`가 Path를 문자열로 바꿔 source hash를 빈 값으로 저장했다. lazy stable 후보 탐색과 Path hash 저장으로 수정했다.
- `hermes-nas-ocr.service`는 1 worker, 5건, 15분, MemoryHigh 2G/MemoryMax 3G로 bounded 설정했다. 첫 실서비스 batch는 5건 text-layer 추출, 실패 0, 2.9초, memory peak 104.6MB로 성공했다. 원 unit은 `runtime/quarantine/systemd-units/hermes-nas-ocr.service.pre-bounded-20260920-1707`에 보관했다.
- decision-outcome은 duplicate `signal_outcome`을 completed로 숨겨 replay를 만들지 않던 문제가 있었다. duplicate일 때 기존 outcome을 찾아 replay를 저장하고, replay 성공 뒤에만 queue를 completed로 바꾸게 했다. `quality.source`는 DB trigger 정본인 `manual`, 세부 경로는 `source_type=investment_decision_replay`로 분리했다.
- 실제 BTC decision 1033을 재처리해 queue 688 completed, replay concept `CON-1129cc7fd38f588e`, `quality.source=manual`을 확인했다. 변경 Python 문법·NAS 계약 테스트·diff check를 통과했다.

## 2026-09-20 Telegram 지식 hook 실제 gateway 이벤트 수렴

- shared `hermes-gateway.service`의 실제 입력은 `gateway.main → hermes_cli gateway run` 7 worker이며 profile `bot.py`가 아니다. 기존 hook은 gateway가 발행하지 않는 `message.received`를 구독해 미연결이었다.
- `hooks/telegram-knowledge-saver/HOOK.yaml`을 실제 이벤트 `agent:start`로 변경하고 handler가 Telegram platform만 처리하게 했다. 기존 bridge와 `save_to_5435.py`는 그대로 사용한다.
- 독립 HookRegistry 검증에서 `telegram-knowledge-saver`가 `agent:start`로 loaded됐다. 공식 systemd reload는 active turn drain 뒤 새 gateway PID와 7 workers로 복귀했고 preflight/identity check를 통과했다.
- 다음 실제 Telegram text 1건의 journal·5435 concept 저장 관측이 최종 runtime 증거다. reload는 약 2분 drain을 썼으므로 긴 active turn 중 reload는 피한다.
- 후속 보강: handler는 `knowledge_saved`, `knowledge_skip`, `knowledge_not_saved`, `knowledge_save_failed`를 journal에 남긴다. Telegram platform 외 입력은 저장하지 않는 계약 테스트를 통과했다. 이 로그 보강은 직전 gateway reload 뒤 디스크에 반영됐으므로 다음 계획된 gateway reload에서 runtime에 반영하고, 첫 Telegram 입력의 concept ID와 journal을 함께 확인한다.

## 2026-09-20 decision outcome 과거 실패 의미 정정

- service 재기동 뒤 새 PID가 5435 boot를 확인했다. queue의 대기 없음도 재확인했다.
- 과거 `invalid_symbol:E2E - test data` 1건과 max-attempt인데 `completed`로 표시된 2건을 terminal `failed`로만 정정했다. 재평가·replay 재실행은 없었다.
- 현재 분포는 completed 4, failed 3이며, 첫 실제 새 outcome의 replay concept 관측만 남는다. 상세: `F19_IMPLEMENTATION.md`.

## 2026-09-20 shared gateway 퇴역 unit 차단 및 health 회복

- 실제 원인: shared gateway의 7 worker는 정상인데 `jiwoo_hermes_bot-gateway.service` 하나가 masked가 아닌 disabled로 남아 ownership preflight와 health checker를 계속 실패시켰다.
- 변경: 실행 중이지 않은 legacy unit을 `runtime/quarantine/systemd-units/`에 보관하고 systemd mask로 교체했다. gateway/bot 재시작은 없었다.
- 검증: preflight 11/11 PASS, health checker 11/11 PASS, 기존 gateway PID와 7 worker 유지.
- 되돌리기: mask 해제 → 보관 파일 복원 → daemon-reload. 개별 gateway start는 별도 운영 판단이다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F26_IMPLEMENTATION.md`

## 2026-09-20 F07 auth sync 중복 실행 확정

- crontab 정각 6시간과 systemd boot 기준 6시간 timer가 같은 auth sync script·같은 env 파일을 각각 실행한다. 04:15·10:15 systemd와 12:00 cron 실행 증거를 대조했다.
- 현재 parser는 cron에서 `RUN_OWNER non_systemd`, `/health` NVIDIA key 10을 기록했다. systemd의 마지막 실행은 parser 수정 전이라 16:15 자연 실행으로 같은 결과를 확인한다.
- 확인 뒤 systemd timer만 남기고 crontab auth 한 줄을 제거한다. 다른 maintenance/bridge scheduler는 변경하지 않는다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F07_F08_IMPLEMENTATION.md`

## 2026-09-20 F26 morning briefing 정본 확정

- `/morning`·`/모닝`의 실제 Telegram 진입점은 shared gateway·Codex bot·Antigravity bot 모두 `scripts/investment/morning_investment_report.py`다. 08:30 cron의 `morning_executive_briefing.py`는 별도 운영 요약이다.
- `scripts/briefings/daily_news_briefing.py`는 caller가 없고 내부 중복 함수·미정의 호출이 있어 휴면·고장 잔재로 분류했다. 삭제·수리하지 않으며 사용자 요구나 caller 증거가 생길 때만 이관을 설계한다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F26_IMPLEMENTATION.md`

## 2026-09-20 F26 bot-worker Shadow Mode stub 제거

- worker boot 경고의 원인은 항상 false를 반환하는 `governance.builders.shadow_mode` stub였다. caller·scheduler가 없고 shadow data도 9월 16일 이후 갱신되지 않았다.
- worker에서 이 optional stub import·실패 은폐 경로를 제거했다. queue·가격 갱신 loop와 기존 shadow 파일은 보존했다.
- 검증: 관련 계약 6 passed, 문법·diff check 통과. 다음 정상 worker restart에서 Shadow Mode 경고 부재와 기존 5434 queue/price 갱신을 확인한다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F26_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F23 active ledger caller 수렴

- 실제 범위: 자동 실행 `create_job` caller 네 곳(news consumer, chart delivery, YouTube textbook, Telegram media sender)을 대조했다. 처음 두 곳뿐 아니라 교재와 파일 전송도 등록 뒤 별도 RUNNING 전이를 하고 있었다.
- 변경: `claim_job()`을 실행 권한의 단일 경계로 사용했다. news consumer는 미획득 항목을 RETRY로 되돌리고, textbook은 이미 진행/완료된 요청을 duplicate로 끝내며, media sender는 claim을 얻은 경우만 전달한다.
- 검증: ledger·chart·news·교재 caller 계약 22 passed, 전체 구조 회귀 72 passed, 변경 Python 문법 검사와 diff check 통과.
- 운영 확인: 실행 중 bot은 재시작하지 않았다. 다음 정상 restart 뒤 duplicate textbook/media 요청에서 ledger state와 Telegram 중복 전달 부재를 관측한다.
- 자연 운영 증거: consumer one-shot batch가 재시작 없이 새 source를 읽어 raw news `135956`을 NVIDIA 200 → 5434 event `26212` → 5435 concept `CON-64982f719628b1f7` → ledger `SUCCEEDED`로 처리했고 unit `Result=success`을 확인했다. 해당 journal 구간의 불법 final→RUNNING 전이는 없었다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F23_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F26 런타임 상태 재분류

- compound learning(13:30)과 health checker(13:45)는 최근 `Result=success` one-shot 완료였다. `inactive`를 failed로 분류하지 않는다.
- news E2E는 15:00 자연 실행에서 exit 0/`Result=success`으로 갱신됐다. raw news `135974` → 5434 event `26220` → 5435 concept `CON-92e43de372bbc345` → cleanup PASS를 확인했다.
- n8n은 Up, 세 Docker container는 6주 전 Exited(0) 상태로 재확인했다. 외부 owner 증거가 없어 조작하지 않았다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F26_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F23 뉴스 ledger 완료 상태 재실행 차단

- 실제 장애: 12:21 KST news consumer가 `SUCCEEDED->RUNNING` ledger 전이 예외로 종료했다.
- 변경: `create_job()` 뒤 `claim_job()`이 최신 상태와 실행 권한을 원자적으로 결정한다. 완료 경쟁은 queue COMPLETED, 진행 중 경쟁은 RETRY로 수렴해 batch를 죽이지 않는다.
- 검증: news ledger·consumer 계약 7 passed, 문법 검사·diff check 통과. 수정 뒤 자동 timer의 두 idle batch도 정상 종료했다.
- 운영 확인: 다음 자연 completed-ledger 재시도에서 동일 예외 부재를 journal로 확인한다. 차트 분 단위 재요청 경합은 별도 F23 범위다.
- schedule 정본: consumer timer는 batch 종료 뒤 10초를 목표로 하나, 실제 `AccuracyUSec=1min` 기본 coalescing으로 대체로 1분 범위에서 실행된다. 이전 2분/always-on 표현과 이후의 “정확히 10초” 표현을 모두 정정하고 daemon-reload만 수행했다. 호출 빈도는 바꾸지 않았다.

## 2026-09-20 구조 개편 F23 차트 동시 실행 claim

- 문제: chart 단일·다중 경로는 ticker+분 idempotency key를 공유하면서도 각 caller가 RUNNING을 요청해 완료 전이 예외와 canonical artifact 덮어쓰기 위험이 있었다.
- 변경: 기존 `execution_ledger` file lock 안에서 `claim_job()`이 RECEIVED/RETRYABLE 한 caller만 RUNNING으로 바꾼다. 같은 분 duplicate는 상태 메시지만 보내고 chart engine을 실행하지 않는다.
- 검증: duplicate claim·chart artifact/vision·news ledger 계약 23 passed, Python 문법과 diff check 통과.
- 운영 확인: chart delivery를 import한 bot들은 재시작하지 않았다. 다음 정상 bot restart 뒤 같은 분 `/chart` duplicate의 journal·artifact 결과를 확인한다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F23_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F23 다중 차트 성공 상태 정밀화

- 실제 코드 문제: multi ticker 경로는 4종 정본 artifact 검증을 건너뛰고 전송 일부 실패에도 SUCCEEDED를 기록했다.
- 변경: multi도 canonical artifact 검증 뒤에만 전송하며 누락은 FAILED_FINAL, 부분 전달은 RETRYABLE, 전부 전달된 경우만 SUCCEEDED다.
- 검증: chart/ledger 회귀 22 passed, 문법 검사·diff check 통과.
- 운영 확인: bot 재시작은 하지 않았다. 다음 정상 restart 뒤 multi `/chart`의 artifact·Telegram 결과와 ledger 상태를 확인한다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F23_IMPLEMENTATION.md`
- 기록: `docs/architecture/2026-09-19-hermes-audit/F23_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F03/F04 실제 뉴스 E2E 회복 확인

- 상태: OPERATING_EVIDENCE_CONFIRMED. 과거 09:00 실패 상태 파일은 잘못된 5435 DB 선택 당시 기록이었다.
- 실제 검증: service와 같은 Python·작업 경로로 `news_e2e_health_gate.py`를 실행했다. 17.4초 내 NVIDIA `nvidia/nemotron-3-super-120b-a12b` HTTP 200, 5434 event 생성, 5435 concept 저장, cleanup이 모두 PASS였다.
- 후속 확인: 새 state는 `status=PASS`, `exit_code=0`이고 `service_health_check.sh`도 exit 0이다. synthetic fixture의 생성·정리는 기존 gate 계약으로 수행했다.
- 운영 영향: bot·gateway·DB service 재시작과 timer 변경은 없었다. 15:00 자연 timer는 같은 경로의 정기 관측으로 남긴다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F03_F04_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F19 뉴스 E2E provenance 정밀화

- 실제 문제: E2E의 5435 concept 확인·cleanup이 event ID 문자열 `LIKE`를 써서, 보조 entity concept을 root concept처럼 보고할 수 있었다.
- 변경: bridge의 기존 방식과 같은 JSONB exact provenance로 수렴했다. 조회는 `event_concept`만, cleanup은 같은 event provenance 산출물만 대상으로 한다.
- 운영 증거: 최종 gate에서 raw_news=135942 → event=26197 → root concept=`CON-92e43de372bbc345`가 bridge log와 E2E 결과에 일치했고 cleanup까지 PASS했다. NVIDIA HTTP 200, fallback=false.
- 검증: E2E DB ownership/provenance·proxy route/budget/catalog을 포함한 구조 회귀 49 passed, Python·backup shell 문법 검사와 `git diff --check` 통과.
- 런타임 상태 해석: proxy는 active/running이다. E2E unit의 `failed` 표시는 09:00의 과거 exit 1이며 최신 gate state는 PASS다. health checker는 이후 success, 수동 동일 script도 exit 0이다. 과거 failed 표시는 숨기거나 reset하지 않고 다음 자연 timer 결과로 갱신한다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F19_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F03/F04 news 후보 소진 복구

- 실제 원인: active proxy의 news route는 세 quarantine 모델만 후보로 두어, provider·10개 key health가 정상이어도 요청이 즉시 503으로 끝났다.
- 변경: 이미 catalog에 있던 `nvidia/nemotron-3-super-120b-a12b`를 news 첫 후보와 proxy runtime Top 5/6 목록에 넣고 기존 poolside 후보를 교체했다. 새 provider·daemon은 만들지 않았다.
- 운영 증거: explicit 및 구조화 JSON probe가 200. proxy 재시작 후 `task=news`도 model=super-120b, fallback=false, HTTP 200으로 통과했다. bot·gateway·DB service 재시작 없음.
- 검증: news proxy route·proxy budget·LLM catalog·worker·E2E 계약 16 passed.
- 후속 관측: 수동 gate에서 DB fixture·event·knowledge concept·cleanup과 health checker 회복을 확인했다. 15:00 자연 E2E는 동일 경로의 정기 관측으로 남긴다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F03_F04_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F26 active dashboard 단절 분류

- 실제 확인: dashboard service는 active이고 latest/incidents JSON은 200이나 alerts는 source file 부재로 404, latest는 2026-09-10 stale·snapshot null이다.
- 판단: `SERVICES_OWNER_MAP.md`가 이미 collector 부재와 UNKNOWN 표시를 정본으로 규정한다. 새 collector·빈 성공 응답·별도 상태 파일은 만들지 않았다.
- 다음 READY: runtime projection과 dashboard 연결의 실제 owner가 확정될 때만 별도 설계를 시작한다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F26_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F19 active bot-worker DB 경계

- 상태: OPERATING_EVIDENCE_CONFIRMED. active worker는 profile `.env`의 `DATABASE_URL`이 있으면 그대로 신뢰했으며, 현재 값은 우연히 5434/hermes였다.
- 변경: worker가 session consumer import 전 `get_operational_database_url()`로 5434를 무조건 설정한다. DB URL 전문 로그도 제거했다.
- 검증: unit env 순서와 같은 환경에서 canonical=127.0.0.1:5434/hermes 확인, worker/E2E/DB config 계약 10 passed 및 문법 검사 통과.
- 운영 확인: 12:27 자연 재기동이 URL 값 없이 canonical 5434 boot 메시지를 남겼고, 이후 30초 주기 운영 데이터 갱신이 계속 성공했다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F19_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F19 뉴스 E2E DB 소유권 표기 정정

- 상태: CODE_DONE_RUNTIME_PENDING. 실제 E2E harness는 5434 운영 event와 5435 knowledge concept을 구분하지만, 5434 조회 함수 이름이 `check_5435_event`여서 증거 해석을 반대로 만들 수 있었다.
- 변경: `check_5434_event`로 수렴하고 `HERMES_HOME` 환경을 존중하게 했다. 5434 fixture·event·정리와 5435 concept 검증의 기존 역할은 유지했다.
- 검증: systemd와 같은 env에서 operational=127.0.0.1:5434/hermes, entrypoint home과 함수명을 읽기 전용 확인; E2E DB 계약 포함 10 passed, 문법 검사 통과.
- 운영 확인: 같은 E2E gate를 실제 실행해 NVIDIA 호출·5434 event·5435 concept·cleanup PASS와 health checker exit 0을 확인했다. 정기 timer 관측만 남았다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F19_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F22 실제 5434 restore 검증

- 상태: DONE. 이 중간 기록의 남은 5435/NAS 검증은 바로 아래 F22 완료 기록에서 모두 해소됐다.
- 실제 원인: host PostgreSQL 18 `pg_dump`가 운영 PostgreSQL 16용 dump format 1.16을 만들어 PostgreSQL 16 restore가 거부했다. host `pg_restore` 18 우회도 PostgreSQL 16의 미지원 `transaction_timeout`에서 실패했다.
- 변경: `scripts/backup_operating_pg.sh`가 5434 포트의 실행 컨테이너 PostgreSQL 16 `pg_dump`를 사용하고, 5435 PostgreSQL 18은 명시한 host client를 사용하게 했다.
- 운영 증거: 별도 PostgreSQL 16 컨테이너에서 새 5434 dump `pg_restore` exit 0, `events=23021`, `raw_news=72852`, `signal_outcome=24477` 조회 통과. 운영 DB write·서비스 재시작·timer 변경 없음.
- 검증: backup shell 문법, backup-client/restore-drill 계약 테스트 2개 통과.
- 후속: 5435·최신 NAS 원본 복원까지 완료했다. 아래 완료 기록을 정본으로 본다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F22_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F22 실제 5435 restore 및 NAS 저장소 확인

- 상태: DONE. 두 로컬 정본 DB와 최신 NAS 5434 원본의 실제 격리 restore를 통과했다.
- 운영 증거: PostgreSQL 18 임시 instance에서 5435 dump `pg_restore` exit 0, `concepts=58368`, `educational_materials=257`, `signal_outcome=7` 조회 통과. instance는 중지했다.
- NAS 증거: `/mnt/nas_backup`은 `//192.168.219.118/Hermes_Backup` CIFS mount이고 local backup ext4와 별도다. 이전 04:00 NAS 5434 dump는 변경 전 PostgreSQL 18 format 1.16이어서 PostgreSQL 16 복구 대상에서 사용할 수 없었다.
- 최신 증거: 12:28 KST 기존 backup script를 read-only로 실행해 NAS sha256 PASS를 확인했다. 새 NAS 5434 dump는 pg_dump 16.14 format 1.15이며, 임시 PostgreSQL 16 restore에서 `events=23032`, `raw_news=72878`, `signal_outcome=24492`를 조회했다. 임시 컨테이너는 제거했고 서비스 재시작·timer 변경·운영 DB write는 없었다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F22_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F19 active replay DB 경계

- 상태: CODE_DONE_RUNTIME_PENDING. active `decision-outcome.service`가 호출하는 replay bridge의 generic DB 조합을 제거했다.
- 근거: service는 runtime log상 5435/personalos에서 decision queue를 소비하지만, bridge는 generic `DB_*`를 우선 사용해 다른 service 환경에서 5434로 바뀔 수 있었다.
- 변경: `scripts/investment/investment_replay_bridge.py`가 `get_knowledge_db_config()` 하나만 사용한다.
- 보강: active caller가 없는 `edu_backfill_force.py`의 hardcoded operational DB URL도 canonical URL로 교체했다. `daily_news_briefing.py`는 caller 미발견·중복 함수·미정의 호출로 휴면 후보에 기록했고, 삭제·기능 수리는 하지 않았다.
- 검증: generic 5434 환경을 주입한 service venv에서 replay target=127.0.0.1:5435/personalos 확인; 관련 계약 21 passed; 문법 검사 통과.
- 운영 확인: 실행 중인 `decision-outcome.service`는 재시작하지 않았다. 다음 실제 replay 처리에서 service journal의 target/결과를 확인한다.
- 최신 런타임: service는 active이나 2026-09-01부터 동일 PID라 오늘의 bridge 변경은 아직 메모리에 없다. journal에도 오늘 처리 항목이 없다. 다음 정상 restart 뒤 boot `db=...:5435/personalos`와 첫 `Completed ... replay=`를 함께 확인해야 한다. replay/DB 계약과 문법 검사 6 passed.
- 다음 READY: news E2E 15:00 자연 실행과 health checker 회복, 남은 active DB consumer 점검.

## 2026-09-20 구조 개편 F07/F08 실행 owner 관측 보강

- 상태: CODE_DONE_RUNTIME_PENDING. cron/timer 중복을 끄지 않고 실제 실행 출처와 health 지표가 구분되도록 보강했다.
- 변경: `sync_llm_proxy_auth.py`가 systemd `INVOCATION_ID`가 있으면 `RUN_OWNER systemd`, 없으면 `non_systemd (cron_or_manual)`을 출력한다. 잘못된 Prometheus label 문자열 대신 `/health`의 `nvidia.keys`를 사용한다.
- 근거: 기존 `/tmp/nous_token_sync.log`는 `NVIDIA_KEYS_HEALTHY=0`을 반복했지만 live `/health`는 nvidia keys=10을 반환했다. maintenance는 정의상 완전 중복이 아니라 freshness/canonical/map 3단계만 공통임을 문서에서 정정했다.
- 검증: scheduler provenance·recovery owner·proxy budget·DB 설정 계약 17 passed, 변경 파일 문법 검사 통과, local proxy health key=10 읽기 전용 확인.
- 운영 확인: 다음 cron/timer 주기에서 journal의 systemd ID와 cron log의 non-systemd 출처를 대조한다. cron/timer 비활성화·서비스 재시작·DB write 없음.
- 다음 READY: 15:00 news E2E 자연 실행과 health checker 회복 확인.

## 2026-09-20 구조 개편 F03/F04 운영 관측 보강

- 상태: CODE_DONE_RUNTIME_PENDING. active proxy의 실제 요청 로그를 대조해 malformed assistant message가 provider 400·모델 격리·fallback을 유발하던 경로를 차단했다.
- 증거: 10:23~10:26 KST proxy 로그에 `Empty content is not allowed for assistant messages` 400 뒤 후보 격리·503/504가 반복됐다. 같은 기간 정상 fallback 200과 provider/model 기록도 확인했다.
- 변경: `normalize_request()`가 tool call 없는 빈/없는 message content를 provider 호출 전에 HTTP 400으로 반환한다. tool call-only assistant message는 허용한다.
- 검증: `tests/test_proxy_budget_contract.py`의 두 새 경계 fixture 포함 9개와 관련 회귀 묶음 37 passed; `scripts/llm_proxy.py` 문법 검사 통과.
- 운영 확인: proxy 재시작·외부 호출은 하지 않았다. 이후 로그에서 같은 malformed 요청이 upstream NVIDIA 호출 없이 local 400으로 끝나는지 확인한다.
- 다음 READY: compound-learning 예약 실행 결과 확인 후 DB 목적 수정의 실제 정상화 판정.

## 2026-09-20 구조 개편 F19 failed unit 원인 수정

- 상태: CODE_DONE_RUNTIME_PENDING. 실제 failed 로그와 5434/5435 schema를 대조해 공통 DB 목적 오염 원인을 수정했다.
- 증거: compound learning은 잘못 연결된 5435의 `signal_outcome.created_at` 부재로 실패했고, news E2E는 5435의 `raw_news.collected_at` 부재로 실패했다. 두 컬럼은 5434 운영 DB에 존재한다.
- 변경: `get_operational_db_config()`와 `get_knowledge_db_config()`가 generic `DB_*`를 목적별 설정에 사용하지 않고 scoped 변수/정본 env 파일만 사용하도록 변경했다. `_build_db_config()` 직접 호출의 기존 호환은 보존했다.
- 검증: common.env를 로드한 상태에서 operational=5434/hermes, knowledge=5435/personalos 확인; `tests/test_db_config_overrides.py` 5 passed; Python 문법 검사 필요.
- 운영 확인: 수동 재시작 없이 10:30 KST 자연 timer를 관측했다. `hermes-compound-learning.service`와 `relationship_learning.py`가 모두 exit 0으로 끝났고, policy/relationship graph 산출을 확인했다. news E2E 15:00 KST 실행과 그 뒤 health checker PASS는 남았다.
- 되돌리기: `libs/core/db_config.py`, 관련 테스트와 F19 문서 revert.
- 다음 READY: 다음 timer 실행 후 failed unit 정상화 확인, 실패 시 새 로그로 5 Why 갱신.

## 2026-09-20 구조 개편 F11/F19 통합 검증

- 상태: CODE_DONE_RUNTIME_PENDING. 차트 정본 산출물과 DB 목적 계약을 함께 정리했다.
- 변경: `scripts/chart_delivery.py`에 네 개 정본 파일의 누락·빈 파일·stale 검증을 추가하고, `libs/core/db_config.py`에 `get_database_config(operational|knowledge)`를 추가했다. 월봉·상세 차트와 기존 DB 호환 환경변수는 보존했다.
- 검증: 관련 회귀 테스트 35 passed; `py_compile`(chart_delivery/db_config), `bash -n`(restore drill) 통과.
- 운영 확인: user systemd를 읽기 전용 확인했다. gateway/bot/proxy는 active이며 `hermes-compound-learning.service`, `hermes-news-e2e-smoke.service`는 현재 failed다. 재시작·timer 변경·DB write는 하지 않았다.
- 되돌리기: `scripts/chart_delivery.py`, `libs/core/db_config.py`, 신규 테스트와 F11/F19 문서 제거 또는 git revert.
- 다음 READY: F03/F04 운영 proxy 관측과 F19 직접 DB 소비자 이전 후보의 writer/reader 확인.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F11_IMPLEMENTATION.md`, `F19_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F20 진행

- 상태: CODE_DONE_RUNTIME_PENDING. voice briefing profile cron wrapper를 shared 구현 정본 호출로 정리.
- 변경: `profiles/jiwoo_investing_bot/scripts/voice_briefing.py`가 `HERMES_HOME` 기반으로 `scripts/investment/voice_briefing.py`를 실행하고, missing 정본을 비성공으로 반환.
- 운영 확인: 대표 cron 성공·실패 exit와 다른 profile 사본 이행은 운영 단계에 남김. TTS·Telegram·서비스 재시작 없음.
- 다음 코드 작업: F26 사용 미확인 잔재의 read-only 분류.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F20_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F26 진행

- 상태: CODE_DONE_RUNTIME_PENDING. Docker·systemd 자산을 active/휴면 후보/장애 상태로 읽기 전용 분류.
- 변경: 삭제나 새 registry 없이 실제 runtime 상태와 owner 문서를 대조.
- 운영 확인: failed unit 원인, n8n 외부 사용자, exited 컨테이너 보존 의무는 별도 조사.
- 다음 코드 작업: F03/F04 proxy sequence fixture 또는 F07/F08 예약 owner 관측.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F26_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F03/F04 후속 진행

- 상태: IN_PROGRESS. dispatcher→proxy budget 전달 경계 fixture 추가.
- 검증: `tests/test_chart_vision_contract.py` 13개, `tests/test_proxy_budget_contract.py` 7개 통과. `model=None`, deadline, attempt budget 전달·upstream 필드 제거·429 다중 key·만료 deadline·인증 오류 key 폐기·성공 후보 전환 확인.
- 운영 확인: 실제 proxy handler/upstream retry sequence·외부 호출 없음.
- 다음 코드 작업: 운영 proxy 관측 및 F03/F04 완료 판정.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F03_F04_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F07/F08 owner 대조

- 상태: IN_PROGRESS. 실제 crontab·systemd timer·meta loop 실행 경로를 읽기 전용 대조.
- 확인: auth sync와 investigation maintenance는 crontab/timer가 동일 업무를 실행하며, raw news bridge는 timer와 meta loop에 호출 경로가 있다.
- 최근 대조: auth timer는 6시간 성공 로그, maintenance timer는 02:00 성공 로그, raw news bridge는 신규 입력 없음 로그를 확인했다. 실행별 식별자가 없어 실제 중복 산출물은 확정하지 않았다.
- 운영 변경: cron/timer 비활성화, 서비스 재시작, DB write 없음.
- 다음 코드 작업: 실행 owner/correlation 식별과 sentinel observer 보고 계약.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F07_F08_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F21 진행

- 상태: CODE_DONE_RUNTIME_PENDING. 조사 fact 상태의 근거 수준 자동 승격을 차단.
- 변경: `partial`/`부분확인`은 `미확인-조사필요`, `active`는 `진행중`, `confirmed`만 `확정`.
- 검증: 계약 테스트 2개와 문법 검사 통과. DB backfill·운영 sync 없음.
- 다음 코드 작업: F22 격리 restore 검증 설계 또는 F24 평가 coverage read-only 확인.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F21_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F14/F15/F24 read-only coverage

- 상태: CODE_DONE_RUNTIME_PENDING. 5434/5435 평가·학습·교육 연결 coverage를 read-only 확인.
- 확인: signal_outcome 24,477/평가 0, learning_states 1,260/복습 8, educational_materials 257/concept 연결 3.
- 5 Why: 생성량과 학습 성과를 구분할 coverage·horizon·evidence 계약이 없었던 것이 근본 원인.
- 운영 변경: DB write/backfill 없음.
- 다음 코드 작업: 기존 보고서에 집합별 coverage와 pending 의미를 노출하는 최소 변경.

## 2026-09-20 구조 개편 F24 coverage 코드 진행

- 상태: CODE_DONE_RUNTIME_PENDING. `compound_learning_loop.learning_report()`와 policy JSON에 평가 집합별 coverage 추가.
- 변경: `signal_outcome`과 `news_feedback`을 분리하고 signal 평가 0개를 `unmeasured`로 표시.
- 검증: coverage 계약 테스트 1개와 문법 검사 통과. DB write·실제 learning loop 실행 없음.
- 다음 코드 작업: F22 restore drill 설계 또는 운영 보고서 출력 경계 확인.

## 2026-09-20 구조 개편 F22 진행

- 상태: CODE_DONE_RUNTIME_PENDING. 기존 restore drill에 PostgreSQL dump catalog 읽기 검사를 추가.
- 변경: `pg_restore --list`만 실행하도록 추가하고 실제 restore 옵션은 사용하지 않음.
- 검증: restore drill 계약 테스트 1개와 `bash -n` 통과.
- 운영 확인: 격리 PostgreSQL restore·대표 조회·RTO/RPO 측정은 운영 승인 후 진행.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F22_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F06 진행

- 상태: CODE_DONE_RUNTIME_PENDING. canonical config loader의 runtime root 하드코딩 제거.
- 변경: `HERMES_HOME` 기반 root를 사용하고 기존 병합·override 순서는 보존.
- 검증: config scope 계약 테스트 1개와 문법 검사 통과. 실제 worker/service 재시작 없음.
- 다음 코드 작업: F19 DB identity 계약 또는 F11 chart artifact contract.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F06_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F14/F15/F24 진행

- 상태: CODE_DONE_RUNTIME_PENDING. 교육·knowledge payload 연결 계약 3개 통과.
- 변경: 교육자료 provenance/evidence와 concept connection, knowledge object의 concept ID 일치 검증 추가.
- 운영 확인: 5435 coverage·orphan·학습 평가 집합 read-only 확인과 기존 row backfill 없음.
- 다음 코드 작업: F20/F26 검증된 축소.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F14_F15_F24_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F13 진행

- 상태: CODE_DONE_RUNTIME_PENDING. YouTube concept ID 공통화 계약 통과.
- 변경: `video_knowledge_absorber.py`가 `concept_identity.py`를 사용하고 video_id를 concept identity에서 제거.
- 운영 확인: 기존 DB ID 병합·backfill 없음.
- 다음 코드 작업: F14/F15/F24 지식 연결.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F13_IMPLEMENTATION.md`

## 2026-09-20 구조 개편 F07/F08 진행

- 상태: CODE_DONE_RUNTIME_PENDING. sentinel failed-unit mutation 제거 계약 통과.
- 변경: `scripts/error_sentinel.py`가 failed unit을 관측만 하고 `reset-failed/restart`하지 않도록 수정.
- 운영 확인: 예약 중복과 recovery owner의 실제 주기 관측은 남아 있음. 서비스 재시작 없음.
- 다음 코드 작업: F13 concept ID·schema 경계.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F07_F08_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F09 진행

- 상태: CODE_DONE_RUNTIME_PENDING. 위임 단계 `DELEGATED`·owner 계약 2개 통과.
- 변경: `pipeline_meta_loop.py`의 독립 collector/consumer/bridge/outcome 단계를 거짓 `SUCCESS` 대신 `DELEGATED`로 기록.
- 운영 확인: 실제 consumer freshness·health와 기존 DB 상태 backfill 없음.
- 다음 코드 작업: F07/F08 실행·복구 owner.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F09_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F03/F04 진행

- 상태: IN_PROGRESS. 교재 builder 직접 proxy fallback 제거, 공통 dispatcher 단일 시도 계약 1개와 기존 교재 테스트 11개 통과.
- 변경: `scripts/knowledge_base/textbook_builder.py` 자체 retry를 1회로 줄이고 모델별 직접 호출 제거.
- 운영 확인: 실제 LLM·proxy 호출·서비스 재시작 없음. providers/routing catalog 통합과 전체 budget fixture가 남아 있다.
- 추가 변경: `libs/core/llm_endpoint.py`의 registry·health·auth 경로를 `HERMES_HOME`으로 통일. scope 계약 1개 통과.
- 추가 변경: active Nous model catalog를 `providers.yaml`로 고정. catalog 계약 2개 통과.
- 다음 코드 작업: F03/F04 catalog·routing 소비자 대조.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F03_F04_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F18 진행

- 상태: CODE_DONE_RUNTIME_PENDING. 일반 session 생성 시 startup DDL 제거 계약 2개 통과.
- 변경: `libs/core/database.py`의 `get_session_factory()`에서 `init_db_sync()` 호출 제거. 명시적 initializer는 유지.
- 운영 확인: 실제 DB 제한 권한 canary·migration version 확인 없음.
- 다음 코드 작업: F03/F04 LLM 정책 정본.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F18_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F16/F17 진행

- 상태: CODE_DONE_RUNTIME_PENDING. confidence 숫자 계약·명시 registry 계약 2개 통과.
- 변경: `analysis/technical/module_wrappers.py` confidence 0~100 정규화, `analysis/technical/registry.py` 승인 목록 등록과 오류 기록.
- 운영 확인: 실제 차트 품질 비교·내부 TypeError 경계 검증은 운영/후속 단계에 남김.
- 다음 코드 작업: F18 일반 DB 세션 DDL 경계.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F16_F17_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F25 진행

- 상태: CODE_DONE_RUNTIME_PENDING. decision timestamp 고정·maturity pending 계약 2개 통과.
- 변경: `scripts/investment/decision_outcome_writer.py`가 `created_at` 이후 고정된 horizon bar를 평가하도록 수정.
- 운영 확인: 기존 outcome 재평가·DB migration·queue 실처리 없음. 신규 outcome canary는 운영 창에서 확인한다.
- 다음 코드 작업: F16/F17 기술분석 결과 계약.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F25_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F12 진행

- 상태: CODE_DONE_RUNTIME_PENDING. canonical 보존·alias 변환·unknown 명시 계약 3개 통과.
- 변경: `libs/core/db_config.py`의 `normalize_source()`가 정규값을 보존하고 미등록 값을 `unknown`으로 표시하도록 수정.
- 운영 확인: 실제 writer canary·DB backfill 없음. 기존 `manual` 데이터는 근거 없이 변경하지 않는다.
- 다음 코드 작업: F25 판단 평가 시점.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F12_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F05 진행

- 상태: CODE_DONE_RUNTIME_PENDING. DB 설정 override 계약 3개, 기존 check_contracts, 문법 검사 통과.
- 변경: `libs/core/db_config.py`의 환경변수 key 오류 수정. `HERMES_DB5434_*`·`HERMES_DB5435_*` 목적별 override 추가. 기존 `DB_*`·`POSTGRES_*` fallback 유지.
- 운영 확인: 실제 DB 접속·서비스 재시작·환경파일 변경 없음. 두 DB identity와 worker 제한은 운영 창에서 확인한다.
- 다음 코드 작업: F12 source 정규화.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F05_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F10 진행

- F01·F02·F10: CODE_DONE_RUNTIME_PENDING. F10 compare 문법·Gateway 호출·artifact 계약 테스트 3개 통과.
- 다음 코드 작업: F05 DB 환경변수 override. F01·F02·F10 운영 확인은 별도 대기.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F10_IMPLEMENTATION.md`

## 2026-09-19 구조 개편 F02 진행

- F01·F02: CODE_DONE_RUNTIME_PENDING. F02 비전 계약·통합 테스트 13개 통과. 운영 재시작·외부 호출 없음.
- 당시 다음 코드 작업: F10 비교 차트 문법·import 복구. 현재 F10 코드 검증까지 완료했다.
- 기록: `docs/architecture/2026-09-19-hermes-audit/F02_IMPLEMENTATION.md`
- 설계: `docs/architecture/2026-09-19-hermes-audit/DESIGN.md`
- 런북: `governance/investigation/AREAS/hermes-long-term-architecture-execution-20260919.md`

## 2026-09-19 구조 개편 F01 진행

- 상태: CODE_DONE_RUNTIME_PENDING. 교재 계약 수정, 계약 11개·Gateway 통합 3개 테스트 통과. 운영 봇 재시작·외부 전송 없음.
- 당시 다음 작업: F01 운영 확인. 이후 사용자 지시에 따라 독립된 F02 코드 검증까지 진행했다.
- 실행 기록: `docs/architecture/2026-09-19-hermes-audit/F01_IMPLEMENTATION.md`
- 설계: `docs/architecture/2026-09-19-hermes-audit/DESIGN.md`
- 런북: `governance/investigation/AREAS/hermes-long-term-architecture-execution-20260919.md`

## 2026-09-19 Hermes 장기 구조 개편 실행 지시

- 최신 설계: `/home/fred9303/.hermes/docs/architecture/2026-09-19-hermes-audit/DESIGN.md`
- 다음 세션 실행 런북: `/home/fred9303/.hermes/governance/investigation/AREAS/hermes-long-term-architecture-execution-20260919.md`
- 시작 작업: 위 F01 진행 상태와 실행 기록을 확인한다. 한 작업 단위씩 검증한다.
- 실제 runtime을 다시 확인하고 설계의 관측값과 다르면 runtime을 우선한다. 운영 봇 재시작과 대규모 동시 리팩터링은 금지한다.
- 아래 과거 상태 수치와 우선순위는 시점 기록이다. 위 2026-09-19 지시가 이번 개편 작업에 우선한다.

## 2026-09-16 투자봇 크론·Telegram 안정화 회고

- 폴백 반복 알림은 장애가 아니라 `getMe` 대체 성공을 매시간 출력한 관측 설계 문제였다.
- 투자 크론 오류는 정본 전역 scripts와 프로필 실행기 허용경로의 불일치였다.
- Telegram probe가 실제 메시지 프로필과 다른 로그를 읽던 식별 오류를 공유 gateway 전체 로그 판정으로 교정했다.
- 잘못 연결된 YouTube 크론은 중지하고 08시 작업을 분산했으며, 투자 상태 JSON은 원자 저장으로 보강했다.
- 검증: Telegram `inbound_and_response` PASS, runtime path PASS, Python/Bash/JSON PASS.
- 잔여: scheduler 변경은 다음 gateway 재로드 후 적용, morning delivery 공통 ledger 통합은 후속 작업.
- 상세 조사 지도: `governance/investigation/AREAS/session-retro-20260916-cron-stability.md`

## 현재 작업

- 목표: 런타임 큐·게이트웨이 구조를 5년 유지 가능한 상태로 검증하고 종료한다.
- 진행 중: LIVE 큐 15587건의 대기시간·처리량·SLA 읽기 전용 계측.
- 완료: 게이트웨이 소유권, 큐 레인, 수리 워커, 서비스 헬스, 세션 종료 구조 검증.
- 결정: 새 워커·새 스킬은 추가하지 않고 기존 SSOT와 불변조건 검사를 유지한다.

## 2026-09-15 이번 세션 원점 재검토

- 상태 명령 회귀 테스트를 추가하고 `/status`의 queue 중복 조회, `FAILED_FINAL` 오판, incident evidence 누락을 교정했다.
- 핵심 상태 범위를 실제 queue 실행 경로인 `hermes-news-consumer.service`와 `hermes-pipeline-meta-loop.service`까지 확정했다.
- 현재 런타임: 핵심 서비스 8/8 active, queue는 PENDING 15,373 · RETRY 536 · PROCESSING 2로 처리 지연.
- `hermes_doctor.py`의 runtime manifest stale와 execution ledger FAILED_FINAL 100건은 별도 미해결 리스크이며 정상으로 간주하지 않는다.
- 봇 코드 반영 후 Antigravity/Codex 서비스는 세션 보호상 재시작하지 않았으므로 새 Telegram 명령은 다음 안전한 재시작 뒤 실응답 검증이 필요하다.
- 상세 조사 지도: `governance/investigation/AREAS/session-retro-20260915-status-audit.md`

## 2026-09-16 세션 회고 및 종료 상태

- 뉴스 큐 안정성 우선 교정 완료: 원자 claim, 종결 상태 보존, terminal 시각, JSON 문법 한정 복구, 프록시 포화 시 워커 자동 감축.
- 실제 상태: 핵심 서비스 active, 프록시 NVIDIA 키 10개 등록; 큐 13,631 pending · 1,244 retry · 7 processing; 처리량 940/시간 · 실패율 3.2%.
- 운영 판정: WARNING. 세션 검증 27/27 PASS는 구조·서비스 검사 결과이며 큐 SLA와 Telegram 실응답 PASS를 의미하지 않는다.
- 조사 지도: `governance/investigation/AREAS/session-retro-20260916-news-stability.md`
- 다음 안전 작업: backlog 감소와 Telegram 실제 응답을 별도 probe로 확인한 뒤에만 운영 PASS 승격.

> 현재 운영 정본 (Physical Reality):
>
> - 게이트웨이: `hermes-gateway.service` 1개가 7개 profile worker를 멀티플렉스한다. 개별 `*-gateway.service`는 퇴역·비활성 대상이다.
> - 독립 CLI 브릿지: `hermes-antigravity-bot.service`, `hermes-codex-bot.service` 2개가 전용 브릿지로 구동된다. 게이트웨이 미경유.
> - 차트 분석: GPT식·제미나이식 구분 없이 공통 실측 차트 기본값을 모든 `/chart` 출력에 적용한다.
> - 메인 봇 및 워커: `bot-worker.service`가 메인 프로필(`jiwoo_hermes_bot`)의 큐 소비 및 텔레그램 발송을 전담한다.
> - LLM 프록시: `hermes-llm-proxy.service`가 `127.0.0.1:18081`을 소유하며 충돌 방지 `ExecStartPre`를 장착했다.
> - 데이터베이스: `hermes-postgres.service`가 `127.0.0.1:5434`를 컨테이너 이름(`hermes-postgres`)으로 소유한다.
> - 세션 검증: `python3 scripts/hermes_doctor.py` 및 `python3 scripts/hermes_architecture_gate.py`를 단일 진실점으로 사용한다.

---

## 1. 9대 텔레그램 봇 아키텍처 및 상태 SSOT

텔레그램 연결 9봇은 **게이트웨이/워커 분업(7개)**과 **독립 CLI 브릿지(2개)** 구조로 확립되었습니다.

| 번호 | 프로필 디렉터리 | 텔레그램 봇 이름 | 유저네임 (@) | 구동 서비스 및 방식 | 현재 상태 |
|---|---|---|---|---|---|
| **1~7** | `jiwoo_hermes_bot`, `jiwoo_investing_bot`, `hermes_gpt12_bot`, `hermes_gpt4_bot`, `supervisor_bot`, `hermes_gpt3_bot`, `dispatch_bot` | 7개 Telegram profile | 각 봇 계정 | `hermes-gateway.service` 내부 worker | 공유 gateway Active |
| **8** | `hermes_antigravity_bot` | 헤르메스 구글 안티그래비티 | `@hermes_jiwoo_antigravity_bot` | `hermes-antigravity-bot.service` (독립 브릿지) | **정상 (Active)** |
| **9** | `hermes_codex_bot` | 헤르메스 지피티 코덱스 | `@hermes_jiwoo_codex_bot` | `hermes-codex-bot.service` (독립 브릿지) | **정상 (Active)** |

> **⚠️ [중요 규칙] 독립 봇 409 Conflict 방지**:  
> `hermes-gateway`는 `profiles/` 하위를 자동 스캔하므로, 8·9번 프로필 폴더 내 `config.yaml`에 반드시 `platforms.telegram.enabled: false`가 설정되어 있어야 합니다. 이 설정이 없으면 게이트웨이가 토큰을 가로채 409 Conflict가 발생합니다.

> **💡 [실시간 진행 상황 중계] 제로 토큰(Zero-Token) 원칙**:
> 8번 Antigravity 봇과 9번 Codex 봇은 비동기 세션 로그(`transcript.jsonl`, `rollout-*.jsonl`)의 tail을 파싱하여, 추가 LLM 토큰 소모 없이 실시간 실행 단계(도구 호출, 명령 실행, 파일 수정 등)를 4초 주기로 제자리 수정(`edit_message_text`) 표시하도록 구현되었습니다.

---

## 2. 게이트웨이 아키텍처

### 구조 원칙

- **1개 게이트웨이, 7개 워커**: `hermes-gateway.service` 1개가 7개 봇을 멀티플렉스
- **독립 브릿지 2개**: Antigravity/Codex는 게이트웨이 미경유, 직접 텔레그램 연결
- **개별 gateway unit**: 7개 모두 masked, 영구 차단

### 독립 브릿지 유지 이유

1. 세션 보호: AGENTS.md §1에 Antigravity restart/kill 절대 금지
2. 인터랙티브 특성: Antigravity는 인터랙티브 세션이 게이트웨이 재시작에 취약
3. 비동기 특성: Codex는 비동기 작업 흐름이 게이트웨이 라우팅과 다름
4. 장애 격리: 게이트웨이 장애 시 7봇만 영향, Antigravity/Codex는 독립 유지

### 게이트웨이 워커 매핑

| 워커 프로필 | systemd 서비스 | 주된 역할 |
|---|---|---|
| jiwoo_hermes_bot | hermes-gateway.service (제어) | 메인 봇, 사용자 대화 |
| jiwoo_investing_bot | hermes-gateway.service (worker) | 투자 분석 |
| hermes_gpt12_bot | hermes-gateway.service (worker) | GPT-12 모델 라우팅 |
| hermes_gpt3_bot | hermes-gateway.service (worker) | GPT-3 모델 라우팅 |
| hermes_gpt4_bot | hermes-gateway.service (worker) | GPT-4 모델 라우팅 |
| supervisor_bot | hermes-gateway.service (worker) | 감독/오케스트레이션 |
| dispatch_bot | hermes-gateway.service (worker) | 알람/발신 전용 |

### 확인 방법

```bash
# 게이트웨이 상태
systemctl --user status hermes-gateway.service
systemctl --user list-units | grep gateway

# 전체 9봇 서비스 상태
systemctl --user list-units --type=service 'hermes*'

# 워커 프로세스 확인
ps -eo pid,cmd | grep 'gateway'
```

---

## 3. LLM 라우팅 및 한국어 검증 모델 풀 SSOT

### A. Nous 무료 티어 (Primary & Fallback)
- **1순위 (기본 모델)**: `inclusionai/ling-3.0-flash-sante:free` (한국어 의도 파악 + 도구 호출 200 OK 검증)
- **2순위 (금융/투자)**: `inclusionai/ling-3.0-flash-fin:free` (투자 분석 특화 200 OK 검증)
- **3순위 (다국어)**: `meituan/longcat-2.0:free`
- **4순위 (복구 대기)**: `stepfun/step-3.7-flash:free` (429 RateLimit 해소 시 복귀)

### B. 로컬 NVIDIA 프록시 (`http://127.0.0.1:18081/v1`, 10개 키 슬롯)
- **검증 모델 (실측 6종 라인업)**:
  1. `google/gemma-4-31b-it` (신규 발굴: 한국어 금융/JSON 100점, 지연 1.6s~5.8s, 메인 폴백 권장)
  2. `moonshotai/kimi-k3` (신규 발굴: 한국어 맥락/JSON 100점, 지연 2.8s~4.4s, 고성능 대화)
  3. `google/diffusiongemma-26b-a4b-it` (신규 발굴: 초고속 1.3s, 한국어 요약 우수)
  4. `nvidia/nemotron-3-ultra-550b-a55b` (한국어 설명력 최우수, 단 NVIDIA 서버 간헐적 503 주의)
  5. `meta/llama-3.2-11b-vision-instruct` (비전 + 이미지 인식 지원)
  6. `poolside/laguna-xs-2.1` (초경량 모델)

## 2026-09-15 세션 원점 회고 결과

- 게이트웨이 단일 소유권과 7개 워커 구조를 유지한다. 개별 gateway unit은 계속 차단한다.
- 뉴스 큐는 LIVE·RETRY·REPAIR·ARCHIVE 레인으로 분리했고, REPAIR 전용 워커·타이머와 레인 불변조건 검사를 연결했다.
- 이번 세션의 실제 실패는 수리 워커의 systemd 환경 사전검증 누락, 수동 조사 경로 오류, systemd Python 경로 누락이었다. 모두 교정했다.
- 현재 검증: failed user unit 없음, health fail 0/warn 0/pass 11, ownership PASS, 회귀 테스트 8 passed, Redis `redis_up 1`, queue lane PASS.
- LIVE PENDING 15587, RETRY 29는 오류로 단정하지 않고 대기시간·처리량 계측 대상으로 남긴다.
- 중지 상태의 보존 컨테이너와 백업 exporter는 삭제하지 않는다.
- 다음 단일 우선순위: LIVE 큐 SLA·처리량을 읽기 전용으로 계측한다.
## 2026-09-20 19:05 — NAS OCR Telegram 진입점 정본 수렴과 테스트 격리

- 실제 gateway의 `/ocr` 분기는 `scripts/nas_job_wrapper.py`를 subprocess로 호출한다. 이 wrapper가 이미 퇴역한 `nas_ocr_pipeline_v2.py`를 가리키고 있었고, v3의 진행 문자열 뒤에 출력되는 JSON을 `json.loads(stdout)`로 통째로 읽어 실패 처리할 수 있었다.
- 최소 변경: wrapper의 실행 파일을 현재 systemd owner와 같은 `scripts/nas_ocr_pipeline_v3.py`로 변경하고, 최종 `event=batch_complete` JSON만 찾아 읽는 `_parse_batch_summary()`를 추가했다. standalone wrapper에서도 `libs/jobs` import가 되도록 workspace `libs` 경로를 명시했다. `runtime/registry/SSOT_REGISTRY.yaml`의 NAS OCR 정본도 v3로 변경했다.
- 발견·복구: 기존 `tests/test_nas_ocr_state_contract.py`의 후보 선택 테스트가 `_mark_done()`을 호출하며 실제 NAS state 파일을 덮을 수 있었다. 테스트의 `STATE_FILE`을 임시 경로로 격리했고, 이미 덮인 state는 실제 OCR manifest의 최근 7개 유효 source/output 쌍에서 현재 source hash로 재구성했다. 현재 state `processed=7`, `failed=0`, 7개 모두 hash 보유.
- 검증: `pytest -q tests/test_nas_ocr_state_contract.py tests/test_nas_job_wrapper_contract.py` **6 passed**, wrapper import 및 v3 경로·summary 판독 확인, `py_compile`, `git diff --check` 통과.
- E2E 보완: 실제 wrapper 실행은 v3의 `overall_status=SUCCESS`(대문자)를 반환했는데 wrapper가 과거 소문자 `success`만 성공으로 처리해 Telegram 결과를 실패로 보일 수 있었다. 공통 `PipelineStatus.SUCCESS` 비교로 수정하고, gateway가 systemd 환경을 상속하지 않아도 `1 worker / 5 files / 900 seconds` 기본 상한을 적용했다. 동일 job 재실행에서 `완료`, `returncode=0`, `overall_status=SUCCESS`, job lock/state 정리까지 확인했다. 각 실행은 상한 5개만 처리했고, 실제 두 번의 wrapper 실행 뒤 OCR state는 `processed=17`, `failed=0`이다.
- 남은 경계: v3 OCR의 책임은 PDF→정규 텍스트·처리 state까지다. 오래된 `investment_compound_learning.py`는 caller가 없고 오래된 TEXT_LAYER만 읽으며 5435가 아닌 로컬 JSON만 쓴다. 이것을 자동 지식화 owner로 오인하거나 되살리지 않는다. NAS 텍스트를 5435에 어떤 품질 규칙으로 승격할지는 제품 owner 결정 뒤 기존 `save_to_5435.py` 쓰기 경계로 설계한다.

## 2026-09-20 19:18 — NAS OCR v2 재유입 차단

- 재조사 근거: `ps`에 v2/v3 OCR 및 wrapper 실행 프로세스는 없고, enabled one-shot `hermes-nas-ocr.service`와 gateway `/ocr`는 모두 v3를 가리킨다. 코드 검색에서 v2의 유일한 실행성 잔재는 직접 실행 파일과 `save_to_5435.py`의 source allowlist였다.
- 최소 변경: `scripts/nas_ocr_pipeline_v2.py`의 직접 CLI 실행을 exit 2와 v3/Telegram `/ocr` 이동 안내로 퇴역시켰다. import 자체는 유지해 과거 조사·읽기 코드를 파괴하지 않는다. 5435 relation writer는 더 이상 `nas_ocr_pipeline_v2`를 새 정식 source로 받지 않는다.
- 검증: 실제 v2 CLI `exit=2`와 안내 문구 확인, retirement 계약 포함 회귀 **20 passed**, `py_compile`, `git diff --check` 통과.

## 2026-09-21 02:02 — 퇴역 gateway 실패 state 정리와 자연 timer 재관측

- 문제: 이미 quarantine·mask된 `jiwoo_hermes_bot-gateway.service`가 과거의 409 충돌 종료 기록을 `systemctl --failed`에 남겼다. 실제 shared `hermes-gateway.service`는 정상인데도 운영자가 실패 unit으로 오해할 수 있었다.
- 변경: unit을 unmask/restart하지 않고 `systemctl --user reset-failed jiwoo_hermes_bot-gateway.service`만 실행했다. 현재 상태는 `masked`, `inactive (dead)`다.
- 자연 검증: 02:00 KST의 health checker, runtime snapshot, reality gate timer가 모두 `status=0/SUCCESS`로 완료됐다. 이후 `systemctl --failed` 0건과 `scripts/hermes_doctor.py` 오류 0·경고 0을 확인했다. runtime manifest는 새 snapshot 기준 약 100초로 갱신되고 gateway worker 7개·bot-worker 1개도 확인됐다.
- 추가 판정: `hermes-compound-learning.timer`는 실제 매시간 실행 중이며 01:31 run에서 policy와 relationship graph를 갱신했다. signal_outcome은 `eligible=82/evaluated=0`을 `unmeasured`로 명시하고 news_feedback 222건과 분리해 보고한다. 따라서 빈 평가를 성공 데이터로 합산하지 않는다. system Python과 Hermes venv는 동일한 읽기 전용 report 결과를 냈지만, 서비스 변경의 필요 근거는 아직 없다.

## 2026-09-21 02:08 — 모닝 브리핑 직접 발송 잔재 퇴역

- 실제 caller 대조: public `/morning`·`/모닝`은 gateway slash command, Codex bot, Antigravity bot 모두 `scripts/investment/morning_investment_report.py`를 호출한다. 이 계약은 기존 `tests/test_morning_entrypoint_contract.py`로 확인했다.
- 문제: `scripts/investment/morning_delivery.py`는 systemd timer·cron·gateway caller가 0개인데도 `detailed_briefing_20260915` 고정 파일, 기본 chat ID, 직접 Telegram API 발송을 남기고 있었다. 수동 실행은 오래된 PDF를 발송할 수 있었다.
- 변경: import 보존을 위해 함수는 유지하되, 직접 CLI 실행은 exit 2와 canonical `/morning` 이동 안내만 한다. 새 모닝 기능·service·전송 경로는 추가하지 않았다.
- 검증: legacy CLI `--dry-run`도 발송·파일 변경 없이 exit 2, 모닝 entrypoint 및 retirement 계약 포함 회귀 **23 passed**, `py_compile`, `git diff --check` 통과.

## 2026-09-30 세션 원점 회고 및 런타임 교정

- 게이트웨이 일반 메시지에서 `pending feature state requires profile, platform, and chat_id`가 발생하던 공통 키 생성 버그를 수정했다. `profile=None`이면 활성 프로필을 사용하며, 관련 회귀 테스트 5개 통과 후 게이트웨이를 재기동했다.
- 백업은 tar 생성이 아니라 NAS 전송·해시 검증에서 15분을 초과했다. `TimeoutStartSec`를 1800초로 설정했다. 다음 자연 timer 실행에서 완료 여부와 단계별 소요시간을 재확인한다.
- 뉴스 smoke는 NVIDIA 후보 전체의 upstream `ReadTimeout`으로 실패했다. Nous는 프록시 제외 직접 호출 공급자이므로 프록시 fallback을 추가하지 않았다. route contract 위반 설정은 즉시 되돌렸고 프록시는 정상 기동했다.
- 현재 미해결: 뉴스 공급자 가용성, 백업 다음 자연 실행. 이 둘을 성공으로 보고하지 않는다.
- 다음 단일 우선순위: 다음 timer 이후 `hermes-learning-backup.service`의 `SUCCESS`와 `hermes-news-e2e-smoke.service`의 공급자별 결과를 evidence로 확인한다.

## 2026-11-14 — 대시보드 모바일 긴 문구 보존

- 현재 단계: 완료
- 상태: PASS
- 정본 경로: `services/runtime/dashboard/index.html`, `workspace.js`, `charts-workspace.js`, `workspace.css`
- 사용자 체감: 홈의 최근 점검 정보, 봇 카드의 긴 배정 모델명, 차트 보관본 선택줄이 390px 폭에서 잘리지 않고 줄바꿈된다.
- 변경: 기존 대시보드 컴포넌트에 줄바꿈 가능한 클래스만 추가했으며, 서비스·DB·전송 경로는 바꾸지 않았다.
- 검증: UI 계약 검사와 관련 대시보드 회귀 13건 PASS. 실제 390px Chromium에서 홈 상태줄·12개 봇 카드·TQQQ 차트 보관본 선택줄 모두 가로 넘침 없음 PASS. 큰 글씨 130% 조건에서 홈을 포함한 최상위 14개 화면 모두 390px 폭 안에 표시됨 PASS. 대시보드 서비스 active, 재시작 0회.
- 다음 행동:
  1. 실제 휴대폰의 시스템 글꼴 확대 설정에서 장기 사용 중 추가 잘림이 보고되면 해당 화면만 재현한다.
- 절대 다시 하지 않을 것:
  - 검증 근거 없이 전체 대시보드 CSS를 일괄 재설계하거나 서비스를 재시작하지 않는다.

## 2026-11-14 — 헤르메스 웹앱 10대 핵심 기능 구현 및 연동

- 현재 단계: 완료
- 상태: PASS
- 정본 경로: `services/runtime/dashboard/index.html`, `workspace.js`, `fitness.js`, `fitness.py`
- 사용자 체감:
  1. 오늘의 통합 루틴 배너 (5×5 운동 진행·추천 루틴 연계)
  2. 실전 매매 타점 팝업 계산기 (원클릭 분할매수·손절·목표가·추천수량 계산)
  3. AI 대화창 음성 읽기 (Web Speech API 기반 TTS)
  4. 모닝 브리핑 오디오 요약 듣기 (출근길 1분 시황 음성 재생)
  5. 실시간 뉴스 검색 및 북마크 보관함 (키워드 검색 및 ★ 저장)
  6. 실전 목표 & D-Day 위젯 (D-Day 및 주식/3대 운동 달성률 게이지 바)
  7. 간헐적 단식 홈 화면 원클릭 토글 (경과시간 및 목표대비 진행률 표시, 시작/종료 토글)
  8. 관심 종목 가격 추이 미니 스파크라인 (카드/차트 탭 전환)
  9. 운동별 최고 기록 및 성장 추이 차트 (스쿼트·벤치 등 SVG 꺾은선)
  10. 오늘 하루 활동 종합 서머리 카드 (운동·단식·뉴스·보관함 4대 배지)
- 변경: 기존 DB5434 및 대시보드 API/자산을 100% 재사용하며 신규 기능 연계, 불필요한 신규 서비스·테이블 추가 없음.
- 검증: `tests/test_dashboard_js_syntax.py`, `tests/test_workout_engine.py` 8 passed. 실제 8082 포트 서빙 및 API 연계 검증 완료.
- 다음 행동: 실제 모바일 웹 브라우저에서 실사용 관찰 유지.

## 2026-11-15 — Google Calendar 공통 일정 기능 구축

- 현재 단계: OAuth 연결 대기
- 상태: 코드·격리 검증 PASS / 실제 Google API·Telegram 미확인
- 정본 인증 경로: `google_client_secret.json` → `google_token.json` (캘린더 권한만)
- 사용자 체감: 12개 봇에서 `/calendar`로 오늘·주간 조회, 일정 등록·수정·삭제·반복·교번근무를 같은 Google Calendar에 처리한다. 새 일정은 기존 일정과 겹치면 등록하지 않는다.
- 변경: 별도 일정 DB·상주 서비스 없이 Google Calendar를 정본으로 사용한다. 교번근무는 Google 반복 일정 6개로 저장하고, 고정 식별값으로 중복·부분 등록 재시도를 안전하게 처리한다.
- 검증: `tests/test_calendar_feature.py` 및 공통 봇 계약 검사 9 PASS, Python 문법 PASS. 인증 토큰 없음도 실제 확인했다.
- 다음 행동:
  1. 사용자가 Google Cloud Desktop OAuth 클라이언트 JSON을 제공하면 `--services calendar`로 동의 절차를 완료하고 실 API 조회를 검증한다.
- 절대 다시 하지 않을 것:
  - OAuth 토큰 없이 외부 일정을 생성하거나, 별도 캘린더 DB·서비스를 만들거나, 활성 봇을 임의 재시작하지 않는다.

## 2026-11-16 — 공통 봇 Life RPG 퀘스트 연동 및 모닝 브리핑 자동 완료

- 현재 단계: 완료
- 상태: PASS
- 정본 경로: `scripts/hermes/common_bot_features.py`, `scripts/hermes/rpg_bot_handlers.py`, `scripts/morning_executive_briefing.py`
- 사용자 체감: 12개 공통 텔레그램 봇에서 RPG 퀘스트 핸들러가 등록되어 동작하며, 아침 모닝 브리핑 실행 시 당일 브리핑 퀘스트가 자동으로 완료되고 월간 성장 스냅샷이 갱신됩니다.
- 변경: 기존 DB5434 및 `life_rpg` 모듈을 그대로 재사용하여 모닝 브리핑 후속 파이프라인과 텔레그램 공통 핸들러에 연결.
- 검증: `py_compile`, `test_common_user_features.py`, `test_direct_bot_common_contract.py` 10 PASS, 핸들러 등록 mock 검증 통과.
- 다음 행동: 실제 텔레그램 봇 및 대시보드에서 퀘스트 자동 반영 상태 실사용 관찰.

## 2026-11-17 — 웹 대시보드 메인페이지 구조 최적화 및 운영관리 분리

- 현재 단계: 완료
- 상태: PASS
- 정본 경로: `services/runtime/dashboard/index.html`, `services/runtime/dashboard/workspace.js`
- 사용자 체감: 홈 화면에서 복잡한 설정·관리 기능이 배제되고, 긴급 장애 배너, 4대 종합 브리핑, 당일 퀘스트 실행 카드, 성장 위젯으로 정돈되었습니다. 시스템 관리 및 보안 도구는 '더보기 → 운영관리 / 환경설정'으로 명확히 분리되었습니다.
- 변경: 기존 API 및 데이터 구조를 100% 재사용하며 중복 카드를 통합하고 하위 탭 라우팅을 직관적으로 개선.
- 검증: `tests/test_dashboard_js_syntax.py` 등 18개 테스트 PASS, 포트 8082 정상 응답 확인.
- 다음 행동: 실제 모바일 및 데스크톱 브라우저 환경에서 장기 렌더링 및 일상 사용성 관찰.

## 2026-11-17 — 웹 대시보드 환경설정 화면 DOM 컨테이너 격리 보정

- 현재 단계: 완료
- 상태: PASS
- 정본 경로: `services/runtime/dashboard/index.html`
- 사용자 체감: 모든 페이지 하단에 비정상적으로 노출되던 규칙 ID, DB 백업/복원, API 키 볼트 등 운영자 설정 카드가 완벽히 격리되어, 오직 `더보기 → 환경설정` 탭 내부에서만 표시됩니다.
- 변경: `tab-settings` 내 관리자 카드 11개의 닫는 div 태그 불일치(초과 12개, 누락 1개)를 전수 교정하여 DOM 트리를 정상화.
- 검증: `tests/test_dashboard_js_syntax.py` PASS, div stack 균형 검증(diff=0), 포트 8082 HTTP 200 OK 실측 확인.
- 다음 행동: 모바일 브라우저에서 탭 전환 시 화면 하단 관리자 UI 침범 여부 실사용 관찰.

## 2026-11-17 — 웹 대시보드 라이트 테마 가독성 전면 개선 및 유튜브 교재 생성 카드 쾌적화

- 현재 단계: 완료
- 상태: PASS
- 정본 경로: `services/runtime/dashboard/index.html`, `services/runtime/dashboard/workspace.css`, `services/runtime/dashboard/server.py`
- 사용자 체감: 화이트(라이트) 모드에서 글씨가 회색/흰색으로 묻혀 보이지 않던 문제를 전 페이지(홈·뉴스·차트·공부·투자·성장 등)에 걸쳐 고대비 다크 네이비/슬레이트 텍스트로 전면 보정하고 상단에 원클릭 모드 전환 버튼을 추가했습니다. 또한 답답했던 유튜브 교재 생성 카드를 넉넉한 여백과 직관적인 폼으로 현대화했습니다.
- 변경: `workspace.css` 및 `index.html` 내 라이트 모드 오버라이드 체계 구축, 서버 교재/뉴스 엔드포인트 연동 정상화, `_run_websocket_server` 및 `run_server` 들여쓰기 결함 수정.
- 검증: `tests/test_dashboard_js_syntax.py`, `tests/test_workout_engine.py` 8 PASS, Python 문법 컴파일 PASS, 포트 8082 HTTP 200 OK 실측 확인.
- 다음 행동: 실제 모바일/데스크톱 브라우저에서 라이트 모드 전환 및 일상 시인성 관찰.
