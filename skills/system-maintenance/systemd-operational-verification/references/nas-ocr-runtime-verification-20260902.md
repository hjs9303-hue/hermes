# NAS OCR Runtime Verification Patterns (2026-09-02)

## Context
NAS OCR 배치 파이프라인(`nas_ocr_pipeline_v2.py`)이 배치 종료 후에도 hanging되는 문제를 해결하기 위한 런타임 검증 패턴.

## 3-Signal Cross-Check for Long-Running Batches

### Signal 1: Service/Process State
```bash
systemctl --user is-active hermes-nas-ocr.service
ps -o pid,%cpu,%mem,etime,stat,cmd -p $(systemctl --user show -p MainPID --value hermes-nas-ocr.service)
```
**정상**: `STAT=Ssl`/`Dsl`이고 CPU > 0%
**비정상**: CPU 0% + 락 정지 + 로그 중단 = hanging

### Signal 2: Progress Log
```bash
tail -5 /path/to/nas_ocr_progress.jsonl
```
**정상**: 최근 타임스탬프의 `skipped`/`extracted`/`batch_timeout` 이벤트
**비정상**: 마지막 이벤트가 과거

### Signal 3: Runtime Lock Files
```bash
ls -lth /tmp/nas_ocr*.lock | head
```
**정상**: 락 파일 최신 mtime이 배치 시작 시간과 일치
**비정상**: 과거 락만 남고 신규 락 없음

## SIGALRM Batch Timeout Implementation

### Pattern
```python
import signal

class _BatchTimeout(Exception):
    pass

def _on_batch_timeout(signum, frame):
    raise _BatchTimeout()

batch_max_seconds = int(os.environ.get('NAS_OCR_BATCH_MAX_SECONDS', '0'))  # 0=off
if batch_max_seconds > 0:
    signal.signal(signal.SIGALRM, _on_batch_timeout)
    signal.alarm(batch_max_seconds)
```

### Critical Scope Rule
- `try` 블록 **안**에 `pdfs`, `results`, `batch_limit` 변수를 둔다.
- `try` 밖에 두면 타임아웃 시 `UnboundLocalError` 발생.
- 초기화 순서:
  1. `results = {k: [] for k in [...]}` (try 전)
  2. `timed_out = False` (try 전)
  3. `pdfs = []` (try 전)
  4. `batch_limit = 0` (try 전)
  5. `try:` (내부에서 pdfs, batch_limit 초기화)

### Verification Command
```bash
cd /home/fred9303/.hermes && \
NAS_OCR_BATCH_MAX_SECONDS=20 \
/home/fred9303/.hermes/hermes-agent/.venv/bin/python3 scripts/nas_ocr_pipeline_v2.py all
```
**PASS**: 20초 내 `batch_timeout` 이벤트 발생 + `exit 0`

## Exit Code Determination Fix

### Problem
배치가 정상 완료되어도 `sys.exit(1)`을 호출하여 systemd가 `failed`로 표시.

### Solution
```python
from analysis.technical.pipeline_status import PipelineStatus

ok = res.get('overall_status') in {PipelineStatus.SUCCESS, 'SUCCESS'}
sys.exit(0 if ok else 1)
```

### Important
- `== 'success'` 소문자 비교는 실패한다.
- 정본 enum(`PipelineStatus.SUCCESS`)과 문자열(`'SUCCESS'`) 양쪽 허용.

## systemd Transient Unit Cleanup

### Problem
`systemd-run` 테스트 유닛이 남아 있으면 다음 생성이 `Device or resource busy`로 실패.

### Cleanup Sequence
```bash
systemctl --user stop <transient-unit>
systemctl --user reset-failed <transient-unit>
rm -f /run/user/1000/systemd/transient/<transient-unit>
systemctl --user daemon-reload
```

### New Unit Creation After Cleanup
유닛 이름을 변경하여 생성 (`hermes-nas-ocr-verify2.service` 등).

## Verification Report Format

### Runtime Verification Output
```
런타임 검증: NAS_OCR_BATCH_MAX_SECONDS=20 → batch_timeout 로그 발생, exit 0
```

### Include in Report
- 검증 명령
- exit code
- 실제 로그 메시지
- 서비스 상태 변화

## References
- `operational-debugging-patterns` skill
- `systemd-operational-verification` skill
- NAS OCR pipeline: `/home/fred9303/.hermes/scripts/nas_ocr_pipeline_v2.py`
- Systemd unit: `/home/fred9303/.config/systemd/user/hermes-nas-ocr.service`
