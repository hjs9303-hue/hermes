# 개발-시험-배포 3단계 (음악·교번 공용)

`release.py` 하나로 라이브를 **합본 교체로만** 바꾼다. 라이브 파일은 0444 로 잠겨 있어
손으로 고치면 OS 가 막는다(2026-12-16 지우님 결정 · 티켓 261216-307).

## 자리

| 무엇 | 어디 |
|---|---|
| 정본(모듈·템플릿) | `music_src/`, `shift_src/` |
| 합본 | `<앱>_src/dist/<앱>.html` |
| 시험 페이지 | `http://127.0.0.1:8082/shift-app/test` · `/music-app/test` (staging 합본) |
| 라이브 | `shift.html` · `music.html` (0444) |

## 순서

```bash
cd ~/.hermes/services/runtime/dashboard

python3 release.py lock    shift core,hero --who keyring_2   # 같은 모듈은 한 사람만
#  ... 모듈 파일을 고친다 (라이브는 절대 건드리지 않는다) ...
python3 release.py stage   shift --who keyring_2             # 합본 → dist + staging
#  시험 페이지를 열어 확인: /shift-app/test
python3 release.py promote shift --who keyring_2             # 확인한 그 합본만 라이브로
python3 release.py unlock  shift core,hero --who keyring_2
```

## 명령

- `check <앱>` — 합본이 라이브와 같은지·어긴 모듈이 있는지 본다.
- `stage <앱>` — 합본을 만들고 시험 자리에 올린다. **라이브는 그대로.**
- `promote <앱>` — 시험 자리 합본을 라이브로. 확인한 것과 다르면 거절한다.
- `lock / unlock / locks` — 모듈 단위 잠금. 다른 모듈은 동시에 잡을 수 있다.
- `baseline <앱>` — 지금 모듈 상태를 기준선으로. 이후 `changed_modules` 가 실제 수정만 보여준다.
- `status <앱>` — 라이브 잠금 상태·드리프트·시험 합본 유무.

## 막는 것

1. **라이브 직접 수정** — 0444 잠금. `promote` 만 잠깐 풀고 다시 잠근다.
2. **확인 안 한 합본 배포** — `promote` 는 staging 과 방금 조립한 것이 다르면 거절(rc 3).
3. **라이브가 정본과 어긋난 채 덮어쓰기** — 기준 지문과 다르면 거절. `resplit.py` 로 정본을 다시 잡거나 `--force`.
4. **남의 모듈 덮기** — 잠금이 있으면 `stage`·`promote` 가 거절(rc 5).

## 교번 앱 정본 다시 잡기

`shift.html` 이 예전에 직접 수정돼 정본과 어긋났다. 그때는:

```bash
cd shift_src && python3 resplit.py            # 검사만(라이브와 바이트 일치 확인)
cd shift_src && python3 resplit.py --write    # 모듈·템플릿을 라이브 기준으로 다시 쪼갠다
```

`resplit.py` 는 라이브를 조각내 정본으로 만들고, 조립하면 라이브와 바이트 단위로 같아지는지
검사한 뒤에만 쓴다(다르면 중단). 2026-12-16 에 이 방법으로 교번 라이브(389,274B)를 18개 모듈로
다시 나눴고, 조립 결과가 라이브와 같아짐을 확인했다.

## 배포 전 검사 — 앱 경계(단방향)

지인·타인에게 건네는 앱에는 대시보드·NAS로 나가는 링크를 넣지 않는다(2026-12-17 · 261217-9936).
`stage` 로 시험 화면을 만든 뒤, `promote` 전에 한 번 돌린다.

```bash
python3 ~/.hermes/scripts/app_boundary_lint.py --app shift    # 위반 있으면 rc 1 → promote 하지 않는다
python3 ~/.hermes/scripts/app_boundary_lint.py                # 앱 전체(shift·music·study·aptech·invest …)
```

앱 안에서 다른 화면으로 가는 링크는 앱 자기 경로(`/shift-app/...`)만 쓴다.
대시보드 바로가기(`index_src/…`)는 그대로 둔다 — 방향은 대시보드 → 앱 하나뿐이다.

## 정본 방향과 라이브 덮어쓰기 가드 (261225-BUILDER-DRIFT-LOCK)

- 정본 방향은 한쪽이다: `*_src/`(template.html + modules/*) → `*_src/dist/<앱>.html` 합본 → 시험 페이지 → `release.py promote` → 라이브.
  라이브 파일을 직접 고치지 않는다(라이브가 정본과 어긋나 있으면 `release.py check <앱>` 이 알려 준다).
- `shift_src/build.py --write` 와 `collab_src/build.py` 는 라이브가 정본과 어긋나 있으면(드리프트) **쓰지 않고 rc 6 으로 멈춘다**.
  정말 덮어야 하면 `--force-overwrite` 를 붙인다(백업은 그대로 뜬다).
- `music_src/build.py --write` 는 원래 라이브 직접 수정을 rc 3 으로 막았다. 이제 같은 뜻의 `--force-overwrite` 로만 뚫는다.
- 라이브를 정본으로 다시 쪼개는 판단은 사람이 한다(`shift_src/resplit.py --write`, music 은 reslice).
