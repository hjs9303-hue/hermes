#!/usr/bin/env python3
"""gcp_api_smoke.py — GCP Gemini·Drive 최소 스모크 테스트 (읽기 전용).

- Gemini: generateContent 최소 1회(maxOutputTokens=8)로 HTTP 200 확인
- Drive : OAuth/서비스계정 자격 존재 여부 확인. 자격이 없으면 SKIP(미검증)으로
          보고하고 실패로 처리하지 않는다.
- API 키 값은 절대 출력하지 않는다(존재 여부·길이만).

사용:
    python3 gcp_api_smoke.py            # 사람이 읽는 요약
    python3 gcp_api_smoke.py --json     # 기계용 JSON
종료코드: 0 = Gemini 통과(Drive 통과 또는 SKIP), 1 = Gemini 실패
"""
from __future__ import annotations

import json
import os
import pathlib
import sys
import urllib.error
import urllib.request

ENV_PATH = pathlib.Path.home() / ".hermes/.env"
GEMINI_MODEL = "gemini-2.5-flash"
DRIVE_CRED_CANDIDATES = [
    pathlib.Path.home() / ".hermes/google_token.json",
    pathlib.Path.home() / ".hermes/resources/secrets/google_token.json",
    pathlib.Path.home() / ".config/gcloud/application_default_credentials.json",
]


def load_env() -> dict[str, str]:
    out: dict[str, str] = {}
    if not ENV_PATH.exists():
        return out
    for line in ENV_PATH.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        out[k.strip()] = v.strip().strip('"').strip("'")
    return out


def smoke_gemini(env: dict[str, str]) -> dict:
    key = os.environ.get("GEMINI_API_KEY") or env.get("GEMINI_API_KEY", "")
    if not key:
        return {"ok": False, "reason": "GEMINI_API_KEY 없음", "key_present": False}
    url = (
        "https://generativelanguage.googleapis.com/v1beta/models/"
        f"{GEMINI_MODEL}:generateContent?key={key}"
    )
    body = json.dumps(
        {
            "contents": [{"parts": [{"text": "Reply with exactly: OK"}]}],
            "generationConfig": {"maxOutputTokens": 8},
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        url, data=body, headers={"Content-Type": "application/json"}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=40) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        text = ""
        try:
            text = data["candidates"][0]["content"]["parts"][0]["text"].strip()
        except Exception:
            pass
        return {
            "ok": True,
            "http": resp.status,
            "model": GEMINI_MODEL,
            "reply": text,
            "usage": data.get("usageMetadata", {}),
            "key_present": True,
            "key_len": len(key),
        }
    except urllib.error.HTTPError as e:
        detail = e.read()[:200].decode("utf-8", "replace")
        return {"ok": False, "http": e.code, "reason": detail, "key_present": True}
    except Exception as e:  # network / timeout
        return {"ok": False, "reason": f"{type(e).__name__}: {e}", "key_present": True}


def smoke_drive(env: dict[str, str]) -> dict:
    found = [str(p) for p in DRIVE_CRED_CANDIDATES if p.exists()]
    folders = {
        "GDRIVE_GEMINI_INBOX_FOLDER_ID": bool(env.get("GDRIVE_GEMINI_INBOX_FOLDER_ID")),
        "GDRIVE_QA_FOLDER_ID": bool(env.get("GDRIVE_QA_FOLDER_ID")),
    }
    if not found:
        return {
            "status": "SKIP",
            "reason": "OAuth 자격(google_token.json 등) 없음 — Drive API 호출 미검증",
            "folder_ids_configured": folders,
        }
    return {
        "status": "CRED_FOUND",
        "cred_paths": found,
        "reason": "자격 파일 존재. 실제 호출 검증은 이 스크립트 범위 밖(토큰 스코프 확인 필요)",
        "folder_ids_configured": folders,
    }


def main() -> int:
    env = load_env()
    gem = smoke_gemini(env)
    drv = smoke_drive(env)
    result = {
        "gemini": gem,
        "drive": drv,
        "project_id_present": bool(env.get("GCP_PROJECT_ID")),
        "env_path": str(ENV_PATH),
        "env_mode": oct(ENV_PATH.stat().st_mode & 0o777) if ENV_PATH.exists() else None,
    }
    if "--json" in sys.argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        g = gem
        print(f"Gemini : {'PASS' if g.get('ok') else 'FAIL'}"
              f" (http={g.get('http')}, model={g.get('model')}, "
              f"key_present={g.get('key_present')}, key_len={g.get('key_len', 0)})")
        if g.get("ok"):
            print(f"         reply={g.get('reply')!r} usage={g.get('usage')}")
        else:
            print(f"         reason={g.get('reason')}")
        print(f"Drive  : {drv.get('status')} — {drv.get('reason')}")
        print(f"         folder_ids={drv.get('folder_ids_configured')}")
        print(f".env   : {result['env_path']} mode={result['env_mode']}"
              f" (project_id_present={result['project_id_present']})")
    return 0 if gem.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
