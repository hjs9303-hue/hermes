# Deprecated Move Without Intent Documentation — 2026-08-06

## 문제
다른 세션이 `사용 중지_verification_20260806/`, `사용 중지_lock_20260806/`로 파일을 이동했지만:
- module_registry.yaml 표준_path가 업데이트되지 않음
- 이동 이유/의도 문서가 없음
- 다음 세션에서 "파일 없음"으로 인식하고 복원 → 의도 덮어씀

## 실측
```bash
stat archive/사용 중지_scripts_20260806/사용 중지_verification_20260806/module_identity_verify.py
# Modify: 2026-08-06 06:09:06

grep "change_gate" 거버넌스/module_registry.yaml
# 표준_path: scripts/change_gate.py
```

## 교훈
1. 사용 중지 이동은 삭제가 아니라 migration event다
2. 이동 전/후로 다음을 함께 변경해야 한다:
   - README.md로 이동 이유/의도/새 표준 경로 기록
   - module_registry.yaml 표준_path 업데이트
   - session_end_verify가 사용 중지 디렉터리 존재 시 경고
3. 의도 문서 없이 사용 중지 이동한 것은 "미완료 작업"으로 간주
4. 다른 세션의 작업을 발견했을 때 즉시 복원하지 말고 먼저 맥락 확인

## 적용 규칙
- DEPRECATED_MOVE_INTENT_REQUIRED: 거버넌스/knowledge/DECISION/DECISION-20260806-change-safety-정책.md
- P11_사용 중지_move_without_intent: 거버넌스/knowledge/recurring_problem_patterns.yaml
