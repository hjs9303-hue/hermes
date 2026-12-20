#!/usr/bin/env python3
import argparse, json, pathlib
MAP_P = pathlib.Path.home() / ".hermes/runtime/state/investigation_map.json"
IDX_P = pathlib.Path.home() / ".hermes/skills/meta/skill-router/skill_index.json"
def main():
    ap = argparse.ArgumentParser(description="Unified lookup across investigation_map.json and skill_index.json")
    ap.add_argument("query")
    args = ap.parse_args()
    q = args.query.lower()
    m = json.loads(MAP_P.read_text(encoding="utf-8"))
    hits_m = {k: v for k, v in m.items() if q in k.lower() or q in json.dumps(v, ensure_ascii=False).lower()}
    hits_s = []
    if IDX_P.exists():
        s = json.loads(IDX_P.read_text(encoding="utf-8"))
        items = s if isinstance(s, list) else s.get("skills", [])
        hits_s = [it.get("name") for it in items if q in json.dumps(it, ensure_ascii=False).lower()][:10]
    print(json.dumps({"query": args.query, "investigation_map_hits": list(hits_m.keys()), "details": hits_m, "skill_index_hits": hits_s}, ensure_ascii=False, indent=2))
if __name__ == "__main__": main()
