#!/usr/bin/env python3
"""research_pipeline.py — 리서치 4부품 단일 흐름 (261226-P0-QB-ADD-RC-RESEARCH4)

한 번의 질문으로 흩어져 있던 4개 기존 부품을 순서대로 하나의 흐름으로 연결한다(LLM 호출 0 · 무료).
  1) searxng   : ~/.hermes/services/searxng/search.py — 온디맨드 검색(Sablier 절전 해제 + Redis 12h 캐시)
  2) yt_dlp    : 유튜브 결과의 메타·자막(VTT) 수집 (yt-dlp -J / --write-auto-subs)
  3) smart_capture : archive/oneoff_scripts_2026-12-24/yt_smart_capture.py — VTT 타임스탬프에서
                     키워드 프레임 후보 선별 (--frames 를 붙이면 ffmpeg 1프레임 캡처까지)
  4) knowledge_graph : scripts/knowledge_base/knowledge_graph.py — 질문·출처·영상을 노드·엣지로
                       적재하고 관련 개념을 조회(state/research_knowledge_graph.json)

사용법)
  python3 ~/.hermes/scripts/research_pipeline.py "질문" [--limit 5] [--yt-limit 2] [--json]
  python3 ~/.hermes/scripts/research_pipeline.py --url "https://youtu.be/..." [--frames]
  python3 ~/.hermes/scripts/research_pipeline.py --selftest     # 네트워크 없이 배선 자체 점검

환경변수)
  RESEARCH_KG_PATH   지식그래프 저장 경로(기본 ~/.hermes/state/research_knowledge_graph.json)
  RESEARCH_PIPE_V1=0 즉시 롤백(아무것도 하지 않고 종료)
"""
from __future__ import annotations

import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HOME = Path.home()
_SCRIPT_HERMES = Path(__file__).resolve().parent.parent
HERMES = Path(os.environ.get("HERMES_HOME", str(_SCRIPT_HERMES if (_SCRIPT_HERMES / "scripts").is_dir() else HOME / ".hermes")))
SCRIPTS = HERMES / "scripts"
SEARX_CLIENT = HERMES / "services" / "searxng" / "search.py"
SMART_CAPTURE = HERMES / "archive" / "oneoff_scripts_2026-12-24" / "yt_smart_capture.py"
KG_PATH = Path(os.environ.get("RESEARCH_KG_PATH",
                              str(HERMES / "state" / "research_knowledge_graph.json")))
YTDLP = shutil.which("yt-dlp") or str(HERMES / "hermes-agent/.venv/bin/yt-dlp")
FFMPEG = shutil.which("ffmpeg") or "ffmpeg"
BGUTIL_URL = os.environ.get("BGUTIL_URL", "http://127.0.0.1:4416")
BGUTIL_EXTRACTOR = f"youtubepot-bgutilhttp:base_url={BGUTIL_URL}" if BGUTIL_URL else ""
SEARXNG_REDIS_HOST = os.environ.get("SEARXNG_REDIS_HOST", "127.0.0.1")
SEARXNG_REDIS_PORT = int(os.environ.get("SEARXNG_REDIS_PORT", "18143"))
# yuvomi(:18114)는 가족 플래너(일정·할일·가계부) 독립 서비스로 헬스 체크만 참조
YUVOMI_URL = os.environ.get("YUVOMI_URL", "http://127.0.0.1:18114")

EN_KEYWORDS = ["chart", "graph", "diagram", "figure", "table", "slide", "as you can see",
               "structure", "formula", "signal", "zone", "support", "resistance", "example"]

YT_RE = re.compile(
    r"(?:https?://)?(?:www\.|m\.)?(?:youtube\.com/watch\?[^\s\"']*v=|youtu\.be/|youtube\.com/shorts/)"
    r"([A-Za-z0-9_-]{11})")


def _on() -> bool:
    return os.environ.get("RESEARCH_PIPE_V1", "1") != "0"


def _load_mod(name: str, path: Path):
    if not path.is_file():
        raise FileNotFoundError(str(path))
    spec = importlib.util.spec_from_file_location(name, str(path))
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def yt_id_of(text: str) -> str:
    m = YT_RE.search(str(text or ""))
    return m.group(1) if m else ""


# ── 1) searxng ────────────────────────────────────────────────────────────
def step_searxng(query: str, limit: int = 5, engines: str = "", no_cache: bool = False) -> list:
    q = (query or "").strip()
    if not q:
        return []
    mod = _load_mod("rp_searx_client", SEARX_CLIENT)
    ckey = "searx:cache:" + hashlib.sha1(
        f"{q}|{engines}|ko-KR|{limit}".encode("utf-8")).hexdigest()
    if not no_cache:
        try:
            cached = mod.cache_get(ckey)
            if cached is not None:
                return cached
        except Exception:
            pass
    mod.wake()
    res = mod.search(q, limit=limit, engines=engines, lang="ko-KR")
    if res and not no_cache:
        try:
            mod.cache_set(ckey, res)
        except Exception:
            pass
    return res or []


# ── 2) yt_dlp ─────────────────────────────────────────────────────────────
def _run_ytdlp(args: list[str], timeout: int = 45) -> subprocess.CompletedProcess:
    """bgutil-provider(:4416) POT 인자를 우선 적용하고 실패 시 기본 yt-dlp로 폴백."""
    cmd = [YTDLP, "--extractor-args", BGUTIL_EXTRACTOR, *args] if BGUTIL_EXTRACTOR else [YTDLP, *args]
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if p.returncode != 0 and BGUTIL_EXTRACTOR:
        p = subprocess.run([YTDLP, *args], capture_output=True, text=True, timeout=timeout)
    return p


def step_ytdlp_meta(video_id: str, timeout: int = 45) -> dict:
    url = f"https://www.youtube.com/watch?v={video_id}"
    try:
        p = _run_ytdlp(["-J", "--skip-download", "--no-warnings", url], timeout=timeout)
        if p.returncode != 0:
            return {"id": video_id, "url": url, "ok": False,
                    "error": (p.stderr or "")[-160:]}
        d = json.loads(p.stdout or "{}")
    except Exception as e:  # noqa: BLE001
        return {"id": video_id, "url": url, "ok": False,
                "error": f"{type(e).__name__}: {str(e)[:120]}"}
    caps = d.get("automatic_captions") or {}
    subs = d.get("subtitles") or {}
    langs = ([x for x in ("ko", "ko-orig", "en") if (x in subs or x in caps)]
             + [k for k in caps if k not in ("ko", "ko-orig", "en")][:3])
    return {"id": video_id, "url": url, "ok": True,
            "title": d.get("title") or "",
            "uploader": d.get("uploader") or d.get("channel") or "",
            "duration": int(d.get("duration") or 0),
            "subtitle_langs": langs[:4]}


# ── 3) smart_capture ──────────────────────────────────────────────────────
def _capture_frame(video_url: str, sec: int, out_jpg: Path, timeout: int = 60) -> bool:
    """영상 전체를 받지 않고 스트림 주소만 얻어 ffmpeg 로 1프레임만 캡처."""
    try:
        g = _run_ytdlp(["-g", "-f", "bv*[height<=720]/b", "--no-warnings", video_url],
                       timeout=timeout)
        if g.returncode != 0:
            return False
        stream = next((ln.strip() for ln in (g.stdout or "").splitlines()
                       if ln.strip().startswith("http")), "")
        if not stream:
            return False
        p = subprocess.run([FFMPEG, "-y", "-ss", str(int(sec)), "-i", stream, "-frames:v", "1",
                            "-q:v", "3", str(out_jpg)], capture_output=True, timeout=timeout)
        return p.returncode == 0 and out_jpg.is_file()
    except Exception:
        return False


def step_smart_capture(video_id: str, langs=None, max_frames: int = 3, min_gap: int = 20,
                       capture_frames: bool = False, out_dir: str = "", timeout: int = 90) -> dict:
    sc = _load_mod("rp_smart_capture", SMART_CAPTURE)
    tmp = Path(out_dir) if out_dir else Path(tempfile.mkdtemp(prefix="rp_cap_"))
    tmp.mkdir(parents=True, exist_ok=True)
    url = f"https://www.youtube.com/watch?v={video_id}"
    langs_s = ",".join(langs or ["ko", "ko-orig", "en"])
    try:
        _run_ytdlp(["--skip-download", "--write-auto-subs", "--write-subs",
                    "--sub-langs", langs_s, "--sub-format", "vtt", "--no-warnings",
                    "-o", str(tmp / "%(id)s.%(ext)s"), url], timeout=timeout)
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}", "targets": []}
    vtts = sorted(tmp.glob(f"{video_id}*.vtt"))
    if not vtts:
        return {"ok": False, "error": "no_vtt", "targets": [], "dir": str(tmp)}
    segs = sc.parse_vtt_segments(vtts[0].read_text(encoding="utf-8", errors="ignore"))
    if hasattr(sc, "merge_vtt_segments"):
        try:
            segs = sc.merge_vtt_segments(segs)
        except Exception:
            pass
    kw = list(getattr(sc, "DEFAULT_KEYWORDS", []) or [])
    targets = sc.select_targets(segs, kw, max_frames=max_frames, min_gap=min_gap) or []
    if not targets:
        # 자동자막이 영어로만 있을 때(ko 없음)는 영어 키워드로 한 번 더 고른다.
        targets = sc.select_targets(segs, kw + EN_KEYWORDS, max_frames=max_frames,
                                    min_gap=min_gap) or []
    frames = []
    if capture_frames:
        for t in targets:
            jpg = tmp / f"{video_id}_{int(t['sec']):05d}s.jpg"
            if _capture_frame(url, int(t["sec"]), jpg):
                frames.append(str(jpg))
    return {"ok": True, "vtt": str(vtts[0]), "segments": len(segs),
            "targets": targets[:max_frames], "frames": frames, "dir": str(tmp)}


# ── 4) knowledge_graph ────────────────────────────────────────────────────
def _kg_libs():
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    from knowledge_base.knowledge_graph import KnowledgeGraph
    from knowledge_base.knowledge_object import KnowledgeObject, KnowledgeObjectType, RelationshipType
    return KnowledgeGraph, KnowledgeObject, KnowledgeObjectType, RelationshipType


def step_knowledge_graph(query: str, sources: list, yt_metas: list, captures: list,
                         kg_path: str = "") -> dict:
    KnowledgeGraph, KnowledgeObject, KOT, RT = _kg_libs()
    path = Path(kg_path or str(KG_PATH))
    path.parent.mkdir(parents=True, exist_ok=True)
    graph = KnowledgeGraph.load(str(path)) if path.exists() else KnowledgeGraph()

    q_txt = (query or "").strip() or "(제목 없음)"
    q_id = "Q-" + hashlib.sha1(q_txt.encode("utf-8")).hexdigest()[:12]
    graph.upsert_node(KnowledgeObject(
        id=q_id, obj_type=KOT.CONCEPT, title=q_txt[:120], content=q_txt[:400]))
    added = []
    for s in sources or []:
        url = str(s.get("url") or "")
        if not url:
            continue
        sid = "SRC-" + hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]
        graph.upsert_node(KnowledgeObject(
            id=sid, obj_type=KOT.TEXT,
            title=(s.get("title") or url)[:120],
            content=(s.get("content") or "")[:300]))
        graph.add_edge(q_id, sid, RT.RELATED, weight=0.5)
        added.append(sid)
    for ym in yt_metas or []:
        if not ym.get("ok"):
            continue
        yid = "YT-" + str(ym["id"])
        graph.upsert_node(KnowledgeObject(
            id=yid, obj_type=KOT.TEXT,
            title=(ym.get("title") or ym["id"])[:120],
            content=f"{ym.get('uploader', '')} · {ym.get('duration', 0)}s · {ym.get('url', '')}"[:300],
            aliases=[str(ym["id"])]))
        graph.add_edge(q_id, yid, RT.RELATED, weight=0.6)
        added.append(yid)
    for cap in captures or []:
        if not cap.get("ok"):
            continue
        vid = cap.get("video_id") or ""
        yid = "YT-" + str(vid)
        for t in cap.get("targets") or []:
            tid = f"TS-{vid}-{int(t.get('sec', 0))}"
            graph.upsert_node(KnowledgeObject(
                id=tid, obj_type=KOT.EXAMPLE,
                title=f"{vid} @ {int(t.get('sec', 0))}s",
                content=(t.get("context") or t.get("reason") or "")[:300]))
            graph.add_edge(yid, tid, RT.PART_OF, weight=0.5)
            added.append(tid)
    graph.save(str(path))

    existing = []
    try:
        from knowledge_base.knowledge_registry import CanonicalRegistry
        reg = CanonicalRegistry()
        for o in (reg.search(q=q_txt[:24]) or [])[:5]:
            existing.append({"id": o.get("id"), "title": (o.get("title") or "")[:100]})
    except Exception:
        pass
    return {"query_id": q_id, "path": str(path),
            "nodes": graph.node_count(), "edges": graph.edge_count(),
            "related": graph.query_related(q_id)[:20],
            "added": added, "existing_registry": existing}


# ── 전체 흐름 ─────────────────────────────────────────────────────────────
def run(query: str, urls=None, limit: int = 5, yt_limit: int = 2, engines: str = "",
        no_cache: bool = False, frames: bool = False, max_frames: int = 3,
        kg_path: str = "", verbose: bool = True) -> dict:
    t0 = time.time()
    out = {"query": query, "ok": False, "steps": {}, "errors": []}

    # 1) 검색
    sources = []
    if query:
        try:
            sources = step_searxng(query, limit=limit, engines=engines, no_cache=no_cache)
            out["steps"]["searxng"] = {"count": len(sources)}
        except Exception as e:  # noqa: BLE001
            out["errors"].append(f"searxng: {type(e).__name__}: {str(e)[:120]}")
            out["steps"]["searxng"] = {"count": 0, "error": str(e)[:120]}

    # 2) 유튜브 대상 추리기 (검색 결과 + 직접 지정 URL)
    yt_ids = []
    for u in (urls or []):
        vid = yt_id_of(u) or (u if re.fullmatch(r"[A-Za-z0-9_-]{11}", str(u)) else "")
        if vid and vid not in yt_ids:
            yt_ids.append(vid)
    for s in sources:
        vid = yt_id_of(s.get("url", ""))
        if vid and vid not in yt_ids:
            yt_ids.append(vid)
    yt_ids = yt_ids[:max(0, yt_limit)]

    # 2-3) yt_dlp 메타 → smart_capture 타임스탬프
    yt_metas, captures = [], []
    for vid in yt_ids:
        meta = step_ytdlp_meta(vid)
        yt_metas.append(meta)
        if meta.get("ok"):
            cap = step_smart_capture(vid, langs=meta.get("subtitle_langs") or None,
                                     max_frames=max_frames, capture_frames=frames)
            cap["video_id"] = vid
            captures.append(cap)
    out["steps"]["yt_dlp"] = {"videos": len(yt_metas),
                              "ok": sum(1 for m in yt_metas if m.get("ok")),
                              "items": yt_metas}
    out["steps"]["smart_capture"] = {"videos": len(captures),
                                     "with_targets": sum(1 for c in captures
                                                         if c.get("ok") and c.get("targets")),
                                     "items": [{k: c.get(k) for k in
                                                ("video_id", "ok", "error", "segments",
                                                 "targets", "frames", "dir")}
                                               for c in captures]}

    # 4) 지식그래프 적재·조회
    try:
        kg = step_knowledge_graph(query, sources, yt_metas, captures, kg_path=kg_path)
        out["steps"]["knowledge_graph"] = {k: kg[k] for k in
                                           ("query_id", "path", "nodes", "edges",
                                            "related", "existing_registry")}
        out["knowledge_graph_added"] = kg["added"]
    except Exception as e:  # noqa: BLE001
        out["errors"].append(f"knowledge_graph: {type(e).__name__}: {str(e)[:120]}")
        out["steps"]["knowledge_graph"] = {"error": str(e)[:200]}

    out["sources"] = [{"title": s.get("title"), "url": s.get("url"),
                       "engine": s.get("engine")} for s in sources]
    out["elapsed_s"] = round(time.time() - t0, 1)
    out["ok"] = bool(sources) or bool(yt_metas)
    if verbose:
        print(f"[research_pipeline] query={query!r} ok={out['ok']} elapsed={out['elapsed_s']}s")
        for s in out["sources"]:
            print(f"  1) 검색: {str(s.get('title'))[:70]} — {s.get('url')}")
        for m in yt_metas:
            print(f"  2) yt_dlp: {m.get('id')} ok={m.get('ok')} "
                  f"{str(m.get('title') or m.get('error'))[:60]} ({m.get('duration', 0)}s)")
        for c in captures:
            print(f"  3) smart_capture: {c.get('video_id')} ok={c.get('ok')} "
                  f"segments={c.get('segments')} targets={len(c.get('targets') or [])} "
                  f"frames={len(c.get('frames') or [])}")
        kgs = out["steps"].get("knowledge_graph") or {}
        print(f"  4) knowledge_graph: nodes={kgs.get('nodes')} edges={kgs.get('edges')} "
              f"path={kgs.get('path')}")
        if out["errors"]:
            print("  ! errors:", "; ".join(out["errors"])[:300])
    return out


# ── selftest (네트워크 없이 4부품 배선 확인) ─────────────────────────────
def selftest() -> int:
    checks = {}
    # 1) searxng 클라이언트 모듈 로드 + 함수 존재
    try:
        sc = _load_mod("rp_selftest_searx", SEARX_CLIENT)
        checks["searxng"] = all(hasattr(sc, f) for f in ("search", "wake", "cache_get", "cache_set"))
    except Exception as e:  # noqa: BLE001
        checks["searxng"] = f"ERR {type(e).__name__}: {str(e)[:80]}"
    # 2) yt-dlp 바이너리 실행
    try:
        p = subprocess.run([YTDLP, "--version"], capture_output=True, text=True, timeout=15)
        checks["yt_dlp"] = (p.returncode == 0 and bool(p.stdout.strip()))
    except Exception as e:  # noqa: BLE001
        checks["yt_dlp"] = f"ERR {type(e).__name__}: {str(e)[:80]}"
    # 3) smart_capture: 합성 VTT → 키워드 타임스탬프 선별
    try:
        cap = _load_mod("rp_selftest_cap", SMART_CAPTURE)
        vtt = ("WEBVTT\n\n00:00:01.000 --> 00:00:04.000\n오늘은 차트 보시면 됩니다\n\n"
               "00:00:30.000 --> 00:00:33.000\n이 그림이 핵심 구조입니다\n")
        segs = cap.parse_vtt_segments(vtt)
        tg = cap.select_targets(segs, list(getattr(cap, "DEFAULT_KEYWORDS", []) or ["차트"]),
                                max_frames=3, min_gap=5)
        checks["smart_capture"] = (len(segs) == 2 and len(tg) >= 1)
    except Exception as e:  # noqa: BLE001
        checks["smart_capture"] = f"ERR {type(e).__name__}: {str(e)[:80]}"
    # 4) knowledge_graph: 임시 파일에 노드·엣지 적재 후 조회 (실제 상태 파일 안 건드림)
    try:
        with tempfile.TemporaryDirectory(prefix="rp_selftest_kg_") as td:
            kg = step_knowledge_graph("자체점검 질문", [{"title": "예시 출처", "url": "https://example.com/a",
                                                      "content": "본문"}],
                                      [{"id": "dQw4w9WgXcQ", "ok": True, "title": "예시 영상",
                                        "uploader": "t", "duration": 10, "url": "https://youtu.be/dQw4w9WgXcQ"}],
                                      [], kg_path=str(Path(td) / "kg.json"))
            checks["knowledge_graph"] = (kg["nodes"] >= 3 and kg["edges"] >= 2
                                         and bool(kg["related"]))
    except Exception as e:  # noqa: BLE001
        checks["knowledge_graph"] = f"ERR {type(e).__name__}: {str(e)[:80]}"

    # 5) 고립 부품 배선 확인 (bgutil-provider:4416, searxng-redis:18143, yuvomi:18114)
    checks["isolated_services"] = (
        "youtubepot-bgutilhttp" in BGUTIL_EXTRACTOR
        and "4416" in BGUTIL_EXTRACTOR
        and SEARXNG_REDIS_PORT == 18143
        and "18114" in YUVOMI_URL
    )
    services_live = {}
    for name, url in (("bgutil", f"{BGUTIL_URL}/ping"), ("yuvomi", f"{YUVOMI_URL}/health")):
        try:
            with urllib.request.urlopen(url, timeout=1.5) as r:
                services_live[name] = (r.status == 200)
        except Exception:
            services_live[name] = False

    ok = all(v is True for v in checks.values())
    print(json.dumps({"selftest": checks, "services_live": services_live, "ok": ok}, ensure_ascii=False))
    return 0 if ok else 1


def main() -> int:
    if not _on():
        print("RESEARCH_PIPE_V1=0 — 롤백 중")
        return 0
    ap = argparse.ArgumentParser(description="리서치 4부품 단일 흐름(searxng→yt_dlp→smart_capture→knowledge_graph)")
    ap.add_argument("query", nargs="?", default="")
    ap.add_argument("--url", action="append", default=[], help="유튜브 URL/영상ID 직접 지정(반복 가능)")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--yt-limit", dest="yt_limit", type=int, default=2)
    ap.add_argument("--engines", default="")
    ap.add_argument("--no-cache", dest="no_cache", action="store_true")
    ap.add_argument("--frames", action="store_true", help="ffmpeg 로 실제 1프레임 캡처까지 수행")
    ap.add_argument("--max-frames", dest="max_frames", type=int, default=3)
    ap.add_argument("--kg-path", dest="kg_path", default="")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    if not a.query and not a.url:
        ap.error("query 또는 --url 이 필요합니다")
    res = run(a.query, urls=a.url, limit=a.limit, yt_limit=a.yt_limit, engines=a.engines,
              no_cache=a.no_cache, frames=a.frames, max_frames=a.max_frames,
              kg_path=a.kg_path, verbose=not a.json)
    if a.json:
        print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())
