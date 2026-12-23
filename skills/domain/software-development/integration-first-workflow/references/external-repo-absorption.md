# 외부 저장소 흡수 사례

이 파일은 `integration-first-workflow`의 외부 저장소 흡수 사례 모음이다.

## InsForge (InsForge/InsForge)

- 핵심 가치: AI 코딩 에이전트가 백엔드를 MCP 도구 호출로 직접 조작
- 흡수한 패턴: read/configure/verify 3단 AP
- 제외: PostgreSQL, Auth, S3 Storage, Edge Functions, Compute, Deploy
- 결과 스킬: `agent-self-management-mcp`
- 연결: `cron-operations-standard`, `session-boundary-verification`에 related_skills 참조 추가

## FastAPI Full Stack Template (fastapi/full-stack-fastapi-template)

- 핵심 가치: 풀스택 프로젝트 구조 템플릿
- 흡수한 패턴: Docker Compose dev/prod 분리, GitHub Actions CI, Pydantic env 관리, Traefik + 자동 HTTPS, Copier 템플릿 시스템
- 제외: React 프론트엔드, SQLModel ORM, Playwright E2E, JWT 인증
- 결과: 인프라/배포 구조 개선 시 참고용으로 분류
