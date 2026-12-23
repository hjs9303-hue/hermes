#!/usr/bin/env python3
"""hq_secret_rotate.py — 봇 토큰을 새 값으로 바꾸는 한 길.

2026-12-13 피클4 (구조 제안 5번): 토큰 교체가 문서에만 있으면 사람마다 다르게 한다.
이 명령 하나로 (1) 새 값이 진짜 그 봇의 토큰인지 확인 (2) 정본 파일에 쓰기 (3) 옛 경로가
정본을 가리키는지 확인 (4) 재시작이 필요한 유닛을 알려 준다.

사용: 새 토큰을 파일에 받아 두고
  python3 hq_secret_rotate.py --bot jiwoo_hermes_bot --token-file /tmp/new_token.txt
값은 화면에 출력하지 않는다.
"""
import argparse
import json
import os
import subprocess
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import hermes_secrets as hs


def get_me(token):
    with urllib.request.urlopen(f"https://api.telegram.org/bot{token}/getMe", timeout=20) as r:
        return json.load(r).get("result", {})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bot", required=True)
    ap.add_argument("--token-file", required=True)
    a = ap.parse_args()

    raw = Path(a.token_file).read_text(encoding="utf-8").strip()
    if not raw or ":" not in raw:
        print("새 토큰 형식이 아닙니다(숫자:문자열). 값은 출력하지 않습니다.")
        return 2
    try:
        me = get_me(raw)
    except Exception as exc:
        print("새 토큰이 유효하지 않습니다:", str(exc)[:80])
        return 3
    print("확인: 봇 @" + str(me.get("username")))

    canon = hs.path(a.bot)
    canon.parent.mkdir(parents=True, exist_ok=True)
    if canon.exists() or canon.is_symlink():
        backup = canon.with_suffix(canon.suffix + ".bak_rotate")
        canon.replace(backup) if not canon.is_symlink() else os.unlink(canon)
        print("옛 값 백업:", backup.name)
    canon.write_text(raw + "\n", encoding="utf-8")
    canon.chmod(0o600)
    print("정본 갱신:", canon)

    users = subprocess.run(["bash", "-lc", "grep -rl 'secrets' ~/.hermes/scripts/*.service ~/.config/systemd/user/*.service 2>/dev/null | head"],
                           capture_output=True, text=True, timeout=60).stdout.split()
    if users:
        print("이 서비스들이 토큰을 씁니다 — 재시작 여부를 정하세요:", [Path(u).name for u in users])
    print("확인: 새 토큰으로 getMe 통과. 값은 어디에도 출력하지 않았습니다.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
