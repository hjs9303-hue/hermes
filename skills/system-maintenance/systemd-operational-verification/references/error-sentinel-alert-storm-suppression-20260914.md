# Error Sentinel 오탐 및 알림 폭주 패턴 (2026-09-14)

## 증상
- `error_sentinel.py`가 텔레그램 알림을 연속으로 발송
- 234x `stable prompt compacted`, 22x `Nous Portal not configured` 등 반복 패턴
- 백업 서비스 `hermes-weekly-backup.service`가 `inactive (dead)`인데도 "복구 불가 실패 서비스"로 보고

## 원인 분석

### 1. 프롬프트 컴팩션 (234x)
- 시스템 프롬프트 용량 초과로 10개 블록 자동 제거
- 실제 장애가 아니라 컨텍스트 관리 동작
- **조치**: STABLE_PATTERNS에 등록하여 알림 대상에서 제외

### 2. Nous Portal 미설정 (22x)
- 보조 클라이언트가 Nous Portal을 요청하지만 미설정
- `hermes auth`로 설정 가능하지만, 무료 모델 fallback에는 영향 없음
- **조치**: 보조 클라이언트 fallback 비활성화 또는 설정 보완

### 3. 백업 서비스 오탐
- oneshot 서비스는 실행 후 `inactive/dead`가 정상
- error_sentinel이 과거 로그를 재스캔하면서 발생
- **조치**: 타이머 상태와 백업 파일 존재 여부로 실제 운영 상태 판별

### 4. Rate Limit 429 (11x)
- 무료 모델(ling-3.0-flash-sante/fin)의 fair-share rate limit
- 동시 요청이 쌓이면 발생
- **조치**: 무료 모델 사용량 조절 또는 유료 모델 우선순위 조정

## 알림 폭주 억제 패턴

### 쿨다운 메커니즘
```python
ALERT_COOLDOWN_SEC = 600  # 10분

def should_alert(pattern_key: str, count: int) -> bool:
    """쿨타임 내 동일 패턴은 알림 억제"""
    hist = load_alert_history()
    last = hist.get(pattern_key, 0)
    if time.time() - last < ALERT_COOLDOWN_SEC:
        return False
    hist[pattern_key] = time.time()
    save_alert_history(hist)
    return True
```

### 안정 패턴 필터
```python
STABLE_PATTERNS = [
    "stable prompt compacted",
    # 추가 예정: 특정 도구 체크 실패, 브라우저 CDP 미사용 등
]

# 필터 적용
recurring_issues = [
    item for item in recurring_issues
    if not any(sp in item["pattern"] for sp in STABLE_PATTERNS)
]
```

## 빈 로그 회전 감지
```python
# errors.log가 비어있으면 rotated .1 파일 스캔
if ERRORS_LOG.stat().st_size == 0 and (HERMES_HOME / "logs" / "errors.log.1").exists():
    rotated = HERMES_HOME / "logs" / "errors.log.1"
    # rotated 파일 스캔 후 오프셋 0으로 초기화
```

## 교점 검증
error_sentinel이 "정상"을 보고하더라도 다음을 교차검증한다:
1. `systemctl --user list-units --failed` — 실패 유닛
2. `systemctl --user is-active <service>.timer` — 타이머 활성
3. `ls /mnt/nas_10tb/hermes/backups/full/` — 최근 백업 파일
4. `journalctl --user -u <service> -n 5` — 최종 실행 로그

## 금지
- 단일 `errors.log` 스캨 결과로 장애를 확정하지 않는다.
- `stable prompt compacted`를 장애로 분류하지 않는다.
- oneshot 서비스의 `inactive/dead`를 실패로 분류하지 않는다.
- 10분 이내 동일 알림을 재발송하지 않는다.
