#!/usr/bin/env python3
"""json_slim.py — 대형 JSON 에서 필요한 필드만 jq 로 스트리밍 추출.
261227-TOOLS-81-100-TOP6-WIRE #95 (신규 설치 0 · 이미 설치된 jq 1.8.1 재사용)

쓰는 곳:
  · prepare_ahead.fetch_backlog()  — /api/backlog(대형 queue_board JSON)에서 필요한 필드만 남긴다
  · n100_diag_snapshot.build_snapshot() — N100_진단스냅샷.json 슬림 사본을 만든다
  · CLI — queue_board.json·스냅샷 같은 대형 JSON 을 손으로 필터할 때

사용:
  json_slim.py FILE --fields id,title,status [--out slim.json] [--json]
  json_slim.py FILE --jq '.[] | {id, title}' [--out out.json] [--json]
  json_slim.py --url http://127.0.0.1:8082/api/backlog --jq '...'
  json_slim.py --selftest

규칙:
  · 원본 파일은 절대 덮어쓰지 않는다(--out 은 새 경로만). 출력은 기본 -c(줄 단위 NDJSON).
  · JSON_SLIM_JQ=0 → jq 없이 파이썬 json 으로 같은 필드 추출(1초 롤백).
  · JSON_SLIM_WIRE_V1=0 → 호출자(prepare_ahead·n100_diag_snapshot)가 슬림화를 건너뛴다.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request


def wire_on() -> bool:
    return os.environ.get("JSON_SLIM_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def jq_available() -> bool:
    if os.environ.get("JSON_SLIM_JQ", "1").strip().lower() in ("0", "false", "off", "no"):
        return False
    return shutil.which("jq") is not None


def fields_filter(fields, array_mode=True):
    """jq 필터 문자열: 각 객체에서 fields 목록의 키만 남긴다."""
    fl = json.dumps(list(fields), ensure_ascii=False)
    base = "with_entries(.key as $k | select($fields | index($k)))"
    sel = ".[] | " + base if array_mode else base
    return {"filter": sel, "argjson": {"fields": fl}}


def _run_jq(text, jq_filter, argjson=None, timeout=20):
    cmd = ["jq", "-c", jq_filter]
    for k, v in (argjson or {}).items():
        cmd += ["--argjson", k, v]
    t0 = time.perf_counter()
    r = subprocess.run(cmd, input=text, capture_output=True, text=True, timeout=timeout)
    ms = round((time.perf_counter() - t0) * 1000, 1)
    if r.returncode != 0:
        return None, ms, (r.stderr or "")[:200]
    return r.stdout, ms, ""


def _py_fields_fallback(text, fields, array_mode=True):
    """jq 가 없을 때(JSON_SLIM_JQ=0) 파이썬 json 으로 같은 필드만 추출."""
    d = json.loads(text)
    fs = set(fields)
    if array_mode:
        items = d if isinstance(d, list) else []
        rows = [{k: v for k, v in it.items() if k in fs} for it in items if isinstance(it, dict)]
        return "\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + ("\n" if rows else "")
    if not isinstance(d, dict):
        return "{}\n"
    return json.dumps({k: v for k, v in d.items() if k in fs}, ensure_ascii=False) + "\n"


def slim_text(text, jq_filter=None, fields=None, timeout=20):
    """문자열 JSON → 슬림 JSON 문자열. 반환 dict(ok, out, engine, ms, error)."""
    before = len(text.encode("utf-8"))
    from_fields = fields is not None
    if jq_filter is None and from_fields:
        stripped = text.lstrip()
        f = fields_filter(fields, array_mode=not stripped.startswith("{"))
        jq_filter, argjson = f["filter"], f["argjson"]
    elif jq_filter is not None:
        argjson = {}
    else:
        return {"ok": False, "out": "", "engine": "", "ms": 0.0, "before_bytes": before,
                "after_bytes": 0, "error": "jq_filter or fields required"}
    if jq_available():
        out, ms, err = _run_jq(text, jq_filter, argjson, timeout=timeout)
        if out is not None:
            return {"ok": True, "out": out, "engine": "jq", "ms": ms, "before_bytes": before,
                    "after_bytes": len(out.encode("utf-8")), "error": ""}
        if not from_fields:  # 임의 jq 필터는 파이썬 폴백이 없다
            return {"ok": False, "out": "", "engine": "jq", "ms": ms, "before_bytes": before,
                    "after_bytes": 0, "error": err}
    if from_fields:
        t0 = time.perf_counter()
        try:
            stripped = text.lstrip()
            out = _py_fields_fallback(text, fields, array_mode=not stripped.startswith("{"))
        except Exception as e:  # noqa: BLE001
            return {"ok": False, "out": "", "engine": "python", "ms": 0.0, "before_bytes": before,
                    "after_bytes": 0, "error": type(e).__name__}
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return {"ok": True, "out": out, "engine": "python", "ms": ms, "before_bytes": before,
                "after_bytes": len(out.encode("utf-8")), "error": ""}
    return {"ok": False, "out": "", "engine": "", "ms": 0.0, "before_bytes": before,
            "after_bytes": 0, "error": "jq unavailable and no fields fallback"}


def slim_file(path, jq_filter=None, fields=None, out_path=None, timeout=20):
    """파일 JSON → 슬림. 원본은 읽기만 한다. out_path 가 있으면 그 경로에 원자적으로 쓴다."""
    path = os.path.expanduser(str(path))
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            text = fh.read()
    except OSError as e:
        return {"ok": False, "error": f"read_failed:{type(e).__name__}", "path": path,
                "before_bytes": 0, "after_bytes": 0, "engine": "", "ms": 0.0, "out_path": ""}
    res = slim_text(text, jq_filter=jq_filter, fields=fields, timeout=timeout)
    res["path"] = path
    res["out_path"] = ""
    if res.get("ok") and out_path:
        op = os.path.expanduser(str(out_path))
        os.makedirs(os.path.dirname(op) or ".", exist_ok=True)
        tmp = op + f".tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(res["out"])
        os.replace(tmp, op)
        res["out_path"] = op
    return res


def slim_url(url, jq_filter=None, fields=None, timeout=20):
    """URL JSON(예: /api/backlog) → 슬림 문자열."""
    try:
        with urllib.request.urlopen(url, timeout=12) as r:
            text = r.read().decode("utf-8", errors="replace")
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "out": "", "engine": "", "ms": 0.0, "before_bytes": 0,
                "after_bytes": 0, "error": f"fetch_failed:{type(e).__name__}"}
    return slim_text(text, jq_filter=jq_filter, fields=fields, timeout=timeout)


def _selftest() -> int:
    td = tempfile.mkdtemp(prefix="json_slim_selftest_")
    src = os.path.join(td, "big.json")
    dst = os.path.join(td, "slim.json")
    data = {"ok": True, "columns": [{"key": "대기", "title": "대기", "items": [
        {"id": str(i), "title": "t" * 40, "owner": "any", "pad": "x" * 200} for i in range(30)]}]}
    with open(src, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    res = slim_file(src, fields=["ok", "columns"], out_path=dst)
    # 배열 필드 필터: items 원소에서 id,title,owner 만
    res2 = slim_text(json.dumps(data["columns"][0]["items"], ensure_ascii=False), fields=["id", "title", "owner"])
    rows = [json.loads(x) for x in res2.get("out", "").splitlines() if x.strip()]
    ok = (bool(res.get("ok")) and res["after_bytes"] < res["before_bytes"] and os.path.isfile(dst)
          and bool(res2.get("ok")) and len(rows) == 30 and set(rows[0]) == {"id", "title", "owner"})
    out = {"ok": bool(ok), "engine": res.get("engine"), "before_bytes": res.get("before_bytes"),
           "after_bytes": res.get("after_bytes"), "array_rows": len(rows),
           "array_before": res2.get("before_bytes"), "array_after": res2.get("after_bytes"),
           "selftest_dir": td}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if ok else 1


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return _selftest()
    as_json = "--json" in argv
    fields = None
    jq_filter = None
    out_path = None
    url = None
    pos = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--fields" and i + 1 < len(argv):
            fields = [x.strip() for x in argv[i + 1].split(",") if x.strip()]; i += 2; continue
        if a == "--jq" and i + 1 < len(argv):
            jq_filter = argv[i + 1]; i += 2; continue
        if a == "--out" and i + 1 < len(argv):
            out_path = argv[i + 1]; i += 2; continue
        if a == "--url" and i + 1 < len(argv):
            url = argv[i + 1]; i += 2; continue
        if a == "--json":
            i += 1; continue
        pos.append(a); i += 1
    if url:
        res = slim_url(url, jq_filter=jq_filter, fields=fields)
        if out_path and res.get("ok"):
            with open(out_path, "w", encoding="utf-8") as fh:
                fh.write(res["out"])
            res["out_path"] = out_path
    elif pos:
        res = slim_file(pos[0], jq_filter=jq_filter, fields=fields, out_path=out_path)
    else:
        print(__doc__.strip())
        return 2
    if as_json:
        show = {k: v for k, v in res.items() if k != "out"}
        print(json.dumps(show, ensure_ascii=False))
    elif res.get("ok"):
        sys.stdout.write(res.get("out") or "")
    if not res.get("ok"):
        print(json.dumps({k: v for k, v in res.items() if k != "out"}, ensure_ascii=False), file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
