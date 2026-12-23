#!/usr/bin/env python3
"""지원팀 극대화 점검·압축 도구 (261218-49).

기본 실행(읽기 전용):
  - 대기 상위 10건 선작업·사전조사 부착 여부와 준비물 5줄 요약
  - 단순·반복 작업 직접완료 후보 판정(실행하지 않음, 목록만)
  - 무료 모델 길 건강에서 3초 컷 대상(느린 길·429) 표시
--compress <파일>: 핵심 5줄 추출 출력
--apply: 5줄 압축본을 조사지도에 저장하고 INDEX에 한 줄 추가(백업 남김)
핵심 엔진(queue_board.py)은 건드리지 않는다. 삭제·타이머 없음.
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import argparse, json, re, shutil, sys
from datetime import datetime
from pathlib import Path

ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
MAP = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도")
HEALTH = Path.home() / ".hermes/state/free_lane_health.json"
SIMPLE_KEYS = ["가사 매칭", "가사매칭", "문구 수정", "문구수정", "OCR", "링크 점검",
               "링크점검", "색인", "오타", "표기 통일"]
SENSITIVE = ["비밀번호", "삭제", "구매", "결제", "키 발급", "토큰", "보안", "결정 대기"]

def meta(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    d = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                d[k.strip()] = v.strip().strip('"')
    return d

def prio(d):
    try:
        return int(d.get("priority", d.get("prio", "9")))
    except ValueError:
        return 9

def five_lines(text):
    keys = ["결론", "원인", "결과", "확인 방법", "다시 쓸 것", "증거", "실패 모양"]
    out = []
    for line in text.splitlines():
        s = line.strip().lstrip("-#>* ").strip()
        if len(s) < 8 or s.startswith("---"):
            continue
        if any(k in s for k in keys) and s not in out:
            out.append(s[:160])
        if len(out) >= 5:
            break
    if len(out) < 5:
        for line in text.splitlines():
            s = line.strip().lstrip("-#>* ").strip()
            if len(s) >= 12 and s not in out and ":" not in s[:20]:
                out.append(s[:160])
            if len(out) >= 5:
                break
    return out[:5]

def scan(root):
    rows = []
    for f in qdb_query.list_paths(root, "대기"):
        text = f.read_text(encoding="utf-8", errors="ignore")
        d = meta(text)
        rows.append({"file": f, "id": d.get("id", f.stem), "title": d.get("title", ""),
                     "prio": prio(d), "size": d.get("size", d.get("규모", "")),
                     "prework": ("선작업 결과" in text or "사전 조사" in text),
                     "scout": "scout_ready" in text, "text": text})
    rows.sort(key=lambda r: (r["prio"], r["id"]))
    return rows

def simple_candidates(rows):
    out = []
    for r in rows:
        blob = r["title"] + r["text"][:2000]
        if any(k in blob for k in SENSITIVE):
            continue
        hit = [k for k in SIMPLE_KEYS if k in blob]
        if hit and r["size"] in ("작음", "small", ""):
            out.append({"id": r["id"], "title": r["title"], "hit": hit, "size": r["size"]})
    return out

def lane_cut():
    if not HEALTH.exists():
        return {"health_file": False}
    try:
        h = json.loads(HEALTH.read_text(encoding="utf-8", errors="ignore"))
    except Exception as e:
        return {"health_file": True, "error": str(e)[:80]}
    slow, limited = [], []
    def walk(obj, path=""):
        if isinstance(obj, dict):
            avg = obj.get("avg_sec") or obj.get("avg_latency") or obj.get("last_sec")
            if isinstance(avg, (int, float)) and avg > 3:
                slow.append({"lane": path, "avg_sec": avg})
            if obj.get("rate_limited") or obj.get("status") == 429:
                limited.append(path)
            for k, v in obj.items():
                walk(v, f"{path}/{k}" if path else k)
    walk(h)
    return {"health_file": True, "slow_over_3s": slow[:10], "rate_limited": limited[:10]}

def main():
    p = argparse.ArgumentParser(description="지원팀 상위10 부착 점검·단순작업 판정·5줄 압축")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--top", type=int, default=10)
    p.add_argument("--compress", type=Path, help="파일 핵심 5줄 추출")
    p.add_argument("--apply", action="store_true", help="압축본을 조사지도에 저장")
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.compress:
        text = a.compress.read_text(encoding="utf-8", errors="ignore")
        lines = five_lines(text)
        out = {"file": str(a.compress), "five_lines": lines}
        if a.apply:
            MAP.mkdir(parents=True, exist_ok=True)
            stamp = datetime.now().strftime("%Y-%m-%d")
            dst = MAP / f"{stamp}_지원팀_5줄압축_{a.compress.stem[:40]}.md"
            if dst.exists():
                shutil.copy2(dst, str(dst) + ".bak")
            dst.write_text("# 5줄 압축 (261218-49)\n\n원본: " + str(a.compress) + "\n\n"
                           + "\n".join(f"{i+1}. {l}" for i, l in enumerate(lines)) + "\n",
                           encoding="utf-8")
            idx = MAP / "INDEX.md"
            if idx.exists():
                shutil.copy2(idx, str(idx) + ".bak_261218-49")
                with idx.open("a", encoding="utf-8") as fh:
                    fh.write(f"\n- [지원팀 5줄압축 {a.compress.stem[:40]}]({dst.name}) — 261218-49 자동 저장\n")
            out["saved"] = str(dst)
            out["saved_bytes"] = dst.stat().st_size
        print(json.dumps(out, ensure_ascii=False, indent=1) if a.json
              else "\n".join(f"{i+1}. {l}" for i, l in enumerate(lines))
              + (f"\n저장: {out.get('saved','-')} {out.get('saved_bytes','')}바이트" if a.apply else ""))
        return 0
    rows = scan(a.root)
    top = rows[:a.top]
    report = {
        "waiting_total": len(rows),
        "top_n": len(top),
        "top_prework_attached": sum(1 for r in top if r["prework"]),
        "top_missing": [{"id": r["id"], "title": r["title"]} for r in top if not r["prework"]],
        "top_five_line_pack": [{"id": r["id"], "title": r["title"],
                                "prework": r["prework"], "lines": five_lines(r["text"])}
                               for r in top],
        "simple_direct_candidates": simple_candidates(rows),
        "free_lane_3s_cut": lane_cut(),
    }
    if a.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"대기 {report['waiting_total']}건 · 상위{report['top_n']} 선작업 부착 "
              f"{report['top_prework_attached']}/{report['top_n']}건 · "
              f"단순작업 직접완료 후보 {len(report['simple_direct_candidates'])}건")
        for m in report["top_missing"]:
            print(f"  부착 없음: {m['id']} {m['title']}")
        for c in report["simple_direct_candidates"][:10]:
            print(f"  단순후보: {c['id']} {c['title']} ({','.join(c['hit'])})")
        print(f"무료 길 3초컷: {json.dumps(report['free_lane_3s_cut'], ensure_ascii=False)}")
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_support_pack', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())

