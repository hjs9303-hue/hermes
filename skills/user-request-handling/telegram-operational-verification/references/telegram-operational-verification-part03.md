# telegram-operational-verification — 상세 3/3

> 원본 SKILL.md(2026-12-21 분할, 삭제 0건)에서 옮긴 상세 본문입니다.

## stale-session 재발방지 (systemd 경로)
Telegram stale-session은 코드 레벨 어댑터 재시도만으로는 막을 수 없다. **systemd 재시작 간격이 Telegram 서버 측 stale-session 만료 시간보다 짧으면**, 빠른 재시작이 새 세션을 열면서도 이전 세션을 서버가 계속 바인딩 → inbound가 지속적으로 먹통이 된다.

확인 신호:
- `gateway.log`에 `Telegram polling conflict (1/5)` 반복
- 재시작 후 `inbound message:` 로그가 예상보다 오랫동안 0건
- 워커 PID별 Telegram fd 중 CLOSE-WAIT 소켓이 남아 있음 (`ss -tnp`)
- `systemctl show` 결과 `RestartSec`이 5~30초처럼 매우 짧음

주의:
- Rapid restart 후에는 단일 worker가 아니라 **멀티플렉스된 6개 worker가 동시에 409 conflict**에 빠지는 패턴이 반복된다. conflict 로그가 1~2개 worker에서만 나오는 것이 아니라 6개 전부에서 나온다.
- 5분 쿨다운으로 해결되지 않으면 10분 추가 쿨다운을 적용한다. 무한정 재시작하면 conflict 세션이 누적되어 고착된다.

의도 대조:
- 어댑터 코드에 polling conflict 자동 복구가 있어도, 이는 "정상적 일시 충돌"만 처리한다.
- `Restart=always` + `RestartSec=5`는 **의도되지 않은 빠른 연속 재시작**을 만든다.
- 이 패턴은 adapter.py 변경과 무관하게 재발한다.

최소 변경 수정 (이 세션에서 검증됨):
- 텔레그램 관련 유닛 3개(`hermes-gateway.service`, `bot-worker.service`, `hermes-dailybrief-worker.service`)의 `RestartSec`을 `310`으로 변경
- `StartLimitIntervalSec=300`, `StartLimitBurst=3` 추가
- 변경 후 `systemd-analyze verify`와 `systemctl show`로 effective 값 확인

주의:
- `hermes-dailybrief-worker.service`는 별도로 `inactive (dead)` 상태일 수 있다. 텔레그램 inbound 장애와 혼동하지 말고 별도로 상태를 확인한다.
- `06:08 SIGTERM`이 `systemd`에서 온 정상 중지라면, 이는 복구 성공 후에도 발생할 수 있는 정상 shutdown이다. 과거 restart loop 로그만으로 현재 장애로 단정하지 않는다.

## 새 봇 온보딩/토큰 교체 패턴 (2026-09-05 회고 추가)
기존 profile 구조를 재사용해 새 봇을 추가하거나 토큰을 교체하는 표준 절차다.

1. **프로필 복사**
   - 운영 중인 profile 디렉터리를 전체 복사해 새 profile명으로 만든다.
   - `cp -r <src_profile> <dst_profile>`
2. **config.yaml 정리**
   - 내부 참조 `<src_profile>` → `<dst_profile>` 로 치환한다.
   - `gateway.profile_routes`에 새 항목을 추가한다.
   - `name`, `profile`, `bot_id` 필드를 정확히 맞춘다.
3. **.env 토큰 교체**
   - 새 profile `.env` 의 `TELEGRAM_BOT_TOKEN` 만 변경한다.
   - 다른 secret은 원본 profile 것을 그대로 두거나 필요시 별도 관리한다.
4. **토큰 유효성 검증**
   - 반드시 실제 Telegram API로 검증한다.
   - **401/404는 토큰이 revoke되었거나 활성화되지 않은 상태**다. 파일/환경변수 값만 보고 정상으로 단정하지 않는다.
5. **실제 inbound 확인**
   - 복사한 profile은 기존 gateway log prefix를 참조하지 않는다.
   - 새 봇으로 직접 메시지를 보내 `inbound message:` 로그가 생성되는지 확인한다.

## 참고
- `references/watcher-recovery-2026-08-14.md`: watcher 복구 체인과 수정 파일/검증 결과
- `references/multiplex-e2e-2026-08-15.md`: 6봇 multiplex E2E 검증 패턴과 CLI 경로
- `references/telegram-inbound-canary-2026-08-15.md`: getUpdates/ESTAB/inbound message 3-path canary 표준
- `references/new-bot-onboarding-2026-09-05.md`: supervisor/dispatch 7봇 온보딩 증거 및 검증 로그
- 연관 스킬 로드: ``
- 연관 스킬 로드: `skill_view(name='local-llm-script-integration')`
