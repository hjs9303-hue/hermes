#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""헤르메스 스킬 목차(skill_index.json) 생성기.

활성 트리(~/.hermes/skills/)와 아카이브(~/.hermes/skills_archive_20261210/)를
읽기 전용으로 훑어 스킬별 이름·설명·경로·도메인·키워드·트리거·사용이력을
한 파일에 담는다(= 프롬프트에 싣지 않고 필요할 때 검색하는 목차).

사용:
  /usr/bin/python3 build_skill_index.py [--out PATH] [--quiet]
기본 출력:
  ~/.hermes/skills/meta/skill-router/skill_index.json          (전체)
  ~/.hermes/skills/meta/skill-router/skill_index.min.jsonl     (한 줄 요약)
  ~/.hermes/skills/meta/skill-router/skill_index.stats.md      (사람용 통계)
읽기 전용: 스킬 파일은 절대 수정하지 않는다. 기존 인덱스는 .bak_<ts> 로 보관.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import time
from datetime import datetime, timezone, timedelta

KST = timezone(timedelta(hours=9))
HOME = os.path.expanduser("~")
SKILLS = os.path.join(HOME, ".hermes", "skills")
ARCHIVE_ROOTS = [
    (os.path.join(HOME, ".hermes", "skills_archive_20261210"), "archived"),
]
DEFAULT_OUT = os.path.join(SKILLS, "meta", "skill-router", "skill_index.json")
USAGE = os.path.join(SKILLS, ".usage.json")

# 도메인(파이프라인) 판정: 경로/이름에 이 조각이 있으면 해당 도메인
DOMAIN_RULES = [
    ("meta", ["meta/", "skill-router", "skill-auto-connector", "skill-library",
              "skill-network", "skill-e2e", "context-window", "housekeeping-policy"]),
    ("invest", ["investment", "chabun", "uncle-", "kobong", "chart", "technical-analysis",
                "trading", "insight", "morning-investment", "investment-report",
                "fvg", "signal-pipeline", "vr5", "infinite-buy", "rebalanc",
                "shadow-trading", "decision-log", "analysis-engine", "portfolio"]),
    ("study", ["pdf-study", "pdf-study-pipeline", "nas-ocr", "ocr", "textbook",
               "knowledge/pdf", "pdf-", "study", "clean_learning", "exam"]),
    ("knowledge", ["knowledge", "5435", "kb-knowledge", "channel-data", "channel-deep",
                   "telegram-channel", "knowledge-graph", "book-report", "pattern_miner"]),
    ("telegram", ["telegram", "bot-", "409-conflict", "multibot", "channel"]),
    ("ops", ["ops/", "monitoring", "system-maintenance", "proxy", "devops", "gateway",
             "systemd", "cron", "backup", "quarantine", "symlink", "service-", "dashboard",
             "provider", "model-", "llm-", "routing", "hermes-agent", "hermes-status",
             "hermes-runtime", "hermes-context", "runtime-", "server-resource", "log-volume",
             "realtime-data", "db-", "config", "env-file", "file-permission", "memory-",
             "canonical", "architecture", "phase-", "migration", "v2-", "v1-",
             "python-path", "image-generation", "local-llm"]),
    ("content", ["youtube", "media", "creative", "textbook-generation", "document-to-action",
                 "meeting-action", "microsoft-office", "weekly-review", "product-price",
                 "competitor-news", "social-media", "email", "note-taking", "web/",
                 "blocked-page", "pm-", "research"]),
]

# 검색어 보강용 동의어 사전(한국어 질의 → 스킬에 붙는 태그)
SYNONYMS = {
    "ocr": ["ocr", "스캔", "scan", "tesseract", "ocrmypdf", "이미지", "텍스트추출", "pdf"],
    "스캔": ["ocr", "scan", "스캔", "tesseract", "이미지pdf", "텍스트추출"],
    "study": ["학습", "공부", "교재", "문제집", "요점", "해설", "기출", "ncs", "면접",
              "기계일반", "법령", "시험"],
    "invest": ["투자", "주식", "매매", "차트", "시세", "코봉", "차분", "삼분", "모닝",
               "브리핑", "시장", "타점", "손절"],
    "라오어": ["라오어", "무한매수", "무한매수법", "vr", "vr5", "리밸런싱", "rebalancing",
               "tqqq", "soxl", "인버스", "거치식"],
    "vr": ["vr", "vr5", "라오어", "무한매수", "리밸런싱", "value-rebalancing", "리밸"],
    "telegram": ["텔레그램", "telegram", "봇", "bot", "채널", "409"],
    "ops": ["운영", "장애", "복구", "재시작", "게이트웨이", "systemd", "서비스", "크론",
            "cron", "로그", "모니터링", "백업", "프록시", "provider", "모델", "라우팅"],
    "knowledge": ["지식", "knowledge", "5435", "개념", "그래프", "채널", "kb"],
    "nas": ["nas", "시놀로지", "synology", "마운트", "폴더", "저장", "10tb"],
    "pickle": ["피클", "pickle", "협업", "키링", "keyring", "이벤트", "events",
               "작업일지", "브리지", "bridge", "8090"],
    "협업": ["협업", "피클", "키링", "keyring", "events", "작업일지", "브리지", "공유"],
    "키링": ["키링", "keyring", "피클", "협업", "이벤트"],
    "textbook": ["교재", "텍스트북", "textbook", "유튜브", "9섹션", "pdf생성", "합본"],
    "dashboard": ["대시보드", "dashboard", "웹", "8082", "ui"],
    "backup": ["백업", "복구", "스냅샷", "restore", "dr"],
}

STOP = set("""the and for with when use used using into from this that will can must should
its it's are was were has have had not but you your our we they them their all any
skill skills file files run runs running please 아래 통해 대한 경우 사용 사용할 때 것 수 및
그리고 하지만 또는 위한 하는 한다 있는 없다 이 그 저 등 좀 더 잘 안""".split())

MATH_CHARS = set("∑∫√±≤≥×÷πΔ∂≈≠∞∮∝∠⊥∥°ⁿ²³⁻¹½¼¾")

RESOURCES = [
    ("라오어 VR5 지식베이스(무한매수·리밸런싱 문서 25종 + 독립 계산기)",
     os.path.join(HOME, ".hermes", "knowledge", "investment", "vr5"), "invest",
     ["라오어", "vr", "vr5", "무한매수", "무한매수법", "리밸런싱", "rebalancing", "tqqq", "soxl"]),
    ("VR 신호 산출물(vr_signal.json)",
     os.path.join(HOME, ".hermes", "investment_decisions", "vr_signal.json"), "invest",
     ["라오어", "vr", "무한매수", "신호", "매수", "매도"]),
    ("VR 샘플 실행 스크립트(_sample_run_vr.py)",
     os.path.join(HOME, ".hermes", "scripts", "_sample_run_vr.py"), "invest",
     ["라오어", "vr", "무한매수", "실행", "스크립트"]),
    ("NAS 라오어 공부자료(무한매수법·VR 카페 PDF 47종)",
     "/mnt/nas_10tb/hermes/헤르메스 학습 자료/라오어 공부자료(무한매수법,VR)", "invest",
     ["라오어", "vr", "무한매수", "무한매수법", "카페", "pdf", "공부자료"]),
    ("NAS 기계일반 원본·OCR 산출물(진리 1502제·610제 등)",
     "/mnt/nas_10tb/hermes/헤르메스 학습 자료/부산교통공사 운전직 대비 자료/기계일반", "study",
     ["기계일반", "ocr", "스캔", "1502제", "610제", "진리", "해설", "문제집"]),
    ("NAS NCS 자료(2017 봉모·DOC-N 번호 186개)",
     "/mnt/nas_10tb/hermes/헤르메스 학습 자료/부산교통공사 운전직 대비 자료/NCS", "study",
     ["ncs", "봉모", "봉투모의", "스캔", "pdf", "문제"]),
    ("NAS 완성 교재 배포함(02_산출물_공부자료 · 아이패드판·99_구판 규칙)",
     "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료", "study",
     ["교재", "배포", "아이패드", "구판", "pdf", "합본"]),
    ("NAS 협업 작업일지(피클·키링·헤르메스 공유 이벤트)",
     "/mnt/nas_10tb/hermes/04_에이전트_협업", "meta",
     ["협업", "피클", "키링", "이벤트", "작업일지", "공유"]),
    ("NAS 시험자료 원본(부교공 기계자료·강의 641GB)",
     "/mnt/nas_10tb/시험자료", "study",
     ["시험자료", "강의", "기계자료", "스캔", "원본"]),
]


def read_frontmatter(path: str) -> dict:
    """SKILL.md 앞머리 YAML을 의존성 없이 최소 파싱한다."""
    try:
        text = open(path, encoding="utf-8", errors="replace").read(6000)
    except OSError:
        return {}
    if not text.startswith("---"):
        return {}
    parts = text.split("\n---", 1)
    if len(parts) < 2:
        return {}
    fm = parts[0][3:]
    out: dict = {}
    cur_key = None
    for raw in fm.splitlines():
        line = raw.rstrip()
        if not line.strip() or line.strip().startswith("#"):
            continue
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_-]*)\s*:\s*(.*)$", line)
        if m:
            key, val = m.group(1), m.group(2).strip()
            cur_key = key
            if val == "":
                out[key] = []
            elif val.startswith("[") and val.endswith("]"):
                inner = val[1:-1].strip()
                out[key] = [v.strip().strip("'\"") for v in inner.split(",") if v.strip()]
            else:
                out[key] = val.strip("'\"")
        elif line.lstrip().startswith("- ") and cur_key:
            if not isinstance(out.get(cur_key), list):
                out[cur_key] = []
            out[cur_key].append(line.lstrip()[2:].strip().strip("'\""))
    return out


def tokens(text: str) -> list:
    """영문/숫자/한글 덩어리를 키워드로 뽑는다."""
    if not text:
        return []
    raw = re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]*|[가-힣]{2,}", text)
    out = []
    for t in raw:
        t = t.strip("._+-").lower()
        if len(t) < 2 or t in STOP:
            continue
        out.append(t)
    return out


def guess_domain(rel: str, name: str, category: str) -> str:
    hay = (rel + " " + name + " " + category).lower()
    for dom, needles in DOMAIN_RULES:
        for n in needles:
            if n in hay:
                return dom
    return "misc"


def add_synonyms(dom: str, blob: str, kw: set) -> None:
    low = blob.lower()
    for key, words in SYNONYMS.items():
        if key in low or any(w in low for w in words):
            if dom in ("invest", "invest") and key in ("study", "ops"):
                continue  # 도메인 교차 오염 방지
            kw.update(words)


def classify(path: str, rel: str, status: str, usage: dict) -> dict:
    fm = read_frontmatter(path)
    name = str(fm.get("name") or os.path.basename(os.path.dirname(path))).strip()
    short = str(fm.get("index_description") or fm.get("description") or "").strip()
    long_desc = str(fm.get("description") or "").strip()
    category = str(fm.get("category") or "").strip()
    trig = fm.get("trigger") or fm.get("triggers") or []
    if isinstance(trig, str):
        trig = [trig]
    trig = [str(t).strip() for t in trig if str(t).strip()][:8]

    dom = guess_domain(rel, name, category)
    kw = set()
    kw.update(tokens(name.replace("/", " ").replace("-", " ")))
    kw.update(tokens(short)[:14])
    kw.update(tokens(long_desc)[:14])
    for t in trig:
        kw.update(tokens(t)[:4])
    kw.update(tokens(rel.replace("/", " ").replace("-", " "))[:8])
    add_synonyms(dom, name + " " + short + " " + rel, kw)
    kw.discard(name.lower())

    u = usage.get(name, {}) if isinstance(usage, dict) else {}
    try:
        use_count = int(u.get("use_count") or 0)
    except (TypeError, ValueError):
        use_count = 0
    last_used = u.get("last_used_at") or u.get("last_viewed_at") or ""

    return {
        "name": name,
        "id": rel.replace("/SKILL.md", ""),
        "title": name.replace("-", " "),
        "desc": short[:240],
        "path": path.replace(HOME, "~", 1),
        "domain": dom,
        "status": status,
        "keywords": sorted(kw)[:28],
        "triggers": trig,
        "use_count": use_count,
        "last_used": str(last_used)[:10],
        "bytes": os.path.getsize(path),
    }


def walk_root(root: str, status_for, out: list, skip_trash: bool = False):
    if not os.path.isdir(root):
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        rel_dir = os.path.relpath(dirpath, root)
        if skip_trash and "_prev_trash" in rel_dir.split(os.sep):
            dirnames[:] = []
            continue
        if "SKILL.md" not in filenames:
            continue
        p = os.path.join(dirpath, "SKILL.md")
        rel = os.path.join("", rel_dir, "SKILL.md").lstrip(os.sep) if rel_dir != "." else "SKILL.md"
        st = status_for(rel)
        if st is None:
            continue
        out.append(classify(p, rel, st, usage_global))


def build(out_path: str) -> dict:
    global usage_global
    usage_global = {}
    try:
        usage_global = json.load(open(USAGE, encoding="utf-8"))
    except Exception:
        usage_global = {}
    if not isinstance(usage_global, dict):
        usage_global = {}

    skills: list = []

    def status_active(rel: str):
        if rel.split(os.sep)[0] == ".archive":
            return "archive_in_tree"   # 아직 트리 안(카탈로그 로드 대상)
        return "active"

    walk_root(SKILLS, status_active, skills)

    for root, st in ARCHIVE_ROOTS:
        def status_arch(rel: str, st=st):
            if "_prev_trash" in rel.split(os.sep)[:2]:
                return None           # 휴지통 잔해는 검색 대상에서 제외
            if rel.split(os.sep)[0] == "_prev_archive":
                return "archive_prev"
            return st
        walk_root(root, status_arch, skills)

    # 중복(id 기준) 정리
    seen = {}
    for s in skills:
        key = s["id"]
        if key not in seen:
            seen[key] = s
    skills = sorted(seen.values(), key=lambda s: (s["status"] != "active", s["domain"], s["name"]))

    resources = []
    for title, path, dom, kws in RESOURCES:
        if os.path.exists(path):
            resources.append({
                "name": os.path.basename(path.rstrip("/")),
                "title": title,
                "path": path,
                "domain": dom,
                "kind": "resource",
                "type": "dir" if os.path.isdir(path) else "file",
                "keywords": kws,
            })

    domains: dict = {}
    for s in skills:
        d = domains.setdefault(s["domain"], {"active": 0, "archived": 0})
        if s["status"] == "active":
            d["active"] += 1
        else:
            d["archived"] += 1

    idx = {
        "version": 1,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "generator": "~/.hermes/skills/meta/skill-router/build_skill_index.py",
        "sources": {
            "active_root": SKILLS,
            "archive_roots": [r for r, _ in ARCHIVE_ROOTS],
            "usage_file": USAGE,
        },
        "counts": {
            "total": len(skills),
            "active": sum(1 for s in skills if s["status"] == "active"),
            "archive_in_tree": sum(1 for s in skills if s["status"] == "archive_in_tree"),
            "archived": sum(1 for s in skills if s["status"].startswith("archive")),
            "resources": len(resources),
            "by_domain": domains,
        },
        "howto": "검색은 find_skill.py · 본문은 skill_view(name) 또는 path 읽기 (인덱스는 목차일 뿐)",
        "skills": skills,
        "resources": resources,
    }

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    if os.path.exists(out_path):
        shutil.copy2(out_path, out_path + ".bak_" + time.strftime("%Y%m%d_%H%M%S"))
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(idx, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out_path)

    # 한 줄 요약(사람·LLM이 도메인 단위로 훑을 때)
    minp = os.path.join(os.path.dirname(out_path), "skill_index.min.jsonl")
    with open(minp, "w", encoding="utf-8") as f:
        for s in skills:
            f.write(json.dumps({"id": s["id"], "d": s["domain"], "s": s["status"][:3],
                                "u": s["use_count"], "t": s["desc"][:90]}, ensure_ascii=False) + "\n")

    # 통계 문서
    statp = os.path.join(os.path.dirname(out_path), "skill_index.stats.md")
    lines = [
        "# 스킬 인덱스 통계",
        "",
        f"- 생성: {idx['generated_at']} (build_skill_index.py)",
        f"- 전체 {idx['counts']['total']}개 = 활성 {idx['counts']['active']}"
        f" + 트리내 아카이브 {idx['counts']['archive_in_tree']}"
        f" + 아카이브 {idx['counts']['archived']}",
        f"- 자료 자산(resources) {len(resources)}개",
        "",
        "| 도메인 | 활성 | 아카이브 |",
        "|---|---|---|",
    ]
    for d, c in sorted(domains.items(), key=lambda kv: -(kv[1]["active"] + kv[1]["archived"])):
        lines.append(f"| {d} | {c['active']} | {c['archived']} |")
    lines += ["", "## 활성 스킬 목록", ""]
    for s in skills:
        if s["status"] == "active":
            lines.append(f"- `{s['id']}` (사용 {s['use_count']}회, 최근 {s['last_used'] or '-'}) — {s['desc'][:80]}")
    open(statp, "w", encoding="utf-8").write("\n".join(lines) + "\n")
    return idx


def main():
    ap = argparse.ArgumentParser(description="헤르메스 스킬 목차(skill_index.json) 생성")
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    idx = build(a.out)
    if not a.quiet:
        c = idx["counts"]
        print(f"OK {a.out}")
        print(f"total={c['total']} active={c['active']} archive_in_tree={c['archive_in_tree']} "
              f"archived={c['archived']} resources={c['resources']}")
        for d, n in sorted(c["by_domain"].items(), key=lambda kv: -(kv[1]["active"] + kv[1]["archived"])):
            print(f"  {d:10s} active={n['active']:3d} archived={n['archived']:3d}")


if __name__ == "__main__":
    main()
