> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: runtime-ssot-governance
description: 헤르메스 내부 설정(env) 및 실행 경로(execution path)의 정본(SSOT) 관리 및 드리프트 방지 표준.
index_description: 설정 파편화 제거 및 실행 경로-정본 지도 일치화 워크플로우.
trigger:
- 설정 파일(.env)이 여러 곳에 분산되어 있을 때
- services.yaml의 정의와 실제 실행 프로세스가 일치하지 않을 때
category: governance
metadata_version: 1
status: L2 (Production Ready)
related_skills:
- canonical-structure-governance
- investigation-cache-architecture
- skill-network-strengthening
- skill-library-stewardship
---

# Runtime SSOT Governance

헤르메스의 지속 가능성은 '설정'과 '실행'이 단일 진실(SSOT)에 종속될 때 보장된다. 이 스킬은 설정 엔트로피와 실행 경로 드리프트를 제거하는 표준 절차를 정의한다.

## 1. 설정 정본(Canonical Env) 아키텍처

설정 파일의 물리적 파편화를 금지하고 다음 3계층 구조로 강제한다.

### 1.1 정본 저장소 구조
- **Global**: `~/.hermes/governance/env/global.env` (모든 서비스 공통)
- **Profile**: `~/.hermes/governance/env/profiles/{profile}.env` (봇별 고유 설정)
- **Secrets**: `~/.hermes/governance/env/secrets.env` (보안 값, 최우선순위)

### 1.2 주입 메커니즘 (Canonical Loader)
- `python-dotenv`를 통한 파일 직접 읽기를 금지한다.
- `libs/core/canonical_loader.py`를 사용하여 `Global` $\rightarrow$ `Profile` $\rightarrow$ `Secrets` 순으로 Merge 하여 `os.environ`에 주입한다.

## 2. 실행 경로(Execution Path) 정본화

`services.yaml`은 단순 문서가 아니라 물리적 실행 명세서(Execution Specification)여야 한다.

### 2.1 실행 경로 매핑 원칙
- **Systemd-First**: 상시 가동 서비스는 반드시 Systemd Unit으로 정의하고 실행한다.
- **Cron-Only**: 주기적 작업은 `jobs.json`에 정의된 잡으로만 실행한다.
- **Ephemeral**: 세션 내 일시적 작업 외의 모든 프로세스는 `services.yaml`에 등록되어야 한다.

### 드리프트 탐지 및 교정 (Execution Guard)
- `libs/core/execution_guard.py`를 사용하여 `ps` 실측값과 `services.yaml`을 대조한다.
- **그림자 프로세스(Shadow Process)**: 지도에 없는 프로세스는 즉시 정본에 등록하거나 제거한다.
- **실행 모드 위반**: `systemd` 정의 서비스가 직접 `python` 명령어로 실행 중인 경우 '비정상'으로 판정하고 유닛 전환을 수행한다.

### Cron 실행 주체 실측 (2026-09-09)

**실측 결과**: Cron은 별도 daemon이 아닌 gateway 프로세스 내부 worker로 실행된다.
- `execution.db`의 `process_id` 필드가 gateway PID와 일치
- `hermes cron` 시스템에 cron이 등록되지 않은 경우도 있음 (jobs.json만 존재)
- `process_id`가 gateway PID와 동일하면 → cron은 gateway 내부 worker

**패턴**:
- Cron이 gateway 내부에서 실행되면, gateway를 재시작하면 Cron도 함께 재시작됨
- Cron 25개가 gateway 하나에서 실행 → 25개 cron 엔진 = 1개 gateway
- 7개 gateway × 25개 cron = 175개 cron 엔진은 비효율 (실측 확인됨)

**검증 방법**:
```python
import sqlite3
db_path = "~/.hermes/profiles/{profile}/cron/executions.db"
conn = sqlite3.connect(db_path)
cur = conn.cursor()
cur.execute("SELECT DISTINCT pid FROM executions ORDER BY pid")
pids = cur.fetchall()
# PID가 gateway PID와 일치하면 cron은 gateway 내부 worker
```

**참고**: `hermes cron list`가 "No scheduled jobs"를 반환할 수 있음 → cron이 hermes cron 시스템에 등록되지 않은 상태. `jobs.json` 또는 `execution.db`가 실제 cron 정본.

## 3. 5년 지속가능성을 위한 체크리스트

- [ ] 모든 `.env` 파일이 `governance/env/`로 이관되었는가?
- [ ] 서비스 시작 시 `canonical_loader`가 호출되는가?
- [ ] 실행 중인 모든 핵심 프로세스가 `services.yaml`에 매핑되어 있는가?
- [ ] `services.yaml`의 `unit_name`과 실제 Systemd 유닛 파일이 일치하는가?
- [ ] 설정 변경 시 `.env`를 직접 수정하는 대신 정본 저장소를 수정하고 서비스를 재시작하는가?

## 4. Pitfalls & Lessons

- **설정 드리프트**: 동일한 키(`DB_HOST` 등)가 여러 파일에 존재할 때, 가장 최근에 수정된 파일이 아니라 '정본 계층'의 우선순위에 따라 결정되어야 한다.
- **유령 프로세스**: `docker run`이나 `nohup`으로 띄운 프로세스는 `services.yaml`에서 누락되기 쉬우므로 주기적인 `execution_guard` 실행이 필수적이다.
- **권한 제약**: Systemd 유닛 등록 시 `sudo` 권한이 필요하므로, 유닛 템플릿을 먼저 생성하고 배포 프로세스를 분리한다.

## 5. Canonical Path Enforcement Pattern (2026-11-24 실측 완성)

이 세션에서 실측으로 검증된 정본 경로 강제 패턴이다. 단순 문서 정의를 넘어 **런타임 강제 게이트**를 구현했다.

### 5.1 정본 경로 매핑 (Canonical Path Registry)

| 데이터 종류 | 정본 경로 패턴 | 비고 |
|------------|----------------|------|
| 환경 설정 | `runtime/config/bots/{profile}..env` | 단일 정본, 프로필 로컬은 심링크 |
| 시크릿 | `resources/secrets/telegram/bots/{bot}.secret` | 토큰 단일 저장 |
| 상태 DB | `runtime/state/{profile}/state.db` | 단일 정본, 프로필 로컬 심링크 |
| 프로필 설정 | `resources/config/bots/{profile}.yaml` | 게이트웨이 정본 |

### 5.2 Canonical Loader (`scripts/canonical_loader.py`)

모든 설정/시크릿/상태 로드는 이 모듈을 거쳐야 함:

```python
from scripts.canonical_loader import load_env, load_secret, CANONICAL

# 환경변수 로드 (정본 경로만 허용)
token = <비밀값은 적지 않음> "TELEGRAM_BOT_TOKEN")

# 시크릿 로드
secret = <비밀값은 적지 않음>

# 전체 검증
CANONICAL.verify_all_canonical()  # 위반 시 예외 발생
```

**강제 규칙**:
- `os.environ.get()` 직접 사용 금지 → import 시 정본 로더가 선로드
- 프로필별 `.env`는 반드시 `runtime/config/bots/{profile}..env` 심링크
- `state.db` 프로필 로컬 실파일 금지 → 심링크만 허용
- `.env.bak_*` 등 백업 파일이 운영 디렉터리에 있으면 위반

### 5.3 크론용 환경 로더 (`scripts/load_canonical_env.py`)

독립 실행 스크립트(크론, 배치, 워커)가 정본 환경만 읽도록 보장:

```python
# 스크립트 최상단에 배치 (가장 먼저 실행)
from load_canonical_env import load_canonical_env
load_canonical_env("jiwoo_investing_bot")
# 이후 os.environ.get() 사용 시 정본 값 보장
```

**적용된 스크립트** (2026-11-24):
- `scripts/investment/morning_delivery.py`
- `scripts/investment/voice_briefing.py`
- `scripts/telegram_sender.py`
- `scripts/clean_bloated_sessions.py`

### 5.4 일일 검증 크론 (`scripts/canonical_verify.py`)

매일 02:00 실행, 위반 시 즉시 알림:

```bash
# 크론 등록
cronjob create --name canonical-path-daily-verify --schedule "0 2 * * *" --script canonical_verify.py --no-agent
```

**검증 항목**:
1. 프로필 `.env`가 정본 심링크인지
2. 정본 `..env` 파일 존재 여부
3. 프로필 로컬에 `state.db` 실파일 없는지
4. 운영 디렉터리에 `.env.bak_*` 누수 없는지

### 5.5 Pitfall: Profile-Local `.env` 역방향 심링크

이 세션에서 발견된 흔한 실수:
```
❌ runtime/config/bots/profile.env -> profiles/profile/.env  (역방향)
✅ profiles/profile/.env -> runtime/config/bots/profile..env  (정방향)
```

**원칙**: 정본은 `runtime/config/bots/{profile}..env` 실파일, 프로필 로컬이 심링크로 가리킴. 거꾸로 하면 정본이 프로필 로컬에 종속되어 마이그레이션 시 깨짐.

### 5.6 환경변수 누락 보완

정본 `..env` 파일에 크론 스크립트가 쓰는 키가 누락된 경우 추가:
```bash
# 예: TELEGRAM_CHAT_ID가 누락되어 있었음
echo "TELEGRAM_CHAT_ID=5579592681" >> runtime/config/bots/jiwoo_investing_bot..env
```
## 참고
- 연관 스킬 로드: `skill_view(name='canonical-structure-governance')`
