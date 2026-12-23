---
name: queue-dwell-analysis
description: "백로그 큐 티켓의 단계별 체류 시간(P2C/C2D/대기)을 이벤트·프론트매터로 실측 분석한다."
tags: [queue, measurement, analysis, evidence, dwell-time]
related_skills: [hermes-prework-loop, hermes-inside-outside, evidence-based-system-modification]
category: ops
status: active
metadata_version: "1.0"
version: "1.0.0"
author: "supervisor_bot"
license: "MIT"
hermes:
  tags: [queue, measurement, analysis, evidence, dwell-time]
  related_skills: [hermes-prework-loop, hermes-inside-outside, evidence-based-system-modification]
---

# queue-dwell-analysis

## When to Use
- 백로그 큐 티켓이 얼마나 빨리/느리게 흐르는지 정량적으로 파악해야 할 때
- 병목 단계(발행→선점 vs 선점→완료)를 찾아야 할 때
- 대기 중인 티켓의 체류 원인(담당 없음/파일 잠금/결정 대기/준비 미달)을 분류해야 할 때
- 완료/대기 티켓의 실측 근거를 CSV/마크다운 증거 파일로 남겨야 할 때

## 절차

### 1. 큐 구조 확인
```python
q = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
for sub in ["대기", "진행중", "보류", "완료", "취소"]:
    print(sub, len(list((q/sub).glob("*.md"))))
```

### 2. 프론트매터 파싱 (두 형식 모두 처리)
- **구형식**: `---\n...\n---\n` 로 닫힘
- **신형식**: `---\n...` 첫 빈 줄에서 끝남 (닫는 `---` 없음)
- 파서는 첫 줄 `---` 확인 후, 비어 있지 않은 `key: value` 줄을 읽고 첫 빈 줄에서 중단
- 값 끝의 `---` 는 잘라내기: `v = v[:-3].rstrip() if v.endswith("---") else v`

### 3. 이벤트 로드 및 티켓 ID 추출
```python
rows = []
for p in [archive, current]:
    for line in open(p):
        rows.append(json.loads(line))
ID_RE = re.compile(r"\b(\d{6}-\d{2,3})\b")
def ticket_id(r):
    for k in ("ticket_id", "task", "summary"):
        v = r.get(k)
        if v and (m := ID_RE.search(str(v))): return m.group(1)
    return None
```

### 4. 완료 티켓 — P2C / C2D 계산
- 대상: `완료/*.md` 중 `completed_at` 있는 것, 최신순 N건 (보통 50)
- 발행 시각 = `created` 있음 → 그것, 없음 → events에서 `claimed_at` 이전 마지막 `create`/`release` 이벤트
- 선점 시각 = `claimed_at` (프론트매터)
- 완료 시각 = `completed_at` (프론트매터)
- P2C = claim - publish, C2D = done - claim
- 측정 불가(created도 이벤트 발행도 없음) → "확인 안 됨"로 기록, C2D만 계산

### 5. 대기 티켓 — 진입→현재 대기 시간
- 스냅샷: `cp -r 대기/ 스냅샷_경로/` 로 고정
- 진입 시각 = max(마지막 `release` 이벤트, `created`) 중 늦은 쪽
- 대기 시간 = 분석 시각 - 진입 시각
- 이유 분류: `blocked_reason`/`gate_reason`/`hold_reason`/`ready`/`assign_reason`/`claimed_by` 본문 키워드로 4분류
  - 담당 없음: owner=any, claimed_by 없음, 선점 기록 없음
  - 파일 잠금: claimed_by 있음, 해제/완료 이벤트 없음, 장시간 점유
  - 결정 대기: `hq_hold`, `결정할 사람`, `blocked_by`
  - 준비 미달: `ready=false`, `지목한 파일이 없어`

### 6. 통계 및 상위 리스트
- `statistics.mean/median/min/max` 로 평균·중앙값·최소·최대
- P2C 상위 5, C2D 상위 5, 대기 상위 10
- 선작업/일반 티켓 분리 비교

### 7. 증거 파일 저장
- CSV: `evidence/stage_dwell_<date>_completed.csv`, `..._pending_top10.csv`
- 마크다운: `evidence/stage_dwell_<date>.md` (요약·방법·주의·재현법)
- 스냅샷: `cache/queue_snapshot_<date>_<time>/`

### 8. 보고
- 결론 한 줄: 병목 단계와 원인
- 실측 숫자·확인 시각·확인 방법·아직 확인 안 된 것·다음 행동

## 피트폴
- **프론트매터 형식 불일치** — 닫는 `---` 없는 파일이 많다. 라인 단위 파서가 첫 빈 줄에서 멈춰야 한다. 정규식 `^---\s*\n(.*?)\n---\s*\n` 은 신형식을 놓친다.
- **선작업 티켓 이벤트 혼동** — 부모/자식 티켓 번호가 같아 events에서 `ticket_id` 추출 시 부모 이벤트가 섞인다. `prework` 플래그로 분리하거나 부모 ID 패턴(`261216-59` vs `261216-126`)을 구별해 필터링한다.
- **발행 시각 누락** — `created` 없는 티켓은 events의 마지막 `create`/`release`를 써야 한다. 둘 다 없으면 P2C는 "확인 안 됨", C2D만 계산.
- **라이브 큐 스냅샷 필수** — 분석 중에도 선점/이동 발생. `cp -r` 로 고정한 스냅샷 기준으로 진입 시각·대기 시간 계산해야 재현 가능.
- **이벤트 타임존** — `datetime.fromisoformat` 은 `+09:00` 처리 가능. naive datetime이면 `replace(tzinfo=timezone.utc).astimezone()` 로 KST 통일.
- **음수/이상치** — P2C < 0 이거나 > 1440(24h) 면 이벤트 순서 꼬임. 원인 티켓 로그 출력해 수동 확인.
- **NAS 스캔 지연** — `pending_files/active_files/done_files` 가 매 호출마다 `glob("*.md")` 로 NAS를 훑는다. 반복 측정·다중 패스 시 5초 TTL 캐시(`_FILE_LIST_CACHE`)를 써서 재탐색을 막는다. 캐시 무효화는 파일 생성/이동/삭제 시 `_invalidate_file_cache()` 호출.
- **상태 기반 승인 게이트** — 큐에 `ready=false`, `blocked_reason`, `gate_reason`, `hold_reason`, `hq_hold`, `waiting_for` 등으로 진입 차단되는 티켓이 있다. 발행→선점 측정 시 `publish` 시각을 마지막 `create`/`release`가 아니라 **게이트 해제 시각**으로 잡아야 실제 대기 시간을 잰다. `_status_based_approval()` 함수가 5조건(준비완료/파일잠금없음/담당가능/결정대기아님/부하정상)을 검사한다.
- **주기적 잠금/재개시각 정리** — `resume_after` 경과 티켓과 3시간 무진행 진행중 티켓이 선점 대기를 부풀린다. `cmd_maint --release-locks --wake-idle` (`_periodic_lock_resume_release()`) 로 정리 후 측정해야 기준선이 맞는다.

## 증거 파일 스키마

### completed.csv
```
id,title,prework,created,claimed_at,completed_at,publish,p2c_min,c2d_min,publish_source
```
- `publish_source`: `event`(이벤트에서 구함) 또는 `frontmatter`(created 사용)

### pending_top10.csv
```
id,title,wait_min,entry,created,last_release,claimed_by,claimed_at,ready,blocked_reason,assign_reason,reason_category,note
```

## 재현 체크리스트
- [ ] 스냅샷 디렉토리 존재 (`cache/queue_snapshot_<date>/`)
- [ ] 원본 이벤트 파일 경로 명시 (`events.jsonl`, `archive/events-<month>.jsonl`)
- [ ] 파서가 구/신 프론트매터 모두 읽는지 확인
- [ ] `publish` 결정 로직(마지막 create/release before claim) 재실행 시 같은 값 나오는지
- [ ] 통계 수치(평균/중앙값/최소/최대)가 마크다운 보고서와 일치하는지

## 관련 정본
- 큐 루트: `/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/`
- 이벤트: `/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl` + `아카이브/events-*.jsonl`
- 증거 저장: `~/.hermes/profiles/<bot>/evidence/`
- 스냅샷 저장: `~/.hermes/profiles/<bot>/cache/queue_snapshot_<date>/`