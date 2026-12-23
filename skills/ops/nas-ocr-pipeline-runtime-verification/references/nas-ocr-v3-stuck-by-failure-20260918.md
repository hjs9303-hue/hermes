# v3 실패 파일 블록킹 패턴 (2026-09-18)

## 현상
- v3 OCR 파이프라인이 718개 처리 후 정체
- 상태 파일 `ocr_pipeline_v3_state.json` 수정시간 40분+ 경과에도 갱신 안됨
- 프로세스는 살아있지만 처리 진행 안됨

## 원인
- `ocr_failed_both_passes`로 실패한 파일이 state json에 기록되지만 큐에서 제거되지 않음
- 그 파일을 다시 처리하려 시도 → 반복 실패 → 진행 불가

## 진단
```bash
python3 -c "
import json
from pathlib import Path
st = Path('ocr_pipeline_v3_state.json')
d = json.loads(st.read_text())
p = len(d.get('processed', {}))
f = len(d.get('failed', {}))
print(f'진행: {p+f}/2367, ok: {p}, fail: {f}')
# failed 항목의 error 확인
for path, info in list(d.get('failed', {}).items())[:3]:
    print(f'  {Path(path).name}: {info.get(\"reason\", \"?\")}')"
```

## 해결
1. 프로세스 종료: `kill <PID>`
2. failed 파일 확인 후 `rerun_failed` 모드로 재시작
3. 또는 failed 파일을 제외하고 전체 재처리

## 참고
- 실패 패턴: 32개 모두 `ocr_failed_both_passes`
- 실패 파일 예시: nh투자증권 2021.09.13.pdf, 2024년_2분기_데브시스터즈_컨퍼런스_콜_정리.pdf