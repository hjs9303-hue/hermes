# 교번표 앱 소스 (shift_src)

`shift.html` 은 **조립 결과물**입니다. 직접 고치지 말고 여기 있는 정본을 고친 뒤
`build.py` 로 다시 조립하세요.

## 구조

```
shift_src/
├─ template.html      HTML 구조 + <style> 전체 (약 1,510줄)
├─ modules/           동작 스크립트 18개
│  ├─ 00-core.js        상태·저장·근무 판정(entry/label/span)·상수·공휴일
│  ├─ 10-hero.js        오늘 근무 히어로·좌우 스와이프·오늘 찾기
│  ├─ 20-calendar.js    달력·주간 띠·날짜 상세 시트
│  ├─ 30-change.js      근무 교환·되돌리기·빠른 선택
│  ├─ 40-team.js        조 편성·설정 화면
│  ├─ 50-alarm.js       매크로드로이드 알람·발화 기록
│  ├─ 60-tools.js       다이아 검색·출근 시간표·백업/복원
│  ├─ 65-commute.js     퇴근·막차·집에서 나가는 시간
│  ├─ 70-weather.js     날씨(Open-Meteo)·출근 조정·월간 리포트
│  ├─ 75-worktools.js   실무 도구(S야간확률·교육가능일·동료·PDF·11시간)
│  ├─ 80-sixtools.js    비상·고장·식사창·수면·연차·연간통계·교번표그림
│  ├─ 85-diasvg.js      다이아 시간표 그림·SVG·근무 시간대
│  ├─ 90-stat.js        근무 집계
│  ├─ 92-pay.js         급여표·호봉 승급·명세서 보정
│  ├─ 94-dday.js        기념일 D-day·약속 잡기
│  ├─ 95-theme.js       다크 모드·동료 교번
│  ├─ 96-common.js      공용 유틸·ICS 내보내기·식단·탭 전환
│  └─ 97-boot.js        달력 슬라이드·토스트·엑셀 업로드·부트
├─ manifest.json      모듈 순서·줄 범위·원본 지문(source_md5)
├─ build.py           조립 스크립트
└─ dist/shift.html    조립 결과 사본
```

## 빌드

```bash
cd ~/.hermes/services/runtime/dashboard/shift_src
python3 build.py --check    # 원문과 같은지만 검사 (기본)
python3 build.py --write    # 조립해서 shift.html 에 쓴다
python3 build.py --write --force   # 라이브가 직접 수정됐어도 덮는다
```

빌드가 하는 일:
1. `manifest.json` 의 모듈 순서대로 `modules/*.js` 의 조각을 이어 붙인다.
2. `template.html` 의 `/* @@SH-MODULE-BODY@@ */` 자리에 넣는다.
3. `node --check` 로 문법을 본다. 실패하면 쓰지 않는다.
4. 라이브 `shift.html` 이 분리 시점(`source_md5`)과 다르면 **직접 수정으로 보고 거부**한다.
5. 쓸 때는 `shift.html.bak_build_<시각>` 백업을 남긴다.

## 모듈을 고치는 법

`modules/10-hero.js` 같은 파일을 열어 `/* --- 원문 … --- */` 와
`/* @@SH-SLICE-END@@ */` 사이의 코드를 고치면 됩니다. 그 사이에 새 코드를 넣거나
빼도 됩니다(줄 범위 표시는 참고용). 다만 **조각을 지우거나
`@@SH-SLICE-END@@` 를 지우면** 빌드가 "모듈에 조각이 없습니다" 로 멈춥니다.

## 새 모듈 추가

1. `modules/` 에 파일을 만든다.
2. `manifest.json` 의 `modules` 배열에 `{name, file, range, title, lines}` 를 넣는다.
   **순서가 곧 실행 순서**입니다. 함수 정의는 호출보다 먼저 오지 않아도 되지만
   (함수 선언은 호이스팅됨), 최상위 `const`/`let` 초기화는 순서에 민감합니다.
3. `python3 build.py --check` → `--write`.

## 주의

- `shift.html` 은 **여러 일꾼이 동시에 만지던 파일**입니다. 2026-12-16 03:26 에
  다른 일꾼이 덮어써 기능이 사라진 적이 있습니다. 이제는 `shift.html` 을 직접
  고치면 빌드가 거부하므로, **정본(`shift_src`)만 고치세요.**
- CSS 는 `template.html` 의 `<style>` 한 곳에 있습니다. 같은 선택자를 뒤에서
  다시 정의하면 뒤엣것이 이깁니다. 중복 정의를 피하세요.
- `node` 경로: `/home/fred9303/.local/bin/node`

## 릴리스 (2026-12-16부터)

라이브는 **합본 교체로만** 바뀐다. 직접 고치면 0444 잠금에 막힌다.
`../release.py` 를 쓴다 — 자세한 것은 `../RELEASE.md`.

```bash
cd ~/.hermes/services/runtime/dashboard
python3 release.py lock  shift <모듈> --who <나>
#  modules/*.js 고치기
python3 release.py stage shift --who <나>     # 시험: /shift-app/test
python3 release.py promote shift --who <나>   # 확인한 것만 라이브로
```
