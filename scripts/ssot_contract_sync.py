#!/usr/bin/env python3
"""CORE.md 해시 드리프트 자동 동기화 (2026-12-23 keyring).

CORE.md 를 편집한 쪽이 paths_contract.json 의 integrity.core_md_sha256 을
같이 갱신하지 않아 모든 done 이 GATE1(SINGLE_SOURCE_35_V1) 에서 막히는 일이
반복돼, 편집 뒤 한 번 돌리면 해시를 실제 값으로 맞춰 주는 도구.

사용: python3 ssot_contract_sync.py [--apply] [--quiet]
  기본은 dry-run. --apply 일 때만 계약 파일을 쓴다. 백업 .bak_ssotsync_<ts> 생성.
종료코드: 0=이미 일치/동기화됨, 1=드리프트 발견(dry-run), 2=오류
"""
import hashlib, json, os, shutil, sys, time
from pathlib import Path

ROOT = Path(os.environ.get("HERMES_ROOT", str(Path.home() / ".hermes")))
CORE = ROOT / "CORE.md"
CONTRACT = ROOT / "state" / "paths_contract.json"


def sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main() -> int:
    apply = "--apply" in sys.argv
    quiet = "--quiet" in sys.argv
    if not CORE.exists() or not CONTRACT.exists():
        print(f"[오류] 파일 없음: CORE={CORE.exists()} CONTRACT={CONTRACT.exists()}")
        return 2
    c = json.loads(CONTRACT.read_text(encoding="utf-8"))
    actual = sha(CORE)
    actual_bytes = CORE.stat().st_size
    expected = str((c.get("integrity") or {}).get("core_md_sha256", ""))
    if actual == expected and c.get("core_md_sha256") == actual[:12] and c.get("core_md_bytes") == actual_bytes:
        if not quiet:
            print(f"[일치] core_md_sha256={actual[:12]}")
        return 0
    print(f"[드리프트] expected={expected[:12]} actual={actual[:12]}")
    if not apply:
        print("  → --apply 로 계약 해시를 실제 값으로 맞출 수 있음")
        return 1
    bak = CONTRACT.with_name(CONTRACT.name + f".bak_ssotsync_{time.strftime('%Y%m%d_%H%M%S')}")
    shutil.copy2(CONTRACT, bak)
    c.setdefault("integrity", {})["core_md_sha256"] = actual
    c["core_md_sha256"] = actual[:12]
    c["core_md_bytes"] = actual_bytes
    c["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    CONTRACT.write_text(json.dumps(c, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[동기화] core_md_sha256={actual[:12]} 백업={bak.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
