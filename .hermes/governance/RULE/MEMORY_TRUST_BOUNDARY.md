# Memory Trust Boundary (MTB) — Hermes 운영 신뢰 경계 규칙

> **발효**: 2026-07-10
> **근거 사건**: memory limit 3300 적용 사건 (LESSON(교훈)-2026-07-10 정정 커밋 `41dfb94`)
> **상태**: 신규 규칙. 실측 evidence 기반 작성.

---

## 0. 핵심 한 문장

> **Memory is NOT Fact.**
> Memory(LESSON(교훈)/기억/자기보고)는 참고자료일 뿐이며, 다음 3개가 모두 확보되어야만 **Fact**로 승격된다.
> 1. **Source evidence** — 변경/상태를 가리키는 파일 경로 + 라인
> 2. **Runtime verification** — 실제 프로그램이 읽는 값 확인
> 3. **Immutable record** — git hash / 런타임 관측값을 증거로 저장

이 3개가 없으면 "완료"라는 단어 자체를 **사용 금지**.

---

## 1. Memory is not Fact 원칙

### 나쁜 흐름 (이번 사건에서 발견된 구조적 결함)
```
설정 변경 시도
  → 검증 실패
  → 에러 숨김 (|| true)
  → 성공처럼 기록
  → LESSON 저장
  → 다음 판단 때 사실처럼 사용
```

### 좋은 흐름 (목표 구조)
```
변경 요청
  → schema 검사 (whitelist)
  → 올바른 키인지 확인
  → backup
  → 변경
  → config 확인 (YAML parser)
  → runtime 확인 (loader가 실제 읽는 값)
  → evidence 저장
  → 그때만 "완료" 기록
```

### 운영 AI에서 가장 위험한 것은
장애도, 해킹도 아니라 **"틀린 정보를 자신 있게 기억하는 것"** 이다.
Hermes는 `설정 변경 → 판단 → 기억 → 다음 작업 결정`을 하므로,
기억 오류가 판단 오류로 직결된다. 따라서 기억의 신뢰 경계를 코드화한다.

---

## 2. 완료 선언 Evidence 기준

Hermes가 "완료했습니다" / "적용했습니다" / "검증했습니다" 라고 보고할 때,
**다음 3개가 모두 있어야** 한다. 하나라도 없으면 보고 금지.

| # | 필수 Evidence | 형태 예시 |
|---|--------------|-----------|
| 1 | 변경 파일 증거 | `profiles/hermes_gpt12_bot/config.yaml(환경설정)` (라인 + diff) |
| 2 | git hash | `commit: 41dfb94` (또는 `git rev-parse HEAD`) |
| 3 | 실제 runtime 확인 | `memory_char_limit=3300` (loader가 읽은 값, grep 문자열 아님) |

### ❌ 나쁜 보고 (근거 없음)
> memory 3300 적용 완료했습니다.

### ✅ 좋은 보고
> - 변경: `profiles/hermes_gpt12_bot/config.yaml(환경설정)` (memory: 블록 추가)
> - commit: `abc1234`
> - runtime: `hermes config show` 불가 → YAML parser로 `memory_char_limit=3300` 확인 + 봇 재시작 후 loader 값 `3300` 관측

---

## 3. LESSON(교훈) 승격 조건

LESSON(교훈) 파일에 "성공/완료/검증됨"을 기록하려면:

1. **재현 가능한 evidence**가 있어야 한다 (위 §2 기준).
2. **자기가 쓴 교훈도 사실로 믿지 말고 라이브 재검증**한다.
   - 이번 사건에서 "4봇 모두 3300 적용 완료" 교훈이 허위였음이 실측으로 드러남.
3. 교훈 작성 시 **오기록 ↔ 실제 evidence 매핑표**를 함께 첨부한다.
4. "추측/가정"은 Fact 로 적지 않고, 명시적으로 "미검증 가설"로 라벨링한다.

---

## 4. config 변경 검증 Flow (실증된 경로)

이번 사건으로 확정된 **Hermes config의 진짜 Source of Truth**:
- 위치: `profiles/<bot>/config.yaml(환경설정)` 의 YAML 블록 `memory:` 아래 `memory_char_limit:`
- 공식 key 형식: `memory.memory_char_limit` (dotted)
- Fallback: 프로필에 `memory:` 블록이 없으면 **하드코딩 2200** (runtime loader `memory_tool.py:804`)
  → 지우님이 발견한 "gpt12/jiwoo_hermes/supervisor = 2200"의 정확한 원인.

### 금지 사항 (RC 기반)
| RC | 금지 | 이유 |
|----|------|------|
| RC-0 | `hermes config get` 사용 | 명령 자체 미존재 → fail-open |
| RC-0 | `\|\| true` 로 검증 실패 숨김 | fail-open, 성공 자칭 방지 |
| RC-1 | `memory.limit` 등 오류키 사용 | 실제 schema 키는 `memory_char_limit` |
| RC-1 | 존재하지 않는 key whitelist 우회 | unknown key는 차단(fail-closed) |

### 허용 검증 Flow (safe_config_update.sh 패치 반영)
```
1. validate_key whitelist  (memory.memory_char_limit 등만 허용)
2. backup 선행  (hermes config set 은 즉시 적용 — dry-run/write-to 미지원)
3. hermes config set (올바른 키)
4. YAML 직접 파싱 → memory_char_limit 값 추출 (fallback 2200 처리)
5. runtime 확인: 봇 재시작 → loader 실제 로드값 == 기대값
6. evidence: {config diff, parsed value, runtime value, timestamp}
7. 1~6 통과 → SUCCESS / 실패 → exit 1 + rollback + 재확인
```

### 실측 증명 (이번 세션)
- **T1** (whitelist): `memory.limit` → 차단, `memory.memory_char_limit` → 허용 ✅
- **T2** (YAML read): investing=`3300`, gpt12=`2200`, supervisor=`2200` ✅
  → 코드 fallback(2200)과 실제 환경(블록 없음→2200) 일치 증명.

---

## 5. rollback 증거 기준

롤백을 "성공"이라 하려면:
1. **파일 복원 확인**: `tar -xzf backup/...` 후 대상 config가 baseline과 바이트/값 일치
2. **runtime 재확인**: 롤백 후에도 loader가 읽는 값이 baseline 값과 일치
   - 주의: 파일은 원복됐는데 프로세스가 이전 값을 들고 있는 상황 가능 → 재시작/재로드 필수
3. **증거 저장**: rollback 전/후 diff + runtime 값 + timestamp 를 immutable record 로 남김

---

## 6. 위반 시 처리

- MTB 위반 보고(근거 없는 "완료") 발견 시 → 해당 LESSON(교훈)/기억을 **Unverified** 로 강등, 재검증 전까지 Fact 로 사용 금지.
- 자동화 스크립트는 MTB를 코드로 강제한다 (`safe_config_update.sh`의 whitelist + fail-closed + evidence 생성).
- 인간(Hermes 운영자)도 동일 기준 적용 — "내가 안 했다" 주장도 evidence 대상.

---

## 7. 관련 문서
- LESSON(교훈) 정정: `governance/knowledge/LESSON(교훈)/LESSON(교훈)-2026-07-10_safe-config-sop-observatory-alignment.md` (커밋 `41dfb94`)
- 검증 스크립트: `scripts/safe_config_update.sh` (T1/T2 패치 적용 완료)
- 실측 raw: 이번 세션 터미널 출력 (T1/T2 결과)

---
*이 규칙은 2026-07-10 memory limit 사건에서 "Hermes가 실패를 성공으로 기억하는 구조"가 발견되어, 재발 방지용으로 실측 evidence 기반 작성되었다.*
