# cron-operations — 상세 2/7

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

### 5. 해결책은 임시방편보다 구조적 해결을 우선한다
다음과 같은 방식으로 문제를 덮지 않는다.
- 단순 재시도만 추가
- 오류를 무시
- 예외를 무조건 통과 처리
- 중복 파일 생성
- 중복 크론 생성
- 새로운 설정 파일을 임시로 생성
- 기존 정본을 복사해서 별도 관리
- 경로 문제를 심링크로 은폐
- 실패한 작업을 백로그에만 기록

이미 존재하는 정본·실행 경로·설정·서비스를 먼저 활용한다.

### 6. 크론 실행 결과는 상세하게 기록한다
모든 신규 크론은 최소한 다음 정보를 남긴다.
- 작업명: 무엇을 하는 작업인지
- 실행 목적: 왜 필요한지
- 실행 주기: 언제 실행되는지
- 실행 대상: 어떤 데이터·파일·서비스를 대상으로 하는지
- 현재 상황: 정상 / 일부 실패 / 전체 실패 / 대기 등
- 발견된 문제: 실제로 무엇이 잘못되었는지
- 직접 원인: 바로 실패하게 만든 원인
- 근본원인: 왜 그런 상태가 발생했는지
- 해결책: 무엇을 어떻게 고칠 것인지
- 수정 내용: 실제로 무엇을 변경했는지
- 검증 결과: 실제 실행 결과, 데이터 변화, 프로세스 상태, 오류 재발 여부
- 남은 문제: 실제로 해결되지 않은 문제가 있을 때만 기록

### 7. "완료"의 기준을 엄격하게 적용한다
파일을 만들었거나 크론 등록에 성공한 것만으로 완료라고 하지 않는다.
다음까지 확인해야 한다.
1. 크론 등록 확인
2. 실제 실행 확인
3. 실행 로그 확인
4. 정상 종료 확인
5. 예상한 데이터 변화 확인
6. 중복 실행 여부 확인
7. 기존 작업과 충돌 여부 확인
8. 문제가 있었다면 수정 후 재실행하여 해결 여부 확인

실제 실행 검증이 되지 않았다면 상태를 "완료"로 표시하지 않는다.

### 8. 최종 보고 형식도 한글 중심으로 통일한다
크론 작업이 끝나면 다음 형식으로 보고한다.

```
[크론 작업 결과]

작업:
- ○○ 작업

목적:
- ○○을 자동 처리

실행 주기:
- 매일 ○○시

현재 상황:
- 정상 / 부분 정상 / 실패

확인된 문제:
- ○○

직접 원인:
- ○○

근본원인:
- ○○

해결책:
- ○○

실제 수정:
- ○○

검증:
- 실제 실행: 통과
- 데이터 확인: 통과
- 오류 재발: 없음

최종 상태:
- 정상 운영

남은 문제:
- 없음
```

단순히 "크론 생성 완료"라고 보고하지 말고,
왜 만들었는지 → 무엇을 확인했는지 → 문제가 무엇이었는지 → 근본원인이 무엇인지 → 어떻게 해결했는지 → 실제로 해결됐는지가 한 번에 보이도록 보고한다.

## 크론 스크립트 심링크/경로 검증
- `script`이 설정된 크론은 `supervisor_bot/scripts/` 내 심링크 또는 실제 파일이어야 한다.
- `Blocked: script path resolves outside the scripts directory` 오류 발생 시:
  1. `jobs.json`의 `script` 값 확인.
  2. `profiles/<profile>/scripts/<script>` 존재 여부 확인.
  3. 누락 시 `/home/fred9303/.hermes/scripts/<script>`로 심링크 생성.
  4. **필수**: `jobs.json` 해당 job에 `"workdir": "/home/fred9303/.hermes"` 추가.
- **cronjob update이 실패하면 jobs.json 직접 편집으로 우회한다.** 심링크만으로는 부족하고, workdir 설정도 같이 필요하다.
- jobs.json에서 해당 job을 삭제한 뒤 동일 내용으로 재등록하면 `last_status`/`last_error`가 초기화되는 경우가 있다. 도구 수정이 불가능할 때 고려하라.

## 중복 실행 경로 검증 (Dual-Path Trap)
- Hermes 크론 외에 **시스템 crontab**에도 동일 스크립트가 등록되어 있으면, Hermes 크론만 정지해도 시스템 crontab이 계속 실행한다.
- 크론 관련 작업 시 다음 두 경로를 반드시 함께 확인한다:
  1. `cronjob action=list` — Hermes 내부 크론
  2. `crontab -l | grep <스크립트명>` — 시스템 crontab
- 둘 중 하나라도 발견되면 **둘 다 수정**해야 완전 차단/변경이 된다.
- 일부 크론은 `/home/fred9303/.hermes/resources/cron/jobs.json` 등 외부 파일에서 참조될 수 있으므로 `search_files`로 추가 경로를 확인하는 것이 안전하다.

## 아침 투자 리포트 스크립트 위치 규칙
- `cronjob create`의 `script` 필드는 `~/.hermes/scripts/` 내부 상대 경로만 허용한다.
- `~/.hermes/scripts/investment/` 하위에 둔 스크립트는 **절대 경로로 참조할 수 없다**.
- 해결: 스크립트를 `~/.hermes/scripts/` 최상위로 복사한 뒤 `script: morning_investment_report.py` 형태로 등록한다.
- 이 규칙은 투자 리포트에 한정되지 않고, 모든 자동 실행 스크립트에 적용된다.

## 제공자 정상화 멀티파일 패턴
- `provider=nvidia` 레거시 드리프트는 단일 `jobs.json`에만 있지 않다.
- 다음 경로의 jobs.json을 **전수** 확인하고 동일하게 정상화해야 한다:
  - `/home/fred9303/.hermes/resources/cron/jobs.json`
  - `/home/fred9303/.hermes/profiles/<profile>/cron/jobs.json`
- 각 job의 `model`/`provider`/`base_url` 뿐 아니라 `model_snapshot`/`provider_snapshot`도 함께 갱신하지 않으면 다음 실행에서 fail-closed가 발생한다.
- 현재 정상 환경 키값: `provider=nous`, `model=stepfun/step-3.7-flash:free`, `base_url`는 null/기본값 사용.
- `cronjob` 도구로 일괄 변경이 불가능하면, 각 jobs.json을 직접 편집한다.

## 크론 정책: systemd timer 우선, crontab 잔재 정리
- Hermes 크론은 **systemd user timer**를 정책 기본으로 운영한다.
- 시스템 `crontab -l`에 동일 스크립트가 있으면 **레거시 잔재**로 분류해 정리 대상으로 삼는다.
- 정리 순서:
  1. `crontab -l` 출력에서 Hermes 크론과 중복되는 라인을 식별한다.
  2. 해당 라인만 제거한 새 crontab을 설치한다.
  3. `systemctl --user list-timers`로 timer 활성 상태를 최종 확인한다.
- `cron.yaml`에 등록된 스크립트가 crontab에도 있으면 **이중 실행 위험**이므로 우선 crontab 잔재를 제거한다.
- 단, 완전히 동일하지 않은 보조 스크립트는 개별 판단 후 유지한다.

## 크론 구조 5년 유지보수 체크리스트
- [ ] 모든 크론 `notify_on`이 `failure`로 명시되어 있는가?
- [ ] LLM 호출 크론의 간격이 6h 이상인가?
- [ ] 수동 실행 전용 크론은 `schedule: {}`인가?
- [ ] **크론 수정 시 Hermes 크론과 시스템 crontab 양쪽을 확인했는가?**
- [ ] `cronjob` 도구 실패 시 JSON 직접 편집 경로가 문서화되어 있는가?
- [ ] provider drift 정리 시 `resources/cron/jobs.json`과 모든 `profiles/*/cron/jobs.json`을 전수 확인했는가?
- [ ] snapshot 필드(`model_snapshot`, `provider_snapshot`)도 함께 갱신했는가?
- [ ] Error Sentinel 경보 시 `lines_scanned` 확인 → 0이면 로그 회전 허위 양성 가능성 검토
- [ ] 백업/타이머 서비스 "실패" 보고 시 `systemctl status`로 실제 타이머 상태 먼저 확인

## 제공자 집중 429 연쇄실패 대응
- 여러 크론이 같은 provider/model에 몰려 있으면, **개별 수정보다 전체 전환**이 빠르다.
- triage: `hermes cron list`로 429 실패 job들을 모아 **공통 provider/model**을 확인하라.
- 해결 순서:
  1. 실패 크론을 일시정지해 알람 차단
  2. 기본 모델/공급자를 안정값으로 변경
  3. 각 크론의 model/provider snapshot을 새 값으로 핀
  4. 다음 실행에서 실제 성공 확인

## Error Sentinel 로그 회전 허위 양성 패턴 (2026-09-14)
- `errors.log`가 로테이션되어 0바이트가 되면, sentinel이 이전 세션의 오류를 "재발"로 재탐지
- `lines_scanned: 0`인데 `recurring_errors`에 항목이 있으면 **허위 양성**
- 텔레그램 알림 발송 명령이 떨어지더라도, 실제 현재 장애가 아니라 과거 이력이면 무시 가능
- 참조: [2026-09-14 Error Sentinel 로그 회전 허위 양성](references/2026-09-14-error-sentinel-log-rotation-false-positive.md)
- 백업 타이머가 `active (waiting)` 상태인데 "실패"로 보고되면 **타이머 상태 먼저 확인**하라

## Telegram Health Check 통합 스크립트 (2026-09-15)

### telegram_health_check.sh
- 경로: `/home/fred9303/.hermes/scripts/telegram_health_check.sh`
- 9개 Telegram 서비스 동시 점검 (gateway 7봇 + Antigravity + Codex)
- JSON 출력: `ts`, `multiplex_active`, `total_services`, `up`, `unmanaged`, `down`, `checks[]`
- 상태 분류: OK / UNMANAGED / NO_PROCESS / DOWN
- 실행: `bash /home/fred9303/.hermes/scripts/telegram_health_check.sh`
- 크론 연동: `dispatch_health_alarm` (`*/5 * * * *`, `no_agent: true`, `alert_on: [DOWN, NO_PROCESS]`, `cooldown: 15min`)
- 정상이면 알림 없이 실패 시에만 dispatch_bot으로 전송
- `system_resource_monitor.py`의 `detect_process_spikes()`가 `ps` 출력 첫 단어를 키로 사용
- 모든 게이트웨이 프로세스가 `/home/fred9303/.../bin/python`로 시작 → 키가 전부 `python`으로 통일 → 다수 서비스共存을 "폭증"으로 오판
- **수정**: 2단계 임계치 적용 (≥20=실제 폭증, 10-19=주의 알림만)
- **참조**: [2026-09-15 프로세스 폭증 오탐](references/2026-09-15-process-spike-false-positive.md)
- Python 프로세스 그룹화 시 `ps -eo cmd` 첫 단어(경로)가 아닌 스크립트명으로 식별해야 함

## 기본 모델 변경 주의점
- `hermes config set model.*`는 **활성 프로파일**에 쓴다. supervisor_bot이 아니다.
- supervisor_bot 기본값 변경은 반드시 `--profile supervisor_bot`을 붙인다.
- 변경 후 `hermes config get --profile supervisor_bot model`으로 실제 저장 경로와 값을 확인하라.
- `hermes config set` 후 경고로 뜨는 unpinned cron snapshot은 반드시 핀까지 마무리해야 다음 실행에서 fail-closed가 발생하지 않는다.

## 크론 model/provider 핀 직접 편집
- `cronjob`/`hermes cron edit` 도구는 현재 model/provider 핀 설정을 지원하지 않거나 job을 찾지 못한다.
- 신뢀할 수 있는 대체 경로:
  1. `profiles/<profile>/cron/jobs.json`을 읽는다.
  2. 대상 `id` job의 `model`, `provider`, `base_url` 필드를 직접 쓴다.
  3. `json.dump(data, f, ensure_ascii=False, indent=2)`로 저장한다.
- snapshot 필드(`model_snapshot`, `provider_snapshot`)도 같이 갱신하지 않으면 다음 실행에서 스냅샷 불일치로 fail-closed가 발생한다.
- 편집 전후로 전체 jobs.json을 재읿어 다른 job이 덮어쓴 내용을 잃지 않도록 한다.

## Gateway 재시작 제한
- **gateway 내부에서 `hermes gateway restart`를 실행할 수 없다.**
- 현재 실행 중인 gateway 프로세스 내의 명령은 `Blocked: command or referenced script cannot restart or stop the gateway from inside the gateway process`로 거부된다.
- 재시작은 별도 셸/세션에서 실행하라.
- 단, 재시작 없이도 config 파일만 변경되면 다음 cron 실행부터 새 기본값을 읽는다. 재시작은 즉시 반영이 필요한 경우에만 고려한다.

## 크론 v2 마이그레이션 패턴
- 레거시 크론을 개선된 크론으로 교체할 때는 **기존 job을 먼저 삭제하지 말고** 새 v2 job을 생성한 뒤 상태를 확인한 다음 기존 job을 삭제한다.
- 투자 아침 리포트의 개선 포맷은 `telegram_formatter.format_detailed_report()` 단일 진입점을 사용한다.
- `cronjob create`에 `workdir`를 전달하면 `'<=' not supported between instances of 'str' and 'int'` 오류가 발생한다.
  - `workdir`를 생략하고 `script`만 지정한 뒤 생성한다.
- 생성 후 `next_run_at`과 `state=scheduled`로 스케줄이 실제 등록되었는지 확인한다.
- **사용자가 기존 크론 이름 유지를 요청하면 v2 이름을 쓰지 않는다.** 기존 job을 삭제한 뒤 같은 이름으로 recreate한다.
- recreate 후 run history는 사라지므로 필요하면 별도 백업한다.

