# Post-Absorption Utilization Audit

외부 repo 패턴 흡수 후, 규칙이 실제 코드에 연결되었는지 감사하는 체크리스트.

## 사용 시점
- `external-repo-pattern-absorption` 워크플로우 Step 6 완료 직후
- 사용자가 "더 활용할 방법 찾아봐"라고 요청한 경우

## 감사 질문 4가지

1. **규칙만 있고 실행 코드가 없는 패턴**은 없는가?
   - 스킬에 "3관점 교차 검증" 규칙이 있지만 integrator 출력에 미적용
2. **신규 스크립트가 기존 워크플로우를 호출하지 않는가?**
   - `briefing_preflight_check.py`를 만들었지만 `infinite_buy_briefing.py`에서 호출 전
3. **기존 스크립트가 새 규칙을 따르지 않는가?**
   - `value_rebalancing_briefing.py`가 Decimal을 사용하지만 experiment_tracker 미사용
4. **스킬 참조 그래프가 실제 코드 참조와 일치하는가?**
   - `impact_graph.py`로 스킬→크론 참조를 검증

## 연결 우선순위

사용자는 "규칙 추가"보다 "기존 부품 연결"을 선호한다.

1. 기존 자주 쓰는 스크립트에 새 규칙 적용
2. 신규 스크립트를 기존 워크플로우에 삽입
3. 스킬 `references/`에 실제 적용 사례 기록
4. 필요시 cron job에 자동화 추가

## 환경 의존적 검증 실패 처리

검증 스크립트가 환경 의존성으로 실패하는 경우:
- 테스트 실패 원인이 "현재 환경에 모듈 없음"이라면, import 테스트를 **파일 내용 기반 검증**으로 대체한다.
- 예: `bot.libs.analysis` 없어서 `classify_market()` 실행 실패 → 파일에 `features_used` 필드가 있는지 직접 grep으로 확인
- 원칙: 검증은 **코드가 존재하고 로직이 맞는지** 확인하는 것이지, **현재 환경에서 전체 실행**하는 것이 아니다.
