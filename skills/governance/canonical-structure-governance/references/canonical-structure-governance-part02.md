# canonical-structure-governance — 상세 2/3

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

### 2-ter. 심링크로 파일 통합 패턴 (Symlink Unification)

관리 장부가 실행 정본을 복제하고 있을 때, **물리적으로 단일 파일로 통합**하는 패턴이다. 이번 세션에서 `cron/jobs.json`에 적용했다.

**사전 조건:**
- 두 파일이 동일한 내용을 가져야 함 (동기화 상태)
- 한쪽만 "실행 정본"으로 읽히고, 다른 쪽은 읽기 전용 호출자만 있어야 함

**실행 순서:**
1. **읽기 호출자 전수 조사**: `grep -rn '경로' --include='*.py'`로 두 파일을 읽는 호출자 식별
2. **쓰기 호출자 전수 조사**: 두 파일에 write하는 호출자 식별
3. **판정**: 쓰기 호출자가 0건이고, 읽기 호출자가 전부 분석/검증 도구면 심링크 전환 안전
4. **백업**: 정본 파일 백업 (`파일.bak.YYYYMMDD`)
5. **전환**: `rm <관리장부> && ln -s <상대경로_정본> <관리장부>`
6. **검증**: `readlink` 확인 + `diff` 확인 + 읽기 호출자 실행 확인

**주의:**
- 쓰기 호출자가 1건이라도 있으면 심링크 전환 불가 → 코드 수정으로 쓰기 경로를 정본으로 변경한 후 다시 조사
- 실행 경로(스케줄러)가 읽는 파일은 절대 심링크로 대체하지 않음. 실행 경로가 읽는 쪽이 "정본"

**사례:**
- `resources/cron/jobs.json` → `../../cron/jobs.json` (2026-09-06)
  - 읽기 호출자 2건: `change_impact_analyzer.py`, `verify_model_consistency.py`
  - 쓰기 호출자: 0건
  - 전환 안전 판정 후 실행

### 3. 구조 교정 (Structural Correction)
1. 영향도 조사 실행
2. 5Why + 맥킨지 메타루프
3. 격리 manifest 생성
4. 파일 이동/심링크 정리
5. 런타임 검증 실행
6. 결과 기록

### 3-bis. 검증 모듈 표준화 (Verification Module Standardization)
검증 모듈을 추가/정리할 때는 다음 표준을 따른다:
- **정본 위치**: `scripts/validation/<module>.py`
- **레거시 호환**: 기존 위치에 심링크 생성
- **정책 등록**: `verification_policy.yaml`에 모듈/스위트 항목 추가
- **스위트 진입점**: `textbook_verify_suite.py`는 도메인 검증의 단일 진입점
- **금지**: 세션 생명주기 점검(`session_end_verify.py`)을 도메인 스위트에 혼합하지 않는다

상세: `references/verification-module-standardization-2026-09-03.md`

### 3-ter. 실행 경로 게이트 배선 검증 (Execution Path Gate Wiring Verification)

**핵심 원칙**: 진단/보호 게이트는 **실제 런타임 실행 경로에 배선된 뒤에야** 의미를 가진다. 배선되지 않은 게이트는 "문서화된 의도"일 뿐 실제 보호 장치가 아니다.

**검증 패턴**: 모든 게이트에 대해 런타임 검증 루프에서 다음을 확인한다:
1. 게이트 모듈이 실행 경로 파일에서 import/호출되는지
2. handoff 등 상태 계약과 실행 경로의 보호 로직이 일치하는지
3. 게이트 테스트 통과 ≠ 런타임 보호 (배선 확인 필수)

**적용 대상 게이트** (2026-11-02 기준):
- 전략 계약 게이트 (`scripts.strategy_contract_gate`) → `hxl_loop.py`, `paper_trader.py`, `news_consumer_v2.py`
- 승인 토큰 게이트 (`libs.core.approval_token`) → `paper_trader.py` (배선됨)
- 세션 시작 검증 (`scripts/session_start_check.py`) → cron 진입점

**드리프트 감지 규칙 확장**:
- 진단 도구에서만 게이트 호출, 실행 경로에서 호출 안 함
- handoff 상태(`unassigned`)와 실행 경로 보호 로직 불일치
- 게이트 테스트 통과를 런타임 보호로 착각

상세: `references/execution-path-gate-wiring-verification-20261102.md`

### 3-quater. DB Source 라벨 변경 절차 (Source Label Change Procedure)

## 금지 사항
- 정본 경로를 하드코딩하지 않는다
- 파일을 직접 삭제하지 않고 격리한다
- "그 위치에 없다"는 이유만으로 "사용되지 않는다"고 판단하지 않는다
- 실행 경로를 확인하지 않고 상태를 판단하지 않는다

### 환경파일 SSOT 패턴 (2026-09-05)
이 세션에서 실측으로 확정된 환경파일 관리 패턴이다. 단순 파일 분산 방지를 넘어 '주입 게이트' 구조를 도입한다.

### 정본 위치 규칙 (Governance Store)
- **Global**: `governance/env/global.env` (공통 설정 정본)
- **Secrets**: `governance/env/secrets.env` (보안/비밀 값 정본)
- **Profiles**: `governance/env/profiles/{bot}.env` (봇별 고유 설정 정본)
- **런타임 참조**: `profiles/{bot}/.env` 및 `runtime/config/*.env` 등은 정본으로의 심볼릭 링크 또는 생성물로 관리

### 주입 게이트 (Canonical Loader)
- 모든 서비스는 `libs/core/canonical_loader.py`를 통해 설정을 로드한다.
- **로드 계층**: `Global` -> `Profile` -> `Secrets` (우선순위 적용)
- **강제 사항**: 코드 내에서 `.env` 파일을 직접 `read()` 하거나 `dotenv.load_dotenv()`를 개별적으로 호출하는 행위를 금지하고 Loader 사용을 강제한다.

### systemd EnvironmentFile 규칙
- **정본 직접 참조 우선**: `EnvironmentFile=/home/fred9303/.hermes/governance/env/profiles/{bot}.env`
- 심링크 경로를 직접 참조하지 않는다. 정본 경로로 직접 지정하면 심링크가 끊어져도 서비스가 죽지 않는다.
- 변경 후 systemd daemon-reload + 서비스 재시작 필수

### 검증 게이트 패턴
- `ExecStartPre`에 env 파일 존재 검증 스크립트 추가
- 파일 존재만 확인하고 내용 검증은 서비스 코드에서 담당한다.
- 검증 실패 시 서비스 시작 전에 차단 -> 원인 파악 시간 15분 -> 1초

### 롤백 안전장치
- 변경 전 반드시 서비스 상태 스냅샷 저장
- DB 컨테이너가 실행 중인 상태에서 `hermes-postgres.service` 를 변경하면 포트 충돌 발생
- `frosty_shaw` 와 같은 실행 중인 컨테이너가 있으면 서비스 변경을 보류한다.

## 언어 규칙 정본 유지보수 (Language Rules Canonical Maintenance)

출력규칙 정본(`HERMES_LANGUAGE_RULES.md`)은 단일 진실원(SSOT)이다. 정본이 바뀌면 **런타임 재생성 → 주입 검증 → 해시 일치 확인**까지 한 절차로 진행한다. 표/형식만 바뀌어도 런타임을 재생성해야 한다.

### 고정 규칙
- 정본 수정만으로 끝내지 않는다.
- 런타임 산출물은 정본의 자동 생성물이다. 수동 편입은 금지한다.
- 주입 코드(`agent/system_prompt.py`)가 stable tier에 규칙 블록을 포함하는지 검증한다.

### 표/형식 정리 패턴
가독성 문제는 규칙 내용 변경보다 **표 정렬·들여쓰기·라인 구조** 문제인 경우가 많다. 다음을 우선 확인한다.
- 절대 규칙 표의 서브 라인(`|||` 등)이 서브 row처럼 보이면 한 줄 규칙 표준으로 통일한다.
- 같은 섹션 안에서 들여쓰기·구분선이 일관되지 않으면 정본 표준과 비교 후 정리한다.

### 재생성·검증 표준
```bash
python3 /home/fred9303/.hermes/scripts/generate_runtime_core.py
python3 /home/fred9303/.hermes/skills/verification/hermes-prompt-injection-verification/scripts/verify_language_rules_injection.py
```
1. 정본 수정
2. 런타임 재생성
3. 주입 검증 `PASS` 확인
4. source hash / runtime contract hash 정상 출력 확인

### 런타임 범위 드리프트 주의
런타임 생성 스크립트의 섹션 포함 범위가 정본보다 좁으면 운영에 반영되지 않는 규칙이 생긴다.
- 정본 섹션 수와 런타임 섹션 수가 다르면 `scripts/generate_runtime_core.py`의 `RUNTIME_SECTIONS`를 먼저 확인한다.
- SOUL_COMMON 등 범위를 넘는 내용을 런타임에 직접 혼입하지 않는다.
- 참조: `references/language-rules-runtime-scope-drift-2026-09-03.md`

### 도메인 용어 분리 패턴
정본이 출력규칙 외 도메인 용어·경계·용어집을 포함하면 범위가 비대해진다. 별도 SSOT로 분리한다:
1. 정본에서 도메인 섹션 추출 → `HERMES_LANGUAGE_GLOSSARY.md` 등 별도 SSOT 생성
2. 정본 해당 섹션 위치에 **한 줄 참조**만 남긴다.
3. 정본 드리프트 방지 3항에 용어집 해시를 추가한다.
4. 생성기 `RUNTIME_SECTIONS`에서 도메인 섹션을 제거한다.
5. 런타임 빠른 목차에 용어집 참조를 추가한다.
6. 런타임 재생성 후 섹션 목록에서 도메인 섹션이 사라졌는지 확인한다.
7. 용어집은 독립 SSOT이므로 정본·런타임 변경 없이 도메인 용어만 확장할 수 있다.

**유령 SSOT 주의**: 용어집 파일을 만들고 정본·런타임·생성기 어디에도 참조를 추가하지 않으면 다음 세션이 용어집 존재를 모른다. 분리 후 반드시 3곳 참조를 확인한다.

### Stable-tier 프롬프트 예산 거버넌스
단일 소형 모델로 장기 운용할 때는 **stable tier 부피**가 규칙 준수의 실제 병목이 된다.
- 컨텍스트 한도가 명시적으로 크지 않은 무료 소형 모델은 입력이 길어질수록 규칙 밀림 발생.
- 해결은 "모델 교체"가 아니라 **프롬프트 예산 + 우선순위 관리**로 접근한다.

#### 1) 스킬 인덱스 예산 렌더링
`agent/prompt_builder.py::build_skills_system_prompt()`에서 다음을 적용한다:
- 스킬 수가 100개를 넘으면 설명을 80자, 아니면 140자로 트리밍
- 카테고리 헤더와 스킬 이름은 보존하고 설명만 자름
- 트리밍 표시(`...`)를 붙여서 이름 기반 recall은 유지

#### 2) Skills 프롬프트 상한 게이트
환경변수 `HERMES_SKILLS_PROMPT_BUDGET`로 상한을 둔다. 기본값: 10,000자.
- 인덱스가 예산을 넘으면 `<available_skills>` 블록 내에서 설명 위주로 뒤에서부터 제거
- 이름/카테고리 헤더/푸터는 보존

#### 3) Stable-tier 전체 상한 게이트
환경변수 `HERMES_STABLE_PROMPT_BUDGET`로 상한을 둔다. 기본값: 32,000자.
- `system_prompt.py::build_system_prompt_parts()` 마지막에서 stable tier 전체 길이를 검사
- 초과 시 앞뒤 2개 블록은 보존하고 중간 블록부터 뒤에서 자름
- 런타임 규칙과 규칙 위반 피드백 블록은 가능한 보존

#### 4) 규칙 위반 피드백 루프
`logs/rule_enforcement.log.1` 최근 40줄에서 위반 마커를 스캔해서 stable tier에 짧은 경고를 추가한다:
- `단일신호확정` → 증거 없이 상태 확정
- `출력전자가검증생략` → 출력 전 자가검증 생략
- `실측없는판단` → 실측 없이 원인 단정
- `검증없는변경` → 검증 없는 변경 작업
- 위반이 감지되면 같은 종류의 위반을 **동일 턴 내 교정**하도록 유도

#### 5) 런타임 규칙 가독성 개선
생성 스크립트(`scripts/generate_runtime_core.py`)에서 extracted sections에 다음을 적용한다:
- **빠른 목차**: 규칙 시작 부분에 1~9장 목차를 넣어 모델이 필요한 규칙을 빠르게 찾을 수 있게 한다.
- **절대 규칙 표 → 리스트 변환**: 기존 표 형태를 스캔하기 쉬운 리스트 형식으로 바꾼다.
- **섹션 시각적 구분**: 작업 실행, 응답 구조 등에 명확한 구분선을 넣어 읽기 쉽게 만든다.
- **부록 압축**: 9장 부록은 예시 패턴과 전수 감사 방법론을 제거한 압축본으로 포함한다.

#### 검증
- 스킬 인덱스 트리밍 후에도 이름 기반 스킬 로드가 정상인지 확인
- `HERMES_STABLE_PROMPT_BUDGET` 이하로 안정 프롬프트가 들어오는지 로그로 확인
- 규칙 위반 피드백이 실제로 다음 턴 system prompt에 포함되는지 확인
- 런타임 규칙에 빠른 목차가 포함되어 있는지 확인
- 부록이 압축되어 있는지 확인

### 금지
- 수동으로 `HERMES_LANGUAGE_RULES_RUNTIME.md`를 직접 편집하지 않는다.
- 표 정리 후 런타임 재생성을 생략하지 않는다.

## 내부 구조 청소 (프로필·정본·스킬·타이머)

### 조사
- 프로필마다 시작 문서(SOUL)의 실제 경로(`readlink -f`), 스킬 링크 2/2, 타이머, 게이트를 확인한다. 중복/어긋남은 파일 개수가 아니라 실제 참조와 실행 경로로 판단한다.
- 같은 규칙이 여러 문서에 있는지, 가리키는 대상이 없는 연결이 있는지, 안 쓰는 타이머/프로필이 있는지 숫자로 센다. "미사용"은 삭제 근거가 아니다.

### 실행 경계
- 승인 없이 풀 수 있는 것: 정본을 가리키지 않는 연결을 정본으로 돌리기, 중복 게이트/중복 링크 정리, 같은 내용의 정본 사본을 정본 심링크로 바꾸기. 고치기 전에 백업(`.bak` + 해시)을 남긴다.
- 승인이 필요한 것: 이동/비활성/아카이브가 운영 경로를 바꾸는 일, 삭제 후보 처리. 계획만 세우고 실행 전에 승인을 받는다.
- 삭제는 하지 않는다. 이동/아카이브/백업으로 처리하고, 지울 후보는 목록으로만 올린다.
- 링크가 정상(2/2)이면 별도 스킬 폴더를 합치지 않는다. 연결 방식의 차이는 고장이 아니다. 문제 없으면 바꾸지 않는다.

### 검증/시험
- 구조 변경 후 런타임 검증(정본 참조, 링크, 타이머/유닛, 실행 경로)을 돌린다.
- 선작업 시험은 대상 티켓이 비었을 때만 한다. 남의 티켓을 뺏지 않는다. 중복 확인, 증거 파일, 부모 기록을 확인하고, 전후 숫자(타이머/프로필/링크/이동)와 확인 안 된 것을 따로 적는다. 세부 절차와 게이트는 `hermes-prework-loop` 스킬을 따른다.

