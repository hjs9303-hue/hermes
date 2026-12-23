# canonical-structure-governance — 상세 3/3

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

### 설정 청소 실행 절차 (타이머·스킬·상태·프로필)
1. 기준선: `daemon-reload` 후 `ls ~/.config/systemd/user/*.timer | wc -l`로 타이머 수를 잰다. 스킬은 최상위 항목 수와 실제 SKILL.md 폴더 수를 따로 센다(카테고리 폴더 안에 여러 스킬이 있다). 상태는 항목/파일/JSON·JSONL 수를 따로 센다.
2. 중복: 타이머는 ExecStart 명령이 같은지, 스킬은 SKILL.md 내용 해시가 같은지 비교한다. 같은 명령이 0이면 타이머 중복이 아니다. 스킬 해시가 같으면 대표 1개만 남긴다.
3. 미사용: 타이머는 `disabled`/`inactive`만으로 판단하지 않는다. 다른 유닛이 온디맨드로 깨울 수 있으므로 최근 실행 로그와 트리거 체인을 본다. 스킬은 참조 검색이 일반 이름에 걸리므로 '참조 0'을 확정하지 못하면 미사용으로 분류하지 않는다. 프로필은 cron jobs 수, 세션 수, 최근 24시간 수정 파일을 함께 본다.
4. 이동: 삭제 금지. 타이머는 유닛 파일/심링크/마스크 중 무엇을 했는지 구분하고, 아카이브 위치와 이유를 manifest에 남긴다. 스킬은 내용 중복만 옮기고 미사용 확정은 보류한다. 상태는 묶음별로 tar+해시+manifest를 만든 뒤 옮기고, 활성 리더가 있는 파일은 리더 수정/검증 전에는 옮기지 않는다.
5. 검증: 이동 전후 항목/파일/JSON 수를 재고, 아카이브에 원본/해시/백업이 있는지 확인한다. 타이머는 `daemon-reload` 후 다시 세고, 서비스는 `is-enabled`/`is-active`와 최근 로그를 확인한다.
6. 선작업 시험: 대상 선작업이 비어 있고 내가 쥔 티켓이 없을 때만 한다. 중복 확인, 증거 파일, 부모 기록을 확인하고, done이 부모에 자동 붙이는 블록과 수동 기록이 겹치지 않게 한다.

## 참고
- `system-investigation-navigation`: 전체 시스템 조사 방법론
- `runtime-path-drift-recovery`: 경로 드리프트 복구
- `canonical-path-drift-resolution`: 정본 경로 불일치 해소
- `skill-library-stewardship`: 스킬 카테고리별 통계 및 정리 패턴
- `references/long-term-compound-structure-audit-20261031.md`: 장기복리구조 5년 유지보수 감사 패턴 (2026-10-31)
- `runtime-ssot-governance`: 런타임 정본 강제 게이트 구현 (2026-11-24)

## 2026-11-24: Canonical Path Enforcement Pattern — 런타임 강제 게이트 완성

이 세션에서 실측으로 검증된 정본 경로 강제 패턴을 본 스킬에도 반영한다. 단순 문서 정의를 넘어 **런타임 강제 게이트**를 구현했다.

### 정본 경로 매핑 (Canonical Path Registry)

| 데이터 종류 | 정본 경로 패턴 | 비고 |
|------------|----------------|------|
| 환경 설정 | `runtime/config/bots/{profile}..env` | 단일 정본, 프로필 로컬은 심링크 |
| 시크릿 | `resources/secrets/telegram/bots/{bot}.secret` | 토큰 단일 저장 |
| 상태 DB | `runtime/state/{profile}/state.db` | 단일 정본, 프로필 로컬 심링크 |
| 프로필 설정 | `resources/config/bots/{profile}.yaml` | 게이트웨이 정본 |

### 강제 게이트 3종 세트

1. **Canonical Loader** (`scripts/canonical_loader.py`) — 모든 설정 로드 단일 진입점
2. **Cron용 환경 로더** (`scripts/load_canonical_env.py`) — 독립 스크립트 정본 강제
3. **일일 검증 크론** (`scripts/canonical_verify.py`) — 매일 02:00 드리프트 자동 감지

### 프로필 12개 정본 심링크 완료 (2026-11-24 실측)
```
profiles/{profile}/.env -> runtime/config/bots/{profile}..env
```
- Antigravity 4개, GPT 3개, Codex, jiwoo 2개, supervisor, dispatch

### 검증 결과
```bash
$ python3 scripts/canonical_verify.py
{"status": "OK", "message": "모든 정본 경로 준수"}
```

### Pitfall: 역방향 심링크 방지
```
❌ runtime/config/bots/profile.env -> profiles/profile/.env  (역방향)
✅ profiles/profile/.env -> runtime/config/bots/profile..env  (정방향)
```
정본은 `runtime/config/bots/{profile}..env` 실파일. 프로필 로컬이 심링크로 가리킴.

상세: `runtime-ssot-governance/references/canonical-path-enforcement-20261124.md`

## 2026-09-09: Gateway 통합 패턴 — 프로세스 최소화 + 프로필 논리적 분리

### 핵심 발견

**문제**: 7개 봇이 각각 독립적인 gateway 프로세스를 실행하여 비효율적이었다.
- 메모리: 7 × ~200-450MB = ~1.4-3GB 낭비
- Nous 접속: 7개 gateway × 각각 Nous Direct = 7배 동시 접속 → fair-share rate limit 터짐
- Telegram connection도 7개씩 → 비효율
- Cron 25개가 7개 gateway에서 중복 실행 = 175개 cron 엔진

**실측**: `gateway_state.json`의 `served_profiles`에 이미 11개 프로필이 등록되어 있었음. 원래 의도된 구조는 하나의 gateway가 11개 프로필을 서빙하는 것이었으나, 실제로는 7개의 gateway가 각각 독립 실행 중이었음.

**패턴: 프로세스는 최소화, 프로필은 논리적 분리**

```
❌ 7개의 gateway 프로세스 (각각 1-2개 프로필)
✅ 1개의 gateway 프로세스 (11개 프로필 served)

┌─────────────────────────────────────┐
│  jiwoo_hermes_bot Gateway          │
│    served_profiles: 11개           │
│    Cron: 25개 (internal worker)   │
│    LLM Router: Nous + NVIDIA      │
│    Telegram: 7개 봇 처리          │
└─────────────────────────────────────┘
```

**원칙**:
- Profile은 **논리적 분리 단위**이지, 프로세스가 아니다
- Gateway는 Telegram + profile serving + scheduler + LLM routing을 하나의 프로세스에서 처리
- Cron은 gateway 프로세스 내부 worker로 실행 (별도 cron daemon 불필요)
- 11개 profile이면 11개 gateway가 아니며, 25개 cron이면 25개 cron 엔진이 아니다

**수행 단계**:
1. `gateway_state.json`에서 `served_profiles` 확인 → 원래 의도된 구조 확인
2. 불필요한 gateway 프로세스 종료 (`hermes gateway stop` 또는 SIGTERM)
3. 메인 gateway만 남기고 `served_profiles`에 모든 프로필이 포함되는지 확인
4. Cron 실행 주체가 메인 gateway 프로세스인지 확인 (execution.db의 pid 매칭)

**Pitfall**:
- gateway를 재시작하면 Cron도 함께 재시작됨 → 장애 격리 고려 필요
- 하지만 Cron이 gateway 내부 worker이므로, gateway가 꺼지면 Cron도 꺼짐
- 장애 격리가 필요한 경우에만 별도 worker 프로세스를 고려

**2026-09-09 실측 결과**:
- Cron 실행의 `process_id`가 gateway PID와 일치 → Cron은 gateway 내부 worker
- 7개 gateway × 25개 cron = 175개 cron 엔진이 동작 중이었음
- health-l1-liveness는 5분 간격으로 7개 gateway에서 각각 실행 → 35회/시간 → Nous 429의 직접 원인

**수정 후 구조 (2026-09-09 목표)**:
- 1 Gateway (jiwoo_hermes_bot) + 1 LLM Proxy + 11 Profiles + 25 Cron
- 메모리: ~300MB
- Nous 접속: 1개
- Cron 엔진: 25개 (1개 gateway에서 실행)

### 환경변수 이중 설정 패턴

**문제**: `.env`에 `HERMES_MODEL`을 설정했으나, cron worker가 이를 읽지 못함.
- 원인: cron worker 프로세스가 `.env`를 로드하지 않음
- 해결: `profile_contract.yaml`에도 `env.HERMES_MODEL`을 추가해야 함

**규칙**:
- `HERMES_MODEL` 설정은 **최소 2곳**에 해야 함:
  1. `.env` (실행 시 로드)
  2. `profile_contract.yaml` (프로필 계약에 명시)
- `.env`만 설정하면 cron worker가 모델을 인식하지 못함
- `profile_contract.yaml`의 `env` 섹션이 cron worker의 실제 동작을 결정

**검증**:
```bash
# profile_contract.yaml에서 HERMES_MODEL 확인
python3 -c "import yaml; d=yaml.safe_load(open('profile_contract.yaml')); print(d.get('env',{}).get('HERMES_MODEL','MISSING'))"
```

## 스킬 라이브러리 전수조사 패턴 (2026-09-07)

전체 스킬 체계를 파악할 때 사용하는 표준 패턴:

```bash
cd /home/fred9303/.hermes && python3 - << 'PY'
import json
from collections import Counter, defaultdict

index = json.loads(open('runtime/registry/skills_index.json').read())
skills = index.get('skills', [])

# 1. 카테고리별 통계
cats = Counter(s.get('category') or '미분류' for s in skills)
print("=== 카테고리별 스킬 수 ===")
for cat, cnt in sorted(cats.items(), key=lambda x: -x[1]):
    print(f"  {cat}: {cnt}개")

# 2. 미분류 스킬 식별
uncategorized = [s['name'] for s in skills if not s.get('category')]
print(f"\n=== 미분류 스킬 ({len(uncategorized)}개) ===")
for name in uncategorized:
    print(f"  - {name}")

# 3. 카테고리별 스킬 이름 출력
print("\n=== 카테고리별 스킬 목록 ===")
by_cat = defaultdict(list)
for s in skills:
    by_cat[s.get('category') or '미분류'].append(s['name'])
for cat, names in sorted(by_cat.items(), key=lambda x: -len(x[1])):
    print(f"\n{cat} ({len(names)}개):")
    for n in sorted(names):
        print(f"  - {n}")
PY
```

**판단 기준:**
- archive 비중 > 35% → 정리 필요
- 미분류 스킬 > 3% → 카테고리 지정 필요
- 같은 기능의 스킬이 서로 다른 카테고리에 있으면 통합/삭제 검토
- 연관 스킬 로드: `skill_view(name='skill-network-strengthening')`
