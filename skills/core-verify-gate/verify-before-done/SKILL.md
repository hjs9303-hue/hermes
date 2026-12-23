---
name: verify-before-done
description: 패치·수리 후 py_compile만 보고 완료 처리하는 실수를 막기 위해, 수정한 그룹·스크립트를 실제로 1회 실행해 rc=0 영수증을 확인한 뒤에만 완료 보고하는 공용 검증 스킬.
---

# verify-before-done (실전 1회 검증 후 완료)

## 언제 쓰나
- `timer_hub_27/37.py`, `zero_routines.py`, `zr_modules/*.py`, `queue_board.py`, 앱 API/JS 등 **실행되는 코드**를 패치했을 때.

## 필수 순서
1. 문법 검사: `python3 -m py_compile <파일>`
2. **실전 1회 실행 (생략 금지)**:
   - 허브 그룹 수정 시: `python3 ~/.hermes/scripts/timer_hub_37.py --group=<수정그룹>`
   - 루틴 수정 시: `python3 ~/.hermes/scripts/zero_routines.py --only=<rXX> --apply`
   - 웹 앱 수정 시: `/health` 또는 해당 페이지 HTTP 200 확인
3. 영수증 확인: `~/.hermes/state/receipts/*.json`의 `rc == 0` (또는 설계된 `rc == 2`) 및 `bad == []` 실측.
4. 위 1~3 통과 전에는 **"완료/완성"** 표현 금지. 타임아웃·실패 시 그대로 미확인/실패 보고.

## 연계 검수 (runtime-verify-no-silent-fail)
- 완료 보고 전 `py_compile`이 아닌 **실제 대상 `venv`에서 1회 실행 `rc=0`** 영수증을 확인한다.
- 핵심 훅의 `except Exception: pass` 조용한 실패를 금지하고 최소 1줄 상태 카운터·로그를 남긴다.
