#!/usr/bin/env python3
"""build_file_graph.py — 대기·진행중 티켓의 target_file을 채우고 파일 기준 연관 그래프를 생성한다."""
import glob
import json
import os
import re
from collections import defaultdict
from pathlib import Path

BASE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
OUT_MD = BASE / "파일_연관그래프.md"
OUT_JSON = Path(os.path.expanduser("~/.hermes/services/runtime/dashboard/file_graph.json"))

KNOWN_FILES = (
    "music.html", "shift.html", "index.html", "collab.html", "invest.html",
    "study.html", "aptech.html", "life.html", "news2.html", "team.html",
    "queue_board.py", "factory_supervisor.py", "ticket_wake.py",
    "project_state.py", "broker.py", "pipe.py", "tg_ingest.py",
)
KW_MAP = (
    (("뮤직", "MuseWave", "음악앱", "가사"), "music.html"),
    (("교번", "근무표"), "shift.html"),
    (("투자앱", "투자", "finathink", "VR"), "invest.html"),
    (("공부앱", "공부방", "OpenTutor"), "study.html"),
    (("협업관제",), "collab.html"),
    (("앱테크",), "aptech.html"),
    (("대시보드", "메인 홈"), "index.html"),
    (("생활앱",), "life.html"),
    (("뉴스앱", "뉴스파이프"), "news2.html"),
)


def infer_targets(name: str, text: str) -> list[str]:
    s = name + " " + text[:1800]
    # 구체적인 .py / .js / .html 경로·파일명 먼저 추출
    mods = re.findall(r"([a-zA-Z0-9_-]+(?:_src/modules/[a-zA-Z0-9_.-]+|\.(?:py|js|html)))", s)
    hits = []
    for m in mods:
        if m not in hits and len(m) >= 5:
            hits.append(m)
    if not hits:
        for fn in KNOWN_FILES:
            if fn in s and fn not in hits:
                hits.append(fn)
    if not hits:
        for kws, fn in KW_MAP:
            if any(k in s for k in kws):
                hits.append(fn)
                break
    return hits[:3]


def parse_meta(text: str) -> dict:
    m = {}
    for ln in text.splitlines()[:45]:
        if ":" in ln and not ln.startswith("#"):
            k, _, v = ln.partition(":")
            m[k.strip()] = v.strip().strip("\"'")
    return m


def main():
    filled_doing = 0
    filled_wait = 0
    graph = defaultdict(lambda: {"doing": [], "waiting": []})

    for folder_name, pattern in (("doing", "진행중/*/*.md"), ("waiting", "대기/*.md")):
        for p in sorted(BASE.glob(pattern)):
            t = p.read_text(encoding="utf-8", errors="replace")
            meta = parse_meta(t)
            tf_raw = meta.get("target_file", "").strip()
            if not tf_raw:
                inferred = infer_targets(p.name, t)
                if inferred:
                    tf_raw = ", ".join(inferred)
                    if t.startswith("---\n"):
                        t = t.replace("---\n", f'---\ntarget_file: "{tf_raw}"\n', 1)
                        p.write_text(t, encoding="utf-8")
                        if folder_name == "doing":
                            filled_doing += 1
                        else:
                            filled_wait += 1
            if not tf_raw:
                continue
            tid = meta.get("id") or p.name.split("_")[0]
            owner = p.parent.name if folder_name == "doing" else (meta.get("owner") or "any")
            for tf in [x.strip() for x in re.split(r"[,;\s]+", tf_raw) if x.strip()]:
                graph[tf][folder_name].append({
                    "id": tid,
                    "owner": owner,
                    "title": (meta.get("title") or p.name)[:50],
                    "depends_on": meta.get("depends_on", ""),
                })

    nodes = []
    for tf, info in sorted(graph.items(), key=lambda x: -(len(x[1]["doing"]) + len(x[1]["waiting"]))):
        nodes.append({
            "file": tf,
            "locked": len(info["doing"]) > 0,
            "doing_count": len(info["doing"]),
            "waiting_count": len(info["waiting"]),
            "doing": info["doing"],
            "waiting": info["waiting"],
        })

    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps({"files": nodes, "total_files": len(nodes)}, ensure_ascii=False, indent=2), encoding="utf-8")

    lines = ["# 파일 기준 티켓 연관 그래프\n", f"- 총 파일 노드: {len(nodes)}개 | 진행중 잠금: {sum(1 for n in nodes if n['locked'])}개\n"]
    for n in nodes[:25]:
        lock = "🔒 잠금" if n["locked"] else "🟢 가능"
        d_str = ", ".join(f"{x['id']}({x['owner']})" for x in n["doing"]) or "-"
        w_str = ", ".join(x["id"] for x in n["waiting"][:6]) + (f" 외 {len(n['waiting'])-6}건" if len(n["waiting"]) > 6 else "")
        lines.append(f"## {n['file']} [{lock}]")
        lines.append(f"- 진행중: {d_str}")
        lines.append(f"- 대기({n['waiting_count']}건): {w_str or '-'}\n")
    OUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(f"filled_doing={filled_doing} filled_wait={filled_wait} nodes={len(nodes)} locked={sum(1 for n in nodes if n['locked'])}")

    # GF-OSS-WIRE Wave 1 (270101-423) — 롤백: GF_OSS_WIRE_V1=0
    if os.environ.get("GF_OSS_WIRE_V1", "1") != "0":
        try:
            import gf_oss_wire
            w1 = gf_oss_wire.run_wave1_incremental()
            print(f"gf_oss_wire={json.dumps(w1, ensure_ascii=False)}")
        except Exception as exc:
            print(f"gf_oss_wire_err={exc}")


if __name__ == "__main__":
    main()
