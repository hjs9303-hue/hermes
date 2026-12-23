---
name: hermes-status-check
description: "Use when <헤르메스 시스템 전체 상태 점검 필요>. Collects system info, memory, CPU, disk, processes, and Hermes services into a text report."
index_description: "Use when <헤르메스 시스템 전체 상태 점검 필요>. Collects system info, memory, CPU, disk, processes, and Hermes services into a text report."
trigger:
  - on_demand
category: unknown
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - hermes-telegram-token-health
  - telegram-token-canonical-maintenance
  - canonical-config-enforcer
  - knowledge-pipeline-stewardship
---

# hermes-status-check

헤르메스 에이전트 시스템의 전체 상태를 수집하고 텍스트 리포트로 생성한다. 시스템 리소스, 프로세스, 헤르메스 서비스 및 게이트웨이 상태를 포함한다.

## 수집 항목

### 1. 시스템 정보
- 운영체제 및 커널 버전
- 호스트명
- 전원 공급 시간 (uptime)

### 2. 메모리
- 총 메모리, 사용 중, 사용 가능, 여유, 버퍼, 캐시
- 스왑 사용량 및 여유
- 사용률 퍼센트

### 3. CPU
- CPU 모델
- 코어 수 (물리/논리)
- 현재 사용률
- 1분/5분/15분 로드 평균

### 4. 디스크
- 마운트별 파일 시스템, 총 용량, 사용, 여유, 사용률

### 5. 네트워크
- 네트워크 인터페이스 및 IP 주소
- 기본 게이트웨이

### 6. 헤르메스 서비스 (Hermes Services)
- 프로필별 게이트웨이 프로세스 (PID, 메모리 사용량)
- 워커/서비스 프로세스 상태
- 크론 잡 상태 (활성/비활성)

### 7. 헤르메스 프로세스 (Top 10)
- 메모리 사용량 순위 (RSS MB)
- CPU 사용률
- 실행 시간

## 실행 방법

### 옵션
| 옵션 | 설명 | 기본값 |
|------|------|--------|
| `--format text` | 텍스트 리포트 출력 | `text` |
| `--format json` | JSON 형식 출력 | - |
| `--save` | 리포트를 cron/output에 저장 | False |
| `--processes N` | Top N 프로세스 표시 | `10` |

### 실행 예시
```bash
# 텍스트 리포트 출력
python3 scripts/hermes_status_report.py

# JSON 형식 저장
python3 scripts/hermes_status_report.py --format json --save

# 상위 5개 프로세스만
python3 scripts/hermes_status_report.py --processes 5
```

## 수집 스크립트

스크립트 경로: `scripts/hermes_status_report.py`

### 의존성
- Python 3 표준 라이브러리 (psutil 미사용, /proc 직접 읽기)
- `ps`, `df`, `free`, `ip`, `uptime` 명령어

### 출력 템플릿
```
╔══════════════════════════════════════════════════════╗
║          헤르메스 시스템 상태 리포트               ║
║          YYYY-MM-DD HH:MM:SS                         ║
╚══════════════════════════════════════════════════════╝

## 시스템 정보
- 운영체제: Linux 7.0.0-27-generic
- 호스트명: <hostname>
- 가동 시간: <days>d <hours>h

## 메모리 (Memory)
- 총량: 14.9 GB
- 사용 중: 5.1 GB (34.2%)
- 사용 가능: 9.8 GB
- 스왑: 2.2 GB / 16.0 GB (14.0%)

## CPU (CPU)
- 모델: <model>
- 코어: <cores> (물리: <physical>)
- 현재 사용률: <x>%
- 로드 평균: 0.54 / 0.48 / 0.42 (1/5/15min)

## 디스크 (Disk)
Filesystem          Size  Used  Avail  Use%  Mounted
overlay              50G   22G    28G   44%  /
tmpfs                 7.7G     0   7.7G    0%  /dev/shm
...

## 헤르메스 게이트웨이 프로세스
Profile             PID    Memory   CPU    Status
hermes_gpt12_bot     666223    290MB    1.3%   running
jiwoo_hermes_bot    4092959    444MB    0.6%   running
supervisor_bot       665943    296MB    1.7%   running
dispatch_bot         665936    205MB    1.6%   running

## Top 10 프로세스 (메모리)
Rank  PID      Memory   CPU    Command
1     244786   896MB    2.7%   nas_ocr_pipeline_v2.py
2     4092959  444MB    0.6%   hermes_cli.main (jiwoo_hermes_bot)
...
```

## 크론 스케줄링

정기적 상태 보고를 설정하려면 (기본: local 전달):

```bash
python3 scripts/hermes_status_report.py --save --format text
```

---
*이 리포트는 hermes-status-check 스킬에 의해 자동 생성됨*
```

## 참조 자료 (References)

- [`references/system-metrics-collection-patterns.md`](references/system-metrics-collection-patterns.md) — /proc 직접 파싱, CPU 이중 샘플링, Hermes 프로세스 식별 패턴, 텍스트/JSON 이중 출력 패턴, 경고 시스템 설계

## 검증 기준
- 스크립트가 모든 섹션(시스템, 메모리, CPU, 디스크, 네트워크, 헤르메스 서비스, 프로세스)을 출력해야 합니다
- `--save` 플래그 시 `cron/output/hermes_status_report_YYYYMMDD_HHMMSS.txt` 경로에 저장되어야 합니다
- `--format json` 시 유효한 JSON을 출력해야 합니다

## 주의사항
- 스왑 사용량이 50%를 초과하면 경고 섹션에 표시합니다
- 메모리 사용률이 80%를 초과하면 "⚠️ 메모리 부족 경고"를 포함합니다
- 헤르메스 게이트웨이 프로세스가 하나도 감지되지 않으면 "❌ 헤르메스 게이트웨이 비활성" 경고를 포함합니다
