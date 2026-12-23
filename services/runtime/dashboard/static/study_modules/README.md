# 공부앱(study.html) 모듈 — 읽는 사람을 위한 안내

공부방(`study.html`)은 원래 HTML 한 파일(313KB·4,430줄)에 화면·스타일·스크립트가 다 들어 있었습니다.
2026-12-13 티켓 **261212-75**에서 스타일과 스크립트를 이 폴더로 옮겼습니다.
**코드는 한 줄도 고치지 않았습니다.** 줄 단위로 잘라 옮기기만 했고, 옮긴 뒤 원문과 같은지 왕복 검사로 확인했습니다.

- 화면 골격: `study.html` (약 22KB, 머리말·본문 마크업·모듈 불러오는 태그만)
- 스타일: `css/*.css` (원래 `<style>` 45KB를 9토막 + 곁가지 2개)
- 스크립트: `js/*.js` (원래 인라인 스크립트 253KB를 20토막 + 곁가지 5개)

## 지켜야 할 것

1. **불러오는 순서가 곧 원래 코드의 순서입니다.** `manifest.json`의 배열 순서와 `study.html`의 `<script>` 순서를 바꾸지 마세요.
   원래 한 함수 안에 있던 코드라서, 순서를 바꾸면 초기화가 어긋납니다.
2. **이름을 바꾸지 마세요.** `renderHome`, `loadLibrary`, `handle` 같은 이름은 원래 한 함수 안의 지역 이름이었는데,
   지금은 파일이 나뉘어 있어서 전역 이름으로 함께 씁니다. 이름을 바꾸면 다른 파일이 못 찾습니다.
3. **전역 이름을 새로 만들지 마세요.** 219개가 이미 `window`를 쓰고 있습니다. 새 이름은 `_memo_` 처럼 겹치지 않게 붙이세요.
4. **기능 하나를 고칠 때는 한 파일만 고치면 됩니다.** 아래 표를 보세요.
5. 고친 뒤에는 `node --check`(해당 파일) → `/study.html` 200 → 폰(390px)·PC(1280px) 콘솔 오류 0건을 확인하세요.
6. `study.html` 맨 아래 `<script>` 태그는 지우거나 합치지 마세요. 파일을 하나로 합치면 원래 문제로 돌아갑니다.

## 어느 파일을 고치면 되나

| 하고 싶은 일 | 파일 |
| --- | --- |
| 공통 함수(`$`, `esc`, `getJSON`, `toast`, `mdRender`, 날짜) | `js/study_core.js` |
| 화면 전환·하단 탭·앱 상태(`S`) | `js/study_state.js` |
| 홈 화면(오늘의 진도·통계·검색·복습·계획) | `js/study_home.js` |
| 자료실 목록·정리·허브 | `js/study_library.js` |
| 기계 단원 집중 화면·도해 | `js/study_machine.js` |
| NCS·법령 허브, 복습 카드 | `js/study_ncs_law.js` |
| 부교공 기업정보 카드 | `js/study_corp.js` |
| 교재 본문·면접 | `js/study_textbook.js` |
| 문제 풀이(채점·해설·결과·오답 저장) | `js/study_run.js` |
| 실전 모의고사 문제은행·모드 설정 | `js/study_exam_data.js` |
| 실전 모의고사 진행(타이머·OMR·제출) | `js/study_exam.js` |
| 오답노트 | `js/study_wrong.js` |
| 플래너(순공 타이머·달력·D-day) | `js/study_planner.js` |
| 리더(마크다운·PDF·테마·글꼴) | `js/study_reader.js` |
| 법령 조문·검색 | `js/study_law.js` |
| 시작 버튼들(모의고사·기출·NCS·OX·이론) | `js/study_launch.js` |
| `data-act` 액션 연결표 | `js/study_handle.js` |
| 개념 찾기·전역 이벤트(클릭·키보드·스와이프) | `js/study_concept.js` |
| 보기 설정(테마·글자 크기·줄간격) | `js/study_view.js` |
| 첫 부팅 순서 | `js/study_boot.js` |
| 화면 색·여백·글꼴 | `css/base.css`(기본), `css/home.css`, `css/reader.css`, `css/run.css`, `css/exam.css`, `css/wrong.css`, `css/planner.css`, `css/settings.css`, `css/corp.css` |
| PDF 뒤로가기 버튼 / 설치 배너 / 기기 확대 기억 / 홈 문제은행 카드 | `js/study_thumb.js`, `js/study_install.js`, `js/study_devzoom.js`, `js/study_qbank.js` (+ 같은 이름의 css) |

## 되돌리는 방법

분리 직전 원본은 대시보드 폴더에 그대로 있습니다.

- `study.html.bak_20261213_0557_261212_75` (313,055B, 분리 직전)
- `study.html.bak_sandbox` (같은 크기의 정상 사본, 12-12 사고 복구용)
- `sw.js.bak_20261213_0603_261212_75` (서비스워커 캐시 목록 수정 직전)

되돌릴 때는 `study.html`만 원본으로 바꾸면 됩니다. `static/study_modules/`는 그대로 두어도 해가 없습니다.

## 오프라인

`sw.js`의 `STATIC_ASSETS`에 이 폴더 파일 37개를 넣었습니다(`hermes-dashboard-v8-20261213studysplit`).
그래서 비행기 모드에서도 공부방이 열립니다(2026-12-13 실측: 오프라인에서 홈·하단 탭 정상).
파일을 새로 추가하면 `sw.js`의 목록에도 넣고 `CACHE_NAME`의 버전을 올려 주세요.
