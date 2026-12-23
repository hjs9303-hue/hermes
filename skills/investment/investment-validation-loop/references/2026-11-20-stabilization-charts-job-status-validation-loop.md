# 2026-11-20 안정화: 차트 생성 잡 상태 동기화 버그 (검증 루프 영향)

## 배경
- 투자 검증 루프에서 차트 생성은 기회 탐지 → 판단 → 실행 파이프라인의 핵심 부품
- `deliver_chart_multi_timeframe`이 백그라운드 잡으로 트리거되나, 잡 상태가 COMPLETED로 안 바뀜

## 영향
- 검증 루프의 "실행" 단계에서 차트 생성 요청 시, 프론트엔드 폴링이 완료 감지 못 함
- 사용자는 차트가 생성된 줄 모르고 대기하거나 중복 요청 발생 가능
- 대시보드의 `pollWorkflowJob`이 COMPLETED 대기하다 타임아웃

## 원인 (상세)
`server.py`의 `_track_job` → `subprocess.run()`이 차트 생성 스크립트를 호출하지만:
1. `deliver_chart_multi_timeframe`은 `asyncio.run()`으로 비동기 차트 렌더링 시작
2. **즉시 exit code 0 리턴** (파일 생성 완료 대기 안 함)
3. Dashboard `_finish_job("completed")` 호출
4. 별도 프로세스에서 실제 렌더링 계속 (~2분)
5. 실행 원장에 `RUNNING` → `COMPLETED` 전이 누락 (이미 completed로 처리됐다고 판단)

## 해결 방안 (우선순위)

### 1단계: chart_delivery.py 수정 (권장)
`deliver_chart_multi_timeframe`이 모든 아티팩트 파일 생성 완료 후 리턴하도록 동기화 보장

### 2단계: Dashboard 폴링 보강 (임시)
`pollWorkflowJob`에서 잡 상태 + 아티팩트 파일 존재 둘 다 확인:
```javascript
async function pollWorkflowJob(jobId, ticker) {
    const [jobRes, artifactRes] = await Promise.all([
        fetch('/api/jobs/status?job_id=' + encodeURIComponent(jobId)),
        fetch('/api/investment/charts-artifacts?ticker=' + encodeURIComponent(ticker))
    ]);
    const jobData = await jobRes.json();
    const artifactData = await artifactRes.json();
    
    // 잡 완료 OR 아티팩트 4종 모두 존재 시 완료로 간주
    const jobDone = jobData.status === 'success' && jobData.job?.state === 'COMPLETED';
    const artifactsReady = artifactData.status === 'success' && 
        Object.values(artifactData.artifacts).every(a => a.exists);
    
    if (jobDone || artifactsReady) {
        loadInvestmentWorkflow();
        return;
    }
    setTimeout(() => pollWorkflowJob(jobId, ticker), 5000);
}
```

### 3단계: 실행 원장 강제 동기화
`scripts/execution_ledger.py`에 `force_complete_job(job_id)` 함수 추가하여 RUNNING → COMPLETED 강제 전환

## 테스트 결과 (2026-11-20)
- ETH-USD 차트 4종 + PDF: **정상 생성 완료** (16:19~16:20 타임스탬프)
- 잡 상태: `RECEIVED` → `RUNNING`만 기록, `COMPLETED` 없음
- 프론트엔드: `pollWorkflowJob` 5초 폴링 중 완료 감지 못 함

## 다음 작업
1. [ ] `chart_delivery.py` 동기 완료 보장 수정
2. [ ] `pollWorkflowJob` 아티팩트 존재 확인 추가
3. [ ] 헬스체크/쿼터 주기적 크론 자동화 (systemd timer)

## 관련 파일
- `services/runtime/dashboard/server.py` — `_track_job`, `_finish_job`
- `scripts/chart_delivery.py` — `deliver_chart_multi_timeframe`
- `scripts/execution_ledger.py` — 상태 전이
- `services/runtime/dashboard/index.html` — `generateChartAndStrategy`, `pollWorkflowJob`
- `references/2026-11-20-stabilization-charts-job-status.md` (hermes-dashboard-operations)