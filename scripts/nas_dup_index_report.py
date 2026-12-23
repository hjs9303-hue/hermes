#!/usr/bin/env python3
"""NAS 중복 후보 실측 리포트 (261217-9919) — 인덱스만 읽는다(읽기 전용, 삭제·이동 없음).

자료: ~/hot_cache/nas_index.db (files: path,name,ext,size,mtime)
- 인우 폴더는 어떤 계산에서도 제외(경로에 '인우' 가 있으면 버린다).
- 1MB 이상만 본다.
- 두 가지로 묶는다:
  1) 크기 같은 묶음(size_groups): 내용 확인 전 후보. same-size.
  2) 이름 변형 묶음(name_groups): 'final', '(1)', 'v3', '복사본' 같은 꼬리만 다른 같은 이름.
출력: ~/.hermes/state/nas_dup_index_report.json + .md
"""
import os, re, sqlite3, json, time
from collections import defaultdict

DB = os.path.expanduser("~/hot_cache/nas_index.db")
OUT_JSON = os.path.expanduser("~/.hermes/state/nas_dup_index_report.json")
OUT_MD = os.path.expanduser("~/.hermes/state/nas_dup_index_report.md")
FORBID = "인우"
SKIP_TOP = {"#recycle", "@eaDir", "$RECYCLE.BIN", ".Trash", "게임", "토렌트 다운로드"}
MIN = 1048576

VAR = re.compile(r"(?:[\s_\-]*\((?:[0-9]{1,2}|복사본[^)]*)\)|[\s_\-]*(?:copy|복사본)(?:[\s_\-]*\d+)?|[\s_\-]*final(?:[\s_\-]*v?\d+)?|[\s_\-]*v\d+(?:\.\d+)?|[\s_\-]*최종(?:본)?|[\s_\-]*\(\d+\))+$", re.I)


def norm_name(name):
    stem, ext = os.path.splitext(name)
    prev = None
    s = stem
    while prev != s:
        prev = s
        s = VAR.sub("", s).strip(" _-")
    return (s.lower() + ext.lower()) if s else ("_" + ext.lower())


def main():
    c = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
    rows = c.execute("SELECT path, name, ext, size FROM files WHERE size >= ?", (MIN,)).fetchall()
    c.close()
    kept = []
    for p, n, e, sz in rows:
        if not p:
            continue
        if FORBID in p:
            continue
        top = p.replace("\\", "/").split("/")
        parts = [x for x in p.split("/") if x]
        if parts and parts[0] in SKIP_TOP:
            continue
        kept.append((p, n or "", (e or "").lower(), int(sz or 0)))

    by_size = defaultdict(list)
    for p, n, e, sz in kept:
        by_size[sz].append(p)
    size_groups = []
    for sz, ps in by_size.items():
        if len(ps) > 1:
            size_groups.append({"size_bytes": sz, "size_mb": round(sz / 1048576.0, 1),
                                "count": len(ps), "waste_bytes": sz * (len(ps) - 1),
                                "paths": ps[:8]})
    size_groups.sort(key=lambda g: -g["waste_bytes"])

    by_name = defaultdict(list)
    for p, n, e, sz in kept:
        by_name[norm_name(n or os.path.basename(p))].append((p, sz))
    name_groups = []
    for k, ps in by_name.items():
        if len(ps) > 1:
            ws = sum(s for _, s in ps) - max(s for _, s in ps)
            name_groups.append({"key": k, "count": len(ps), "waste_bytes": ws,
                                "sizes": sorted(set(s for _, s in ps))[:5],
                                "paths": [p for p, _ in ps[:8]]})
    name_groups.sort(key=lambda g: -g["waste_bytes"])

    both = 0
    size_keys = {g["size_bytes"] for g in size_groups}
    out = {
        "generated": time.strftime("%Y-%m-%d %H:%M:%S"),
        "source": DB,
        "examined_files": len(kept),
        "examined_gb": round(sum(s for _, _, _, s in kept) / 1073741824.0, 1),
        "forbidden_excluded": True,
        "size_groups": len(size_groups),
        "size_waste_gb": round(sum(g["waste_bytes"] for g in size_groups) / 1073741824.0, 2),
        "name_groups": len(name_groups),
        "name_waste_gb": round(sum(g["waste_bytes"] for g in name_groups) / 1073741824.0, 2),
        "top_size_groups": size_groups[:30],
        "top_name_groups": name_groups[:30],
    }
    os.makedirs(os.path.dirname(OUT_JSON), exist_ok=True)
    json.dump(out, open(OUT_JSON, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    md = ["# NAS 중복 후보 실측 (261217-9919)", "",
          "인덱스 나스 파일 30,406개 중 1MB 이상 · **인우 폴더 제외** %d개(%.1f GB)만 계산했습니다. 아무것도 지우지 않았습니다." % (len(kept), out["examined_gb"]), "",
          "- 크기 같은 묶음: **%d개** · 최대 회수 후보 **%.2f GB**" % (out["size_groups"], out["size_waste_gb"]),
          "- 이름 변형 묶음(final·(1)·v3 등): **%d개** · 후보 **%.2f GB**" % (out["name_groups"], out["name_waste_gb"]), "",
          "## 큰 크기-같음 묶음 15", "", "| 크기 | 사본 | 회수 | 예시 경로 |", "|---|---|---|---|"]
    for g in size_groups[:15]:
        md.append("| %.1f MB | %d | %.0f MB | %s |" % (g["size_mb"], g["count"], g["waste_bytes"] / 1048576.0, g["paths"][0][-90:]))
    md += ["", "## 이름 변형 묶음 15", "", "| 이름 | 사본 | 회수 | 경로 |", "|---|---|---|---|"]
    for g in name_groups[:15]:
        md.append("| %s | %d | %.0f MB | %s |" % (g["key"][:40], g["count"], g["waste_bytes"] / 1048576.0, g["paths"][0][-90:]))
    md += ["", "> 확인: 내용 해시는 안 봤습니다(크기·이름 후보). 지우는 것은 지우님 결정 뒤에만."]
    open(OUT_MD, "w", encoding="utf-8").write("\n".join(md))
    print(json.dumps({"ok": True, "examined": len(kept), "examined_gb": out["examined_gb"],
                      "size_groups": out["size_groups"], "size_waste_gb": out["size_waste_gb"],
                      "name_groups": out["name_groups"], "name_waste_gb": out["name_waste_gb"],
                      "out": OUT_JSON}, ensure_ascii=False))


if __name__ == "__main__":
    main()
