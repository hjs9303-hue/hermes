# 시스템 메트릭 수집 패턴 (System Metrics Collection Patterns)

## 1. /proc 직접 파싱 vs. psutil

### 원칙
- **psutil 미사용**: Hermes 환경에서 psutil이 설치되지 않았거나 버전 불일치가 발생할 수 있음
- **/proc 파일 직접 파싱**: Linux 커널이 보장하는 가장 안정적인 인터페이스
- **subprocess fallback**: `ps`, `df`, `ip` 같은 표준 유틸리티를 보조 수단으로 사용

### /proc 파일 매핑
| 파일 | 용도 | 파싱 팁 |
|------|------|--------|
| `/proc/meminfo` | 메모리 정보 | `key: value kB` 형식, `split()`으로 정수 추출 |
| `/proc/cpuinfo` | CPU 모델 | "model name" 필드에서 첫 번째 라인만 필요 |
| `/proc/stat` | CPU 사용률 | 첫 번째 줄 `cpu` 섹션, 0.5초 간격 이중 샘플링 |
| `/proc/uptime` | 가동 시간 | 첫 번째 값이 부동소수 uptime (초) |
| `/proc/loadavg` | 로드 평균 | 공백으로 구분된 3개 값 (1/5/15min) |
| `/proc/version` | 커널 버전 | "Linux version X.Y.Z-generic"에서 정규식 추출 |
| `/etc/hostname` | 호스트명 | 직접 읽기 |

### CPU 사용률 측정 (이중 샘플링 패턴)
```python
def read_cpu_times():
    with open("/proc/stat", "r") as f:
        line = f.readline()
    parts = list(map(int, line.split()[1:]))
    idle = parts[3] + parts[4]  # idle + iowait
    total = sum(parts)
    return total, idle

t1, i1 = read_cpu_times()
time.sleep(0.5)
t2, i2 = read_cpu_times()
usage_pct = (1 - (i2 - i1) / (t2 - t1)) * 100
```
- 0.5초 간격이 블로킹과 정확도의 좋은 균형점
- `/proc/stat` 첫 번째 줄은 aggregate CPU 사용량

## 2. Hermes 프로세스 식별 패턴

### 프로필별 게이트웨이 워크패턴
```bash
ps aux --sort=-%mem | grep "hermes" | grep "gateway"
```

### 프로필 이름 추출 패턴
- Hermes 게이트웨이 명령어: `python -m hermes_cli.main --profile <profile_name> gateway run`
- 프로필 목록: `hermes_gpt12_bot`, `jiwoo_hermes_bot`, `hermes_gpt4_bot`, `hermes_gpt3_bot`, `jiwoo_investing_bot`, `dispatch_bot`, `supervisor_bot`
- 명령어에서 `--profile` 플래그 뒤의 값을 추출하여 프로세스 식별

### 게이트웨이 vs. 일반 프로세스 구분
```python
is_gateway = "gateway" in cmd_parts[10]
```
- `gateway` 키워드가 명령어에 포함되면 게이트웨이 프로세스
- 일반 스크립트 (예: `nas_ocr_pipeline.py`)는 게이트웨이가 아님

## 3. 리포트 출력 패턴 (Text + JSON 이중 지원)

### 원칙
- **텍스트 리포트**: 인간이 읽기 좋은 포맷 (박스 그리기, 정렬, 섹션 헤더)
- **JSON 리포트**: 프로그래밍 인터페이스용 (파이프라인, 대시보드, 자동화에 사용)
- **단일 코드베이스에서 분기**: `args.format`으로 출력 형식 전환

### 텍스트 포맷 팁
- Unicode 박스 그리기: `╔═══╗`, `║`, `╚═══╝`
- f-string 정렬: `{value:>8}` (우측 정렬 8자리), `{value:<20}` (좌측 정렬 20자리)
- 섹션 구분: `## 섹션명` (Markdown 스타일)

## 4. 경고 시스템 패턴

### 경고 조건 정의
| 메트릭 | 경고 기준 | 심각도 |
|--------|----------|--------|
| 메모리 사용률 | >80% | ⚠️ 경고 |
| 스왑 사용률 | >50% | ⚠️ 경고 |
| 게이트웨이 비활성 | 0개 감지 | ❌ 치명 |
| 게이트웨이 부족 | <3개 | ⚠️ 경고 |

### 경고 메시지 형식
- 이모지 + 설명 + 현재 값 + 기준값
- 예: `⚠️ 메모리 부족 경고: 사용률 82.3% (80% 이상)`

## 5. 파일 저장 패턴

### cron/output 저장 경로
```
~/.hermes/profiles/hermes_gpt12_bot/cron/output/
```

### 파일명 패턴
```
hermes_status_report_YYYYMMDD_HHMMSS.{txt|json}
```

### 저장 플래그
- `--save` 플래그으로 저장 여부 제어
- 저장 시 stderr로 파일 경로 출력 (stdout은 리포트 내용만)
