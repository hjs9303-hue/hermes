# 2026-08-06: Hermes News Pipeline 85점(B+) 운영 단계 진입

## 파이프라인 현재 상태

수집 → 정제 → 분석 → 이벤트화 4단계 모두 작동. 85/100 (B+) 평가.

| 단계 | 점수 | 핵심 |
|------|------|------|
| 수집 (raw_messages) | 35/40 | 32개 채널, 하루 593건 |
| 정제 (raw_news, bridge) | 18/20 | 중복 제거 정상 |
| 필터링 (pre_filter) | 15/20 | pass 69% → 더 강화 필요 |
| LLM 분석 (news_consumer) | 12/15 | events 24h 284건, FAILED 276건 |
| 안정성 (서비스) | 5/5 | 핵심 서비스 active |

## 이번 세션에서 추가/구축한 것

### 1) Pre-filter v1 (즉시 필터)

파일: `/home/fred9303/bot/libs/core/news_pre_filter.py`
DB: `filter_evidence` 테이블 (decision, reason, raw_news_id, stage)

5중 방어선:
1. 길이 검사 (10자 미만 폐기)
2. 중복 해시
3. LLM confidence 임계치 (< 0.6 폐기)
4. is_fact 플래그
5. 엔티티 추출 (없으면 No entities found)

systemd timer: `hermes-news-pre-filter.timer` (15분 주기)

### 2) Channel Registry v1

파일: `/home/fred9303/bot/channel_registry.json`
구조: chat_id → trust_score, category, tier

초기값 전부 0.5로 시작. 향후 자동 조정 메커니즘 필요.

### 3) Event Deduplication v1

파일: `/home/fred9303/bot/libs/core/event_deduplicator.py`
DB: `events.event_group_id` (uuid, indexed)
fingerprint: entity + event_type + 24h window

초기 운영: 삭제 안 하고 group_id만 부여.

### 4) Backfill Script

파일: `/opt/stacks/investment-os/watcher/telegram_backfill.py`
방식: Telethon `iter_messages()` 14일치 수집
결과: raw_messages 1800 → 8704 (681% 증가)

실행 시 주의: sqlite lock — watcher와 동시 실행 불가. 30초 대기 권장.

### 5) Template 채널 정리

파일: `/home/fred9303/.hermes/거버넌스/templates/telegram_channels.json`
chat_id 36개 등록 (이전 31개 + 5개 미상 채널)

## 다음 개선 (Phase 1)

Evidence Filter v2 — 점수 기반:
- 숫자 포함 +3
- 기업명 +2
- 정책기관 +2
- 상승/하락 이벤트 +2
- 의견/홍보 -3
- threshold ≥ 5 → LLM, 미만 → discard

목표: pre-filter 통과율 69% → 40% (LLM 비용 60% 절감)
예상 점수: 85 → 91 (A-)

## 환경 정보

- DB: `postgresql://hermes:hermes@localhost:5434/hermes`
- Watcher: `/opt/stacks/investment-os/watcher/main.py`
- LLM: NVIDIA (meta/llama-3.1-70b-instruct)
- Session: `/home/fred9303/bot/run_news_consumer.sh`

## 검증 명령

```bash
# 파이프라인 카운트
docker exec compassionate_fermat psql -U hermes -d hermes -c "
SELECT 'raw_messages' AS t, count(*) FROM raw_messages
UNION ALL SELECT 'raw_news', count(*) FROM raw_news
UNION ALL SELECT 'news_queue', count(*) FROM news_queue
UNION ALL SELECT 'events', count(*) FROM events
UNION ALL SELECT 'filter_evidence', count(*) FROM filter_evidence;"
```
