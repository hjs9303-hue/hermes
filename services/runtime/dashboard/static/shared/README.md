# 가족 앱 공용 모듈 (`static/shared/`)

음악앱(`music.html`), 공부앱(`study.html`), 투자앱(`invest.html`), 앱테크(`aptech.html`) 및 새 앱이 함께 쓰는 공용 모듈입니다.

## 공용 모듈 목록
- : 공통 디자인 3축(밝기 기기·라이트·다크 / 스타일 9종 형태 / 강조 색상 9종). 옛 20종 저장값은 대응표로 자동 이전, 명시된 밝기가 스타일보다 우선. 설정 시트 포함 (261218-10163)
- `app-shell.css`: `--app-font-scale`, `safe-area` CSS 토큰
- `app-core.js`: `AppShared` (`esc`, `clamp`, `fmtNum`, `fmtKRW`, `lsGet`, `lsSet`, `fetchJSON`, `toast`)
- `app-settings.js`: `AppShared.settings` (글씨 크기 `s/m/l`, 배율 `80~120%`, 테마 `light/dark/auto`)
- `app-chart.js`: `AppShared.chart` (`bar`, `line` 경량 SVG 차트)

## 새 앱에서 쓰는 법
```html
<link rel="stylesheet" href="/static/shared/app-shell.css">
<script src="/static/shared/app-core.js"></script>
<script src="/static/shared/app-settings.js"></script>
<script src="/static/shared/app-chart.js"></script>
```

- `app-gesture.js`: AppShared.gesture — 공용 손짓(이미지 확대 라이트박스 · 좌우 스와이프 넘김, 끄기 `AppShared.settings.applySwipe(false)`)

## 공통 뼈대 1세트 (261218-46)
- `shared_app_core.css` + `shared_app_core.js`: 4대 앱(교번·공부·MuseWave·8082)이 함께 쓰는 한 세트.
  - ① 캐시 `AppShared.cache` (TTL 캐시 `get`/`set`/`fetchJSON`, `bust`, `registerSW` 새 버전 막대)
  - ② 모바일 2줄 `AppShared.mobile` (`[data-two-line]`/`.app-2line`, `overflowPx()`)
  - ③ 팝업(다시 보지 않기) `AppShared.notice` (`show({id,title,body})`, 같은 저장 키 `hd_dismiss_*`로 `window.HermesDismiss` 호환)
  - ④ 에러 감지 `AppShared.errors` (`error`·`unhandledrejection` 수집, `list()`·`total`·`report()`)
- 기존 `app-core.js`·`app-settings.js`·`app-gesture.js`·`app-design.js`·`pwa-install.js`·`sw-shell.js` 는 그대로 두고 함께 쓴다(하위호환).
- 앱 `<head>` 에 두 줄만 더하면 된다:
```html
<link rel="stylesheet" href="/static/shared/shared_app_core.css?v=1">
<script src="/static/shared/shared_app_core.js?v=1"></script>
```
