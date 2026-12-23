---
name: auth-precheck
description: 외부 계정 세션(네이버 naver_1·2, Google OAuth jiwoo:, Telegram tg_jiwoo.session) 만료를 본 작업 시작 전 0원으로 사전 감지하는 공용 스킬.
---

# auth-precheck (외부 세션 0원 사전 감지)

## 언제 쓰나
- 네이버 크롤링/로그인 작업, 구글 드라이브 업로드(`rclone jiwoo:`), 텔레그램 수집·분석 작업 전.

## 점검 항목 (비밀값 열람 금지)
1. **Telegram**: `~/.hermes/secrets/tg_jiwoo.session` 존재·크기 확인 (내용 열람 금지).
2. **Google Drive**: `rclone listremotes`에 `jiwoo:` 존재 및 최근 Outbox `pushed_rc=0` 확인.
3. **Naver**: `zero_routines.py --only=r47` (`r47_naver_auth_precheck`) 실행으로 401 여부 사전 확인.
4. 만료(401)가 확인되면 **반복 재시도하지 말고** 즉시 `보류/` 이동 + `auth_required: true` + 1줄 사유 기록.

## 연계 검수 (runtime-verify-no-silent-fail)
- 인증·세션 확인 코드가 실패를 조용히 삼키지 않도록(`except: pass` 금지) 누락 시 즉시 `auth_required` 상태를 기록한다.
- 외부 패키지(`redis` 등) 의존이 없는지 실제 서비스 `venv`에서 1회 확인한다.
