# MuseWave 소스 — 기능별 모듈 (261212-71)

`music.html` 한 파일(38만 바이트)을 기능별로 나눠 여러 명이 동시에 고칠 수 있게 한 작업본입니다.

## 구조

```
dashboard/music_src/
  modules/00-core.js       (167줄)  IIFE 시작 · S 상태 · aud · 헬퍼 · 아이콘 · 유틸
  modules/01-player.js     (677줄)  큐 · 재생 · 이어듣기 · 취침타이머 · 미니/풀플레이어 스와이프
  modules/02-lyrics.js     (717줄)  가사 화면 · 첫소리 자동싱크 · 전주 건너뛰기 · AP080 가사묶음
  modules/03-chart.js      (498줄)  빨리가기·그때 1위 · 차트 · AP034 순위 등락
  modules/04-search.js     (727줄)  검색 · 가수 페이지 · 제목정리 · AP081 탐색
  modules/05-playlist.js  (1213줄)  내 음악 모으기 · AP079 AI 뮤직
  modules/06-video.js     (289줄)   영상 모드 (2026-12-14 02-lyrics에서 분리)
  modules/07-settings.js  (1681줄)  공유 · 설정판 · 이퀄라이저 · AP082 오프라인/시간대
  modules/08-changelog.js  (데이터)   버전별 업데이트 내역 (설정 > 업데이트 내역, 261212-169)
  manifest.json                     구역↔모듈 대응표, 원문 body md5
  build.py                          모듈 → music.html 되붙이기
  dist/music.html                   빌드 결과 (앱이 실제로 쓰는 파일)
```

## 고치는 법

1. 자기 모듈 파일 **하나만** 고칩니다. 담당이 겹치면 안 됩니다.
   - 00-core: 곡 상태(`S`·`aud`·큐)는 **여기 한 곳에만** 있습니다. 다른 모듈에서 상태를 새로 만들지 마세요. 필요하면 core 에 함수를 더하고 가져다 씁니다.
2. `python3 music_src/build.py` — 검사만. `body_identical: true` 인지 확인합니다.
3. `python3 music_src/build.py --write` — 기존 `music.html` 을 화면 폴더 밖 `~/.hermes/backups/dashboard/YYYY-MM-DD/music.html.bak_YYYYMMDD` 로 백업하고 갱신합니다.
4. `curl -o /dev/null -w '%{http_code}' http://127.0.0.1:8082/music-app` → 200, 그리고 브라우저에서 재생·가사·차트·검색을 확인합니다.
   (`music.html` 은 요청마다 디스크에서 읽으므로 서버 재시작은 필요 없습니다. `server.py` 를 고쳤을 때만 `systemctl --user restart hermes-dashboard`.)

## 규칙

- **기능은 다 살립니다.** 지금 되는 기능이 하나라도 없어지면 안 됩니다.
- 조각 표시(`/* --- 원문 a-b행 --- */` ~ `/* @@MW-SLICE-END@@ */`)를 지우거나 순서를 바꾸지 마세요. build.py 가 이 표시로 조각을 도로 꺼냅니다.
- 모듈 파일 하나만으로는 `node --check` 가 통과하지 않습니다(조각이라 문법이 열려 있음). 문법 검사는 빌드 결과로 합니다: build.py 가 만든 `dist/music.html` 의 인라인 script 를 떼어 `node --check` 에 넣으세요.
- `study.html` 은 건드리지 않습니다.

## 지금 상태 (2026-12-13 17:20, 261213-136 / pickle_2 확인)

- 라이브 `music.html` 과 `dist/music.html` 이 **바이트 단위로 같습니다** (md5 `a94c5c749dca03399f777125a3668c69`, 587,871바이트, 2026-12-13 17:08:29 저장분).
- 모듈 34조각이 라이브 인라인 script 8,365줄을 빈틈없이 덮습니다(조각 34 = 구역 34, 빠진 조각·남는 조각 0). 설정·다운로드(`07-settings.js` AP082), 플레이어(`01-player.js`), 내 음악(`05-playlist.js`) 조각 모두 라이브 본문에 그대로 있습니다.
- 확인 명령: `python3 ~/.hermes/scripts/music_sync_gate.py` → `"본문_같음": true`, `python3 music_src/build.py` → `body_identical: true`, `html_identical_to_live: true`. 마지막 확인 기록: `~/.hermes/data/music/evidence_261213_136_module3_sync.json`.
- 라이브를 직접 고쳤다면 `python3 ~/.hermes/scripts/reslice_music.py` 로 모듈을 라이브에 다시 맞춥니다(라이브는 읽기만 하고, 모듈은 백업 후 갱신). 조각 파일 단독 `node --check` 는 금지, 검사는 합친 본문에.
- 위 숫자는 확인 시점 값입니다. 라이브가 계속 직접 수정되는 동안에는 md5·줄 수가 곧 낡으니, 숫자보다 위 확인 명령의 결과를 믿으세요.


## 08-changelog (261212-169)

`modules/08-changelog.js` 는 빌드에 되붙는 코드 조각이 아니라 **데이터 배열**(`MW_CHANGELOG`)입니다.
음악앱을 고칠 때마다 맨 위에 `{ date: "YYYY-MM-DD", items: [...] }` 항목을 더하고, 옛 항목은 지우지 않습니다.
라이브 `music.html` 안에도 같은 배열이 들어 있어요(앱이 한 파일로 서빙되므로). 둘을 함께 갱신하세요.

## 2026-12-14 재분해 (261214-02)
- 이름표와 실제 내용이 어긋난 조각 14개를 제자리로 옮겼어요. 설정 파일 맨 앞의 재생 조각은 재생 파일로, 가사 파일의 화면 동기화·다음 곡 조각도 재생 파일로, 재생·설정 파일에 있던 가사 조각 다섯 개는 가사 파일로, 가사 파일에 있던 다운로드 조각 다섯 개는 설정 파일로, 재생 파일의 유튜브 분류·검색 결과 조각은 검색 파일로 옮겼어요.
- 조각 경계와 순서는 그대로라 되붙인 본문은 라이브와 바이트 단위로 같아요(698,140바이트, 어긋남 0건). 라이브 파일은 바꾸지 않았어요.
- 아직 섞인 조각 세 곳은 아래 2026-12-14 정리에서 경계를 새로 잘라 제자리로 옮겼어요.


## 2026-12-14 남은 섞인 조각 정리 (뮤즈2)
- 설정 파일에 섞여 있던 가사 동기화 버튼은 가사 파일로, 이어서 듣기·취침·스와이프와 재생 화면 버튼은 재생 파일로 옮기고 공유·공유 링크는 설정 파일에 남겼어요.
- 가사 파일 마지막 큰 조각은 공통 클릭 처리와 초기 설정을 핵심 파일로, 가사 묶음은 가사 파일에, 탐색은 검색 파일로 나눴어요.
- 검색 파일 앞부분의 차트 날짜 고르기와 차트 불러오기·순위 등락은 차트 파일로, 화면 그리기 마무리는 핵심 파일로 옮겼어요.
- 조각은 모두 46개가 됐고 경계만 새로 잘라 되붙인 본문은 라이브와 바이트 단위로 같아요. 라이브 파일은 바꾸지 않았어요. 고치기 전 백업: /home/fred9303/.hermes/backups/dashboard/2026-12-14/music_src_섞인조각정리전_20261214_170400

## 단일 원본 규칙 (2026-12-15)
- 화면 틀·모양·꼬리 스크립트는 `template.html`, 본문 기능은 `modules/*.js`가 원본입니다.
- `music.html`은 조립 결과물이라 직접 고치지 않습니다. 직접 고치면 기준값과 달라져 `--write`가 덮어쓰기를 거부합니다.
- 고친 뒤 `python3 ~/.hermes/scripts/music_build_locked.py --write`로 조립하고, 기준값은 빌드가 자동으로 갱신합니다.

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

## 2026-12-19 본 파일 조각 분리 (261219-MODSEP1)
- `template.html`은 4,840줄에서 304줄로 줄었다. 화면 틀과 불러오기 자리만 남았다.
- 기능 조각 원본은 `music_src/parts/` 15개 파일이다: 01-base-style.css, 02-mobile-design.html, 11-install-guide.js, 12-confirm-queue.html, 13-touch.js, 14-player-polish-styles.html, 15-player-design-a.html, 16-player-design-b.html, 17-title-video-rail.html, 18-volume-install-scroll.html, 19-mini-readability.html, 20-consumer.js, 21-fab-cleanup.css, 22-home-fix-297.css, 29-player-themes.html.
- template.html 안의 `<!-- @@MW-INCLUDE:parts/...@@ -->` 자리에 build.py가 조각을 원래 순서 그대로 끼워 넣는다. 새 기능은 template.html에 직접 붙이지 말고 parts/ 새 파일이나 modules/*.js에 넣고 불러오기 자리 한 줄만 더한다.
- 분리 전후 조립 결과(dist/music.html과 해시 자산)는 바이트 단위로 같음을 조각마다 확인했다.
