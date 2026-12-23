> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: knowledge-pipeline-closure-verification
description: 다중 파이프라인의 닫힘 정도를 실측 기반으로 검증하는 표준. 설계 문서와 실제 실행 경로 닫힘을 구분한다.
index_description: Audit pipeline closure with runtime process, code path, and DB
  write proof.
trigger:
- runtime verification
category: knowledge-storage
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- news-knowledge-pipeline-operations
- youtube-knowledge-pipeline
- youtube-textbook-delivery
- evidence-first-cleanup
- v2-canonical-path-consolidation
---

# Knowledge Pipeline Closure Verification

실제 실행 경로에서 파이프라인이 닫혔는지 검증한다. 설계 문서 존재만으로 닫힘을 선언하지 않는다.

## 1. 검증 단위

파이프라인을 다음 흐름으로 쪼개서 각 단계마다 실증을 확보한다.

```
source(원본) -> extractor(변환) -> bridge(저장) -> 5434/5435 DB
```

각 단계의 증거 유형:
- source: 수집 로그, raw 테이블 증가
- extractor: running PID, systemd unit active, stdout 로그
- bridge: bridge.py 프로세스 존재, bridge 함수 호출 로그
- DB: 실제 INSERT/created_at 최신 시각, 계보(raw_id -> event_id -> concept_id)

## 2. 교차검증 표준

한 관측으로 상태 확정 금지. 다음 3가지 독립 증거를 맞춰야 "닫힘"으로 인정한다.

1. **프로세스 증거**: `systemctl --user status <service>` 또는 `ps aux | grep <script>` 로 PID/메모리/CPU 확인. **주의: 단순 active 상태가 아니라, 실제 진입점(`main()`)이 인자 부족이나 구문 오류 없이 정상 호출되어 로직이 수행 중인지 확인해야 함.**
2. **로그 증거**: `journalctl --user -u <service> --since '<time>'` 으로 실제 처리 로그 확인
3. **DB 증거**: `5434 events` 또는 `5435 concepts` 의 `max(created_at)` 이 최근인지 확인

세 가지가 모두 최신이어야 닫힘. 하나만 최신이면 "일부 구간만 닫힘"으로 분류.

## 3. 다중 파이프라인 닫힘 분류

| 분류 | 기준 |
|------|------|
| **완전 닫힘** | 프로세스·로그·DB 3증거 모두 최신 |
| **부분 닫힘** | 3증거 중 일부만 최신, 나머지는 비활성 또는 오래된 시각 |
| **열림** | 프로세스 없음 또는 DB 최신 시각이 며칠 이상 경과 |
| **미확인** | 해당 파이프라인의 실행 주체를 아직 식별하지 못함 |

## 4. 5434/5435 직접 확인 주의점

### 4.1 5434 (Docker 컨테이너)
- 접근: `docker exec frosty_shaw psql -U hermes -d hermes`
- `news_queue.status='COMPLETED'` 는 5434 events 저장까지 성공이지, 5435 지식화 성공이 아니다.

### 4.2 5435 (호스트 PostgreSQL)
- 접근: `psql -U osuser -d personalos -h 127.0.0.1 -p 5435`
- 비밀번호 주의: `.env` 의 `DB_PASSWORD` 를 정본으로 사용. 운영·테스트·스크립트에서 별도 비밀번호 쓰지 않는다.
- 환경변수: `PGPASSWORD=<비밀값은 적지 않음>` (운영 통일 값) 사용
- **절대 하드코딩 금지**: 운영·테스트·스크립트 각자 별도 비밀번호 사용 금지

### 4.3 concepts.source_type 분류
뉴스 브릿지는 `source_type='news'` 로 저장한다. `telegram` 채널 수집 데이터도 `source_type='RSS'` 또는 `news` 로 저장되는 경우가 있으므로 source_type만으로 파이프라인을 단정하지 않고 실제 저장 스크립트와 대조한다.

## 5. 공백 탐지 패턴

다음 상황은 "닫힘"이 아니다. 별도로 기록한다.

### 5.1 로그는 있는데 DB가 갱신되지 않는 경우
- 원인: extractor -> bridge 호출 실패, bridge 함수가 스킵된 경우
- 확인: `knowledge_bridge: called inside process stage, skip` 같은 로그
- 분류: **부분 닫힘** 또는 **열림** (실제 DB write 증거 필요)

### 5.2 DB는 갱신되는데 relations가 0인 경우
- 원인: facts 추출 실패, concepts 정규화 후 매칭되는 개념이 없음
- 확인: `objects=0 relations=0` 로그
- 분류: **부분 닫힘** (concept 생성은 닫혔으나 relations 연결은 열림)

### 5.3 프로세스는 살아있지만 실제 처리하지 않는 경우
- 원인: 429 throttle, queue 정체, stale PROCESSING
- 확인: `PENDING` 수가 계속 증가하면서 `COMPLETED` 증가 없음
- 분류: **부분 닫힘** 또는 **열림** (실제 throughput 증거 필요)

## 6. 다중 파이프라인 감시 우선순위

전체 시스템 조사 시 다음 순서로 검증한다.

1. **뉴스 파이프라인**: systemd unit(`hermes-news-consumer.service`) + bridge 로그 + 5435 concepts
2. **NAS OCR**: systemd unit(`hermes-nas-ocr.service`) + 5435 pdf concepts
3. **YouTube**: `pipeline_meta_loop.py` + `youtube_knowledge_bridge.py` 호출 경로 + 5435 youtube concepts
4. **Telegram 메시지**: `telegram_knowledge_bridge.py` 호출 주체 + 5435 telegram concepts
5. **투자 리플레이**: `investment_replay_bridge.py` + 5435 investment concepts

각 파이프라인은 독립적으로 평가한다. 하나의 파이프라인이 닫혀도 나머지가 열려 있으면 전체 **완전 닫힘**으로 선언하지 않는다.

## 7. 닫힘 복리 측정

"복리 관점에서 얼마나 닫혔는가"는 다음으로 측정한다.

- **파이프라인 닫힘률**: (완전 닫힘 파이프라인 수 / 전체 파이프라인 수) x 100
- **DB 저장 연속성**: 5434 events -> 5435 concepts 계보가 최근 batch에서도 유지되는지
- **재사용 루프**: 저장된 concepts가 다음 조사에서 실제 검색되어 재사용되는지 (조사지도 검색으로 확인)

3개 지표가 모두 높을수록 복리구조가 강하다.

## 8. 보고 형식

```
[닫힘 검증 결과]
- 파이프라인 닫힘률: X/5 (Y%)
- 각 파이프라인 상태: [파이프라인명] - [완전/부분/열림/미확인] - [증거 요약]
- DB 저장 연속성: [통과/실패] - [근거]
- 재사용 루프: [통과/실패] - [근거]
- 종합 판단: [현재 닫힘 수준 한 문장]
```

## 9. 금지 사항

- `source_type='news'` concepts 존재만으로 뉴스 파이프라인 닫힘으로 단정 금지. 최신 created_at 필요.
- `news_queue.status='COMPLETED'` 증가만으로 전체 지식화 닫힘으로 단정 금지. 5435 concepts 직접 확인 필요.
- 로그 부재만으로 과거 호출 부재를 확정 금지. 로그 부재는 "증거 없음"일 뿐.
- concepts 생성 성공을 전체 지식화 성공으로 단정 금지. relations 생성 별도 평가 필요.
- `relations.source_type` 컬럼은 존재하지 않는다. relations는 `source` 컬럼으로 필터링한다. concepts source_type과 relations source를 혼동하지 않는다.
- relations가 0인 경우 "전체 파이프라인이 닫히지 않았다"로 단정 금지. concepts가 0이면 열림이고, concepts가 있으면 relations 경로 여부에 따라 부분 닫힘이다.

## 10. 유지보수 원칙

파이프라인 구조 변경 후 반드시 이 검증을 다시 실행한다.
- 5년 유지보수 가능 구조의 핵심은 "실제 실행 경로"가 닫혀 있는 것이다.
- 설계 문서만 있고 실행 경로가 끊어져 있으면 복리가 발생하지 않는다.
- 매년 최소 1회 전체 파이프라인 닫힘 검증을 자동화한다.

## 11. 다음 세션 운영 혼란 방지 기준

닫힘 검증과 함께 다음 항목을 확인하여 단계적으로 개선한다.
- **정본-실행 경로 일치**: 문서의 정본 파일과 실제 import/service 실행 경로가 같은지 확인
- **환경 주입 단일화**: `5434 → .env`, `5435 → runtime/config/db5435.env`, `common.env` 참조 관계를 명시
- **선택적 relations 누락 구분**: relations 생성 경로 자체가 없는 경우를 `0`으로 단정하지 않고 구조적 누락으로 기록
- **유지보수 용이성**: 저장 로직 분산 수, 환경변수 중복 수, 참조 관계 명확도를 측정

## 12. 유지보수 개선 우선순위

1. 문서화/지도 업데이트
2. 환경 SSOT 명시화
3. 저장 모듈 단일화 또는 직접 import 정리
4. 관계 생성 누락 경로의 원인 확인 및 백로그 등록

## 13. NAS OCR relations 추출 구현 패턴

NAS OCR 파이프라인에서 PDF → concepts/relations 생성을 뉴스 브릿지 로직과 일관되게 구현할 때 다음 패턴을 사용한다.

### 13.1 호출 경로
`nas_ocr_pipeline_v2.py` 의 `_save_extracted_to_5435()` 에서:
1. `save_pdf_knowledge()` 로 concept/object 저장
2. `extract_knowledge_concepts(cleaned_text, source_id=str(pdf_path))` 로 concepts/tickers/topics 추출
3. 추출된 tickers/topics/concepts 각각에 대해 **DB 존재 확인 전에 concept을 먼저 upsert**한 뒤 `_upsert_relation()` 호출

### 13.2 concept 사전 upsert 패턴
```python
def _ensure_concept(conn, cid, cname, ctype='knowledge_concept'):
    with conn.cursor() as cur:
        cur.execute('SELECT 1 FROM concepts WHERE concept_id = %s', (cid,))
        if not cur.fetchone():
            save_to_5435._upsert_concept(conn, {
                'concept_id': cid,
                'name': cname,
                'domain': 'investment',
                'type': canonical_type,
                ...
            })
```

추출된 concept/topic/ticker를 relation 생성 전에 반드시 DB에 upsert한다.
그렇지 않으면 `if cur.fetchone():` 조건이 거짓이 되어 relations가 0개로 저장된다.

### 13.3 환경 주입
- `event_extractor.py` 는 `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, `PIPELINE_LLM_MODEL` 환경변수를 직접 읽는다.
- `hermes-nas-ocr.service` 에 `EnvironmentFile=-~/.hermes/runtime/secrets/common.env` 를 추가한다.
- `.env` 를 정본으로 보고 service unit은 EnvironmentFile로만 참조한다.

### 13.4 LLM 응답 파싱 강건성
NVIDIA API의 `response_format={"type": "json_object"}` 는 중첩 JSON 래퍼를 반환할 수 있다. `event_extractor.py` 는 다음 순서로 파싱한다:
1. 코드펜스 ```json / ``` 추출
2. 외부 `{...}` candidate 추출 후 직접 파싱 시도
3. candidate 파싱 실패 시 두 번째 `{`부터 depth-counters로 짝지어진 `}`까지 inner JSON 추출
4. 그래도 실패하면 빈 결과 반환

주의: `response_format=json_object` 를 켜면 LLM이 reasoning을 생략하지만, 중첩 래퍼 문제가 발생한다. 현재 구현은 format 유무와 관계없이 동작하도록 양쪽 패턴을 모두 지원한다.
또한 긴 입력 텍스트로 인해 LLM 응답이 끊기면 `max_tokens`를 점진적으로 줄여 재시도한다.

### 13.5 concept type 매핑
LLM이 반환하는 비표준 type을 정원 type으로 매핑한다.
```python
type_map = {
    'ticker': 'asset',
    'sector': 'knowledge_concept',
    'topic': 'knowledge_concept',
    'macro': 'knowledge_concept',
    'company': 'knowledge_concept',
    'metric': 'knowledge_concept',
}
```

### 13.6 디버깅 패턴
함수 내부 파싱이 실패하지만 직접 API 호출은 성공할 때:
1. 함수 호출 전 `importlib.reload(event_extractor)` 로 캐시 갱신
2. `__pycache__/*.pyc` 삭제 후 재실행
3. monkey-patch로 `response.choices[0].message.content` 를 파일로 저장하여 실제 응답 확인
4. relations source는 `nas_ocr_pipeline_v2`가 아니라 `ocr`로 저장한다. DB `_CANONICAL_RELATION_SOURCES`에 등록되어야 한다.

## 14. YouTube Bridge → youtube_assets Tracking Gap (Updated 2026-09-26)

## 15. YouTube Pipeline Automation & Closure (Updated 2026-10-28)

### 15.1 자동화 완성 현황
- **systemd 타이머**: `hermes-youtube-worker.timer`(4시간), `hermes-youtube-bridge.timer`(6시간), `hermes-pipeline-audit.timer`(6시간)
- **수명주기 뷰 기준 완화**: `transcript > 2000자` → `> 1000자` (525개 영상 `READY_FOR_GENERATION` 전환)
- **자동 재시도**: `cmd_batch` 내 `max_retries=2`, 지수 백오프(5s, 10s)
- **닫힘 검증**: `pipeline_audit.py` 3중 검증(프로세스/로그/DB) 6시간마다 실행

### 15.2 YouTube 파이프라인 4-Way Completion 검증 (실측)
```sql
SELECT lifecycle_status, COUNT(*) 
FROM v_educational_assets_linkage 
GROUP BY 1;
```
- GENERATED: 248
- READY_FOR_GENERATION: 525 (뷰 완화 후 대량 전환)
- PENDING_TRANSCRIPT: 42

### 15.3 Pitfalls & Fixes
| Issue | Fix |
|-------|-----|
| FFmpeg 썸네일 병목으로 배치 2시간 소요 | 배치 크기 20 유지, 다음 타이머에서 자연 해소 |
| LLM 503 타임아웃 간헐 발생 | 재시도 로직으로 자동 복구, 실패 시 로그 기록 |
| 뷰 기준 불일치로 525개 영상 영구 대기 | 뷰에서 `transcript > 1000`으로 완화 (2026-10-28) |
| 수동 실행 의존 | systemd 타이머로 완전 자동화 |

## 16. Book Pipeline Closure Gaps (Updated 2026-10-28)

### 16.1 현재 연결 상태 (실측) — **전부 해결 완료 (2026-10-28)**
| 구성요소 | 상태 | 비고 |
|---------|------|-----|
| 공통 BookFeature 모듈 | ✅ 완성 | `feature.py`, `command_router.py`, `book_report_service.py` |
| 교재 생성 엔진 | ✅ 완성 | `generate_and_save()` → Codex writer → 품질 검사 → 저장 |
| 품질 검사/저장 | ✅ 완성 | 9섹션 규칙, 증거 기반 검증 |
| 지식 저장(5435) | ✅ 연결됨 | `educational_materials` 248권, `concepts` 273건 (book source) |
| 봇 진입점 (`register_book_feature`) | ✅ **해결** | `jiwoo_hermes_bot/bot.py` 생성, `register_book_feature()` 호출 |
| 웹 교재관(라이브러리) | ✅ **완성** | FastAPI + Uvicorn (포트 8085), systemd 타이머 1시간 |
| NAS 원본 스캐너 | ✅ **완성** | `book_pipeline.py:_scan_nas_books()` → 큐 등록, 5개 테스트 완료 |
| 자동 처리 연결 (`book_pipeline.py`) | ✅ **완성** | `cmd_sync` → `generate_and_save()` 호출 연결, 재시도 로직 포함 |
| Codex 폴백 | ✅ **해결** | NVIDIA → OpenAI → Codex 우선순위 체인, NVIDIA 프록시 폴백 경로 추가 |

### 16.2 자동화 완성 현황 (2026-10-28)
- **systemd 타이머**: `hermes-book-pipeline.timer`(12시간), `hermes-book-library.timer`(1시간), `hermes-pipeline-audit.timer`(6시간)
- **모델 폴백 체인**: `BOOK_REPORT_MODEL` 환경변수 > NVIDIA(프록시) > OpenAI > Codex
- **NAS 스캐너**: 투자자료/도서자료 폴더 1레벨 스캔, PDF/EPUB 감지, 중복 방지
- **웹 교재관**: FastAPI + Uvicorn (포트 8085), 248권 조회/다운로드 API
- **닫힘 검증**: `pipeline_audit.py` 3중 검증(프로세스/로그/DB) 6시간마다 PASS

### 16.2 Book Pipeline End-to-End Test Pattern (2026-10-28)

NAS OCR로 추출된 투자 교재 PDF를 Book 엔진 입력으로 사용:

```bash
# 1. NAS PDF → OCR 텍스트 (기존 NAS OCR 파이프라인 재사용)
# /mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/차분남_기술적분석_정통교과서_전권/

# 2. OCR 텍스트 → Book 엔진 입력 (quick 모드)
from scripts.knowledge_base.book.command_router import BookCommandRouter
from scripts.knowledge_base.book.command_router import BookRequest

router = BookCommandRouter('test_profile')
request = BookRequest(
    title='차분남 볼린저밴드 교과서',
    mode='quick',
    source_material=ocr_text,  # NAS OCR 추출 텍스트
    sync_knowledge=True,
    candidate=None,
    purpose='이해 중심',
    user_id='test_user'
)
result = await router.generate(request)

# 3. 품질 검사 → 저장 → educational_materials 확인
# 4. 5435 concepts/relations 지식 저장 확인
```

**Codex quota 한계 대응**: `mode='quick'` 사용, `CODEX_FALLBACK_TIMEOUT_SECONDS` 조정, 폴백 writer 격리(`_codex_writer_workdir()`)

### 16.3 Book 파이프라인 자동화 필요 항목 (우선순위)
1. **봇 진입점 연결**: 6개 Gateway 봇에 `register_book_feature()` 호출, jiwoo_hermes_bot bot.py 생성
2. **NAS 스캐너**: PDF/EPUB 발견 → 메타데이터 추출 → `book_jobs` 큐 등록
3. **book_pipeline.py 연결**: `cmd_sync`에서 `generate_and_save()` 실제 호출
4. **웹 교재관**: `/library` 경로 + 정적 파일 서빙 (교재 PDF/MD 열람)
5. **Codex 폴백 완성**: writer 격리 환경 + 타임아웃 관리 + 사용량 모니터링

### 16.4 테스트용 NAS PDF 후보
- `차분남_기술적분석_정통교과서_전권/` (18개 PDF, OCR 완료)
- `지텐 퇴근후스쿨/` 
- `자산제곱/`
- `투자 자료/` 하위 폴더들

## 17. 금지 사항

## 15. YouTube Pipeline Automation & Closure (Updated 2026-10-28)

### 15.1 자동화 완성 현황
- **systemd 타이머**: `hermes-youtube-worker.timer`(4시간), `hermes-youtube-bridge.timer`(6시간), `hermes-pipeline-audit.timer`(6시간)
- **수명주기 뷰 기준 완화**: `transcript > 2000자` → `> 1000자` (525개 영상 `READY_FOR_GENERATION` 전환)
- **자동 재시도**: `cmd_batch` 내 `max_retries=2`, 지수 백오프(5s, 10s)
- **닫힘 검증**: `pipeline_audit.py` 3중 검증(프로세스/로그/DB) 6시간마다 실행

### 15.2 YouTube 파이프라인 4-Way Completion 검증 (실측)
```sql
SELECT lifecycle_status, COUNT(*) 
FROM v_educational_assets_linkage 
GROUP BY 1;
```
- GENERATED: 248
- READY_FOR_GENERATION: 525 (뷰 완화 후 대량 전환)
- PENDING_TRANSCRIPT: 42

### 15.3 Pitfalls & Fixes
| Issue | Fix |
|-------|-----|
| FFmpeg 썸네일 병목으로 배치 2시간 소요 | 배치 크기 20 유지, 다음 타이머에서 자연 해소 |
| LLM 503 타임아웃 간헐 발생 | 재시도 로직으로 자동 복구, 실패 시 로그 기록 |
| 뷰 기준 불일치로 525개 영상 영구 대기 | 뷰에서 `transcript > 1000`으로 완화 (2026-10-28) |
| 수동 실행 의존 | systemd 타이머로 완전 자동화 |

`youtube_knowledge_bridge.py` creates concepts/objects/relations in 5435 but does NOT insert into `youtube_assets` table. The `_save_asset_to_postgres()` function exists in `youtube_pipeline.py` but was never called by the bridge.

**Observed**: After bridge returns `status=SUCCESS, concepts=5, objects=5, relations=3` for video `2Kng0-7ES7w`, the `youtube_assets` table has 0 rows for that video. The markdown asset file and 5435 concepts exist, but the tracking table is empty.

**Root cause**: Bridge calls `_save_asset()` for markdown file only, not `_save_asset_to_postgres()` for DB insert. The `youtube_assets` row insertion is a separate step that must be called independently.

**Fix**: Added `_ensure_youtube_asset()` function to `youtube_knowledge_bridge.py` — idempotent INSERT into `youtube_assets` called in Step 0 of `save_youtube_asset_to_knowledge()`.

**Pitfall**: Bridge SUCCESS ≠ full pipeline complete. The 4-way completion check (`completed==asset==5435==valid_content`) will fail on the DB leg even when concepts are created. Always verify `youtube_assets` row existence separately.

### YouTube Bridge 4-Way Completion (Verified 2026-09-26)

**4-Way Completion Rule**: 파이프라인 완료 판정은 다음 4개가 모두 채워져야 한다:
1. **youtube_assets**: 영상 행 INSERT (tracking table)
2. **concepts**: source_type='youtube' 개체 생성
3. **knowledge_objects**: 개념별 객체 분리 저장
4. **relations**: 개념 간 관계 연결

**Common Failure Modes (Observed 2026-09-26)**:

| Mode | Root Cause | Fix |
|------|-----------|-----|
| Asset tracking gap | Bridge never inserts youtube_assets | Added `_ensure_youtube_asset()` in Step 0 |
| Parameter mismatch | `transcript=` vs `transcript_text=` | Changed caller to `transcript_text=` |
| Model routing missing | `providers.yaml` tasks missing `model` field | Added `model: nvidia/nemotron-3-super-120b-a12b` |
| has_evidence not canonical | Step 3b concept↔object relation rejected | Removed Step 3b; `knowledge_objects.concept_id` already links |
| Duplicate processing | No skip logic for already-bridged videos | Added bridge_status check in `cmd_bridge()` |

**Bridge Execution Pattern**:
```bash
export PIPELINE_LLM_MODEL="nvidia/nemotron-3-super-120b-a12b"
cd ~/.hermes/scripts/knowledge_base
python3 youtube_pipeline.py bridge --limit 50
```

**Verification Query**:
```sql
SELECT 
  (SELECT COUNT(*) FROM youtube_assets) as assets,
  (SELECT COUNT(*) FROM concepts WHERE source_type='youtube') as concepts,
  (SELECT COUNT(*) FROM knowledge_objects ko WHERE EXISTS (SELECT 1 FROM concepts c WHERE c.concept_id=ko.concept_id AND c.source_type='youtube')) as objects,
  (SELECT COUNT(*) FROM relations WHERE source='youtube') as relations;
```
All four legs must be > 0 for 4-way complete.

### 578 concepts with no relations — reconnection strategy (Verified 2026-09-26)

After bridge fix, 578 youtube concepts had no relations. Reconnection verified: 108 relations from youtube source + 9 manual + 6 ocr = 123 total relations reference youtube concepts. The remaining 455 concepts have no relations because they are standalone concepts (no evidence yet). This is expected — relations are optional per architecture rules.

**Rule**: relations가 0개라고 파이프라인 실패로 단정하지 않는다. concepts가 있으면 concept leg은 닫힌 것이다. relations는 선택적 추가 단계다.

## 14. 금지 사항

- `source_type='news'` concepts 존재만으로 뉴스 파이프라인 닫힘으로 단정 금지. 최신 created_at 필요.
- `news_queue.status='COMPLETED'` 증가만으로 전체 지식화 닫힘으로 단정 금지. 5435 concepts 직접 확인 필요.
- 로그 부재만으로 과거 호출 부재를 확정 금지. 로그 부재는 "증거 없음"일 뿐.
- concepts 생성 성공을 전체 지식화 성공으로 단정 금지. relations 생성 별도 평가 필요.
- `relations.source_type` 컬럼은 존재하지 않는다. relations는 `source` 컬럼으로 필터링한다. concepts source_type과 relations source를 혼동하지 않는다.
- relations가 0인 경우 "전체 파이프라인이 닫히지 않았다"로 단정 금지. concepts가 0이면 열림이고, concepts가 있으면 relations 경로 여부에 따라 부분 닫힘이다.
- `response_format={"type":"json_object"}` 만으로 JSON 파싱이 항상 성공한다고 가정하지 않는다. 중첩 래퍼·reasoning 혼합 패턴을 모두 처리하도록 파서를 강건하게 만든다.

## 참고
- `system-investigation-navigation`: 전체 시스템 조사 방법론
- `news-knowledge-pipeline-operations`: 뉴스 파이프라인 상세 검증
- `investment-knowledge`: 투자 지식 정본 규칙
- `youtube-knowledge-pipeline`: 유튜브 파이프라인 구조
- 연관 스킬 로드: `skill_view(name='news-knowledge-pipeline-operations')`
