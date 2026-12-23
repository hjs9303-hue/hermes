# v3 실패 파일 블록킹 재발 패턴 (2026-09-18, 재발)

## 현상
- v3 OCR 파이프라인이 718개 처리 후 정체
- 상태 파일 mtime 경과에도 갱신 안됨
- 프로세스는 살아있지만 처리 진행 안됨

## 원인
- `ocr_failed_both_passes`로 실패한 파일이 state json에 기록되지만 큐에서 제거되지 않음
- 그 파일을 다시 처리하려 시도 → 반복 실패 → 진행 불가

## 진단
```bash
python3 -c "
import json, time
from pathlib import Path
st = Path('ocr_pipeline_v3_state.json')
d = json.loads(st.read_text())
p = len(d.get('processed', {}))
f = len(d.get('failed', {}))
mt = st.stat().st_mtime
print(f'진행: {p+f}/2367, ok: {p}, fail: {f}')
print(f'최근 수정: {time.ctime(mt)}')
print(f'갱신됨: {\"예\" if time.time() - mt < 120 else \"아니오 (정체)\"}')
"
```

## 해결
1. 프로세스 종료: `kill <PID>`
2. 실패 파일 제외 재처리: `v3.py all`
3. 또는 `rerun_failed` 모드로 개별 재시도

## 패턴
- 32개 모두 `ocr_failed_both_passes`
- 실패 파일 예시: nh투자증권 2021.09.13.pdf, 2024년_2분기_데브시스터즈_컨퍼런스_콜_정리.pdf