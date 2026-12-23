---
name: human-ui-design
description: Apple HIG, Linear, Vercel Geist 디자인 시스템 기준의 'AI 티 없는' 인간 디자이너 UI/UX 표준 스킬. 음악·공부·교번·투자·대시보드 웹 화면 수정 시 필독.
---

# Human UI Design Standard (Apple HIG · Linear · Vercel Geist 기반)

## 1. AI 티 100% 금지 목록
- 보라/파랑 네온 그라데이션, 형광 글로우, 과한 유리(Glassmorphism) 블러 남발 금지
- 제목·카드·버튼에 이모지 도배 금지 (아이콘은 단정한 1.5px 스트로크 SVG)
- 카드마다 두꺼운 테두리·배지(pill chip) 도배 금지
- 모듈 내부 인라인 `style="..."` 남발 금지 (반드시 CSS 변수 토큰 사용)

## 2. 4대 핵심 디자인 원칙
1. **면 단계(Surface Ladder)로 깊이 표현**: 다크 모드에서 그림자 대신 4단계 표면(`--bg-canvas: #0B0B0D` → `--bg-s1: #131316` → `--bg-s2: #1B1B20` → `--bg-s3: #232329`) + `1px solid rgba(255,255,255,0.08)` 헤어라인으로만 구역 구분. (라이트는 `#F7F8FA` / `#FFFFFF` + `rgba(0,0,0,0.07)`)
2. **포인트 컬러는 딱 1개만 (Restraint)**: 액센트는 앱당 1색(음악 `#FA2D48`, 공부 `#2563EB`, 교번 `#059669`, 투자 `#0F766E`, 대시보드 `#5E6AD2`)만 주요 CTA·활성 상태에 절제해서 사용.
3. **타이포 & 숫자 고정폭**: 제목은 `font-weight: 600; letter-spacing: -0.02em`, 본문은 `line-height: 1.5`, 시간·가격·점수·수량은 반드시 `font-variant-numeric: tabular-nums`.
4. **터치 & 라운드 규격**: 모바일 인터랙티브 요소 최소 `44x44px`, 기본 카드 라운드 `12px`, 작은 버튼 `8px`, 모달만 `16px`.

## 3. 앱 수정 전후 체크
- 수정 전 `shared_tokens.css` 또는 각 앱 `:root` 토큰 우선 연결
- 수정 후 모바일(390px) · 데스크톱(1280px) 기준 상하단 겹침·글자 잘림 0건 확인
- 8082 실제 URL HTTP 200 및 JS 문법 확인 (`quick_test.py`)

## 깃밥 디자인 3종 흡수 규격 (2026-12-21)
- **순수 HTML+SVG 도식 (`diagram-design`)**: 외부 JS 금지, `1px` 선·`4px` 그리드·`max-width:100%;height:auto;overflow:hidden`.
- **AI UI 환각·모바일 감사 (`ui-ux-design-pro-skill`)**: 스타일시트에 없는 CSS 클래스/변수 환각 금지, `390px` 가로스크롤 `0px`, 터치영역 `>=44px`.
- **토큰·모션 패턴 (`design-extract` + `ui-moments`)**: 기존 `:root` 변수 재사용, 단독 CSS `@keyframes` 15줄 이내 경량 모션만 허용.

## 실전 디자인 규격 & 복붙 템플릿 (2026-12-21 보강)
- **공통 CSS 토큰 (`:root`)**: `--bg`, `--card`, `--text`, `--muted`, `--accent`, `--border` 외 임의 색상 하드코딩 금지.
- **인라인 SVG 도식 기본 틀 (`diagram-design`)**:
  `<svg viewBox="0 0 360 180" style="max-width:100%;height:auto;display:block" shape-rendering="geometricPrecision">` + `stroke-width="1"`, `4px` 단위 좌표(`4, 8, 12, 16...`).
- **경량 CSS 모션 (`ui-moments`)**: `@keyframes fadeUp { from { opacity:0; transform:translateY(6px); } to { opacity:1; transform:none; } }` 수준(15줄 이내)만 허용.
- **배포 전 3줄 감사 (`ui-ux-design-pro`)**:
  1) HTML/JS의 모든 `class`/CSS 변수가 스타일시트에 실존하는가?
  2) `390px` 뷰포트에서 `scrollWidth <= clientWidth`인가?
  3) 버튼·탭 터치 높이 `>= 44px`이고 내부코드·더미(`qa-unit`, `390배치`) 노출이 0건인가?
