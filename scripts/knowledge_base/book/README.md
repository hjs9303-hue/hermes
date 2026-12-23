# Book Feature SSOT

이 디렉터리만 독서 기능의 정본이다.

## 유일한 진입점

모든 봇은 다음 한 줄로 기능을 등록한다.

```python
from scripts.knowledge_base.book.feature import register_book_feature

register_book_feature(bot, PROFILE_NAME, is_authorized)
```

봇 파일에 `/book` 처리, `bookmode:*` callback, 책 생성·저장 로직을 직접 추가하지 않는다.

## 사용자 인터페이스

명령어는 `/book` 하나만 사용한다.

```text
/book 책 제목
```

`/book`만 입력하면 제목을 받고, `/book 책 제목 저자 출판사`를 입력하면
바로 판본 후보를 찾는다. 사용자는 판본 하나만 선택한다.

그 뒤 파이프라인은 공개 서지와 목차를 먼저 확정하고 장별 근거 지도를 만든다. 이후 미확인 범위만
유튜브 자막·저자 인터뷰·공개 해설로 보강한다. 서점에 없는 책도 내용 근거가 충분하면 진행하며,
검증을 통과한 논지 중심 리포트와 PDF·Markdown만 실제 첨부로 전송한다. 책과 대화,
복습, 추천, 지식 연결까지 같은 Book 계약 안에서 이어진다. 세부 불변 조건은
`BOOK_PRINCIPLES.md`를 따른다.

## 책임

| 파일 | 책임 |
|---|---|
| `feature.py` | 봇 등록, 명령·callback 처리, 결과 전송 |
| `command_router.py` | 입력 파싱과 생성 요청 검증 |
| `inline.py` | 버튼 배치와 callback 규격 |
| `session.py` | 영속 대기 상태 |
| `book_report_service.py` | 기존 생성 엔진 호환 facade |
| `evidence_snapshot.py` | 모델과 분리된 근거 카드·지문 고정 |
| `coverage_map.py` | 목차·장별 확인 상태와 발행 범위 결정 |
| `writer_adapter.py` | 교체 가능한 집필 모델 호출 경계 |
| `writer_contract.py` | 모델이 반환한 근거 ID·URL의 소유권 검증 |
| `claim_evidence_validator.py` | 주장과 실제 발췌의 의미 연결 검증 |
| `learning_context.py` | 책 근거·교육용 풀이·AI 가상 예시 분리 |
| `evidence_quality.py` | URL 개수와 분리된 근거 충실도 평가 |
| `report_quality.py` | 교재의 학습 가치 독립 평가 |
| `report_composer.py` | 검증된 주장으로 학습·복습 표면 조립 |
| `book_report_validator.py` | 저장 전 검증과 저장 |

## 레거시

다음 구현은 새 기능의 정본이 아니다.

- `profiles/*/bot.py` 안의 기존 `cmd_reading_report`
- `bookmode:*`
- `bookrefresh`
- 봇별 `generate_and_save` 직접 호출

레거시 코드는 마이그레이션 동안만 보존하며 새 기능 수정 대상에서 제외한다.

## 완료 조건

9개 프로필이 모두 `register_book_feature()`를 한 번만 호출하고,
개별 `/book` handler가 0개가 되면 통합 완료로 판정한다.

## 릴리즈 운영 계약

Book은 다음 상태 전이만 허용한다.

```text
idle → await_title → await_candidate → collecting_and_generating → completed
  └────────────────────────────────────────────────────────────── cancel
```

- 모든 상태는 `session.py`가 관리하며 10분 후 만료된다.
- `feature.py`는 Telegram 어댑터이고, 생성은 `BookCommandRouter` 하나만 호출한다.
- 판본 선택 뒤에는 서지·목차를 먼저 확정하고, 장별 공백에 맞춰 자막·공개 해설을 구분해 수집한다.
- 생성 실패 결과는 저장·완료로 보고하지 않는다.
- 완료 상태는 제목과 모드를 보존해 `refresh`를 다시 실행할 수 있다.
- 봇 파일에는 기능 로직을 추가하지 않는다. 다음 세션의 작업자는 이 문서와 계약 JSON을 먼저 읽는다.

장기 유지보수 기준은 `BOOK_PRINCIPLES.md`, `runtime/registry/book_feature_contract.json`,
이 문서의 상태 전이를 함께 변경하는 것이다. 셋 중 하나만 변경하면 릴리즈로 간주하지 않는다.
