---
name: runtime-verify-no-silent-fail
description: 수정·분할·패치 완료 보고 전 실제 실행 환경(venv) 1회 검증, import */rXX 번호 충돌 AST 점검, except:pass 조용한 실패 금지를 강제하는 공용 검수 스킬.
---
# runtime-verify-no-silent-fail

모든 에이전트(피클1·피클2·일꾼)는 코드·루틴·모듈을 고치고 완료로 보고하기 전에 아래 3가지를 통과한다.

1. **실제 실행 환경(`venv`) 1회 실행 `rc=0` 확인**
   - `py_compile` 통과만으로 완료 보고하지 않는다.
   - 기본 `python3`가 아니라 대상 서비스의 실제 Python(`.hermes/venv/bin/python` 등)으로 1회 스모크 테스트하고 `rc=0` 출력을 남긴다.
   - 핵심 훅에는 가급적 외부 패키지 의존성을 넣지 않는다(예: Redis `SET NX EX`는 stdlib `socket` RESP 사용).

2. **동시 수정 충돌·`import *` `_헬퍼` AST 사전 점검**
   - `zero_routines.py` / `zr_modules/`에 새 루틴(`rXX`)을 추가하기 전 `python3 ~/.hermes/scripts/zero_routines.py --only=r62`로 번호 충돌·`_헬퍼` 누락이 0건인지 확인한다.
   - `from X import *`를 쓰는 분할 모듈은 `_`로 시작하는 헬퍼가 건너뛰어지지 않도록 명시적으로 `import`한다.

3. **조용한 실패(`except Exception: pass`) 금지**
   - fail-open이 필요하더라도 에러를 완전히 삼키지 말고 최소 1줄 카운터/상태 키/로그를 남긴다.
   - 수정 후 `r62`(복리연결)·`r65`(스킬강제)가 `rc=0`인지 확인한 뒤 완료 보고한다.

## 연계 공용 스킬 (5종)
- `verify-before-done` (실환경 1회 `rc=0` 영수증)
- `auth-precheck` (인증 실패 조용한 무시 금지)
- `app-html-safe-patch` (패치 후 HTTP 200·실환경 검증)
- `queue-ticket-ops` (`r62` 번호 충돌·`import *` AST 사전 점검)
- `archive-with-refcheck` (이동 후 `r62`·`r65` 실전 `rc=0` 확인)


<!-- ABSORBED_LEGACY_6_V1 -->
## 흡수된 구형 검수·무결성·호환성 스킬 6종 핵심 체크리스트 (2026-12-23)

### archive-with-refcheck
- `scripts/*.py`, 하위 폴더, 구형 자산 등을 `~/.hermes/archive/`로 이동/정리할 때.
- 삭제 금지**: 항상 `~/.hermes/archive/<분류>_YYYY-MM-DD/`로 무삭제 이동.
- 이동 전 역참조 스캔**:

### auth-precheck
- 네이버 크롤링/로그인 작업, 구글 드라이브 업로드(`rclone jiwoo:`), 텔레그램 수집·분석 작업 전.
- Telegram**: `~/.hermes/secrets/tg_jiwoo.session` 존재·크기 확인 (내용 열람 금지).
- Google Drive**: `rclone listremotes`에 `jiwoo:` 존재 및 최근 Outbox `pushed_rc=0` 확인.

### verify-before-done
- `timer_hub_27/37.py`, `zero_routines.py`, `zr_modules/*.py`, `queue_board.py`, 앱 API/JS 등 **실행되는 코드**를 패치했을 때.
- 문법 검사: `python3 -m py_compile <파일>`
- 실전 1회 실행 (생략 금지)**:

### worker-truth-check
- `진행중/{who}/` 폴더 점유 및 `booster_control.py` 설정값만으로 작업 중 추정 금지**:
- 한도초과·휴면으로 죽기 직전 잡은 티켓 파일이 폴더에 남아 있을 수 있다.
- 순위 정본은 대시보드 `/api/worker-status` + 실제 `ps` PID 생존 여부**:

### backup-auto-audit
- backup audit
- weekly 백업
- llm-provider-runtime-verification

### systematic-pipeline-audit
- Evidence collection first**
- Inspect actual files, configs, logs, scripts, and outputs.
- Quantify state with real counts: failure rates, duplicate counts, path mismatches.
<!-- /ABSORBED_LEGACY_6_V1 -->


<!-- ABSORBED_CORE6_V1 -->
## 흡수된 1순위 디자인·안전패치·SSOT·근본원인 스킬 6종 (2026-12-23)

### design-system-ivory-dark
- `music.html`, `study.html`, `shift.html`, `invest.html` 등 앱 화면의 색·테마·목록·플레이어 UI를 만들거나 고칠 때.
- `human-ui-design` 스킬의 하위 규격이다. 충돌하면 human-ui-design의 원칙(액센트 1색·면 단계·터치 44px)이 우선하고, 이 스킬은 색 토큰 값과 결함 린트만 정한다.
- 새 타이머·데몬·상시 감시 금지. 린트는 기존 `app_deep_qa.py`·`zero_routines.py` 0토큰 체계에 규칙으로 얹어 패치 전후 1회 실행으로만 돈다.

### human-ui-design
- 보라/파랑 네온 그라데이션, 형광 글로우, 과한 유리(Glassmorphism) 블러 남발 금지
- 제목·카드·버튼에 이모지 도배 금지 (아이콘은 단정한 1.5px 스트로크 SVG)
- 카드마다 두꺼운 테두리·배지(pill chip) 도배 금지

### app-html-safe-patch
- `music.html`, `study.html`, `shift.html`, `invest.html` 또는 각 앱 모듈 JS/CSS를 수정할 때.
- 패치 전 `~/.hermes/archive/bak_2026-12/`에 원본 백업 저장.
- 모듈 정본(`*_src/` 등)과 라이브 HTML이 어긋나 있으면 **임의 덮어쓰기 금지** — 먼저 재조각/동기화 티켓으로 분리 (`261222-MUSIC-RESYNC1` 방식).

### 5why-root-cause
- Why 1 (현상)**: 왜 이 작업이 멈췄는가? (예: 파일 잠금 / 타임아웃 / 권한 오류)
- Why 2 (직접 원인)**: 왜 그 오류가 났는가? (예: 다른 일꾼이 점유 중 / NAS 직접 스캔)
- Why 3 (구조 원인)**: 왜 한 명에게 전체가 묶여 있거나 매번 거기서 막히는가?

### runtime-ssot-governance
- 설정 파일(.env)이 여러 곳에 분산되어 있을 때
- services.yaml의 정의와 실제 실행 프로세스가 일치하지 않을 때
- canonical-structure-governance

### evidence-based-system-modification
- services: `systemctl --user is-active` for all related units
- processes: `pgrep -af` for related module names
- config: SHA256, sizes, and timestamps of canonical files; record baseline functional output of the target (e.g., a search query or
<!-- /ABSORBED_CORE6_V1 -->
