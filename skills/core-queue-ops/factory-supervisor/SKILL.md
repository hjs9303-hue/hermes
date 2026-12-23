---
name: factory-supervisor
description: N100 무토큰 공장 감독관. 오타 owner 교정, 장기 티켓 선점 보호, 번호매핑 자동 보완, 진행중 .bak 찌꺼기 정리, 대기열 정체 해소를 토큰 0으로 5분마다 수행한다.
---

# N100 공장 감독관 (토큰 0원 자동 유지보수)

## 실행 스크립트
- `/home/fred9303/.hermes/scripts/factory_supervisor.py`
- 타이머: `factory-supervisor.timer` (5분마다 자동 실행)

## 자동 수행 항목
1. **오타 owner 자동 교정**: `queueing`, `hermes2` 등 흔한 오타를 `any` 또는 정규 이름으로 교정.
2. **장기 작업(`long_running: true`) 선점 보호**: 10분/30분 반납 규칙에 걸리지 않게 `claimed_at` 갱신.
3. **번호매핑(`#N`) 자동 보완**: `번호매핑.md`에 빠진 신규 `YYMMDD-NN` 티켓을 자동으로 다음 `#N`에 등록.
4. **진행중 `.bak` 찌꺼기 정리**: 완료된 티켓의 `.md.bak_*` 파일을 아카이브로 이동.
5. **완전 중복 티켓 자동 정리**: 같은 ID가 `대기/`에 2개 있으면 동일 내용 사본 아카이브.
6. **워커 깨우기**: `대기/`에 `any`가 있는데 `hermes-worker.service`가 비활성이면 깨움(load < 10.0).
