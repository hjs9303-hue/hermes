# 2026-09-14 GPT 차트 공통 구조 세션 회고

## 범위

기존 정본 차트 PNG 위에 GPT식 시나리오 오버레이를 적용하고, TSLA·AAPL·BTC-USD에서 공통 레이아웃과 자동 경로를 검증했다.

## 확정된 사실

- 정본 차트 생성 진입점은 `scripts/chart_delivery.py`와 `scripts/investment/stock_technical_report_engine.py`다.
- 오버레이 정본은 `skills/ops/gpt-style-chart-analysis/scripts/render_liquidity_overlay.py`다.
- HERMES 종합진단은 일봉 하단 좌측, 시나리오 카드는 공통 `bottom_row` 레이아웃으로 배치한다.
- 상승·하락 경로는 점선 화살표로 분리하고, 근거 없는 rationale은 렌더링하지 않는다.
- AAPL과 BTC-USD에서 엔진 산출물, 실제 지지·저항, 축 변환 메타데이터, 오버레이 렌더링을 실행 검증했다.
- BTC-USD의 1,000 이상 가격이 원화로 표시되던 오류를 숫자 크기가 아닌 시장 식별자 기준 통화 판정으로 교정했다.
- 일봉 렌더러는 `*.daily_chart.png.meta.json`에 축 범위와 plot bbox, 현재가, 지지·저항을 저장하고 공통 서비스가 이를 사용한다.

## 5Why 메타루프

1. 종목이 바뀔 때마다 좌표를 다시 조정했다.
2. 시나리오 경로와 가격·축 변환이 하나의 정본 계약으로 연결되지 않았다.
3. 오버레이가 샘플 컴포넌트로만 존재하고 `/chart` 전달 경로에 자동 연결되지 않았다.
4. 이미지 좌표와 엔진 실측 데이터 사이의 메타데이터 계약이 없었다.
5. 생성·표시·전송을 하나의 실행 경로로 검증하는 규칙이 설계되지 않았다.

## 최소 교정

- 엔진이 일봉 축 변환 메타데이터를 저장한다.
- `scenario_overlay_service.py`가 실제 가격 레벨을 공통 이미지 좌표로 변환한다.
- `chart_delivery.py`가 정본 일봉 생성 후 오버레이를 적용한다.
- 실패 시 기본 차트를 전송하고 브리핑에 실패 사실을 기록한다.
- 수동 좌표 대신 `auto_scenario`와 `bottom_row`를 기본 계약으로 사용한다.
- 근거 라벨은 자동 충돌 회피하며, 시나리오선은 추세선과 점선으로 구분한다.

## 남은 위험

- 현재 오버레이 데이터 자동 생성은 일봉 핵심 지지·저항 중심이며, FVG·스윕·오더블록 자동 공급은 별도 upstream 계약이 필요하다.
- 실제 Telegram `/chart` 전체 사용자 경로는 서비스 중단 없이 호출 가능한 테스트 범위가 제한되어, 이번 검증은 엔진→메타데이터→오버레이와 Codex 프로필 파일 전송으로 분리 기록한다.
- 기존 다중 gateway 프로세스 구조는 이번 차트 작업 범위에서 변경하지 않았다.

## 재발 방지

- 이미지 좌표를 직접 하드코딩하지 않고 엔진 메타데이터에서 계산한다.
- 새 종목 교차 검증은 미국 주식 1개와 코인 1개를 최소 기준으로 한다.
- 통화 표기는 가격 크기가 아니라 시장 식별자로 결정한다.
- 기본 차트 생성 실패와 오버레이 실패를 분리하고 모두 사용자에게 표시한다.

## 세션 종료 게이트 결과

- 코드·문서·심볼릭 링크 검증: 12/12 통과.
- 하베스트 32건 및 중복 제거 13/13 통과.
- 런타임 검증: 16/20 통과.
- 최초 실패 원인: `runtime_services.yaml`과 실제 멀티플렉스 구조가 서로 다른 게이트웨이를 정본으로 선언했고, 개별 서비스 3개가 실제로 중복 실행 중이었다.
- 교정 완료: `runtime_services.yaml`, 운영 점검기, 서비스 레지스트리, Telegram health check, 세션 검증기, 런타임 신원 검증기를 공유 gateway 정본으로 통일했다.
- 교정 완료: 중복 `dispatch`, `supervisor`, `jiwoo_investing` 서비스를 정지하고 재발 플래그 `runtime/flags/enable-individual-gateway-units`를 제거했다. 공유 gateway와 7개 worker는 유지됐다.
- 재검증: `hermes_architecture_gate.py` PASS, 공유 gateway active, 개별 gateway 비활성 확인.
- 추가 실측: 초기 중복 서비스 정지 직후 공유 부모의 `dispatch/supervisor` 워커가 Telegram 충돌 재시도 한도에 걸려 일시적으로 5개만 살아 있었다. 공유 gateway 단독 재기동 후 7개 worker 모두 동일 부모 PID 아래 복구됐고, 개별 gateway active는 0개로 재확인했다.
- 메타루프 교정: 서비스 상태 PASS만으로 worker 수를 추정하지 않고 `부모 PID → profile worker 7개`를 종료 게이트의 필수 증거로 추가해야 한다.
