# 2026-09-02 GC=F 차트 생성 경로 조사

## 배경
- GC=F 기술적 분석 이미지가 Telegram에 도착
- 투자 크론 2개는 paused/error 상태
- 이미지 생성 시간: 2026-09-02 17:46
- 가장 가까운 실행: 텔레그램-이미지-지식연결 16:03 (+103분)

## 5Why 결과
1. 이미지가 17:46 생성, 투자 크론은 paused/error
2. 크론 상태 API의 `last_status`는 실제 실행 경로가 아님
3. 텔레그램-이미지-지식연결 외에는 17:46 실행 경로 없음
4. `telegram_chart_handler.py`가 17:42 수정됨 → 대화형/직접 실행 가능성
5. **근본 원인**: 상태값 신뢰 → 실제 경로 불투명

## 메타루프 개선
- `cron_health_verify.py` evidence-aware 패치
- `runtime_path_verify.py` 신규 생성
- `cron_maintenance_loop.sh` 신규 생성
- evidence dir: `governance/evidence/cron/`

## 파일
- `scripts/cron_health_verify.py`
- `scripts/runtime_path_verify.py`
- `scripts/cron_maintenance_loop.sh`
- `scripts/cron_evidence_collector.sh`
- `scripts/meta_loop_verify.py`
