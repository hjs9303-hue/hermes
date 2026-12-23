---
name: ui-bug-scan
description: N100 전팀 공용 0토큰 Playwright 모바일(390x844) 실화면 UI 검사기 + 4대 앱 전용 도메인 검사 + 투박함 감지기 5종(벽돌 텍스트·여백 미달·맨몸 박스·저대비·시각요소 수).
---

# ui-bug-scan (전팀 공용 표준 · 공통 + 앱전용 + 투박함 5종 + 실전 UI 6종)

- 실행: `python3 ~/.hermes/scripts/ui_bug_scan.py --json [앱이름...]`
- **투박함 감지기(`polish`)**: `text_walls` (400자+ 줄글) · `tight_pads` (여백<8px) · `flat_boxes` (구분 없는 맨몸 구역) · `low_contrast` (저대비) · `vis_elements` (시각 요소 수)
- **실전 UI 6종 패턴 (`261223-CORE-055`)**:
  1) `word_wrap_break` · `btn_size_out_of_range` (`36~44px` 이탈) · `grid_misaligned` (오와열 격자 어긋남)
  2) `iso_raw_date` (날짜 축약 `MM/DD HH:MM` 미준수) · `hscroll` (가로 스크롤 `>0px`) · `vscroll_stuck` (세로 스크롤 먹통)
  3) `dead_buttons` (무반응 버튼) · `transparent_overlay_block` (투명 오버레이 `pointer-events`) · `btn_overlap_card` (버튼이 카드 내용 가림)
  4) `watch8_bezel_clip` (워치8 원형 480x480 베젤 잘림) · `mobile_5tab_crowded` (모바일 390x844 5탭 과밀)
