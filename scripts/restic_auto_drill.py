#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""restic_auto_drill.py — restic 야간 자동 복구 훈련 (실제 복원 → 해시 대조 → 격리 정리 → 기록).

흐름
  1) ~/.hermes/state/restic_repo(.restic_key) 에서 최신 스냅샷을 고른다.
  2) 최신 스냅샷에 들어 있는 핵심 파일 1개를 고른다(우선순위: free_llm_helper.py 등).
  3) `/tmp/restic_drill_verify` 격리 폴더로 `restic restore --include <파일>` 로 실제 복원한다.
  4) 복원 파일의 sha256 을 `restic dump` 내용 해시와 대조한다(무결성). 라이브 파일 해시도 참고 기록.
  5) 임시 격리 폴더를 지우고 남아있지 않은지 확인한다.
  6) 결과(ok, 소요시간, 스냅샷·파일·해시)를 state/restic_drill_last.json 에 기록한다.

종료코드: 0이면 모든 검증 통과(ok=true), 그 외 실패.
"""
import argparse
import datetime as _dt
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path(os.environ.get("HOME", str(Path.home())))
HERMES = Path(os.environ.get("HERMES_HOME", str(HOME / ".hermes")))
STATE = HERMES / "state"
REPO = STATE / "restic_repo"
KEY_FILE = STATE / ".restic_key"
OUT_JSON = STATE / "restic_drill_last.json"
TMP_DIR = Path("/tmp/restic_drill_verify")

PREFERRED = [
    "free_llm_helper.py",
    "study_backup.py",
    "rss_knowledge_harvester.py",
    "study.html",
    "invest.html",
    "shift.html",
    "agent_team_recipes.json",
    "server.py",
]


def _now_kst() -> str:
    return _dt.datetime.now().astimezone().strftime("%Y-%m-%dT%H:%M:%S%z")


def _restic_bin() -> str:
    cand = shutil.which("restic")
    if cand:
        return cand
    p = HOME / ".local" / "bin" / "restic"
    return str(p)


def _env() -> dict:
    env = dict(os.environ)
    env["RESTIC_REPOSITORY"] = str(REPO)
    env["RESTIC_PASSWORD_FILE"] = str(KEY_FILE)
    env["PATH"] = f"{HOME / '.local' / 'bin'}:{env.get('PATH', '')}"
    return env


def _run(args: list, timeout: int = 120, text: bool = True):
    return subprocess.run(
        [_restic_bin()] + args,
        env=_env(), capture_output=True, text=text, timeout=timeout,
    )


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def list_snapshots() -> list:
    r = _run(["snapshots", "--json"], timeout=90)
    if r.returncode != 0:
        raise RuntimeError(f"restic snapshots rc={r.returncode}: {(r.stderr or '')[:300]}")
    rows = json.loads(r.stdout or "[]")
    if not isinstance(rows, list):
        rows = []
    rows.sort(key=lambda x: str(x.get("time") or ""))
    return rows


def list_nodes(snap_id: str) -> list:
    r = _run(["ls", snap_id, "--json"], timeout=90)
    if r.returncode != 0:
        raise RuntimeError(f"restic ls rc={r.returncode}: {(r.stderr or '')[:300]}")
    nodes = []
    for line in (r.stdout or "").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if obj.get("struct_type") == "node" or obj.get("type"):
            nodes.append(obj)
    return nodes


def pick_core_file(nodes: list, override: str = "") -> str:
    files = [n for n in nodes if n.get("type") == "file" and int(n.get("size") or 0) > 0]
    by_path = {str(n.get("path") or ""): int(n.get("size") or 0) for n in files}
    if override:
        if override in by_path:
            return override
        raise RuntimeError(f"override file not in snapshot: {override}")
    by_name = {}
    for p in by_path:
        by_name.setdefault(Path(p).name, p)
    for name in PREFERRED:
        if name in by_name:
            return by_name[name]
    # 우선순위 파일이 없으면 .hermes 아래 가장 큰 코드·문서 파일
    cands = [p for p in by_path if "/.hermes/" in p and Path(p).suffix in (".py", ".html", ".json", ".md", ".sh")]
    if not cands:
        cands = list(by_path)
    if not cands:
        raise RuntimeError("no restorable file in snapshot")
    return max(cands, key=lambda p: by_path[p])


def main() -> int:
    ap = argparse.ArgumentParser(description="restic 자동 복구 훈련")
    ap.add_argument("--file", default="", help="복원할 스냅샷 내 절대경로(기본: 자동 선택)")
    ap.add_argument("--keep", action="store_true", help="검증 후 임시 폴더를 남김(디버그)")
    args = ap.parse_args()

    t0 = time.time()
    res = {
        "ok": False,
        "ts": _now_kst(),
        "elapsed_sec": 0.0,
        "repository": str(REPO),
        "key_file": str(KEY_FILE),
        "snapshot": {},
        "file": "",
        "restored_path": "",
        "bytes": 0,
        "sha256": "",
        "dump_sha256": "",
        "hash_match": False,
        "live_sha256": "",
        "live_match": None,
        "cleanup_ok": False,
        "tmp_dir": str(TMP_DIR),
        "steps": [],
        "error": "",
    }

    try:
        if not REPO.exists():
            raise RuntimeError(f"restic repo missing: {REPO}")
        if not KEY_FILE.exists():
            raise RuntimeError(f"restic key missing: {KEY_FILE}")
        snaps = list_snapshots()
        res["snapshots_total"] = len(snaps)
        if not snaps:
            raise RuntimeError("no snapshots in repository")
        snap = snaps[-1]
        snap_id = str(snap.get("short_id") or snap.get("id") or "")
        res["snapshot"] = {
            "id": snap_id,
            "full_id": snap.get("id"),
            "time": snap.get("time"),
            "hostname": snap.get("hostname"),
            "paths_count": len(snap.get("paths") or []),
        }
        res["steps"].append({"step": "snapshots", "ok": True, "count": len(snaps)})

        nodes = list_nodes(snap_id)
        res["snapshot"]["files"] = sum(1 for n in nodes if n.get("type") == "file")
        target = pick_core_file(nodes, args.file)
        res["file"] = target
        res["steps"].append({"step": "pick_file", "ok": True, "file": target})

        # 라이브 원본 해시(참고용 — 스냅샷 이후 바뀌었을 수 있다)
        live = Path(target)
        if live.exists() and live.is_file():
            try:
                res["live_sha256"] = _sha256_file(live)
            except OSError:
                res["live_sha256"] = ""

        # 격리 폴더 준비 (정확히 /tmp/restic_drill_verify 만 사용)
        if str(TMP_DIR) != "/tmp/restic_drill_verify":
            raise RuntimeError("unexpected tmp dir")
        if TMP_DIR.exists():
            shutil.rmtree(TMP_DIR)
        TMP_DIR.mkdir(parents=True, exist_ok=True, mode=0o700)
        res["steps"].append({"step": "mkdir_tmp", "ok": True})

        # 실제 복원
        r = _run(["restore", snap_id, "--target", str(TMP_DIR), "--include", target], timeout=180)
        res["steps"].append({
            "step": "restore", "ok": r.returncode == 0, "rc": r.returncode,
            "msg": (r.stderr or r.stdout or "").strip()[-200:],
        })
        if r.returncode != 0:
            raise RuntimeError(f"restic restore rc={r.returncode}: {(r.stderr or '')[:300]}")

        restored = TMP_DIR / target.lstrip("/")
        res["restored_path"] = str(restored)
        if not restored.exists() or not restored.is_file():
            # 경로가 다르게 복원됐을 가능성: 이름으로 1개 탐색
            found = list(TMP_DIR.rglob(Path(target).name))
            if not found:
                raise RuntimeError(f"restored file not found under {TMP_DIR}")
            restored = found[0]
            res["restored_path"] = str(restored)

        size = restored.stat().st_size
        res["bytes"] = size
        if size <= 0:
            raise RuntimeError("restored file is empty")
        restored_hash = _sha256_file(restored)
        res["sha256"] = restored_hash
        res["steps"].append({"step": "restore_verify_exists", "ok": True, "bytes": size})

        # 무결성 해시 대조: 리포지토리에서 직접 흘려 읽은 내용(restic dump)과 복원 파일 해시 비교
        r2 = _run(["dump", snap_id, target], timeout=120, text=False)
        if r2.returncode != 0:
            raise RuntimeError(f"restic dump rc={r2.returncode}: {((r2.stderr or b'')[:200]).decode('utf-8', 'replace')}")
        dump_hash = hashlib.sha256(r2.stdout or b"").hexdigest()
        res["dump_sha256"] = dump_hash
        res["hash_match"] = bool(restored_hash == dump_hash)
        res["steps"].append({"step": "hash_compare", "ok": res["hash_match"],
                             "restored": restored_hash[:16], "dump": dump_hash[:16]})
        if res["live_sha256"]:
            res["live_match"] = bool(restored_hash == res["live_sha256"])

        # 격리 폴더 정리
        if args.keep:
            res["cleanup_ok"] = True
            res["cleanup_skipped"] = True
        else:
            shutil.rmtree(TMP_DIR)
            res["cleanup_ok"] = not TMP_DIR.exists()
        res["steps"].append({"step": "cleanup", "ok": res["cleanup_ok"]})

        checks = [
            res["hash_match"],
            res["bytes"] > 0,
            res["cleanup_ok"],
            res["snapshot"].get("id") != "",
        ]
        res["ok"] = bool(all(checks))
        if not res["ok"]:
            res["error"] = "one or more checks failed"
    except Exception as exc:  # noqa: BLE001
        res["error"] = f"{type(exc).__name__}: {str(exc)[:300]}"
        # 실패 시에도 격리 폴더는 치운다(안전 경로 확인 후)
        try:
            if str(TMP_DIR) == "/tmp/restic_drill_verify" and TMP_DIR.exists():
                shutil.rmtree(TMP_DIR, ignore_errors=True)
                res["cleanup_ok"] = not TMP_DIR.exists()
        except Exception:
            pass

    res["elapsed_sec"] = round(time.time() - t0, 3)
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        tmp_out = OUT_JSON.with_suffix(".tmp")
        tmp_out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp_out.replace(OUT_JSON)
    except Exception as exc:  # noqa: BLE001
        print(f"[warn] failed to write {OUT_JSON}: {exc}", file=sys.stderr)

    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
