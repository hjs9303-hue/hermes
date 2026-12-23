# 2026-11-20 차트 생성 잡 상태 동기화 버그 수정 세션 기록

## 배경
- 대시보드에서 차트 생성 작업(`generate_chart`) 완료 후 상태가 `RECEIVED`로 멈춤
- 실제로는 차트 4종(PNG) + PDF 리포트가 정상 생성됨
- 원인: 백그라운드 스레드에서 `_finish_job` 호출 시 ledger 상태 매핑 누락

## 발견된 버그들

### 1. Ledger 상태 매핑 불일치
| 대시보드 상태 | Ledger 상태 | 문제 |
|--------------|-------------|------|
| `completed` | `SUCCEEDED` | `_finish_job`이 `completed` 전달 → ledger 거부 |
| `failed` | `FAILED_FINAL` | 동일하게 매핑 안 됨 |
| `RECEIVED` | `RUNNING` | 완료 후에도 `RECEIVED`로 표시 |

### 2. 차트 생성 타임아웃 부족
- `est_seconds=18`로 설정 → 4차트 + 10P PDF 생성에 30~60초 소요
- 타임아웃으로 `FAILED_FINAL` 기록되나 실제론 성공

### 3. 잡 상태 조회 시 ledger 상태 미매핑
- `serve_action_jobs`에서 `SUCCEEDED`/`FAILED_FINAL`을 `completed`/`failed`로 변환 안 함
- `completed`/`failed`만 체크해서 `SUCCEEDED` 상태인 잡을 `RECEIVED`로 오인

## 수정 내용

### `_finish_job`에서 ledger 상태 매핑 추가
```python
def _finish_job(jid: str, status: str, message: str, elapsed: int, error: str = ""):
    try:
        # ledger 상태: "completed" -> "SUCCEEDED", "failed" -> "FAILED_FINAL"
        ledger_state = "SUCCEEDED" if status == "completed" else "FAILED_FINAL"
        _record_ledger_job(jid, action, title, state=ledger_state, detail=message, evidence_path="", params=params)
```

### 차트 생성 타임아웃 연장
```python
_track_job(job_id, action, f"[{ticker}] 멀티 차트 & 10P 리포트 생성", cmd, est_seconds=60, params={"ticker": ticker})
```

### `serve_action_jobs`에서 ledger 상태 정규화
```python
st = d.get("state", "RUNNING")
# ledger 상태를 대시보드 상태로 매핑
if st == "SUCCEEDED":
    st = "completed"
elif st == "FAILED_FINAL":
    st = "failed"
elif st == "CANCELLED":
    # CANCELLED인데 차트 아티팩트가 이미 있으면 completed로 간주
    ...
if st == "CANCELLED":
    st = "failed"
```

### 완료 시 evidence_path 자동 설정
```python
epath = evidence_path
if state == "SUCCEEDED" and not epath:
    if action == "generate_chart":
        ticker = params.get("ticker", "") if params else ""
        if ticker:
            epath = str(HERMES_HOME / "charts" / f"{ticker}_technical_analysis_report.pdf")
transition(latest["job_id"], state, detail=detail, evidence_path=epath or None, path=target_path)
```

## 검증 결과
- AVAX-USD, DOT-USD, XRP-USD, ADA-USD, SOL-USD, ETH-USD, LINK-USD 7종목 모두 `completed` 전환
- PDF 파일(`technical_analysis_report.pdf`)이 evidence로 자동 연결됨
- 타임아웃 60초로 연장 후 정상 완료

## 주요 학습사항
1. **상태 기계 불일치는 조용히 실패함** — 예외가 나지 않고 상태만 안 바뀜
2. **ledger는 엄격한 상태 전이 규칙(ALLOWED) 적용** — `SUCCEEDED`/`FAILED_FINAL` 필수
3. **evidence_path 필수** — `SUCCEEDED` 시 non-empty evidence_path 요구
4. **타임아웃은 넉넉하게** — 차트 4종 + PDF는 최소 30초 이상