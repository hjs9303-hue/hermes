# 서비스 목표 상태와 실제 상태 분리

- 상태: 구조·운영 개선 완료
- 마지막 검증: 2026-10-22
- 목적: 문서에 적힌 목표와 systemd의 순간 상태를 섞지 않고, 다음 세션도 같은 정본과 판정기를 사용하게 한다.
- 완료 기준: 목표 상태 SSOT 단일화, 배치·상시 서비스 구분, 오탐 제거, 실패 종료 코드 보장, 실제 불일치 명시.

## 원인

- `registry/services/services.yaml`에 실제처럼 보이는 `status` 값이 저장돼 시간이 지나면 거짓 정보가 됐다.
- `service_ownership_registry.py`가 별도의 하드코딩 목록을 가져 같은 서비스의 목표가 두 곳에서 달라졌다.
- 정상 종료하는 배치 서비스도 상시 데몬처럼 판정해 `inactive`를 장애로 오인했다.
- 미등록 비활성 unit을 문제로 보고하고, 실제 미등록 활성 서비스는 놓쳤다.
- 결과가 `FAIL`이어도 대문자 상태값 때문에 프로세스 종료 코드는 0이었다.

## 변경

- 목표 상태 정본을 `registry/services/services.yaml` 하나로 통합했다.
- 실제 상태 필드 `status`를 금지하고 `desired_state: active|inactive|any`만 허용했다.
- 뉴스 소비기와 NAS OCR은 유한 배치이므로 정상 종료를 허용하는 `any`로 선언했다.
- 뉴스 소비기 타이머, 통합 세션 하베스트 타이머, 활성 파이프라인 메타루프를 실제 소유 구조에 맞춰 등록했다.
- 미등록 탐지는 비활성 설치 흔적이 아니라 활성 shadow service만 보고한다.
- 판정 결과를 공통 출력 계약의 소문자 `pass|fail`로 맞춰 실패 시 종료 코드 1을 보장했다.
- 아키텍처 계약과 게이트웨이 사전검사에서 서비스 정본·12봇 토폴로지·코드 소유 범위를 강제한다.

## 검증

- `py_compile`: 통과.
- 관련 회귀 테스트: 24개 통과.
- `registry_sync.py`: 파생 레지스트리 생성 성공.
- `architecture_contract_verify.py`: PASS, 12봇 정합.
- `gateway_preflight.py`: PASS.
- 변경 직후 `service_ownership_registry.py`: 종료 코드 1로 실제 불일치 2건만 보고.
  - `hermes-dailybrief-worker.service`: 목표 active, 실제 inactive/미로딩.
  - `hermes-signal-generator.timer`: 목표 active, 실제 inactive/미로딩.
- 사용자 승인 후 두 unit을 `enable --now`로 복구했다.
  - dailybrief worker: active/running, APScheduler 08:00 KST 등록·대기 확인.
  - signal generator timer: active/waiting, 즉시 보충 실행 성공, signal 1건 생성, 다음 주기 등록 확인.
- 복구 후 `service_ownership_registry.py`: `status=pass`, findings 0, 종료 코드 0.

## 결론과 경계

구조적 오탐과 이중 정본을 제거했고, 사용자 승인 아래 실제 운영 드리프트도 복구했다. 목표 상태와 실제 상태가 일치하며 소유권 검사 findings는 0이다.

## 재검증 조건

- 서비스 또는 타이머 추가·삭제·이름 변경.
- 배치 서비스를 상시 데몬으로, 또는 그 반대로 변경.
- 12봇 토폴로지나 코드 소유 경로 변경.
- systemd 활성화 정책 변경.
