#!/usr/bin/env python3
"""model_health_watch.py - 업스트림 모델 생존 감시 + 프록시 선제 격리.

왜 만들었나 (2026-12-13):
  error_sentinel 은 systemd failed unit 과 errors.log 만 본다. 모델이 업스트림에서
  DEGRADED(HTTP 400)로 꺼져도 서비스는 active 라 아무 경고가 없었다. 그 결과
  bolt-e4b 가 12-11 8,638건 / 12-12 981 / 12-13 617번 400 을 맞으며 조용히
  폴백만 돌았다.

하는 일:
  1) 설정에 등재된 nvidia 모델을 업스트림에 직접 찔러 본다(max_tokens=8).
  2) DEGRADED / 400 / not found 면 llm_proxy_health.json 에 30분 격리를 미리 써서
     프록시가 그 모델을 첫 후보로 붙잡지 않게 한다.
  3) 상태가 바뀔 때만 텔레그램으로 알린다(같은 내용 반복 금지).
  4) 결과를 runtime/reports/model_health_watch_latest.json 에 남긴다.

키 값은 읽기만 하고 출력하지 않는다.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
STATE = HOME / "runtime" / "state" / "model_health_watch_state.json"
HEALTH = HOME / "runtime" / "state" / "llm_proxy_health.json"
REPORT = HOME / "runtime" / "reports" / "model_health_watch_latest.json"
ALERT = HOME / "scripts" / "send_telegram_alert.py"
ENV = HOME / ".env"
UPSTREAM = "https://integrate.api.nvidia.com/v1/chat/completions"
QUARANTINE_SEC = 1800

# 감시할 모델: 설정 파일에 적힌 것 + 항상 보는 핵심 후보
# 2026-12-13: 업스트림에서 내려간 모델(bolt-e4b·step-5-preview)은 ALWAYS 에서도 뺐다.
# 여기 남겨 두면 매 실행마다 '죽은 모델'로 다시 격리 기록을 써서 진짜 장애가 묻힌다.
ALWAYS = [
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    "nvidia/nemotron-3-ultra-550b-a55b",
    "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "z-ai/glm-5.3-flash",
]


def load_keys() -> list[str]:
    keys: list[str] = []
    try:
        for line in ENV.read_text(errors="replace").splitlines():
            if line.startswith("HERMES_NVIDIA_KEYS="):
                keys += [k.strip() for k in line.split("=", 1)[1].split(",") if k.strip()]
            elif line.startswith("NVIDIA_API_KEY="):
                v = line.split("=", 1)[1].strip().strip('"').strip("'")
                if v and v not in keys:
                    keys.append(v)
    except OSError:
        pass
    return keys


def excluded_models() -> set[str]:
    """routing_preference.yaml 의 excluded_models — 이미 뺀 모델은 감시 대상이 아니다."""
    out: set[str] = set()
    p = HOME / "config" / "routing_preference.yaml"
    try:
        text = p.read_text(errors="replace")
    except OSError:
        return out
    in_block = False
    for line in text.splitlines():
        st = line.strip()
        if st == "excluded_models:":
            in_block = True
            continue
        if in_block:
            if st.startswith("- "):
                out.add(st[2:].strip().strip("'\""))
            elif st and not st.startswith("-"):
                in_block = False
    return out


def configured_models() -> list[str]:
    out: list[str] = []
    for rel in ("config.yaml", "config/providers.yaml"):
        p = HOME / rel
        try:
            text = p.read_text(errors="replace")
        except OSError:
            continue
        for line in text.splitlines():
            s = line.strip().lstrip("- ").strip()
            if s.startswith(("nvidia/", "z-ai/", "moonshotai/", "stepfun-ai/")) and ":" not in s:
                out.append(s)
    return out


def probe(model: str, key: str) -> tuple[str, float, str]:
    body = json.dumps({"model": model, "messages": [{"role": "user", "content": "ping"}],
                       "max_tokens": 8}).encode()
    req = urllib.request.Request(UPSTREAM, data=body, method="POST",
                                 headers={"Authorization": "Bearer " + key,
                                          "Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=25) as r:
            data = json.loads(r.read())
            ok = bool(data.get("choices"))
            return ("ok" if ok else "empty"), time.time() - t0, ""
    except urllib.error.HTTPError as e:
        txt = e.read()[:200].decode("utf-8", "replace")
        low = txt.lower()
        if "degraded" in low:
            return "degraded", time.time() - t0, "DEGRADED function"
        # 404/410 은 모델이 목록에서 사라진 것(Gone)이다. 일시 장애가 아니다.
        if e.code in (404, 410) or "not found" in low or "invalid model" in low or "gone" in low:
            return "missing", time.time() - t0, f"HTTP {e.code} 모델 없음"
        return "error", time.time() - t0, f"HTTP {e.code}"
    except Exception as e:  # noqa: BLE001
        return "error", time.time() - t0, type(e).__name__


def pre_quarantine(models: list[str]) -> None:
    """죽은 모델을 프록시 상태 파일에 미리 격리해 첫 후보로 쓰이지 않게 한다."""
    if not models:
        return
    try:
        data = json.loads(HEALTH.read_text(encoding="utf-8")) if HEALTH.exists() else {"models": {}}
    except (OSError, json.JSONDecodeError):
        data = {"models": {}}
    entries = data.setdefault("models", {})
    now = time.time()
    changed = False
    for m in models:
        k = f"nvidia::{m}"
        cur = entries.get(k) or {}
        until = float(cur.get("cooldown_until", 0) or 0)
        if until < now + QUARANTINE_SEC - 60:
            entries[k] = {"provider": "nvidia", "model": m,
                          "cooldown_until": now + QUARANTINE_SEC,
                          "failures": int(cur.get("failures", 1) or 1),
                          "last_error": "model_health_watch: 업스트림 응답 없음",
                          "updated_at": now}
            changed = True
    if changed:
        HEALTH.parent.mkdir(parents=True, exist_ok=True)
        tmp = HEALTH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, sort_keys=True), encoding="utf-8")
        os.replace(tmp, HEALTH)


def load_state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, sort_keys=True), encoding="utf-8")


def alert(msg: str) -> None:
    try:
        subprocess.run(["/usr/bin/python3", str(ALERT), msg], capture_output=True, timeout=40)
    except Exception:  # noqa: BLE001
        pass


def main() -> int:
    keys = load_keys()
    if not keys:
        print("no keys")
        return 0
    key = keys[0]
    skip = excluded_models()
    models = [m for m in dict.fromkeys(ALWAYS + configured_models()) if m not in skip]
    results = {}
    dead = []
    for m in models:
        status, secs, note = probe(m, key)
        results[m] = {"status": status, "seconds": round(secs, 1), "note": note}
        if status in ("degraded", "missing"):
            dead.append(m)
        print(f"{m} {status} {secs:.1f}s {note}")

    pre_quarantine(dead)

    prev = load_state()
    prev_dead = set(prev.get("dead") or [])
    now_dead = set(dead)
    newly = sorted(now_dead - prev_dead)
    recovered = sorted(prev_dead - now_dead)

    lines = []
    if newly:
        lines.append("모델 장애 감지: " + ", ".join(newly))
        lines.append("30분 격리하고 다음 후보로 넘겼습니다.")
    if recovered:
        lines.append("모델 복구: " + ", ".join(recovered))
    if lines:
        alert("[헤르메스 모델 감시]\n" + "\n".join(lines))

    save_state({"dead": sorted(now_dead), "checked_at": time.time()})
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text(json.dumps({"checked_at": time.time(), "dead": sorted(now_dead),
                                  "results": results}, ensure_ascii=False, indent=1),
                      encoding="utf-8")
    return 0


if __name__ == "__main__":
    # 261220-364: 도움말/오타 인자에도 모델 점검·격리가 돌지 않게 (호출처는 무인자)
    _args = sys.argv[1:]
    _usage = "사용법: model_health_watch.py  (무인자만 모델 건강 감시 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); raise SystemExit(0)
    if _args:
        print(_usage, file=sys.stderr); raise SystemExit(2)
    sys.exit(main())
