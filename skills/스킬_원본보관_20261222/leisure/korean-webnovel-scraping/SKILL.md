> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: korean-webnovel-scraping
description: 뉴토끼(newtoki1.org) 웹소설 회차 수집·본문 복호화(shadow-v3), 만화(/manhwa)·웹툰(/webtoon) 이미지 수집, NAS 03_소설·04_만화 저장, 429 쿨다운·도메인 죽음·차단·중복 실행 대응, 완결/연재 확인까지. "웹소설 받아 줘", "뉴토끼 회차 수집", "뉴토끼 만화/웹툰 받아 줘" 요청에 읽어요.
---

# 뉴토끼 웹소설·만화·웹툰 수집 표준 절차 (2026-12-20 갱신)

이 문서는 **두 패턴**을 다룬다. A) 소설 본문(shadow-v3 복호화) · B) 만화·웹툰 이미지.
마지막 절 "새 사이트/새 도메인에 적용하는 표준 8단계"는 어떤 사이트에서도 같은 순서로 재는 법이다.

## 0. 공통 원칙 (어느 환경에서도)
- **IPv4 강제.** IPv6 로 나가면 `403 NGINX_CIDR_CF`. 파이썬은 `socket.getaddrinfo` 를 AF_INET 로 패치, 셸은 `curl -4`.
- **쿠키 2개 필수**: `ntk_pid`(32 hex) · `ntk_fp`(16~64 hex). 없으면 403 `cookie_required`.
- **한 IP·한 사이트를 두 프로세스가 동시에 두드리지 않는다.** 잠금 파일 + `pgrep` 이중 확인. 중복 실행은 429/차단을 부른다.
- **목록은 화수가 늘거나 사이트 개편이 있을 때만 `--refresh`.** 목록은 `/tmp/kr3_toon_listing_<kind>_<wid>.json` 캐시.
- **실행 전에 세 가지를 잰다**: ① 목록 응답 수 ② 뷰어 JSON 에 토큰이 있는가 ③ 이미지/본문 API 가 200 인가. 하나씩 프로브로 확인한 뒤에만 전체 루프를 돌린다.
- **저장은 멱등(idempotent)하게.** 이미 받은 회차는 건너뛰고(SKIP), 받은 것은 `_manifest.json`(또는 txt 파일)으로 남겨 재개할 수 있게 한다.
- **진행 보고 형식**: "제목 1~N화" (1화부터 빠짐없이 받은 최대 화). 결측 화가 있으면 "1~N화 중 M화 빠짐(목록: …)"으로 따로 적는다.

## 1. 언제 쓰나
- 뉴토끼 회차를 NAS 로 받아 달라는 요청(소설 `/novel/<nid>`, 만화 `/manhwa/<wid>`, 웹툰 `/webtoon/<wid>`).
- "완결까지" 요청은 먼저 **공식 페이지에서 완결 여부·총화수**를 확인한다. 공식 확인처: 네이버시리즈 `series.naver.com/novel/detail.series?productNo=…`, 노벨피아 `novelpia.com/novel/…`, 문피아 `munpia.com/novel/detail/…`. 연재 중이면 완결분이 없다 — 07:42 정정 사례(4717만 완결 415, 가챠 381·즉사기 235·초월자 292 연재 중).

---

## A. 소설 본문 경로 (shadow-v3, 2026-12-20~)
본문이 페이지 HTML 에 없다. `toki_collect.py`(innerText)는 0건 저장.
1. `GET /novel/<nid>/<eid>` → `#theme-novel-viewer-data` JSON 의 `token`
2. `POST /api/nv-issue` → Set-Cookie `nv` = `b64url(32B키).서명`
3. `POST /api/novel-content` 헤더 `x-novel-client: shadow-v3`, `x-nv-session: <nv>`,
   body `{novelId, episodeId, token, nonce, proof}`
   - `nonce = urlsafe_b64(os.urandom(24))`
   - `proof = urlsafe_b64(HMAC-SHA256(key=nv문자열, msg=token + "." + nonce))`
4. 복호화 `key = SHA256(b64url_decode(nv.split('.')[0]) + ":<nid>:<eid>:v3")`,
   payload = b64url(`iv[12] || AES-GCM ct`)
5. 결과 `kind=text-shuffled` → `perm` 배열로 문단 순서 복원
6. 회차 목록: `?epage=N` (한 페이지 101편), JSON-LD `hasPart[].url` / `li.list-item a`

### 빠른 실행 (N100 서버 기준)
```bash
# 한 권: 이어 받기(이미 받은 회차 SKIP)
TMPDIR=/tmp python3 ~/.hermes/scripts/kr3_toki_collect4.py <novel_id> --sleep 5 --log /tmp/toki.log

# 여러 권: 429 쿨다운을 지켜 순차 재개
setsid nohup ~/.hermes/scripts/kr3_toki_run.sh 3 4717 34907 58550 34038 >> /tmp/kr3_toki_run.log 2>&1 < /dev/null &
```
- 종료코드: `0` 끝(실패 0) · `1` 일부 실패 · `2` 회차 목록 0 · `3` 이미 실행 중 · `4` 429 쿨다운 · `5` 도메인 죽음(인증서 불일치).
- 실행기 `kr3_toki_run.sh` 는 rc=4 면 `PACE_COOLDOWN.json` 의 `retry_after+30` 초를 쉬고 재시도한다. **하한 1800초 패치됨**(2026-12-20, 600초로는 안 풀림).
- 저장: `/mnt/nas_10tb/hermes/03_소설/뉴토끼/<제목>/회차/<0000화>_<eid>_<제목>.txt` + `<제목>_전편합본.txt`(끝에 자동 재조립) + `<제목>/PACE_COOLDOWN.json`.
- 진행 확인: `ls "<제목>/회차" | wc -l` · 첫/마지막 파일 이름.

### 429 쿨다운 (제일 중요)
- 응답 429 `error=novel_pace_cooldown` + `retryAfter`(초, 기본 600). 그 시간만큼 **완전히 쉰 뒤** 재개. 반복하면 `novel_collection_blocked`(영구 차단, IP 단위).
- `scope=net` 이면 같은 IP 의 **다른 권도 같이 잠긴다**.
- 실측(2026-12-20): 600초를 지켜도 즉시 429 → `retry_after` 를 3600 으로 올리고 실행기 sleep 하한 1800초. 그래도 안 풀리면 더 늘리고 사람에게 알린다.
- 쿨다운을 무시하고 재시도하지 않는다. 한 대기 중 재시도는 그 쿨다운만큼 늘린다.
- 권장 간격: 회차당 3~5초(`SLEEP_EP=5.0`).

## B. 만화·웹툰 이미지 경로 (2026-12-20 실측)
- 목록: `/{manhwa|webtoon}/<wid>?epage=N` (100편/쪽). `<li class="list-item">` 안 `wr-num`·`item-subject`.
- 회차 페이지 `#theme-viewer-data` JSON → `token`, `imageApiPath`.
  - **manhwa**: `POST /api/manhwa-images` body `{workId, episodeId, token, nonce, proof:""}` + 헤더 `x-images-client: viewer-v1`, Origin/Referer → 200, 이미지 URL 목록.
  - **webtoon**: 같은 API 가 401 `missing session` → `POST /api/nv-issue {}` 로 쿠키 `nv` 받고,
    `proof = urlsafe_b64(HMAC-SHA256(nv, token + "." + nonce))`, 헤더 `x-nv-session: nv` → 200.
- 이미지 호스트 `apitk.peertrk.com` — **호스트별 성공률이 다르다. 실측: 로컬 VM 8/8, NAS 15%(TLS reset, 순차 4초 간격도 0/6).**
  → **환경 표준: 이미지는 다운로드가 되는 기계에서 받아 NAS 로 `POST /put-file?path=` 로 기록.** (133KB 1.2초 성공)
- 저장: `/mnt/nas_10tb/hermes/04_만화/뉴토끼/<제목>/<0000화>_<eid>/pNNN.jpg`(3자리 1부터) + `_manifest.json`
  `{kind,wid,eid,num,title,count,expected,bad,complete,ts}` — `complete = count==expected and count>0`.
- 스크립트: NAS `~/.hermes/scripts/kr3_toon_urls.py`(목록/URL, exec 60초 제한 때문에 4화 배치) · 로컬 `~/workspace/kr3_toon_local.py`(병렬 6~8, 상태 `~/workspace/toon_state/<kind>_<wid>.json`).
- 실행 예:
```bash
python3 -u ~/workspace/kr3_toon_local.py webtoon 4229 --max-eps 2000 --sleep 1   --workers 8 --batch 4
python3 -u ~/workspace/kr3_toon_local.py manhwa  2    --max-eps 2000 --sleep 0.5 --workers 6 --batch 4 \
  --filter-re '^(?!.*(상디|별편|콜라보|스핀|번외)).*원피스.*\d+(\.\d+)?화$'
```
- 속도: 웹툰 1화 20~80초(20~107장), 만화 1화 4~40초(20장). 1180화·251화면 몇 시간 → **40초 남짓마다 상태 파일 저장, 감시 크론(30분)으로 완료 판정**.

### 제목 필터 함정 (원피스 사례)
- 목록 제목이 **중간이 잘려** 나온다: `원피스(ONE PI…ECE) 555화`, `(ONE PIECE…)원피스 774화`.
  → `^원피스\(ONE PIECE\)` 같은 앞머리 고정 패턴은 본편 다수를 놓친다.
  → `^(?!.*(상디|별편|콜라보|스핀|번외)).*원피스.*\d+(\.\d+)?화$` 처럼 "포함 + 숫자화로 끝 + 스핀오프 제외".
  → 본편 수는 `화` 번호 집합으로 검증(1..max 빠짐 목록). 실측 원피스 본편 1180화(1100만 빠짐), 스핀오프 80건·권 단위 50여건은 제외.
- 같은 화수의 eid 가 여러 개면 최신만 남긴다.

---

## 차단·도메인 죽음 (공통)
- **`자동 수집으로 사이트 이용이 차단되었습니다`** 문구: 짧은 시간 다량 요청(특히 소설+만화 동시)의 결과다. 실행을 멈추고 몇 분 뒤 재개하면 회복(실측 08:31 1회→멈추니 정상). 판정 마커: `자동 수집으로`.
- 429는 있었으나(소설) 만화 API 는 아니었다.
- **도메인 죽음**: TLS `Hostname mismatch`/`CERTIFICATE_VERIFY_FAILED`, 루트 404. 실측 2026-12-20 01:40~08:15(Azure Front Door 150.171.x 로 잠깐 넘어감 → 08:15 복구).
  판정 `curl -4 -s -o /dev/null -w "%{http_code}" --max-time 12 -A Mozilla/5.0 https://newtoki1.org/` → 200 살아 있음. 죽으면 실행기 중단(rc=5) + 사용자 알림.
- 대체 도메인은 검증 없이 쓰지 않는다(Cloudflare `Just a moment` 403 은 수집 불가). 실제 회차 페이지에 `theme-novel-viewer-data`/`theme-viewer-data` 가 있는지로 확인.
- 잠깐 죽다 살아날 수 있다 → 복구되면 같은 id 로 재실행(받은 건 SKIP).

## 환경 차이 대응표 (어느 환경에서도)
| 증상 | 원인 | 표준 대응 |
|---|---|---|
| 원격 exec 이 60초에 끊김 | 브리지/원격 타임아웃 | 회차 목록은 4화 배치, 장시간 루프는 `setsid nohup ... > log`, 결과 파일만 읽기 |
| 이미지 다운로드 실패(TLS reset) | 그 호스트의 IP/네트워크 | 다른 기계에서 받아 `put-file` 로 기록 |
| 브리지 502 간헐 | 터널 불안정 | 6회 재시도(1→15초 백오프), 실패 시 12초 쉬고 루프 계속(예외로 죽지 않게 try/except) |
| 실행기 여러 개 | 여러 곳에서 동시 복구 | `pgrep` 으로 1개만 남기고 kill, 잠금 파일 확인 |
| 상태 파일 없음 | 첫 실행 | total·title 을 목록 응답에서 채워 새로 만든다 |
| 완료 판정 불가 | 크론 기준 수치가 옛 값 | 기준 화수는 목록에서 센 total 로 맞춘다(고정 상수로 두지 말 것) |

## 스크립트 사본 (이 폴더 `scripts/`)
- `toki_collect_shadow.py` = `~/.hermes/scripts/kr3_toki_collect4.py`
- `toki_run.sh` = `~/.hermes/scripts/kr3_toki_run.sh` (쿨다운 하한 1800초·DOMAIN_DEAD rc=5)
- `toon_urls.py` = `~/.hermes/scripts/kr3_toon_urls.py` (NAS 쪽 URL 뽑기)
- `toon_local.py` = `~/workspace/kr3_toon_local.py` (다운로드→put-file→manifest)
실행 위치는 `~/.hermes/scripts/`·`~/workspace/`. 스킬 폴더 사본은 다른 서버에 옮길 때.

## 새 사이트·새 도메인에 적용하는 표준 8단계 (어떤 사이트든)
1. **살아 있나**: 루트 GET 200 · 응답 시간 · IPv4(AF_INET).
2. **목록**: 한 페이지 요청 → 항목 셀렉터/JSON 찾기 → 총 개수·최대 화수·중복 eid 확인 → 캐시 파일로 저장.
3. **회차 페이지**: 뷰어 데이터 블록(JSON) 존재 확인 → 토큰 필드 이름.
4. **API 프로브**: 있는 API 를 **한 화만** 호출해 200/401/403 의 몸을 읽는다(힌트 문구가 다음 단계를 알려 준다: `missing session`, `cookie_required`).
5. **세션·서명**: 필요하면 `/api/nv-issue` 같은 세션 발급 → HMAC proof 규칙 그대로.
6. **내용 받기**: 본문이면 복호화 키식·perm, 이미지면 URL 배열.
7. **저장·매니페스트**: 경로 규칙 + `_manifest.json`(complete) + 상태 json → 멱등 재개.
8. **감시·보고**: 30분 크론(완료 조건·재기동 명령·PARTIAL 재시도 지침을 본문에) → 완료 시 보고 후 enabled:false.

## 함정 요약 (반드시)
- IPv6 → `403 NGINX_CIDR_CF`.
- Playwright: `TMPDIR=/tmp`, 프로필 `/home/fred9303/pw_profile_nt`(숨김 폴더 프로필은 Snap 거부), `--disable-ipv6 --host-resolver-rules=MAP newtoki1.org <IPv4>`. 같은 프로필 두 프로세스 → `ProcessSingleton` 종료.
- 제목이 `Cloudflare`/`Access denied` 인 채로 폴더를 만들지 않는다(가짜 폴더 방지).
- `kr3_toki_run.sh` 40회 반복은 rc=1 계속이면 그대로 돈다 → 도메인 죽음(rc=5)으로 끊기.
- 원격 heredoc 은 셸이 먼저 해석해 깨진다 → base64 로 보내 실행.
- `build.py`·브리지 스크립트를 만화·소설 수집과 무관하게 건드리지 않는다.
