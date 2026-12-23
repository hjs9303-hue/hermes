# F01: 호출자/구현체 계약 불일치 (2026-09-19, 수정 적용 완료)

## 문제 (이력)
세 bot이 `process_youtube_textbook`을 import하지만 실제 함수는 `build_and_deliver_textbook`. 반환 형식도 불일치: 호출자는 `{"ok": bool}` 기대, 서비스는 `None` 또는 `{"status": ...}` 반환.

## 실측 증거 (수정 전)

### 호출자 (3곳)
- `profiles/hermes_antigravity_bot/bot.py:884` — `from scripts.knowledge_base.youtube_textbook_service import process_youtube_textbook`
- `profiles/hermes_codex_bot/bot.py:905` — 동일
- `hermes-agent/gateway/slash_commands.py:3294` — 동일

### 실제 함수
- `scripts/knowledge_base/youtube_textbook_service.py:89` — `async def build_and_deliver_textbook(...) -> None`
- 모든 성공 경로가 `return`만 수행 (None 반환)
- `stage=completed`를 반환하지만 키는 `stage`이지 `ok`가 아님

### 결과
- ImportError가 아닌 실행 시 `res.get("ok")` → None → `not None` = True → 항상 "실패"로 처리
- builder가 성공해도 서비스 단계에서 실패로 전환됨

## 수정 (2026-09-19 적용 완료)
1. `build_and_deliver_textbook`의 모든 return 경로에 `{"ok": bool, "stage": str, "error": str, "pdf_path": str, "markdown_path": str}` 추가
2. `process_youtube_textbook` 래퍼 추가: None→`{"ok": True, "stage": "completed"}`, 예외→`{"ok": False, "stage": ..., "error": ...}`
3. 상태 머신 제약 확인: FAILED_FINAL→RUNNING 불가 (이미 FAILED_FINAL인 job은 재실행 불가)

## 현재 상태
- 세 bot 모두 `process_youtube_textbook` 호출로 일관
- 반환 형식 `{"ok": bool, ...}`으로 교재 성공/실패 판단 정상 동작
- `jiwire_hermes_bot` bot.py도 동일 래퍼 사용

## 패턴 (다른 파이프라인에도 동일 적용 가능)
1. 호출자가 import하는 함수 이름과 실제 정의된 함수 이름을 대조
2. 반환 형식: 호출자가 기대하는 키(setting/res.ok 등) vs 실제 반환 키(stage/status/ok) 교차 확인
3. 래퍼 함수로 계약 맞추기: 기존 함수 유지, 새 래퍼에서 기대 형식으로 변환
4. 래퍼에서 None→{"ok": True, "stage": "completed"} 매핑, 예외 경로도 {"ok": False, "stage": ..., "error": ...} 일괄 반환

## 검증
- py_compile 통과
- import 성공 확인
- invalid URL→{"ok": False, "stage": "input_error"}
- bad format→{"ok": False, "stage": "transcript_missing"}