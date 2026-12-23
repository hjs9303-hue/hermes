# 텔레그램 뉴스 파이프라인 10개 개선 (2026-08-07)

이 파일은 2026-08-07 세션에서 발견하고 교정한 10개 개선점의 상세 기록이다.
skill 본문의 함정 섹션에 요약이 있으며, 이 파일은 재현·검증용 상세이다.

## 개선 요약

1. **watcher bot_token login session guard**
   - 파일: `/opt/stacks/investment-os/watcher/main.py`
   - 변경: `if BOT_TOKEN and 'bot' not in str(SESSION_PATH):` guard 추가
   - 이유: 기존 user session 파일이 있으면 Telethon이 bot 모드 대신 user 모드로 fallback

2. **watcher alert cooldown 무한 차단**
   - 파일: `/opt/stacks/investment-os/watcher/main.py`
   - 변경: 실패 루프 else 브랜치에 `_alert_sent = False` 추가
   - 이유: 1회 알림 후 영원히 차단되어 장애 시 알림이 사라짐

3. **signal_outcome raw_news_id NULL 저장**
   - 파일: `/home/fred9303/bot/libs/core/news_consumer_v2.py`
   - 변경: `_record_signal_outcome()`에 `raw_news_id=None` 파라미터 추가, 호출부에서 전달
   - 이유: INSERT 시 raw_news_id가 NULL로 저장되어 외래키 무결성 위반

4. **LLM 경고 메시지 혼동**
   - 파일: `/home/fred9303/bot/libs/core/news_consumer_v2.py`
   - 변경: `"OPENROUTER_API_KEY not found"` → `"NVIDIA_API_KEY not found"`
   - 이유: 실제로 NVIDIA 키를 찾는데 OpenRouter 키가 없다고 경고가 출력되어 혼란

5. **extract_with_retry 1회만 시도**
   - 파일: `/home/fred9303/bot/libs/core/news_consumer_v2.py`
   - 변경: `range(1)` → `range(2)`로 2회 재시도
   - 이유: 문서에는 2회 재시도라고 적혀 있으나 실제로는 1회만 시도

6. **LLM 본문 길이 제한 없음**
   - 파일: `/home/fred9303/bot/libs/core/news_consumer_v2.py`
   - 변경: `max_body_chars = 10000` 제한 추가, 초과 시 잘라서 전달
   - 이유: 긴 뉴스 body가 토큰 한도를 초과하여 LLM 호출 실패 가능

7. **keyword_prefilter DB keywords만 사용 시 registry 매칭 누락**
   - 파일: `/home/fred9303/bot/libs/core/keyword_prefilter.py`
   - 변경: db_keywords가 존재해도 registry 로드 + 매칭 추가, kw_match에 병합
   - 이유: category 정보가 누락되어 shadow mode 정책 검증이 불완전

8. **shadow_filter_log diff일 때만 기록**
   - 파일: `/home/fred9303/bot/libs/core/keyword_prefilter.py`
   - 변경: 모든 실행에 shadow_filter_log INSERT, diff인 경우만 shadow_review_queue INSERT
   - 이유: diff가 없으면 정책 drift 감지 데이터가 없음

9. **dailybrief_worker RSS 타임아웃 없음**
   - 파일: `/home/fred9303/bot/dailybrief_worker.py`
   - 변경: `feedparser.parse(feed_url)` → `requests.Session().get(feed_url, timeout=10)`
   - 이유: 외부 피드 지연시 워커가 블로킹됨

10. **news_consumer transaction abort 복구**
    - 파일: `/home/fred9303/bot/libs/core/news_consumer_v2.py`
    - 변경: `sess.rollback()` 후 `sess.execute(text("SELECT 1"))` 추가
    - 이유: 1건 실패 후 연쇄 장애로 전체 consumer가 무효화됨
