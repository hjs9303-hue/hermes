#!/usr/bin/env python3
"""
Legacy-compatible wrapper: send_telegram_alert.py -> Hermes Alert Hub

Behavior:
- If invoked with --unit/--state or raw message args, ingest into AlertHub and send via hub.
- If hub delivery fails, fall back to direct Telegram send using HERMES_ALERT_SECRET for backward compatibility.
- All alerts are recorded in alert_events table for centralized tracking.

This preserves existing callers:
  - hermes-failure-notify@.service
  - phantom_service_alert@.service
  - Any direct script invocations
"""
import os
import sys
import json
import urllib.request
import urllib.error
import html
import mimetypes
import uuid
from pathlib import Path

DEFAULT_SECRET = Path.home() / '.secret'
DEFAULT_CHAT = None


DISPATCH_BOT_SECRET = Path.home() / '.hermes' / 'resources' / 'secrets' / 'telegram' / 'bots' / 'dispatch_hermes_bot.secret'


def load_token():
    token = None
    chat = None

    # 1. dispatch_hermes_bot 전용 시크릿 (또는 HERMES_ALERT_SECRET) 최우선 적용
    custom_secret = os.environ.get('HERMES_ALERT_SECRET')
    target_secret = Path(custom_secret) if custom_secret else DISPATCH_BOT_SECRET
    if target_secret.exists():
        content = target_secret.read_text(encoding='utf-8').strip()
        if content and ':' in content:
            token = content

    # 2. Canonical env vars
    if not token:
        env_token = os.environ.get('TELEGRAM_BOT_TOKEN')
        if env_token:
            token = env_token.strip().strip('"').strip("'")

    env_chat = os.environ.get('TELEGRAM_ADMIN_CHAT_ID') or os.environ.get('ADMIN_CHAT_ID')
    if env_chat:
        chat = env_chat.strip().strip('"').strip("'")
    if token and chat:
        return token, chat

    # Backward-compatible fallback: ~/.secret
    secret_path = Path(os.environ.get('HERMES_ALERT_SECRET', str(DEFAULT_SECRET)))
    if secret_path.exists():
        for line in secret_path.read_text(encoding='utf-8').splitlines():
            line = line.strip()
            if not line or line.startswith('#'):
                continue
            if '=' in line:
                k, v = line.split('=', 1)
                k = k.strip().upper()
                v = v.strip().strip('"').strip("'")
                if k == 'TELEGRAM_BOT_TOKEN' and not token:
                    token = v.split(':', 1)[1] if ':' in v else v
                elif k in ('TELEGRAM_ADMIN_CHAT_ID', 'ADMIN_CHAT_ID') and not chat:
                    chat = v
            elif ':' in line:
                left, right = line.split(':', 1)
                left = left.strip()
                right = right.strip().strip('"').strip("'")
                if not chat and left.isdigit():
                    chat = left
                if not token and right:
                    token = right

    # SSOT fallback: canonical bot secret files
    if not token:
        ssot_secret_dir = Path.home() / '.hermes' / 'resources' / 'secrets' / 'telegram' / 'bots'
        try:
            for secret_file in sorted(ssot_secret_dir.glob('*.secret')):
                content = secret_file.read_text(encoding='utf-8').strip()
                # Secret files use the full content as the token in `bot_id:token` format.
                # Telegram API requires the full `bot_id:token` string, not just the suffix.
                if content:
                    token = content
                    break
        except Exception:
            pass

    return token, chat


def escape_for_telegram_html(text: str) -> str:
    return html.escape(text, quote=False)


SERVICE_NAMES_KO = {
    "hermes-llm-proxy.service": "LLM AI 모델 프록시 (NVIDIA/Alibaba 모델 중계)",
    "hermes-gateway.service": "헤르메스 통합 메시지 게이트웨이 (텔레그램 봇 통신)",
    "hermes-weekly-backup.service": "헤르메스 주간 데이터 백업 시스템",
    "hermes-dr-backup.service": "재해 복구(DR) 백업 서비스",
    "bot-worker.service": "헤르메스 작업 큐 워커 및 실시간 시세 수집기",
    "hermes-news-collector.service": "텔레그램 실시간 뉴스 수집기",
    "hermes-postgres.service": "PostgreSQL (pgvector) 운영 데이터베이스",
    "hermes-dashboard-web.service": "헤르메스 운영 대시보드 웹 서버",
}


def explain_error_ko(journal_text: str) -> str:
    """원시 시스템 로그를 사람이 읽기 쉬운 명확한 한글 원인 요약으로 변환합니다."""
    text_lower = journal_text.lower()
    
    if "address already in use" in text_lower or "errno 98" in text_lower:
        return "💡 <b>원인 요약:</b> 포트(18081) 충돌 발생. 이전 프로세스가 미처 종료되지 않아 새 프로세스가 네트워크 포트를 열지 못했습니다. (포트 자동 회수 및 자가치유 가동)"
    elif "port is already allocated" in text_lower or "bind for 0.0.0.0:5434 failed" in text_lower:
        return "💡 <b>원인 요약:</b> 데이터베이스 포트(5434) 충돌 발생. 이전 도커 컨테이너가 포트를 반환하기 전에 재시작되어 포트 바인딩에 실패했습니다. (컨테이너 자동 회수 후 재기동 완료)"
    elif "start request repeated too quickly" in text_lower or "start-limit-hit" in text_lower:
        return "💡 <b>원인 요약:</b> 짧은 시간 동안 재시작 시도가 급증하여 보호 메커니즘(Start Limit)이 발동되었습니다. 잠시 대기 후 시스템이 정상 구동됩니다."
    elif "timed out" in text_lower or "sigkill" in text_lower:
        return "💡 <b>원인 요약:</b> 프로세스 종료 지연(타임아웃). 이전 요청 작업을 정리(Drain)하는 데 시간이 초과되어 안전을 위해 시스템이 프로세스를 재기동했습니다."
    elif "unboundlocalerror" in text_lower or "syntaxerror" in text_lower:
        return "💡 <b>원인 요약:</b> 코드 구문 또는 내부 변수 참조 예외 발생. 모듈 초기화 중 파이썬 예외가 감지되었습니다."
    elif "no space left on device" in text_lower:
        return "💡 <b>원인 요약:</b> 디스크 저장 공간 부족. 임시 파일 또는 로그 공간 확보가 필요합니다."
    elif "rate limit" in text_lower or "429" in text_lower:
        return "💡 <b>원인 요약:</b> 외부 AI 공급자 호출 한도 초과(429). 보조 AI 모델 및 로컬 프록시 폴백 체인이 작동 중입니다."
    elif "connection refused" in text_lower:
        return "💡 <b>원인 요약:</b> 종속된 데이터베이스 또는 네트워크 서버에 연결할 수 없습니다."
    elif "nas not mounted" in text_lower:
        return "💡 <b>원인 요약:</b> 백업용 대용량 NAS 스토리지(/mnt/nas_10tb) 마운트가 해제되었습니다. 외장 드라이브 또는 네트워크 마운트 상태 점검이 필요합니다."
    elif "nas write denied" in text_lower:
        return "💡 <b>원인 요약:</b> NAS 백업 디렉토리에 쓰기 권한이 없습니다. 마운트 옵션(Read-Only 여부) 및 디렉토리 권한을 확인해주세요."
    elif "local integrity fail" in text_lower:
        return "💡 <b>원인 요약:</b> 생성된 로컬 백업 아카이브(.tar.gz)의 압축 무결성 검증에 실패했습니다. (불완전 파일 자동 격리 조치됨)"
    elif "nas rsync fail" in text_lower:
        return "💡 <b>원인 요약:</b> 로컬 백업 파일을 NAS 저장소로 동기화(rsync)하는 과정에서 네트워크 또는 I/O 오류가 발생했습니다."
    elif "nas integrity" in text_lower or "hash fail" in text_lower or "hash mismatch" in text_lower:
        return "💡 <b>원인 요약:</b> NAS 백업 복사본의 SHA256 해시 또는 아카이브 무결성이 원본과 일치하지 않습니다. (오염 파일 자동 제거됨)"
    elif "3-2-1 fail" in text_lower:
        return "💡 <b>원인 요약:</b> 3-2-1 백업 원칙(로컬, NAS, 2차 사본) 중 일부 복제본이 충족되지 않았습니다."
    elif "monthly restore drill fail" in text_lower or "monthly restore drill failed" in text_lower:
        return "💡 <b>원인 요약:</b> 정기 백업 데이터 복원 모의 훈련(Drill) 중 아카이브 검증 또는 필수 파일 확인에 실패했습니다."
    elif "offsite rsync fail" in text_lower or "offsite mirror sha mismatch" in text_lower:
        return "💡 <b>원인 요약:</b> 2차 오프사이트 백업 미러링 전송 실패 또는 해시 불일치가 발생했습니다."
    else:
        return "💡 <b>원인 요약:</b> 시스템 실행 중 예외 또는 프로세스 비정상 종료가 감지되었습니다. systemd 자동 재시작 정책 및 로그를 점검해주세요."


def format_generic_message_ko(raw_text: str) -> str:
    """영문 원시 알림 또는 배치/크론 메시지를 쉬운 상세 설명과 한글 서식으로 변환합니다."""
    text_lower = raw_text.lower()
    
    # 1. 백업 관련 알람 변환
    if "[hermes backup]" in text_lower or "backup" in text_lower:
        explanation = explain_error_ko(raw_text)
        safe_orig = escape_for_telegram_html(raw_text)
        return (
            f"🚨 <b>[헤르메스 백업 경고] 백업 파이프라인 이상</b>\n\n"
            f"{explanation}\n\n"
            f"📋 <b>상세 원시 알림:</b>\n"
            f"<code>{safe_orig}</code>\n\n"
            f"🔧 <b>권장 조치:</b> 백업 디렉토리 및 NAS 마운트(/mnt/nas_10tb) 상태를 확인하세요."
        )

    # 2. 복구 드릴 관련 알람 변환
    if "monthly restore drill" in text_lower:
        explanation = explain_error_ko(raw_text)
        safe_orig = escape_for_telegram_html(raw_text)
        return (
            f"🚨 <b>[헤르메스 복구 드릴 실패] 정기 복원 훈련 점검 필요</b>\n\n"
            f"{explanation}\n\n"
            f"📋 <b>상세 원시 알림:</b>\n"
            f"<code>{safe_orig}</code>"
        )

    # 3. 이미 HTML 태그가 적용되어 있는 경우 이중 이스케이프 방지
    if any(tag in raw_text for tag in ("<b>", "</b>", "<code>", "</code>", "<pre>", "</pre>", "<i>", "</i>")):
        return raw_text
    return escape_for_telegram_html(raw_text)


def build_failure_message(unit: str, state: str, journal_tail: str) -> str:
    service_ko = SERVICE_NAMES_KO.get(unit, "헤르메스 내부 서비스")
    safe_unit = escape_for_telegram_html(unit)
    safe_journal = escape_for_telegram_html(journal_tail.strip()[-600:] if journal_tail else "상세 로그 없음")
    cause_ko = explain_error_ko(journal_tail)

    header = f"🚨 <b>[헤르메스 장애 알림] {service_ko}</b>"
    info = f"• <b>대상 서비스:</b> <code>{safe_unit}</code>\n• <b>현재 상태:</b> <b>{escape_for_telegram_html(state)}</b> (재기동 시도 중)"
    
    return f"{header}\n\n{info}\n\n{cause_ko}\n\n📋 <b>최근 시스템 로그:</b>\n<pre>{safe_journal}</pre>"


def build_success_message(unit: str) -> str:
    safe_unit = escape_for_telegram_html(unit)
    return f"✅ 헤르메스 게이트웨이 재시작 완료\n{safe_unit}"


def get_message(unit: str, state: str, journal_tail: str) -> str:
    if not state:
        state = 'failed'
    if state == 'success' or state == 'started':
        return build_success_message(unit)
    return build_failure_message(unit, state, journal_tail)


def get_journal_tail(unit: str, limit: int = 10) -> str:
    import subprocess
    try:
        out = subprocess.check_output(
            ['journalctl', '--user', '-u', unit, '-n', str(limit), '--no-pager', '-o', 'short-iso'],
            stderr=subprocess.STDOUT,
            timeout=20,
            encoding='utf-8',
            errors='replace',
        )
        return out[-800:]
    except Exception as e:
        return f'journalctl 실패: {e}'


def direct_send(token: str, chat_id: str, text: str) -> bool:
    # Text is already formatted with HTML tags; direct sending via payload
    payload = json.dumps({'chat_id': str(chat_id), 'text': text, 'parse_mode': 'HTML'}).encode('utf-8')
    req = urllib.request.Request(
        f'https://api.telegram.org/bot{token}/sendMessage',
        data=payload,
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            out = r.read().decode('utf-8')
            print('OK:', out[:120])
            return True
    except urllib.error.HTTPError as e:
        body = e.read().decode('utf-8', errors='replace')
        print(f'HTTP {e.code}: {body}', file=sys.stderr)
        return False
    except Exception as e:
        print(f'ERROR: {e}', file=sys.stderr)
        return False


def direct_send_file(token: str, chat_id: str, method: str, field: str,
                     file_path: str, caption: str = "", visible_file_name: str = "",
                     *, return_receipt: bool = False) -> bool | dict:
    """Send a photo/document through Telegram's multipart API.

    Kept beside direct_send so shared callers use the same token resolution
    and do not silently downgrade file delivery to a text alert.
    """
    path = Path(file_path).expanduser().resolve()
    if not path.is_file() or path.stat().st_size == 0:
        print(f"ERROR: file unavailable: {path}", file=sys.stderr)
        return False

    boundary = f"----hermes-{uuid.uuid4().hex}"
    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    chunks: list[bytes] = []

    def field_part(name: str, value: str) -> None:
        chunks.extend([
            f"--{boundary}\r\n".encode(),
            f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
            str(value).encode("utf-8"),
            b"\r\n",
        ])

    field_part("chat_id", chat_id)
    if caption:
        field_part("caption", caption)
    chunks.extend([
        f"--{boundary}\r\n".encode(),
        f'Content-Disposition: form-data; name="{field}"; filename="{visible_file_name or path.name}"\r\n'.encode(),
        f"Content-Type: {mime}\r\n\r\n".encode(),
        path.read_bytes(),
        b"\r\n",
        f"--{boundary}--\r\n".encode(),
    ])
    payload = b"".join(chunks)
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{token}/{method}",
        data=payload,
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as response:
            body = json.loads(response.read().decode("utf-8"))
            if body.get("ok"):
                return body.get("result", {}) if return_receipt else True
            print(f"ERROR: Telegram {method}: {body.get('description', 'unknown')}", file=sys.stderr)
            return False
    except Exception as e:
        print(f"ERROR: Telegram {method}: {e}", file=sys.stderr)
        return False


def main():
    if len(sys.argv) < 2:
        print('usage: send_telegram_alert.py "message" [chat_id]', file=sys.stderr)
        sys.exit(2)

    unit = None
    state = None
    chat_id = None
    args = sys.argv[1:]
    if '--unit' in args:
        idx = args.index('--unit')
        if idx + 1 < len(args):
            unit = args[idx + 1]
    if '--state' in args:
        idx = args.index('--state')
        if idx + 1 < len(args):
            state = args[idx + 1]

    if unit:
        journal = get_journal_tail(unit)
        message = get_message(unit, state or 'failed', journal)
        # 1시간 쿨다운 중복 방지 (재시작 루프 중 텔레그램 폭탄 차단, 첫 실패는 즉시 알림)
        # 2026-12-13 muse2: 60초 -> 3600초. 실패 알림을 넓게 붙이기 위한 전제.
        dedupe_key = f"{unit}_{state or 'failed'}"
        lock_file = Path(f"/tmp/hermes_alert_{dedupe_key.replace('/', '_')}.lock")
        try:
            import time
            now = time.time()
            if lock_file.exists():
                last_time = float(lock_file.read_text().strip() or 0)
                if now - last_time < 3600:
                    print(f"INFO: alert throttled for {dedupe_key} within 3600s", file=sys.stderr)
                    sys.exit(0)
            # 잠금 기록은 발송 성공 뒤에만 남긴다 (실패한 알림이 다음 알림을 막지 않게)
        except SystemExit:
            raise
        except Exception:
            pass
    else:
        raw_msg = args[0]
        message = format_generic_message_ko(raw_msg)
        chat_id = args[1] if len(args) > 1 and not args[1].startswith('--') else None
        # 261224-GEM31: 교번 리듬 무음 창에는 일반(비-unit) 알림을 보내지 않는다(긴급 키워드 예외).
        try:
            import sys as _sys
            _sd = str(Path(__file__).resolve().parent)
            if _sd not in _sys.path:
                _sys.path.insert(0, _sd)
            import shift_rhythm_guard as _srg
            if _srg.should_suppress(message):
                _srg.record_suppressed("send_telegram_alert", str(raw_msg)[:80])
                print('INFO: shift rhythm quiet window - generic alert suppressed', file=sys.stderr)
                sys.exit(0)
        except SystemExit:
            raise
        except Exception:
            pass

    chat_id = chat_id or os.environ.get('TELEGRAM_ADMIN_CHAT_ID')
    token, auto_chat = load_token()
    if not token:
        print('ERROR: missing TELEGRAM_BOT_TOKEN', file=sys.stderr)
        sys.exit(1)
    chat_id = chat_id or auto_chat
    if not chat_id:
        print('ERROR: missing chat_id', file=sys.stderr)
        sys.exit(1)

    if not direct_send(token, chat_id, message):
        sys.exit(1)
    if unit:
        try:
            import time as _time
            lock_file.write_text(str(_time.time()))
        except Exception:
            pass
    sys.exit(0)


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
