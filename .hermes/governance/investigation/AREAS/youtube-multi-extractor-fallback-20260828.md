유형: area
상태: 확정
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:

# 유튜브 다중 추출 폴백 구조 완료

## 상태: 완료
- 경로: transcript → yt-dlp metadata/JSON3 → audio+STT → 보조정보
- 정본 연동: `libs/youtube/analysis/run_youtube_analysis.py`가 orchestrator 자동 호출
- bridge 연동: `save_youtube_asset_to_knowledge` 실제 호출 확인
- 운영표준: `youtube-knowledge-pipeline` SKILL.md에 "유튜브 분석 중단 금지" 기록
- failure code 체계 표준화

## 검증
- bARF75QgOtM: SUCCESS, metadata 경로, 15836자
- z-jew4y_D0Y: SUCCESS, metadata 경로, 18599자
