#!/usr/bin/env python3
"""nas_dedupe_report.py — NAS 중복 대용량 파일 조사 리포트 생성기 (읽기 전용 · 삭제 없음)

왜 이렇게 만들었나
  NAS 는 CIFS 로 붙어 있어 파일 하나 읽기가 실측 11MB/s 수준이다. 10TB 전체를 해시로
  훑으면 몇 시간이 걸려 다른 에이전트 작업까지 느려진다. 그래서
    (1) 야간 인덱스(~/.hermes/hot_cache/nas_index.db)에서 '크기가 같은 파일'만 후보로 뽑고,
    (2) 32MB 이하 파일은 전체 MD5, 그보다 큰 파일은 앞/뒤 512KB 지문으로 내용 일치를 확인한다.
  읽는 양에 상한(--read-budget-mb)을 두고, 상한을 넘으면 남은 그룹은 '미검증'으로 남긴다.
  삭제·이동은 절대 하지 않는다. 리포트만 만든다.

사용법
  python3 ~/.hermes/scripts/nas_dedupe_report.py --md /tmp/x.md --json /tmp/x.json
출력(마지막 줄)
  DEDUPE_DONE groups=<후보그룹> confirmed=<확인그룹> reclaim_gb=<GB> read_gb=<GB> elapsed=<초>
"""
import argparse
import hashlib
import json
import os
import sqlite3
import threading
import time
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor

DB = os.path.expanduser("~/hot_cache/nas_index.db")
FORBIDDEN = "/mnt/nas_10tb/인우"
SKIP_NAMES = {"#recycle", "@eaDir", "$RECYCLE.BIN", ".Trash", "인우", "게임",
              "토렌트 다운로드", "99_시스템_운영_백업", "backups", "backups-archive"}
MIN_BYTES = 1048576          # 1MB 미만은 조사 대상에서 뺀다
SMALL_FULL_HASH = 33554432   # 32MB 이하 파일은 전체 해시
SAMPLE = 524288              # 큰 파일은 앞/뒤 512KB 지문

_lock = threading.Lock()
_read_bytes = 0


def blocked(path):
    if path.startswith(FORBIDDEN) or FORBIDDEN in path:
        return True
    return any(("/%s/" % n) in path or path.endswith("/" + n) for n in SKIP_NAMES)


def fingerprint(path, size, budget):
    """(지문, 읽은바이트, 오류) 반환. 읽기 예산을 넘으면 (None, 0, 'budget')."""
    global _read_bytes
    h = hashlib.md5()
    used = 0
    try:
        with open(path, "rb") as f:
            if size <= SMALL_FULL_HASH:
                while True:
                    chunk = f.read(1048576)
                    if not chunk:
                        break
                    h.update(chunk)
                    used += len(chunk)
                    with _lock:
                        _read_bytes += len(chunk)
                        if _read_bytes > budget:
                            return None, used, "budget"
            else:
                head = f.read(SAMPLE)
                h.update(head)
                used += len(head)
                with _lock:
                    _read_bytes += len(head)
                f.seek(max(0, size - SAMPLE))
                tail = f.read(SAMPLE)
                h.update(tail)
                used += len(tail)
                with _lock:
                    _read_bytes += len(tail)
    except OSError as e:
        return None, used, str(e)[:80]
    return h.hexdigest(), used, None


def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.1f %s" % (n, unit) if unit != "B" else "%d B" % n
        n /= 1024.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", required=True)
    ap.add_argument("--json", required=True)
    ap.add_argument("--read-budget-mb", type=int, default=3000)
    ap.add_argument("--max-seconds", type=int, default=240)
    ap.add_argument("--workers", type=int, default=6)
    ap.add_argument("--cache", default="/tmp/nas_fp_cache.json",
                    help="지문 캐시(있으면 재사용, 없으면 새로 씀) — 재실행 시 이미 읽은 파일을 다시 읽지 않는다")
    args = ap.parse_args()
    t0 = time.time()
    budget = args.read_budget_mb * 1048576

    con = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
    total_rows, total_gb = con.execute(
        "SELECT COUNT(*), ROUND(SUM(size)/1073741824.0,1) FROM files").fetchone()
    rows = con.execute(
        "SELECT path, name, size, mtime FROM files WHERE size >= ? ORDER BY size DESC",
        (MIN_BYTES,)).fetchall()
    con.close()

    by_size = defaultdict(list)
    for path, name, size, mtime in rows:
        if blocked(path):
            continue
        by_size[size].append((path, name, mtime))

    groups = []
    for size, files in by_size.items():
        if len(files) < 2:
            continue
        groups.append({"size": size, "count": len(files), "files": files,
                       "waste": size * (len(files) - 1)})
    groups.sort(key=lambda g: g["waste"], reverse=True)

    # 후보 파일 지문 계산 (그룹 우선순위 순서대로)
    tasks = []
    for gi, g in enumerate(groups):
        for path, name, mtime in g["files"]:
            tasks.append((gi, path, g["size"]))

    try:
        with open(args.cache, encoding="utf-8") as f:
            cache = json.load(f)
    except (OSError, ValueError):
        cache = {}
    cache_lock = threading.Lock()
    results = {}

    def work(item):
        gi, path, size = item
        hit = cache.get(path)
        if hit and hit.get("size") == size and hit.get("fp"):
            return (gi, path, hit["fp"], 0, None)
        if time.time() - t0 > args.max_seconds:
            return (gi, path, None, 0, "timeout")
        fp, used, err = fingerprint(path, size, budget)
        if fp:
            with cache_lock:
                cache[path] = {"size": size, "fp": fp}
        return (gi, path, fp, used, err)

    with ThreadPoolExecutor(max_workers=args.workers) as ex:
        for gi, path, fp, used, err in ex.map(work, tasks):
            results.setdefault(gi, {})[path] = {"fp": fp, "err": err}

    try:
        with open(args.cache, "w", encoding="utf-8") as f:
            json.dump(cache, f, ensure_ascii=False)
    except OSError:
        pass

    confirmed_groups = []
    unverified_groups = []
    total_reclaim = 0
    for gi, g in enumerate(groups):
        res = results.get(gi, {})
        buckets = defaultdict(list)
        errors = []
        unknown = False
        for path, name, mtime in g["files"]:
            r = res.get(path) or {"fp": None, "err": "not_run"}
            if r["fp"]:
                buckets[r["fp"]].append(path)
            elif r["err"] in ("budget", "timeout", "not_run"):
                unknown = True
            else:
                errors.append((path, r["err"]))
        for fp, paths in buckets.items():
            if len(paths) > 1:
                reclaim = g["size"] * (len(paths) - 1)
                total_reclaim += reclaim
                confirmed_groups.append({
                    "size": g["size"], "paths": paths, "reclaim": reclaim,
                    "names": sorted({os.path.basename(p) for p in paths})})
        if unknown:
            unverified_groups.append({"size": g["size"], "count": g["count"],
                                      "waste": g["waste"],
                                      "paths": [p for p, _, _ in g["files"]][:6]})
    confirmed_groups.sort(key=lambda c: c["reclaim"], reverse=True)

    # '중복 사본을 가지고 있는 폴더' 별로 회수 가능량 집계 (남길 사본은 첫 경로로 본다)
    folder_tally = defaultdict(int)
    for c in confirmed_groups:
        for p in c["paths"][1:]:
            folder_tally["/".join(p.split("/")[:5])] += c["size"]

    # 이름이 같고 상위 폴더만 다른 '폴더 복사본' 패턴
    by_name = defaultdict(set)
    for path, name, size, mtime in rows:
        if blocked(path) or size < MIN_BYTES:
            continue
        by_name[name].add(path)
    folder_pairs = defaultdict(lambda: [0, 0])
    for name, paths in by_name.items():
        if len(paths) < 2:
            continue
        tops = defaultdict(int)
        for p in paths:
            parts = p.split("/")
            key = "/".join(parts[:5])
            tops[key] += 1
        keys = list(tops)
        for i in range(len(keys)):
            for j in range(i + 1, len(keys)):
                k = tuple(sorted((keys[i], keys[j])))
                folder_pairs[k][0] += 1
    top_pairs = sorted(folder_pairs.items(), key=lambda kv: kv[1][0], reverse=True)[:10]

    elapsed = time.time() - t0
    payload = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "scope": {"db": DB, "indexed_files": total_rows, "indexed_gb": total_gb,
                  "examined_files": len(rows),
                  "min_size": human(MIN_BYTES)},
        "candidate_groups": len(groups),
        "candidate_waste_gb": round(sum(g["waste"] for g in groups) / 1073741824.0, 2),
        "confirmed_groups": len(confirmed_groups),
        "confirmed_reclaim_gb": round(total_reclaim / 1073741824.0, 2),
        "unverified_groups": len(unverified_groups),
        "read_gb": round(_read_bytes / 1073741824.0, 2),
        "elapsed_sec": round(elapsed, 1),
        "confirmed_all": [
            {"size_mb": round(c["size"] / 1048576.0, 1), "count": len(c["paths"]),
             "reclaim_gb": round(c["reclaim"] / 1073741824.0, 2), "paths": c["paths"]}
            for c in confirmed_groups],
        "folder_summary": [
            {"folder": k, "reclaim_gb": round(v / 1073741824.0, 2)}
            for k, v in sorted(folder_tally.items(), key=lambda kv: kv[1], reverse=True)[:12]],
        "top_confirmed": [
            {"size_mb": round(c["size"] / 1048576.0, 1), "count": len(c["paths"]),
             "reclaim_gb": round(c["reclaim"] / 1073741824.0, 2), "paths": c["paths"]}
            for c in confirmed_groups[:40]],
        "unverified": [{"size_mb": round(u["size"] / 1048576.0, 1),
                        "count": u["count"],
                        "waste_gb": round(u["waste"] / 1073741824.0, 2),
                        "sample": u["paths"]} for u in unverified_groups[:20]],
        "folder_pairs": [{"a": k[0], "b": k[1], "same_name_files": v[0]}
                         for k, v in top_pairs],
    }
    with open(args.json, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=1)

    # Markdown
    L = []
    A = L.append
    A("# NAS 중복 대용량 파일 조사 리포트 (읽기 전용 · 삭제 없음)")
    A("")
    A("- 생성: %s (pickle_2 백로그 261212-105)" % payload["generated"])
    A("- 조사 범위: 야간 인덱스 `nas_index.db` — 파일 %s건 / %s" %
      (format(total_rows, ","), human(total_gb * 1073741824)))
    A("- 후보 규칙: 크기 1MB 이상 + 크기가 완전히 같은 파일 2개 이상")
    A("- 내용 확인: 32MB 이하 전체 MD5, 그 이상은 앞/뒤 512KB 지문")
    A("")
    A("## 한 줄 결론")
    A("")
    A("크기만 같은 후보 %d그룹 중 %d그룹은 내용까지 같았고, 정리하면 **%s** 를 회수할 수 있다. "
      "삭제는 하지 않았고, 실행하려면 지우 님 승인이 필요하다." %
      (len(groups), len(confirmed_groups), human(total_reclaim)))
    A("")
    A("## 회수 가능 용량 상위 25")
    A("")
    A("| # | 크기 | 개수 | 회수 | 경로 |")
    A("|---|---|---|---|---|")
    for i, c in enumerate(confirmed_groups[:25], 1):
        paths = "<br>".join("`%s`" % p for p in c["paths"][:3])
        A("| %d | %s | %d | %s | %s |" % (i, human(c["size"]), len(c["paths"]),
                                          human(c["reclaim"]), paths))
    A("")
    if folder_tally:
        A("## 어느 폴더에 사본이 쌓였나 (회수 가능량)")
        A("")
        A("| 폴더 | 회수 가능 |")
        A("|---|---|")
        for k, v in sorted(folder_tally.items(), key=lambda kv: kv[1], reverse=True)[:10]:
            A("| `%s` | %s |" % (k, human(v)))
        A("")
    if unverified_groups:
        A("## 아직 확인 못 한 후보 %d그룹" % len(unverified_groups))
        A("")
        A("읽기 예산(%dMB)·시간 상한 때문에 지문을 못 떠 본 그룹이다. 크기만 같을 뿐 내용은 다를 수 있다." %
          args.read_budget_mb)
        A("")
        for u in unverified_groups[:10]:
            A("- %s × %d개 (최대 %s)" % (human(u["size"]), u["count"], human(u["waste"])))
        A("")
    if top_pairs:
        A("## 폴더 통째로 겹치는 곳 (이름이 같은 파일이 많은 폴더 쌍)")
        A("")
        for p in payload["folder_pairs"][:8]:
            A("- `%s` ↔ `%s` — 같은 이름 파일 %d개" % (p["a"], p["b"], p["same_name_files"]))
        A("")
    A("## 방법과 한계")
    A("")
    A("- 인덱스는 hermes·시험자료·지우 취업자료·자기계발만 훑는다. 사진백업·게임·토렌트·시스템 백업은 빠져 있어, 실제 중복은 이보다 많을 수 있다.")
    A("- NAS 읽기 속도가 11MB/s라 전체 해시는 하지 않았다. 큰 파일은 앞/뒤 512KB만 비교했으므로, 영상처럼 중간이 다른 파일이 같은 지문을 낼 가능성은 낮지만 0은 아니다.")
    A("- 크기가 같아도 내용이 다르면 목록에서 빠진다(오탐 방지 우선). 그래서 이 숫자는 회수 가능량의 하한선이다.")
    A("- 삭제·이동·압축은 하지 않았다. 승인 뒤에도 지우 님이 남길 사본을 고르는 절차가 먼저다.")
    A("- 사진앨범처럼 '셀렉'과 '원본'을 일부러 두 벌 두는 폴더가 있다. 이런 곳은 중복이 의도된 것이니 지우실 때 같이 봐야 한다.")
    A("")
    A("---")
    A("작성: pickle_2 (N100 백로그 261212-105) · 문의: 피클")
    with open(args.md, "w", encoding="utf-8") as f:
        f.write("\n".join(L) + "\n")

    print("DEDUPE_DONE groups=%d confirmed=%d reclaim_gb=%.2f read_gb=%.2f elapsed=%.1fs md=%s json=%s" %
          (len(groups), len(confirmed_groups), total_reclaim / 1073741824.0,
           _read_bytes / 1073741824.0, elapsed, args.md, args.json))


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
