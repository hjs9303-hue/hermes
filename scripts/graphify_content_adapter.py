#!/usr/bin/env python3
"""0토큰 공부·투자 개념 그래프 어댑터 (graphify 방식 로컬 그래프, 외부 API 키 없음).

티켓: 261222-82 [승인 재발행 261222-OSS-W2-GRAPH]
- study 도메인: study_jinri_concepts.json(《기계의 진리》·철도왕) + study_hwp_summary_index.json(있을 때)
- invest 도메인: 투자 교과서(.md) + 투자 지식 프로필(.md/.json) + 전략 팩 키워드
- 물리 분리: study / invest 그래프 파일을 별도 경로(graphify_study.json / graphify_invest.json)로 저장·조회
- 롤백 스위치: GRAPH_ADAPT_V1=0 이면 즉시 비활성 응답 반환(파일 미생성/미수정)
"""
from __future__ import annotations

import argparse
import collections
import datetime
import json
import os
import re
import sys
import tempfile
from pathlib import Path

VERSION = "1.0.0"
FLAG_ENV = "GRAPH_ADAPT_V1"

INVEST_CORE_TERMS = (
    "VR", "밸류리밸런싱", "무한매수법", "리밸런싱", "현금 풀", "안전 하한선",
    "밴드", "상단 밴드", "하단 밴드", "TQQQ", "SOXL", "ETF", "RSI", "EMA",
    "ICT", "FVG", "IFVG", "OB", "오더블록", "유동성", "스윕", "BOS", "CHoCH",
    "MSS", "POI", "EQH", "EQL", "비트코인", "이더리움", "스테이킹", "스마트 컨트랙트",
    "디파이", "금리", "유동성 회수", "손절", "분할매수", "백테스트",
)

STOPWORDS = {
    "있다", "없다", "하는", "되는", "이다", "한다", "된다", "것이다", "수", "등",
    "및", "또는", "그리고", "하지만", "그러나", "때문에", "통해", "대한", "위해",
    "한눈에 이해하기", "핵심 주장", "내용을 쉽게 풀어 설명", "핵심 논리",
    "화자의 전망과 주장", "판단으로 잇기", "복습 질문", "참고", "출처",
}


def resolve_hermes_home() -> Path:
    env_home = os.environ.get("HERMES_HOME")
    if env_home:
        return Path(env_home)
    candidate = Path.home() / ".hermes"
    if candidate.is_dir():
        return candidate
    fallback = Path("/home/fred9303/.hermes")
    if fallback.is_dir():
        return fallback
    return candidate


def flag_on(env: dict | None = None) -> bool:
    env = os.environ if env is None else env
    raw = str(env.get(FLAG_ENV, "1")).strip().lower()
    return raw not in ("0", "false", "off", "no", "")


def disabled_payload(domain: str = "all") -> dict:
    return {
        "enabled": False,
        "flag": FLAG_ENV,
        "domain": domain,
        "reason": f"{FLAG_ENV}=0 롤백 스위치 비활성",
        "nodes": [],
        "edges": [],
    }


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _atomic_write_json(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _extract_study_terms(concept: dict) -> list[str]:
    terms: list[str] = []
    for kw in concept.get("keywords") or []:
        s = str(kw).strip()
        if s and s not in terms:
            terms.append(s)
    title = str(concept.get("title") or "").strip()
    if title and title not in terms:
        terms.append(title)
    body = str(concept.get("body_md") or "")
    for m in re.findall(r"\*\*([^*]{2,28})\*\*", body):
        t = m.strip(" .,:;·-—")
        if t and t not in STOPWORDS and t not in terms and len(terms) < 12:
            terms.append(t)
    return terms


def build_study_graph(hermes_home: Path, out_path: Path | None = None) -> dict:
    if not flag_on():
        return disabled_payload("study")

    data_dir = hermes_home / "services/runtime/dashboard/data"
    jinri_path = data_dir / "study_jinri_concepts.json"
    if not jinri_path.is_file():
        raise FileNotFoundError(f"study_jinri_concepts.json 없음: {jinri_path}")

    raw = json.loads(jinri_path.read_text(encoding="utf-8"))
    concepts = raw.get("concepts") or []

    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    kw_to_concepts: dict[str, list[str]] = collections.defaultdict(list)
    unit_to_concepts: dict[str, list[str]] = collections.defaultdict(list)

    def add_node(nid: str, ntype: str, label: str, **extra) -> None:
        if nid not in nodes:
            nodes[nid] = {"id": nid, "type": ntype, "label": label, "domain": "study", **extra}

    for c in concepts:
        cid = str(c.get("concept_id") or "").strip()
        if not cid:
            continue
        title = str(c.get("title") or cid).strip()
        cat = str(c.get("category") or "기타").strip()
        unit_id = str(c.get("unit_id") or "").strip()
        unit_title = str(c.get("unit_title") or "").strip()
        source = str(c.get("source") or "진리해설 개념사전").strip()
        terms = _extract_study_terms(c)

        add_node(cid, "concept", title, category=cat, unit_id=unit_id, source=source, keywords=terms)
        cat_id = f"cat:{cat}"
        add_node(cat_id, "category", cat)
        edges.append({"src": cid, "dst": cat_id, "rel": "belongs_to_category"})

        if unit_id:
            uid = f"unit:{unit_id}"
            add_node(uid, "unit", unit_title or unit_id, category=cat)
            edges.append({"src": cid, "dst": uid, "rel": "belongs_to_unit"})
            unit_to_concepts[uid].append(cid)

        for t in terms:
            kid = f"kw:{t}"
            add_node(kid, "keyword", t)
            edges.append({"src": cid, "dst": kid, "rel": "has_keyword"})
            kw_to_concepts[kid].append(cid)

    # 철도왕 요약 색인 보조 연결 (study 도메인 내부)
    hwp_idx = data_dir / "study_hwp_summary_index.json"
    hwp_count = 0
    if hwp_idx.is_file():
        try:
            hwp_data = json.loads(hwp_idx.read_text(encoding="utf-8"))
            items = hwp_data if isinstance(hwp_data, list) else (hwp_data.get("items") or hwp_data.get("entries") or [])
            for idx, item in enumerate(items[:200]):
                if not isinstance(item, dict):
                    continue
                ttl = str(item.get("title") or item.get("unit_title") or item.get("name") or "").strip()
                if not ttl:
                    continue
                hwp_count += 1
                hid = f"hwp:{idx}"
                add_node(hid, "study_summary", ttl, source="study_hwp_summary_index")
                for kw in (item.get("keywords") or []):
                    ks = str(kw).strip()
                    if ks:
                        kid = f"kw:{ks}"
                        add_node(kid, "keyword", ks)
                        edges.append({"src": hid, "dst": kid, "rel": "has_keyword"})
                        kw_to_concepts[kid].append(hid)
        except Exception:
            pass

    # 동일 키워드 공유 개념 간 연결 (상한 15개/키워드)
    shared_edges = 0
    for kid, cids in kw_to_concepts.items():
        if 2 <= len(cids) <= 15:
            for i in range(len(cids)):
                for j in range(i + 1, len(cids)):
                    edges.append({"src": cids[i], "dst": cids[j], "rel": "shares_keyword", "via": kid})
                    shared_edges += 1

    payload = {
        "schema": "graphify_content_adapter/v1",
        "domain": "study",
        "enabled": True,
        "generated_at": _now_iso(),
        "zero_token": True,
        "sources": {
            "study_jinri_concepts": str(jinri_path),
            "study_hwp_summary_index": str(hwp_idx) if hwp_count else "",
        },
        "stats": {
            "concepts": len(concepts),
            "hwp_entries": hwp_count,
            "nodes": len(nodes),
            "edges": len(edges),
            "shared_keyword_edges": shared_edges,
        },
        "nodes": list(nodes.values()),
        "edges": edges,
    }
    if out_path is not None:
        _atomic_write_json(out_path, payload)
    return payload


def _parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    parts = text.split("---", 2)
    if len(parts) < 3:
        return {}, text
    meta = {}
    for ln in parts[1].splitlines():
        if ":" in ln:
            k, v = ln.split(":", 1)
            meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, parts[2]


def _extract_invest_keywords(text: str, meta: dict) -> list[str]:
    found: list[str] = []

    def add(term: str) -> None:
        t = re.sub(r"\s+", " ", term).strip(" .,:;·-—#*`[]()")
        if len(t) < 2 or len(t) > 40 or t in STOPWORDS:
            return
        if t not in found:
            found.append(t)

    for term in INVEST_CORE_TERMS:
        if term.lower() in text.lower() or term.lower() in str(meta.get("title", "")).lower():
            add(term)

    for h in re.findall(r"^#{1,3}\s+(.+)$", text, flags=re.MULTILINE):
        add(h)

    for b in re.findall(r"\*\*([^*]{2,32})\*\*", text):
        add(b)
        if len(found) >= 24:
            break

    return found[:24]


def build_invest_graph(hermes_home: Path, out_path: Path | None = None) -> dict:
    if not flag_on():
        return disabled_payload("invest")

    tb_dir = hermes_home / "knowledge/textbooks/investment"
    inv_dir = hermes_home / "knowledge/investment"
    packs_dir = hermes_home / "scripts/packs"

    nodes: dict[str, dict] = {}
    edges: list[dict] = []
    kw_to_docs: dict[str, list[str]] = collections.defaultdict(list)
    doc_count = 0

    def add_node(nid: str, ntype: str, label: str, **extra) -> None:
        if nid not in nodes:
            nodes[nid] = {"id": nid, "type": ntype, "label": label, "domain": "invest", **extra}

    md_files: list[Path] = []
    if tb_dir.is_dir():
        md_files.extend(sorted(tb_dir.glob("*.md")))
    if inv_dir.is_dir():
        md_files.extend(sorted(inv_dir.glob("*.md")))

    for p in md_files:
        txt = p.read_text(encoding="utf-8", errors="ignore")
        meta, body = _parse_frontmatter(txt)
        title = meta.get("title") or p.stem
        channel = meta.get("channel") or ("투자교본" if p.parent == inv_dir else "투자교재")
        did = f"doc:{p.stem}"
        kws = _extract_invest_keywords(body, meta)
        add_node(did, "invest_doc", title, channel=channel, path=str(p), keywords=kws)
        doc_count += 1

        cid = f"cat:{channel}"
        add_node(cid, "channel", channel)
        edges.append({"src": did, "dst": cid, "rel": "in_channel"})

        for kw in kws:
            kid = f"kw:{kw}"
            add_node(kid, "keyword", kw)
            edges.append({"src": did, "dst": kid, "rel": "has_keyword"})
            kw_to_docs[kid].append(did)

    if inv_dir.is_dir():
        for jp in sorted(inv_dir.glob("*.json")):
            try:
                jdata = json.loads(jp.read_text(encoding="utf-8", errors="ignore"))
            except Exception:
                continue
            if not isinstance(jdata, dict):
                continue
            title = str(jdata.get("channel_name") or jdata.get("name") or jp.stem)
            did = f"profile:{jp.stem}"
            kws = []
            for key in ("keywords", "core_concepts", "themes", "tags"):
                vals = jdata.get(key)
                if isinstance(vals, list):
                    for v in vals[:12]:
                        s = str(v).strip()
                        if s and s not in kws:
                            kws.append(s)
            add_node(did, "invest_profile", title, path=str(jp), keywords=kws)
            doc_count += 1
            for kw in kws:
                kid = f"kw:{kw}"
                add_node(kid, "keyword", kw)
                edges.append({"src": did, "dst": kid, "rel": "has_keyword"})
                kw_to_docs[kid].append(did)

    pack_file = packs_dir / "pack_vr_mummae.py"
    if pack_file.is_file():
        ptxt = pack_file.read_text(encoding="utf-8", errors="ignore")
        did = "pack:vr_mummae"
        kws = _extract_invest_keywords(ptxt, {"title": "VR · 무한매수법 실전 교과서"})
        add_node(did, "invest_pack", "VR · 무한매수법 실전 교과서", path=str(pack_file), keywords=kws)
        doc_count += 1
        for kw in kws:
            kid = f"kw:{kw}"
            add_node(kid, "keyword", kw)
            edges.append({"src": did, "dst": kid, "rel": "has_keyword"})
            kw_to_docs[kid].append(did)

    shared_edges = 0
    for kid, dids in kw_to_docs.items():
        if 2 <= len(dids) <= 20:
            for i in range(len(dids)):
                for j in range(i + 1, len(dids)):
                    edges.append({"src": dids[i], "dst": dids[j], "rel": "shares_keyword", "via": kid})
                    shared_edges += 1

    payload = {
        "schema": "graphify_content_adapter/v1",
        "domain": "invest",
        "enabled": True,
        "generated_at": _now_iso(),
        "zero_token": True,
        "sources": {
            "textbooks_investment": str(tb_dir),
            "knowledge_investment": str(inv_dir),
            "pack_vr_mummae": str(pack_file) if pack_file.is_file() else "",
        },
        "stats": {
            "documents": doc_count,
            "nodes": len(nodes),
            "edges": len(edges),
            "shared_keyword_edges": shared_edges,
        },
        "nodes": list(nodes.values()),
        "edges": edges,
    }
    if out_path is not None:
        _atomic_write_json(out_path, payload)
    return payload


def query_graph(graph_path: Path, keyword: str, limit: int = 10) -> dict:
    if not flag_on():
        return disabled_payload("query")
    if not graph_path.is_file():
        return {"enabled": True, "found": 0, "matches": [], "error": f"그래프 없음: {graph_path}"}
    data = json.loads(graph_path.read_text(encoding="utf-8"))
    q = keyword.strip().lower()
    nodes_by_id = {n["id"]: n for n in data.get("nodes", [])}
    matched_ids = [
        n["id"]
        for n in data.get("nodes", [])
        if q in str(n.get("label", "")).lower()
        or any(q in str(k).lower() for k in (n.get("keywords") or []))
    ]
    matched_set = set(matched_ids)
    neighbors: dict[str, list[dict]] = collections.defaultdict(list)
    for e in data.get("edges", []):
        if e["src"] in matched_set and e["dst"] in nodes_by_id:
            neighbors[e["src"]].append({"rel": e["rel"], "target": nodes_by_id[e["dst"]]["label"]})
        elif e["dst"] in matched_set and e["src"] in nodes_by_id:
            neighbors[e["dst"]].append({"rel": e["rel"], "target": nodes_by_id[e["src"]]["label"]})

    results = []
    for nid in matched_ids[:limit]:
        n = nodes_by_id[nid]
        results.append({
            "id": nid,
            "type": n["type"],
            "label": n["label"],
            "domain": n.get("domain"),
            "neighbors": neighbors.get(nid, [])[:8],
        })
    return {
        "enabled": True,
        "domain": data.get("domain"),
        "query": keyword,
        "found": len(matched_ids),
        "matches": results,
    }


def selftest(hermes_home: Path) -> int:
    # 1) GRAPH_ADAPT_V1=0 롤백 스위치 검증
    old = os.environ.get(FLAG_ENV)
    try:
        os.environ[FLAG_ENV] = "0"
        off_res = build_study_graph(hermes_home)
        assert off_res["enabled"] is False, "GRAPH_ADAPT_V1=0 비활성 실패"
        off_inv = build_invest_graph(hermes_home)
        assert off_inv["enabled"] is False, "GRAPH_ADAPT_V1=0 invest 비활성 실패"
    finally:
        if old is None:
            os.environ.pop(FLAG_ENV, None)
        else:
            os.environ[FLAG_ENV] = old

    # 2) 임시 폴더에 study / invest 물리 분리 생성 및 조회 검증
    with tempfile.TemporaryDirectory() as td:
        tdir = Path(td)
        s_out = tdir / "graphify_study.json"
        i_out = tdir / "graphify_invest.json"
        s_res = build_study_graph(hermes_home, s_out)
        i_res = build_invest_graph(hermes_home, i_out)

        assert s_res["enabled"] and s_res["domain"] == "study"
        assert i_res["enabled"] and i_res["domain"] == "invest"
        assert s_res["stats"]["concepts"] > 0
        assert i_res["stats"]["documents"] > 0
        assert s_out.is_file() and i_out.is_file()

        # 도메인 교차 오염 없음 확인
        assert all(n["domain"] == "study" for n in s_res["nodes"])
        assert all(n["domain"] == "invest" for n in i_res["nodes"])

        sq = query_graph(s_out, "결정구조", limit=5)
        iq = query_graph(i_out, "VR", limit=5)
        assert sq["found"] > 0, f"study 조회 실패: {sq}"
        assert iq["found"] > 0, f"invest 조회 실패: {iq}"

    print(
        f"GRAPH_ADAPT_SELFTEST_OK "
        f"study(concepts={s_res['stats']['concepts']},nodes={s_res['stats']['nodes']},edges={s_res['stats']['edges']}) "
        f"invest(docs={i_res['stats']['documents']},nodes={i_res['stats']['nodes']},edges={i_res['stats']['edges']}) "
        f"rollback=OK isolation=OK"
    )
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="0토큰 공부·투자 개념 그래프 어댑터")
    ap.add_argument("--domain", choices=("study", "invest", "all"), default="all")
    ap.add_argument("--out-dir", help="출력 폴더 (기본: ~/.hermes/state)")
    ap.add_argument("--query", help="키워드 조회")
    ap.add_argument("--limit", type=int, default=10)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    hermes_home = resolve_hermes_home()
    out_dir = Path(args.out_dir) if args.out_dir else (hermes_home / "state")

    if args.selftest:
        return selftest(hermes_home)

    if not flag_on():
        print(json.dumps(disabled_payload(args.domain), ensure_ascii=False))
        return 0

    if args.query:
        if args.domain == "all":
            res = {
                "study": query_graph(out_dir / "graphify_study.json", args.query, args.limit),
                "invest": query_graph(out_dir / "graphify_invest.json", args.query, args.limit),
            }
        else:
            res = query_graph(out_dir / f"graphify_{args.domain}.json", args.query, args.limit)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0

    summary = {}
    if args.domain in ("study", "all"):
        s = build_study_graph(hermes_home, out_dir / "graphify_study.json")
        summary["study"] = s["stats"]
    if args.domain in ("invest", "all"):
        i = build_invest_graph(hermes_home, out_dir / "graphify_invest.json")
        summary["invest"] = i["stats"]
    print(json.dumps({"enabled": True, "out_dir": str(out_dir), "summary": summary}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
