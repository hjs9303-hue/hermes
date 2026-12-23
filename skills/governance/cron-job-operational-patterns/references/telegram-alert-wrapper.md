# telegram_alert.py / telegram_alert_send.sh 래퍼 패턴

## 증상
- `cronjob action=list`에서 `script: "scripts/telegram_alert.py send"`로 저장됨
- 실제 파일 `/home/fred9303/.hermes/scripts/telegram_alert.py send`는 없음
- 유령 크론 검증에서 오탐 발생
- cron 실행 시 "Script not found" 에러

## 해결
### 1. 래퍼 스크립트 생성
```bash
cat > /home/fred9303/.hermes/scripts/telegram_alert_send.sh << 'EOF'
#!/bin/bash
cd /home/fred9303/.hermes
python3 scripts/telegram_alert.py send
EOF
chmod +x /home/fred9303/.hermes/scripts/telegram_alert_send.sh
```

### 2. cron 설정 변경
```python
cronjob(
    action='update',
    job_id='<job_id>',
    script='telegram_alert_send.sh',
    workdir='/home/fred9303/.hermes',
    no_agent=True,
)
```

### 3. telegram_alert.py 수정 (NORMAL 알림 방지)
```python
# Before:
print("NO_ALERT: tier NORMAL, skipping")
sys.exit(0)

# After:
sys.exit(0)
```

## 교훈
- `no_agent=True` 크론은 stdout을 메시지로 전달한다.
- NORMAL 등급일 때는 stdout 출력 없이 조용히 종료해야 한다.
- `print("NO_ALERT: ...")` 패턴은 금지.
