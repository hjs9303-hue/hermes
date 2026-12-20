#!/usr/bin/env python3
"""nas_check.py — NAS 읽기 전용 점검 결과를 모아 직전 결과와 비교한다.

기존 nas_engine.py 의 status / security / update 동사를 읽기만 해서
한 덩어리로 모으고, 지난 결과(~/.hermes/services/runtime/nas_last.json)와
비교해 달라진 것만 알린다. 달라진 것이 없으면 아무것도 보내지 않고
종료코드 0 으로 끝난다.

이 스크립트는 설정을 바꾸지 않는다. nas_engine.py 는 수정하지 않는다.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME") or "/home/fred9303/.hermes")
SCRIPTS_DIR = HERMES_HOME / "scripts"
RUNTIME_DIR = HERMES_HOME / "services" / "runtime"
ENGINE = SCRIPTS_DIR / "nas_engine.py"
STATE_PATH = RUNTIME_DIR / "nas_last.json"
CHANGE_LOG = RUNTIME_DIR / "nas_changes.log"

VERBS = ("status", "security", "update")

# 실행 때마다 값이 달라지는 필드: 비교에서 제외한다.
VOLATILE_KEYS = {"uptime", "checked_at", "timestamp", "generated_at"}

VERB_TIMEOUT = 120
MAX_ALERT_CHANGES = 10
MISSING = "__missing__"

# 볼륨 사용률은 이 정도 차이가 나야 알림으로 본다. 0.1%포인트 변동은
# 정상 범위이고, 매번 알림이 오면 사람이 읽지 않게 된다.
VOLUME_PCT_THRESHOLD = 2.0
# 이 선을 처음 넘는 순간은 차이와 무관하게 알린다.
VOLUME_WARN_PERCENT = 85.0

# 사람이 읽기 좋은 이름. 모르는 항목도 사람이 읽을 이름으로 바꾼다.
LABELS = {
    "status.model": "NAS 모델",
    "status.dsm": "DSM 버전",
    "status.volumes.볼륨 1.used_pct": "볼륨 1 사용량",
    "security.firewall": "방화벽",
    "security.autoblock": "자동 차단",
    "security.firewall_profile": "방화벽 프로필",
    "security.firewall_rules": "방화벽 규칙 수",
    "security.autoblock_attempts": "자동 차단 시도 횟수",
    "security.autoblock_window_minutes": "자동 차단 시간창(분)",
    "security.autoblock_ban_days": "자동 차단 기간(일)",
    "security.two_factor": "2단계 인증",
    "update.available": "새 DSM 제공",
    "update.latest": "최신 DSM",
    "update.current": "설치된 DSM",
    "status.read_error": "상태 조회 실패",
    "security.read_error": "보안 조회 실패",
    "update.read_error": "업데이트 조회 실패",
    "status.ok": "상태 점검 성공",
    "security.ok": "보안 점검 성공",
    "update.ok": "업데이트 점검 성공",
    "security.two_factor_detail": "2단계 인증 세부 상태",
}


def run_verb(verb: str) -> dict:
    """nas_engine.py 의 읽기 전용 동사 하나를 실행해 JSON 으로 받는다."""
    try:
        proc = subprocess.run(
            [sys.executable, str(ENGINE), verb],
            capture_output=True,
            text=True,
            timeout=VERB_TIMEOUT,
            cwd=str(HERMES_HOME),
        )
    except subprocess.TimeoutExpired:
        return {"ok": False, "why": f"nas_engine.py {verb} 응답 시간 초과({VERB_TIMEOUT}초)"}
    except OSError as exc:
        return {"ok": False, "why": f"nas_engine.py {verb} 실행 실패: {exc}"}

    if proc.returncode != 0:
        lines = [line for line in (proc.stderr or proc.stdout or "").splitlines() if line.strip()]
        tail = lines[-1][:300] if lines else "출력 없음"
        return {
            "ok": False,
            "why": f"nas_engine.py {verb} 실패(종료코드 {proc.returncode}): {tail}",
        }

    lines = [line for line in (proc.stdout or "").splitlines() if line.strip()]
    if not lines:
        return {"ok": False, "why": f"nas_engine.py {verb} 출력이 비어 있음"}
    try:
        data = json.loads(lines[-1])
    except json.JSONDecodeError:
        return {"ok": False, "why": f"nas_engine.py {verb} 응답을 JSON으로 읽지 못함: {lines[-1][:200]}"}
    return data if isinstance(data, dict) else {"ok": False, "why": "예상치 못한 응답 형식"}


def collect(previous_result: dict | None = None) -> dict:
    """세 동사를 한 번에 읽어 한 덩어리로 모은다. 각 동사 실패도 결과에 남긴다.

    읽기 실패 시에는 직전 값을 그대로 남기고 read_error 만 덧붙인다.
    읽지 못한 값을 전부 사라진 것으로 바꾸면 일시적인 지연에도 알림이
    쏟아지기 때문이다. 값이 실제로 바뀐 것인지 못 읽은 것인지는 구분한다.
    """
    result = {}
    for verb in VERBS:
        data = run_verb(verb)
        previous = (previous_result or {}).get(verb)
        if not data.get("ok") and isinstance(previous, dict) and previous.get("ok"):
            merged = dict(previous)
            merged["read_error"] = data.get("why") or "읽기 실패"
            data = merged
        if isinstance(data, dict):
            # 실행마다 달라지는 시각/가동시간은 비교 대상에서 뺀다.
            data = {k: v for k, v in data.items() if k not in VOLATILE_KEYS}
        result[verb] = data
    return result


def _flatten(value, prefix: str = "", out: dict | None = None) -> dict:
    """중첩 구조를 '경로=값' 형태로 편다.

    같은 이름의 항목(볼륨, 백업 작업, 패키지)은 이름으로 구분해서
    목록 순서가 바뀌어도 변경으로 잡히지 않게 한다. 항목 자신을 가리키는
    이름 필드는 경로에 이미 들어 있으므로 값 비교에서 뺀다.
    """
    if out is None:
        out = {}
    if isinstance(value, dict):
        for key in sorted(value, key=str):
            if key == "uptime":
                # 가동 시간은 실행마다 달라지므로 어디서 나와도 비교하지 않는다.
                continue
            child = f"{prefix}{key}."
            _flatten(value[key], child, out)
    elif isinstance(value, list):
        if value and all(isinstance(item, dict) for item in value):
            id_key = next(
                (key for key in ("name", "target") if all(key in item for item in value)),
                None,
            )
            if id_key:
                for item in value:
                    ident = str(item.get(id_key) or "?")
                    child = f"{prefix}{ident}." if prefix else ident
                    # 이름 필드는 경로의 일부이므로 값 비교에서 뺀다.
                    cleaned = {k: v for k, v in item.items() if k != id_key}
                    _flatten(cleaned, child, out)
                return out
        out[prefix.rstrip(".") or "value"] = json.dumps(
            value, ensure_ascii=False, sort_keys=True
        )
    else:
        out[prefix.rstrip(".") or "value"] = value
    return out


def format_value(value) -> str:
    if value is True:
        return "켜짐"
    if value is False:
        return "꺼짐"
    if value is None:
        return "없음"
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


SECTION_LABELS = {
    "status": "상태",
    "security": "보안",
    "update": "업데이트",
}

FIELD_LABELS = {
    "used_pct": "사용량",
    "current": "현재",
    "latest": "최신",
    "available": "사용 가능",
    "model": "모델",
    "dsm": "DSM 버전",
    "state": "상태",
    "detail": "세부 상태",
    "rules": "규칙 수",
    "attempts": "시도 횟수",
    "window_minutes": "시간창(분)",
    "ban_days": "기간(일)",
}


def _as_number(value):
    """숫자로 쓸 수 있는 값만 float 로 바꾼다. 아니면 None."""
    if isinstance(value, bool):
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _volume_values(result):
    """볼륨 이름별 사용률 값을 모은다. 값이 없으면 MISSING 으로 남긴다."""
    if not isinstance(result, dict):
        return {}
    status = result.get("status")
    if not isinstance(status, dict):
        return {}
    volumes = status.get("volumes")
    if not isinstance(volumes, list):
        return {}
    values = {}
    for item in volumes:
        if not isinstance(item, dict):
            continue
        name = item.get("name")
        if not name:
            continue
        values[str(name)] = item.get("used_pct", MISSING)
    return values


def volume_names_above_85(result, threshold=VOLUME_WARN_PERCENT):
    """85% 이상인 볼륨 이름 목록을 이름순으로 돌려준다."""
    names = []
    for name, value in _volume_values(result).items():
        number = _as_number(value)
        if number is not None and number >= threshold:
            names.append(name)
    return sorted(names)


def _value_text(value, side):
    if value == MISSING:
        return "이전 값 없음" if side == "before" else "새 값 없음"
    return format_value(value)


def _label_for(key: str) -> str:
    if key in LABELS:
        return LABELS[key]

    # 항목 이름에 점이 들어갈 수 있으므로 마지막 점 기준으로 나눈다.
    if key.startswith("update.packages."):
        name, sep, field = key[len("update.packages."):].rpartition(".")
        if sep:
            field_label = {"current": "현재 버전", "latest": "최신 버전"}.get(field)
            if field_label:
                return f"패키지 {name} {field_label}"
            return f"패키지 {name} 항목"
    if key.startswith("status.volumes."):
        name, sep, field = key[len("status.volumes."):].rpartition(".")
        if sep:
            if field == "used_pct":
                return f"{name} 사용량"
            return f"{name} 항목"

    # 모르는 키도 내부 경로 대신 사람이 읽을 이름으로 바꾼다.
    parts = key.split(".")
    section = SECTION_LABELS.get(parts[0], "점검")
    if len(parts) == 1:
        return section
    field_label = FIELD_LABELS.get(parts[-1])
    if field_label:
        return f"{section} {field_label}"
    return f"{section} 기타 항목"


def diff_changes(
    previous: dict,
    current: dict,
    previous_above_85=None,
) -> list[tuple[str, str, str]]:
    """(무엇이, 이전값, 새값) 목록만 돌려준다.

    볼륨 사용률은 2.0%포인트 이상 차이만 변경으로 본다. 85%를 처음 넘는
    볼륨은 차이가 작아도 별도 항목으로 알려, 처음 넘은 순간을 놓치지
    않는다. previous_above_85 는 지난 상태에 저장된 목록이며, 없으면 지난
    결과에서 다시 계산한다.
    """
    old_flat = _flatten(previous)
    new_flat = _flatten(current)

    # 볼륨 사용률은 아래에서 따로 다루므로 일반 비교에서는 빼 둔다.
    volume_keys = {
        key
        for key in set(old_flat) | set(new_flat)
        if key.startswith("status.volumes.") and key.endswith(".used_pct")
    }

    entries: dict[str, tuple[str, str, str]] = {}
    for key in sorted((set(old_flat) | set(new_flat)) - volume_keys):
        before = old_flat.get(key, MISSING)
        after = new_flat.get(key, MISSING)
        if before == after:
            continue
        entries[key] = (
            _label_for(key),
            _value_text(before, "before"),
            _value_text(after, "after"),
        )

    old_volumes = _volume_values(previous)
    new_volumes = _volume_values(current)
    for name in sorted(set(old_volumes) | set(new_volumes)):
        key = f"status.volumes.{name}.used_pct"
        before = old_volumes.get(name, MISSING)
        after = new_volumes.get(name, MISSING)
        if before == after:
            continue
        before_number = _as_number(before)
        after_number = _as_number(after)
        if (
            before_number is not None
            and after_number is not None
            and abs(after_number - before_number) < VOLUME_PCT_THRESHOLD
        ):
            continue
        entries[key] = (
            f"{name} 사용량",
            _value_text(before, "before"),
            _value_text(after, "after"),
        )

    if previous_above_85 is None:
        previous_above_85 = set(volume_names_above_85(previous))
    else:
        previous_above_85 = {str(name) for name in previous_above_85}
    current_above_85 = set(volume_names_above_85(current))
    for name in sorted(current_above_85 - previous_above_85):
        key = f"status.volumes.{name}.used_pct"
        before = old_volumes.get(name, MISSING)
        after = new_volumes.get(name, MISSING)
        label = f"{name} 사용량 85% 초과"
        if key in entries:
            # 이미 2%포인트 이상 차이로 함께 알려졌다. 값만 유지하고
            # 실제로 85%를 넘은 경우에만 라벨을 바꿔 사실을 드러낸다.
            before_number = _as_number(before)
            after_number = _as_number(after)
            if (
                before_number is not None
                and after_number is not None
                and before_number < VOLUME_WARN_PERCENT
                and after_number >= VOLUME_WARN_PERCENT
            ):
                _, before_text, after_text = entries[key]
                entries[key] = (label, before_text, after_text)
            continue
        entries[key] = (
            label,
            _value_text(before, "before"),
            _value_text(after, "after"),
        )

    return [entries[key] for key in sorted(entries)]


def build_alert(now: datetime, changes: list[tuple[str, str, str]]) -> str:
    lines = [f"[NAS 점검 변경] {now:%Y-%m-%d %H:%M:%S %Z}"]
    for label, before, after in changes[:MAX_ALERT_CHANGES]:
        lines.append(f"- {label}: {before} → {after}")
    if len(changes) > MAX_ALERT_CHANGES:
        lines.append(f"- 외 {len(changes) - MAX_ALERT_CHANGES}건")
    lines.append("")
    lines.append("읽기 전용 점검 결과 비교입니다.")
    return "\n".join(lines)


def append_change_log(now: datetime, changes: list[tuple[str, str, str]]) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    with CHANGE_LOG.open("a", encoding="utf-8") as handle:
        for label, before, after in changes:
            handle.write(f"{now.isoformat(timespec='seconds')} | {label} | {before} → {after}\n")


def send_alert(text: str) -> None:
    """기존 telegram_sender.send_message 를 그대로 쓴다. 토큰/chat id 는 만들지 않는다."""
    # telegram_sender 가 scripts.send_telegram_alert 를 import 하므로 경로를 붙인다.
    sys.path.insert(0, str(HERMES_HOME))
    sys.path.insert(0, str(SCRIPTS_DIR))
    import telegram_sender  # noqa: PLC0415

    telegram_sender.send_message(text)


def load_previous() -> dict | None:
    try:
        raw = STATE_PATH.read_text(encoding="utf-8")
    except FileNotFoundError:
        return None
    except OSError as exc:
        print(f"경고: 지난 결과를 읽지 못했습니다({exc}). 기준선으로 새로 저장합니다.", file=sys.stderr)
        return None
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print("경고: 지난 결과 파일이 깨져 있습니다. 기준선으로 새로 저장합니다.", file=sys.stderr)
        return None
    if not isinstance(data, dict):
        return None
    return data


def save_state(current: dict, now: datetime, volumes_above_85=None) -> None:
    RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
    if volumes_above_85 is None:
        volumes_above_85 = volume_names_above_85(current)
    payload = {
        "version": 1,
        "saved_at": now.isoformat(timespec="seconds"),
        "result": current,
        "volumes_above_85": list(volumes_above_85),
    }
    tmp = STATE_PATH.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True), encoding="utf-8")
    os.replace(tmp, STATE_PATH)


def main() -> int:
    # 261215-53: 부하 10 이상이면 NAS 스캔 신규 시작 연기 (실행 중인 것은 건드리지 않음)
    if os.environ.get("HERMES_IGNORE_LOAD") != "1":
        try:
            if str(SCRIPTS_DIR) not in sys.path:
                sys.path.insert(0, str(SCRIPTS_DIR))
            from server_lock_guard import should_defer_heavy_job
            defer, l1 = should_defer_heavy_job("nas_check")
            if defer:
                print(f"DEFER nas_check: load1={l1} >= 10.0 (신규 시작 연기)")
                return 0
        except Exception:
            pass

    now = datetime.now().astimezone()
    previous = load_previous()
    previous_result = previous.get("result") if previous else None
    current = collect(previous_result)

    if previous is None:
        save_state(current, now)
        print(f"기준선 저장: {STATE_PATH} (첫 실행이라 비교 대상이 없어 알리지 않습니다)")
        for verb in VERBS:
            data = current.get(verb) or {}
            if data.get("ok"):
                print(f"  {verb}: 정상")
            else:
                print(f"  {verb}: 실패 - {data.get('why')}")
        return 0

    stored_above = previous.get("volumes_above_85") if previous else None
    if not isinstance(stored_above, list):
        stored_above = None
    changes = diff_changes(previous_result or {}, current, stored_above)
    if not changes:
        print(f"변경 없음 ({now:%Y-%m-%d %H:%M:%S %Z})")
        # 상태 파일에 85% 초과 목록이 없으면 한 번만 채워 둔다.
        if previous and not isinstance(previous.get("volumes_above_85"), list):
            save_state(current, now, volume_names_above_85(current))
        return 0

    text = build_alert(now, changes)
    try:
        send_alert(text)
    except Exception as exc:
        # 조용히 삼키지 않는다. 상태는 갱신하지 않아 다음 실행에서 다시 알린다.
        RUNTIME_DIR.mkdir(parents=True, exist_ok=True)
        with CHANGE_LOG.open("a", encoding="utf-8") as handle:
            handle.write(
                f"{now.isoformat(timespec='seconds')} | 알림 발송 실패: {exc} | "
                f"변경 {len(changes)}건, 상태 미갱신(다음 실행 재시도)\n"
            )
        print(f"알림 발송 실패: {exc}", file=sys.stderr)
        print("변경 내용은 상태 파일에 반영하지 않아 다음 실행에서 다시 알립니다.", file=sys.stderr)
        return 1

    append_change_log(now, changes)
    try:
        save_state(current, now, volume_names_above_85(current))
    except OSError as exc:
        print(f"경고: 상태 저장 실패: {exc}", file=sys.stderr)
        return 1

    print(f"변경 {len(changes)}건 알림 발송 완료 ({now:%Y-%m-%d %H:%M:%S %Z})")
    for label, before, after in changes[:MAX_ALERT_CHANGES]:
        print(f"  - {label}: {before} → {after}")
    if len(changes) > MAX_ALERT_CHANGES:
        print(f"  - 외 {len(changes) - MAX_ALERT_CHANGES}건")
    return 0


if __name__ == "__main__":
    sys.exit(main())