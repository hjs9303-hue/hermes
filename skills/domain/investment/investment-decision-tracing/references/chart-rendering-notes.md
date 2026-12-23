# Chart Rendering Notes

## 문제
- SMA 선이 차트 오른쪽 끝에서 튀는 현상
- 라벨이 겹쳐서 가독성 저하
- 종가선이 검정색/낮은 zorder로 묻힘

## 원인
- pandas rolling SMA는 초기 구간에 NaN을 생성한다.
- `.dropna()` 후 개별 Series 인덱스로 plot하면 인덱스 정렬/경계에서 끊김이 생긴다.
- 개별 `annotate()`는 y 위치에 따라 겹치기 쉽다.

## 해결
- rolling만 하고 dropna 하지 말고, `df.index` 전체에 직접 plot한다.
- 라벨은 우측 상단 1줄 박스 라벨로 통합한다.
- 종가선은 `#222222`, `zorder=3`.
- 현재가/지지/저항 annotate에는 반투명 배경 박스를 사용한다.

## 교훈
- pandas 시계열 그래프는 항상 전체 인덱스에 그리는 게 안전하다.
- 레이블 개수 > 3일 때는 개별 annotate 대신 통합 라벨을 우선한다.