---
유형: area
상태: 확정
검증상태: 검증중
마지막검증일: 2026-10-28
재검증조건: ["engine_v3.py 변경 시", "outcome_evaluator.py 변경 시"]
다음행동: "저장 원본 화면 일치 교정 운영 반영 후 META 1일 실제 결과 검증"
근거: ["/home/fred9303/.hermes/analysis/technical/telegram_chart_handler.py", "/home/fred9303/.hermes/analysis/technical/storage.py", "/home/fred9303/.hermes/analysis/technical/outcome_evaluator.py"]
영향: ["technical analysis 결과 지속성 및 평가 정확도"]
관련조사: ["2026-09-03-analysis-technical-canonical"]
관련의사결정: []
관련문제사건:
---

# investment-technical-analysis-e2e

> 단일 진실점(SSOT): 분석→저장→평가 end-to-end 경로

## 상태: 확정

- **문제**: `_persist_result()`가 `indicators["close"]`(정규화값)를 종가로 매핑해 평가가 0건이었음
- **원인**: `engine.analyze()` 결과 dict에 실제 종가 필드 없고, `_persist_result`가 df를 받지 못해 실제 종가 접근 불가
- **해결**:
  - `telegram_chart_handler.run_asset_analysis()` 결과에 `last_close` 추가
  - `_persist_result`에서 `result.get("last_close")` 매핑
  - `storage.py`에 `_json()` 직렬화 추가 (dict/list JSON 변환)
  - `storage_reader.py`에 `close`, `prediction`, `direction_predicted` 컬럼 추가
  - `outcome_evaluator.py`:
    - 단일 진입점 `run_outcome_evaluation()` 유지
    - `prediction` fallback: `judgment["prediction"]` → `row["prediction"]`
    - `details` 리스트 채우도록 변경
    - Decimal 타입 오류 수정 (`float()` 명시)
- **실행 경로**:
  - `telegram_chart_handler.py` → `_run_analysis()` → `indicators["close"]`(정규화) + `last_close`(실제 종가)
  - `_persist_result()` → `payload["close"] = last_close`
  - `storage.save_technical_result()` → `_json()` 직렬화 후 DB 저장
  - `storage_reader.fetch_versions()` → `close`, `prediction`, `direction_predicted` 반환
  - `outcome_evaluator.run_outcome_evaluation()` → 단일 진입점
- **검증**:
  - `run_asset_analysis('NVDA')` → `last_close=224.41`, `prediction=HOLD`
  - `run_outcome_evaluation(limit=3)` → `evaluated=1, details=[{...}]`
  - `cron_wrapper.sh` 6종 → 모두 PASS/exit 0
  - `investment_watchdog.timer` → active (waiting), 30분 주기
- **연결**:
  - `investment_watchdog.service` + `.timer`로 30분 주기 자동 실행
  - `cron_wrapper.sh` 6종 자동화
  - `outcome_evaluator.py` 단일 진입점으로 호출 경로 단일화

## 관련 파일

- `/home/fred9303/.hermes/analysis/technical/telegram_chart_handler.py`
- `/home/fred9303/.hermes/analysis/technical/storage.py`
- `/home/fred9303/.hermes/analysis/technical/storage_reader.py`
- `/home/fred9303/.hermes/analysis/technical/outcome_evaluator.py`
- `/home/fred9303/.hermes/scripts/investment_watchdog.py`
- `/home/fred9303/.config/systemd/user/hermes-investment-watchdog.service`
- `/home/fred9303/.config/systemd/user/hermes-investment-watchdog.timer`

## 2026-10-28 Hermes 2.0 종목 분석 연결 교정

- 현재 코드 재검증에서 최근 `technical_analysis_versions`가 `close`, `prediction`, `direction_predicted`, `observations`, `interpretation`을 저장하지 않는 계약 드리프트를 확인했다.
- `storage.py`가 기존 컬럼에 기준가격·판단·근거·무효화 조건을 저장하고 `storage_reader.py`가 1·7·30일 후 저장 일봉으로 읽기 전용 복기를 구성하도록 교정했다. 새 DB·테이블·서비스는 추가하지 않았다.
- 기존 기술 엔진의 점수 단위가 0~100에서 0~1로 축소되고 패턴·추세선이 빠지는 회귀를 재현해, 표준 모듈 결과의 `data`를 사용하고 공개 결과를 평탄화하도록 최소 교정했다.
- Hermes 2.0 기존 종목 화면에 현재 기술판단과 과거 판단 복기 조회를 추가했다. 매매 타점은 진입·손절·목표 실행계획으로 별도 유지한다.
- 검증: Python·JavaScript 문법 PASS, 관련 회귀 74 PASS, 저장 SQL 운영 스키마 `EXPLAIN` PASS, 격리 HTTP 포트에서 현재 판단·과거 복기·기존 화면 응답 PASS.
- 운영 반영: 사용자 승인 후 2026-10-28 21:08 KST 웹 대시보드 재기동. 운영 주소에서 현재 판단·과거 복기·차트 4종·교재 191건·대기열 0건 PASS, 기술판단 저장 행 수 231건 유지 PASS.
- 재기동 직후 19초 뒤 동일 서비스의 두 번째 명시적 재기동이 관측됐다. 자동 장애 재시작은 0회이고 이후 서비스와 API는 정상이나 두 번째 호출 주체는 미확인이다.
- 과거 231건 중 기준가격·방향이 모두 있는 기록은 5건뿐이다. 누락 기록은 평가 불가로 표시하며 소급 생성하지 않았다. 교정 후 자연 분석 저장 표본은 미확인이다.

## 2026-10-28 실제 저장·복기 운영 검증

- 검증 전 231건은 가격·방향 완전 기록 5건과 불완전 기록 226건으로 정확히 구성됐다. `TEST`, `DEBUG_SAVE_TEST` 2건이 기존 저장소에 있으나 삭제·평가·보강하지 않았다.
- 실제 META 일봉 분석 1건을 기존 분석 경로로 실행했다. 데이터 시각 2026-10-27, 기준가격 620.1900024414062, 방향 HOLD, 분석 근거와 무효화 조건이 저장되고 DB 재조회와 복기 API에서 일치했다.
- 같은 META 분석을 다시 실행한 뒤 행 수 1건, 최초 분석 시각, 전체 행 해시가 모두 같았다. 원본 보호를 위해 동일 종목·주기·기준일 충돌은 갱신하지 않도록 최소 교정했다.
- 복기 목표일은 달력일 기준이며 목표일 이후 처음 저장된 일봉 종가를 쓴다. 목표일 당일은 평가 대기, 휴장일·가격 누락은 이후 첫 저장 종가를 쓰도록 회귀 검증했다.
- 실제 평가 완료 표본은 전체 0건이다. 따라서 1·7·30일 적중 정확성과 주식 분할 처리 신뢰성은 미확인이다. 현재 가격 수집은 `auto_adjust=True`지만 서로 다른 날짜에 저장된 원본 간 기업행사 보정 계약은 없다.
- 현재 판단 화면이 저장 원본 대신 별도 재계산해 200일선과 무효화 조건이 달라지는 결함을 확인했다. 같은 데이터 날짜의 완전한 저장 원본이 있으면 그 원본을 표시하도록 교정했고, 격리 HTTP에서 화면 API와 복기 API 값 일치 PASS다. 운영 서비스에는 아직 반영하지 않았다.
- 과거 문서가 가리키는 `analysis.technical.outcome_evaluator`는 현재 파일이 없고 활성 crontab·systemd 작업도 없다. 현재 웹 복기는 저장 판단을 수정하지 않고 조회 시 읽기 전용으로 계산한다.
- 21:08:39와 21:12:39 추가 재기동은 자동 장애 재시작이 아니라 명시적 stop/start이며 `NRestarts=0`이다. systemd 기록에는 호출자 정보가 없었다. 21:08:30 `news-feed.js` 변경과 첫 추가 재기동의 시간상 연관은 확인했으나 호출 주체와 직접 원인은 미확인이다.
- 검증: Python·JavaScript 문법 PASS, 관련 회귀 29 PASS, 저장 SQL 운영 스키마 PASS, META 실저장·중복 방지·격리 HTTP 화면 일치 PASS. 차트 4종·교재 191건·대시보드 서비스 active PASS.
- 사용자 재기동 승인 후 직전 점검에서 서비스가 21:51:37 이미 외부 명시 호출로 기동된 상태를 확인했다. 수정 파일보다 늦은 기동이라 중복 재기동하지 않았다.
- 운영 주소에서 현재 판단과 복기 API의 데이터 시각·분석 시각·가격·방향·라벨·근거·무효화 조건 일치 PASS. 1일은 평가 대기 유지, 차트 4종·교재 191건·대기열 0건 PASS, DB 232건과 전체 해시 불변 PASS.
- 22:07 KST TQQQ 자연 분석이 추가되어 총 233건=완전 7건+불완전 226건이 됐다. 가격 71.04000091552734, 방향 HOLD, 근거가 저장됐고 운영 화면은 저장 원본을 표시했다.
- 목표일 당일의 미완성 일봉은 미래 기록이 있어도 평가하지 않도록 차단했다. 평가 시 종목별 분할 이력을 확인해 원래 기준가격을 보정하고, 분할 정보 조회 실패 시 적중 판정을 만들지 않도록 기존 조회 경로를 교정했다.
- 실제 NVDA 2024년 10대1 분할 이력에서 보정계수 10.0 PASS, 분할·조회실패·목표일 당일 회귀를 포함한 관련 테스트 32 PASS. 운영 저장 기록 중 분할을 지난 평가 표본은 아직 없어 이 부분의 운영 검증은 미확인이다.
- 사용자 모두 진행 승인 후 대기열 0건을 확인하고 22:08:18 KST 웹 대시보드만 1회 재기동했다. 서비스 active, 자동 재시작 0회, META·TQQQ 평가 대기, 차트 4종·교재 193건, DB 233건과 해시 불변 PASS.
