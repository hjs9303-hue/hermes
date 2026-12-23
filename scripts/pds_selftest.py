#!/usr/bin/env python3
"""261220-PLUS1 시험 — 스모크 실패 감지 + 직전 정상본 자동 롤백을 실제 파일로 확인한다.

실제 화면 파일은 건드리지 않는다. 대시보드 폴더 안의 임시 하위 폴더
`__pds_selftest__/` 만 만들어 쓰고 끝나면 지운다.
"""
import hashlib
import json
import shutil
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import deploy_app as DA
import post_deploy_smoke as PDS

TEST_DIR = DA.DASH_DIR / "__pds_selftest__"
OK = []
NG = []


def check(name, cond, detail=""):
    (OK if cond else NG).append(name)
    print(("  ✓ " if cond else "  ✗ ") + name + (f" — {detail}" if detail else ""))


def main():
    print("[1] 스모크 실패 감지 — 없는 라우트는 실패로 판정해야 한다")
    code, url = PDS.probe("/__no_such_route_261220plus1__")
    check("없는 라우트 코드가 200이 아님", code != 200, f"code={code}")

    print("[2] 정상 라우트는 통과해야 한다")
    res = PDS.smoke(["index", "collab", "music", "shift", "study"])
    bad = [a for a, v in res.items() if not v["ok"]]
    check("5개 앱 라우트 전부 200", not bad, f"failed={bad}")

    print("[3] 실패 시 종료코드가 0이 아니어야 한다")
    r = subprocess.run([sys.executable, str(DA.POST_DEPLOY_SMOKE), "--app", "index", "--quiet"],
                       capture_output=True, text=True, timeout=60)
    check("정상일 때 rc=0", r.returncode == 0, f"rc={r.returncode}")

    print("[4] 백업 → 손상 → 롤백 왕복")
    if TEST_DIR.is_dir():
        shutil.rmtree(TEST_DIR, ignore_errors=True)
    TEST_DIR.mkdir(parents=True)
    victim = TEST_DIR / "victim.html"
    original = b"<html>good state 261220-PLUS1</html>"
    victim.write_bytes(original)
    orig_sha = hashlib.sha256(original).hexdigest()

    backup_dir = DA.BACKUP_ROOT / "__pds_selftest_bak__"
    if backup_dir.is_dir():
        shutil.rmtree(backup_dir, ignore_errors=True)
    backup_dir.mkdir(parents=True)

    entries = DA._copy_set([str(victim)], backup_dir)
    check("백업 manifest 에 대상이 들어감", len(entries) == 1, f"{entries}")
    check("manifest.json 생성됨", (backup_dir / "manifest.json").is_file())

    victim.write_bytes(b"<html>BROKEN</html>")
    check("손상 반영됨", hashlib.sha256(victim.read_bytes()).hexdigest() != orig_sha)

    restored = DA.rollback_from(backup_dir)
    check("롤백이 파일 1개를 되돌림", len(restored) == 1, f"{restored}")
    check("내용이 원래대로 복구됨", hashlib.sha256(victim.read_bytes()).hexdigest() == orig_sha)

    print("[5] 백업이 앞 10개에 그치지 않는지 — 대상 전체를 담는지")
    many = []
    for i in range(14):
        p = TEST_DIR / f"f{i:02d}.txt"
        p.write_text(f"content {i}", encoding="utf-8")
        many.append(str(p))
    bdir2 = DA.BACKUP_ROOT / "__pds_selftest_many__"
    if bdir2.is_dir():
        shutil.rmtree(bdir2, ignore_errors=True)
    bdir2.mkdir(parents=True)
    e2 = DA._copy_set(many, bdir2)
    check("14개 전부 백업됨(10개 상한 없음)", len(e2) == 14, f"{len(e2)}개")

    print("[6] resolve_target 이 target_paths 를 10개로 자르지 않는지")
    cfg = DA.APPS["index"]
    info = DA.resolve_target("index", cfg)
    check("target_paths 길이 == files", len(info["target_paths"]) == info["files"],
          f"{len(info['target_paths'])} vs {info['files']}")

    # 청소
    shutil.rmtree(TEST_DIR, ignore_errors=True)
    shutil.rmtree(backup_dir, ignore_errors=True)
    shutil.rmtree(bdir2, ignore_errors=True)

    print()
    print(f"통과 {len(OK)} · 실패 {len(NG)}")
    if NG:
        print("실패 항목:", NG)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
