# External Repo Scan Checklist

Use this when evaluating a new repo for pattern absorption.

## 30-Second Scan

- [ ] README 훑음 (web_extract, 15000자)
- [ ] Languages 확인 — Python/TS/JS만 허용, C/Rust/Go는 검토 필요
- [ ] Stars/Forks 확인 — stars < 100이면 실사용 검증 부족 가능성
- [ ] Topics 확인 — agentic-ai, agent-skills, memory-system 등 핵심 토픽만
- [ ] 폴더 구조만 확인 — 코드는 보지 말고 구조만

## 사양 필터

- [ ] GPU 필요? → GPU 없는 환경이면 제외
- [ ] Docker 필요? → N100에서 과함, 패턴만 추출
- [ ] 의존성 > 5개? → 단일 패턴 추출로 해결 가능한지 확인
- [ ] 데이터셋/모델 가중치 필요? → 라이선스/용량 확인

## 결정

- [ ] **흡수**: 단일 패턴, N100 실행 가능, Hermes 기능 강화
- [ ] **참고**: 아이디어만 참고, 구현은 자체 개발
- [ ] **보류**: 과도한 의존성, 라이선스 문제, 사양 초과
