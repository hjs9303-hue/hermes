# Chart Rendering Rules

이 파일은 `chart_image.py` 수정을 통해 확정된 TQQQ 일봉 차트 렌더링 규칙을 저장한다.

## 필수 규칙

- 종가선: `#222222`, `linewidth=1.4`, `zorder=3`
- SMA: 5일선 `#2196F3`, 20일선 `#FF9800`, 40일선 `#9C27B0`, 200일선 `#F44336`, `linewidth=1.6`
- 모든 SMA는 `df.index` 전체에 그려서 오른쪽 끝까지 부드럽게 이어지게 한다.
- 200일선은 조건부 제한 없이 전체 기간에 표시한다.
- 현재가 표시: `axhline` + 좌측 상단 텍스트 박스(`transform=ax_price.transAxes`, `ha='left', va='top'`, `bbox`). 선 위 annotation은 금지.
- SMA 라벨: 선 끝에 `name value`만 간단히 표기. 우측 상단 한 줄 라벨 블록은 사용하지 않는다.
- 볼린저 밴드: 밴드 상단/하단은 수평 점선 + 라벨로 표기.
- 지지/저항: `_hline_with_label` 사용.
- 매수 구간/위험 구간: `axhspan`으로 표시.
- 거래량: 20일 평균 대비 1.5배 이상이면 crimson, 나머지 steelblue.
- RSI: 14일 기준, 과매수 70, 과매도 30 표시.
- Hermes Signal: 우측 하단 `transAxes` 박스.
- x축 날짜: `sharex=True` 유지, `plt.tight_layout()` 전에 날짜 포맷을 명시적으로 지정한다. 하단에 날짜가 표시되지 않으면 `matplotlib.dates`로 `DateFormatter`를 적용한다.
- 날짜 표시 누락은 차트 하단 가독성 저하로 직결되므로, 렌더링 후 vision 분석에서 하단 라벨 존재 여부를 반드시 확인한다.

## 검증

- 렌더링 후 vision 분석으로 오른쪽 끝 단절/겹침/라벨 침범 확인.
- pycache 삭제 후 재실행 검증.
