"""Google Calendar-backed schedule feature shared by every Hermes transport.

Google Calendar remains the only schedule store.  This module deliberately
keeps no event cache or local calendar database; it only validates user input,
calls the official Calendar API, and renders a compact Korean response.
"""
from __future__ import annotations

import os
import shlex
from hashlib import sha256
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any, Callable
from zoneinfo import ZoneInfo


SEOUL = ZoneInfo("Asia/Seoul")
ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[2]))
TOKEN_PATH = ROOT / "google_token.json"
CLIENT_SECRET_PATH = ROOT / "google_client_secret.json"
CALENDAR_SCOPE = "https://www.googleapis.com/auth/calendar"


class CalendarFeatureError(RuntimeError):
    """A safe error suitable for showing to an end user."""


def _parse_day(value: str) -> date:
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CalendarFeatureError("날짜는 YYYY-MM-DD 형식으로 입력해주세요.") from exc


def _parse_datetime(day_value: str, time_value: str) -> datetime:
    try:
        parsed_time = time.fromisoformat(time_value)
    except ValueError as exc:
        raise CalendarFeatureError("시간은 HH:MM 형식으로 입력해주세요.") from exc
    return datetime.combine(_parse_day(day_value), parsed_time, tzinfo=SEOUL)


def _format_event(event: dict[str, Any]) -> str:
    start = event.get("start", {})
    raw = start.get("dateTime") or start.get("date") or ""
    try:
        when = datetime.fromisoformat(raw.replace("Z", "+00:00")).astimezone(SEOUL)
        prefix = when.strftime("%m/%d %H:%M")
    except ValueError:
        prefix = raw
    return f"- {prefix} · {event.get('summary') or '(제목 없음)'}"


class GoogleCalendarClient:
    """Thin official-client wrapper.  Credentials are shared with Workspace setup."""

    def __init__(self, token_path: Path = TOKEN_PATH) -> None:
        self.token_path = token_path

    def _service(self) -> Any:
        if not self.token_path.exists():
            raise CalendarFeatureError(
                "구글 캘린더가 아직 연결되지 않았습니다. /calendar connect로 연결 방법을 확인해주세요."
            )
        try:
            from google.auth.transport.requests import Request
            from google.oauth2.credentials import Credentials
            from googleapiclient.discovery import build
        except ImportError as exc:
            raise CalendarFeatureError("구글 캘린더 구성 요소가 준비되지 않았습니다.") from exc

        try:
            credentials = Credentials.from_authorized_user_file(str(self.token_path))
            scopes = set(credentials.scopes or [])
            if scopes and CALENDAR_SCOPE not in scopes:
                raise CalendarFeatureError("연결된 Google 권한에 캘린더 접근 권한이 없습니다. 다시 연결해주세요.")
            if credentials.expired and credentials.refresh_token:
                credentials.refresh(Request())
                self.token_path.write_text(credentials.to_json(), encoding="utf-8")
            if not credentials.valid:
                raise CalendarFeatureError("구글 캘린더 연결이 만료되었습니다. 다시 연결해주세요.")
            return build("calendar", "v3", credentials=credentials, cache_discovery=False)
        except CalendarFeatureError:
            raise
        except Exception as exc:
            raise CalendarFeatureError("구글 캘린더 인증을 확인하지 못했습니다. 다시 연결해주세요.") from exc

    def status(self) -> str:
        service = self._service()
        try:
            service.calendarList().list(maxResults=1).execute()
        except Exception as exc:
            raise CalendarFeatureError("구글 캘린더 연결을 확인하지 못했습니다. 다시 연결해주세요.") from exc
        return "✅ 구글 캘린더 연결이 정상입니다."

    def list_events(self, start: datetime, end: datetime) -> list[dict[str, Any]]:
        try:
            result = self._service().events().list(
                calendarId="primary",
                timeMin=start.isoformat(),
                timeMax=end.isoformat(),
                singleEvents=True,
                orderBy="startTime",
            ).execute()
            return list(result.get("items", []))
        except CalendarFeatureError:
            raise
        except Exception as exc:
            raise CalendarFeatureError("일정을 불러오지 못했습니다. 잠시 후 다시 시도해주세요.") from exc

    def has_conflict(self, start: datetime, end: datetime) -> bool:
        """Use Calendar's free/busy endpoint so a new event never silently overlaps."""
        try:
            result = self._service().freebusy().query(
                body={
                    "timeMin": start.isoformat(),
                    "timeMax": end.isoformat(),
                    "timeZone": "Asia/Seoul",
                    "items": [{"id": "primary"}],
                }
            ).execute()
            calendars = result.get("calendars", {})
            return bool(calendars.get("primary", {}).get("busy", []))
        except CalendarFeatureError:
            raise
        except Exception as exc:
            raise CalendarFeatureError("기존 일정과의 겹침을 확인하지 못했습니다. 새 일정을 등록하지 않았습니다.") from exc

    def create_event(
        self,
        summary: str,
        start: datetime,
        end: datetime,
        recurrence: list[str] | None = None,
        private_properties: dict[str, str] | None = None,
        all_day: bool = False,
        event_id: str | None = None,
    ) -> dict[str, Any]:
        try:
            if all_day:
                body: dict[str, Any] = {
                    "summary": summary,
                    "start": {"date": start.date().isoformat()},
                    "end": {"date": (end.date() + timedelta(days=1)).isoformat()},
                }
            else:
                body = {
                    "summary": summary,
                    "start": {"dateTime": start.isoformat(), "timeZone": "Asia/Seoul"},
                    "end": {"dateTime": end.isoformat(), "timeZone": "Asia/Seoul"},
                }
            if recurrence:
                body["recurrence"] = recurrence
            if private_properties:
                body["extendedProperties"] = {"private": private_properties}
            if event_id:
                body["id"] = event_id
            return self._service().events().insert(
                calendarId="primary",
                body=body,
            ).execute()
        except CalendarFeatureError:
            raise
        except Exception as exc:
            status = getattr(getattr(exc, "resp", None), "status", None)
            if event_id and status == 409:
                try:
                    return self._service().events().get(calendarId="primary", eventId=event_id).execute()
                except Exception:
                    pass
            raise CalendarFeatureError("일정을 등록하지 못했습니다. 잠시 후 다시 시도해주세요.") from exc

    def find_private_property(self, key: str, value: str) -> list[dict[str, Any]]:
        try:
            result = self._service().events().list(
                calendarId="primary",
                privateExtendedProperty=f"{key}={value}",
                singleEvents=False,
                showDeleted=False,
            ).execute()
            return list(result.get("items", []))
        except CalendarFeatureError:
            raise
        except Exception as exc:
            raise CalendarFeatureError("기존 교번근무 일정을 확인하지 못했습니다.") from exc

    def delete_event(self, event_id: str) -> None:
        try:
            self._service().events().delete(calendarId="primary", eventId=event_id).execute()
        except CalendarFeatureError:
            raise
        except Exception as exc:
            raise CalendarFeatureError("일정을 삭제하지 못했습니다. 일정 ID를 확인해주세요.") from exc

    def update_event(self, event_id: str, summary: str, start: datetime, end: datetime) -> dict[str, Any]:
        try:
            return self._service().events().patch(
                calendarId="primary",
                eventId=event_id,
                body={
                    "summary": summary,
                    "start": {"dateTime": start.isoformat(), "timeZone": "Asia/Seoul"},
                    "end": {"dateTime": end.isoformat(), "timeZone": "Asia/Seoul"},
                },
            ).execute()
        except CalendarFeatureError:
            raise
        except Exception as exc:
            raise CalendarFeatureError("일정을 수정하지 못했습니다. 일정 ID를 확인해주세요.") from exc


def usage_text() -> str:
    return (
        "📅 캘린더 사용법\n"
        "/calendar · 오늘 일정\n"
        "/calendar week · 이번 주 일정\n"
        "/calendar add 2026-11-16 14:00 60 운동\n"
        "/calendar update 일정ID 2026-11-16 15:00 60 운동\n"
        "/calendar repeat 2026-11-16 14:00 60 운동 weekly 10\n"
        "/calendar shift 2026-11-16 09:00 480 주간,주간,야간,비번,휴무,휴무 60\n"
        "/calendar delete 일정ID\n"
        "/calendar status · 연결 확인\n"
        "/calendar connect · 연결 준비 상태"
    )


def handle_calendar_command(
    raw_args: str,
    *,
    client_factory: Callable[[], GoogleCalendarClient] = GoogleCalendarClient,
    now: datetime | None = None,
) -> str:
    """Execute the compact slash-command grammar used by Telegram and gateway."""
    try:
        args = shlex.split(raw_args or "")
    except ValueError:
        return "명령의 따옴표를 확인해주세요.\n" + usage_text()
    command = (args[0].lower() if args else "today")
    current = (now or datetime.now(SEOUL)).astimezone(SEOUL)

    if command in {"help", "도움말"}:
        return usage_text()
    if command == "connect":
        if TOKEN_PATH.exists():
            return "연결 정보가 있습니다. /calendar status로 실제 연결을 확인해주세요."
        if CLIENT_SECRET_PATH.exists():
            return "OAuth 인증 파일이 준비되었습니다. 브라우저 동의 절차를 완료한 뒤 /calendar status로 확인하세요."
        return (
            "구글 캘린더 인증 파일이 없습니다. Google Cloud에서 Desktop OAuth 클라이언트 JSON을 만든 뒤 "
            "Hermes에 등록하면 캘린더 권한만 승인합니다."
        )

    client = client_factory()
    try:
        if command == "status":
            return client.status()
        if command in {"today", "오늘"}:
            start = datetime.combine(current.date(), time.min, tzinfo=SEOUL)
            end = start + timedelta(days=1)
            title = f"📅 오늘의 일정 · {start.strftime('%m월 %d일')}"
            events = client.list_events(start, end)
            return title + ("\n일정이 없습니다." if not events else "\n" + "\n".join(_format_event(item) for item in events))
        if command in {"week", "이번주"}:
            start_date = current.date() - timedelta(days=current.weekday())
            start = datetime.combine(start_date, time.min, tzinfo=SEOUL)
            end = start + timedelta(days=7)
            events = client.list_events(start, end)
            return "📅 이번 주 일정" + ("\n일정이 없습니다." if not events else "\n" + "\n".join(_format_event(item) for item in events))
        if command in {"add", "등록"}:
            if len(args) < 5:
                return "입력이 부족합니다.\n예: /calendar add 2026-11-16 14:00 60 운동"
            start = _parse_datetime(args[1], args[2])
            try:
                minutes = int(args[3])
            except ValueError as exc:
                raise CalendarFeatureError("시간은 분 단위의 숫자로 입력해주세요.") from exc
            if minutes <= 0 or minutes > 1440:
                raise CalendarFeatureError("일정 시간은 1분에서 1440분 사이여야 합니다.")
            summary = " ".join(args[4:]).strip()
            if not summary:
                raise CalendarFeatureError("일정 제목을 입력해주세요.")
            end = start + timedelta(minutes=minutes)
            if client.has_conflict(start, end):
                return "같은 시간에 기존 일정이 있어 새 일정을 등록하지 않았습니다. 시간을 바꿔 다시 입력해주세요."
            event = client.create_event(summary, start, end)
            return f"✅ 일정 등록 완료 · {summary}\n{start.strftime('%m/%d %H:%M')} · ID: {event.get('id', '확인 불가')}"
        if command in {"update", "수정"}:
            if len(args) < 6:
                return "입력이 부족합니다.\n예: /calendar update 일정ID 2026-11-16 14:00 60 운동"
            start = _parse_datetime(args[2], args[3])
            try:
                minutes = int(args[4])
            except ValueError as exc:
                raise CalendarFeatureError("시간은 분 단위의 숫자로 입력해주세요.") from exc
            if minutes <= 0 or minutes > 1440:
                raise CalendarFeatureError("일정 시간은 1분에서 1440분 사이여야 합니다.")
            summary = " ".join(args[5:]).strip()
            event = client.update_event(args[1], summary, start, start + timedelta(minutes=minutes))
            return f"✅ 일정 수정 완료 · {event.get('summary') or summary}"
        if command in {"repeat", "반복"}:
            if len(args) < 7:
                return "입력이 부족합니다.\n예: /calendar repeat 2026-11-16 14:00 60 운동 weekly 10"
            start = _parse_datetime(args[1], args[2])
            try:
                minutes, count = int(args[3]), int(args[-1])
            except ValueError as exc:
                raise CalendarFeatureError("시간과 반복 횟수는 숫자로 입력해주세요.") from exc
            frequency = args[-2].upper()
            if frequency not in {"DAILY", "WEEKLY", "MONTHLY", "YEARLY"}:
                raise CalendarFeatureError("반복 단위는 daily, weekly, monthly, yearly 중 하나입니다.")
            if minutes <= 0 or minutes > 1440 or count < 2 or count > 365:
                raise CalendarFeatureError("일정 시간은 1~1440분, 반복 횟수는 2~365회여야 합니다.")
            summary = " ".join(args[4:-2]).strip()
            if not summary:
                raise CalendarFeatureError("일정 제목을 입력해주세요.")
            event = client.create_event(
                summary, start, start + timedelta(minutes=minutes), [f"RRULE:FREQ={frequency};COUNT={count}"],
            )
            return f"✅ 반복 일정 등록 완료 · {summary} · {frequency.lower()} {count}회\nID: {event.get('id', '확인 불가')}"
        if command in {"shift", "교번"}:
            if len(args) != 6:
                return (
                    "입력이 부족합니다.\n"
                    "예: /calendar shift 2026-11-16 09:00 480 주간,주간,야간,비번,휴무,휴무 60"
                )
            start = _parse_datetime(args[1], args[2])
            try:
                minutes, count = int(args[3]), int(args[5])
            except ValueError as exc:
                raise CalendarFeatureError("근무 시간과 반복 횟수는 숫자로 입력해주세요.") from exc
            shifts = [item.strip() for item in args[4].split(",") if item.strip()]
            if len(shifts) < 2 or len(shifts) > 14 or minutes <= 0 or minutes > 1440 or count < 1 or count > 365:
                raise CalendarFeatureError("교번은 2~14일, 근무 시간은 1~1440분, 반복 횟수는 1~365회여야 합니다.")
            cycle_key = sha256(f"{start.isoformat()}|{minutes}|{'|'.join(shifts)}|{count}".encode()).hexdigest()[:20]
            existing = client.find_private_property("hermes_shift_cycle", cycle_key)
            if len(existing) >= len(shifts):
                return "이미 같은 교번근무 일정이 등록되어 있습니다. 중복 등록하지 않았습니다."
            work_labels = {"주간", "야간", "근무"}
            recurrence = [f"RRULE:FREQ=DAILY;INTERVAL={len(shifts)};COUNT={count}"]
            created = 0
            for offset, shift in enumerate(shifts):
                shift_start = start + timedelta(days=offset)
                is_work = shift in work_labels
                client.create_event(
                    shift,
                    shift_start,
                    shift_start + timedelta(minutes=minutes if is_work else 0),
                    recurrence,
                    {"hermes_shift_cycle": cycle_key},
                    all_day=not is_work,
                    event_id=f"hermes{cycle_key}{offset}",
                )
                created += 1
            recovered = f" · 누락 {len(shifts) - len(existing)}개 복구" if existing else ""
            return f"✅ 교번근무 등록 완료 · {len(shifts)}일 패턴 × {count}회 ({created}개 반복 일정){recovered}"
        if command in {"delete", "삭제"}:
            if len(args) != 2:
                return "삭제할 일정 ID를 입력해주세요.\n예: /calendar delete 일정ID"
            client.delete_event(args[1])
            return "✅ 일정이 삭제되었습니다."
    except CalendarFeatureError as exc:
        return str(exc)

    return usage_text()
