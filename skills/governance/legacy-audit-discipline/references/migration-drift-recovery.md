# Migration Drift Recovery

migration drift는 구조 전환 중 symlink가 실파일로 분리되면서 동일 이름 파일이 profile-local과 global canonical 양쪽에 생기는 현상이다.

## Detection

조건:
1. profile-local에 실파일 존재
2. global canonical에도 동일 이름 파일 존재
3. 과거 세션 기록에 심링크 흔적 존재

## Recovery Order

1. 운영 코드/스킬 참조 확인
2. loader 우선순위 확인
3. hash 비교
4. 조치:
   - 동일 hash → 심링크 복원
   - hash 불일치 → 내용 재검토 후 canonical 승인 또는 별도 관리
   - canonical 없음 → profile-local을 canonical로 승격 또는 archive_review

## Pitfall

삭제 우선 금지. loader가 profile-local 실파일을 우선하면 삭제 전 운영 영향 평가 필요.