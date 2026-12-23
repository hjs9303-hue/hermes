## failure-notify 실제 전송 검증

### 목적
systemd OnFailure로 트리거되는 `send_telegram_alert.py`가 실제 Telegram 메시지를 보내는지 확인한다.

### 검증 순서
1. `systemctl --user status hermes-failure-notify@<unit>.service` 로 인스턴스 존재 여부 확인.
2. `getMe` 로 bot 토큰 유효성 확인.
3. 대상 chat_id로 실제 테스트 메시지 전송.
4. `message_id` 수신으로 최종 확인.

### 알려진 오탐
- 400 `chat not found`: token은 있으나 chat_id가 실제 채팅과 매칭되지 않음.
- .env 자동 로드 기대: systemd oneshot은 사용자 세션 env를 물려받지 않음. `~/.secret` 또는 registry secret을 직접 참조해야 함.
