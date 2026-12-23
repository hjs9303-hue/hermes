# 차트 오버레이 부품화 패턴

## 정본
- 진입점: `scripts/chart_image.py` (호환 re-export)
- 기능별 모듈: `scripts/chart/overlays/<기능>.py`
- 적용 메커니즘: `apply_overlays()` 에서 조건 분기

## 사용자 선호
- 추가 기능은 하나에 모으지 말고 각 모듈로 분리한다.
- 새 기능은 새 파일 1개 생성 + `apply.py` + `overlays/__init__.py` 에 추가한다.
- 레거시 파일은 삭제하지 않고 `deprecated/<date>-<topic>/` 로 격리한다.
- 정본 경로는 `SSOT_REGISTRY.yaml` 에 등록한다.

## 규칙
1. 단일 책임 모듈: 1파일 1기능
2. 각 오버레이는 `chart.overlays.<기능>` 로 개별 import 가능
3. `apply_overlays()` 는 등록만 담당, 각 모듈이 자체 렌더링
4. 공유 헬퍼는 `base.py` 에만 둔다
5. 폰트 로딩, 색상, 배경색은 `base.korean_fontprops` + dark 플래그로 통일

## 금지
- 기존 기능을 다른 파일로 이동하지 않는다
- `apply_overlays()` 에 새 기능 로직을 직접 구현하지 않는다
- overlay 함수 시그니처를 깨뜨리지 않는다
