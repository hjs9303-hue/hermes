# Shadow Review Queue

## Purpose
Shadow diff 결과를 운영자가 검토하여 정책 개선 근거로 활용하는 워크플로.

## Schema
```sql
CREATE TABLE shadow_review_queue (
    id bigserial PRIMARY KEY,
    shadow_log_id bigint NOT NULL,
    priority text NOT NULL DEFAULT 'MEDIUM',
    raw_news_id uuid,
    live_decision text,
    shadow_decision text,
    live_reason_code text,
    shadow_reason_code text,
    matched_keywords jsonb,
    status text NOT NULL DEFAULT 'PENDING',
    reviewer_action text,
    created_at timestamptz DEFAULT now(),
    reviewed_at timestamptz
);
```

## Priority Rules
- `HIGH`: live=PASS, shadow=DISCARD (좋은 뉴스 손실 위험)
- `MEDIUM`: live=DISCARD, shadow=PASS (숨은 기회)
- `LOW`: reason만 변경, decision 동일

## Workflow
1. consumer에서 shadow_prefilter 호출
2. diff 발생 → shadow_filter_log INSERT
3. 자동으로 shadow_review_queue INSERT
4. 운영자 검토: approve/reject/ignore
5. 승인된 diff 패턴 분석 → Registry/Rule 개선

## CLI
```bash
python shadow_review_queue.py summary
python shadow_review_queue.py list --priority HIGH
python shadow_review_queue.py approve 1 --note "Registry에 HBM3E 추가"
python shadow_review_queue.py reject 2 --note "정상 동작, 무시"
```

## Pitfalls
- 모든 diff를 넣을 필요 없음. priority 기준으로 필터링.
- 자동 수정하지 않음. 1단계는 APPROVED 기록만.
- 승인 패턴 20회 이상 반복 → Registry 후보 생성 검토.
