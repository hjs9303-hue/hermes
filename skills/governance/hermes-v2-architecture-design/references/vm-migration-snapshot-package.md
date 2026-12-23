# VM Migration Snapshot Package

VM에서 읽기 전용으로 Hermes 자산을 조사하고 스냅샷을 생성하는 기준.

## 산출물 위치
- VM: `~/hermes-vm-snapshot/vm_snapshot_<YYYYMMDD_HHMMSS>.txt`
- 로컬 설계 산출물: `/home/fred9303/.hermes/v2-design/VM_SNAPSHOT_PACKAGE.md`

## 수집 항목
- 전체 디렉터리 구조
- 실행 중 서비스
- cron
- systemd
- 환경 변수
- Python 의존성
- Git 정보
- DB 구조
- Telegram 설정 구조
- 데이터 위치
- 테스트 위치

## 금지
- VM 내 파일 생성/수정/삭제
- service restart/cron 수정/DB write

## 사용 시점
- Phase 0 또는 Phase 사이클에서 VM 실측이 필요할 때
- VM 스냅샷 파일을 받으면 `/home/fred9303/.hermes/v2-design/REAL_ASSET_CLASSIFICATION.md`와 비교한다.
