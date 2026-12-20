#!/usr/bin/env python3
# 261221 muse_4: 산출물 등록부 — 설계 문서·검수 영수증·적용 여부 추적 (무토큰)
import json, pathlib, time
SHARED = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
OUT = pathlib.Path.home() / ".hermes/state/artifact_registry.json"
def scan():
    items = []
    box = SHARED / "제미나이_함"
    if box.is_dir():
        for f in sorted(box.glob("*.md")):
            items.append({"kind": "design", "name": f.name, "size": f.stat().st_size,
                          "applied": None, "ticket": None})
    qa = pathlib.Path.home() / ".hermes/state"
    for f in sorted(qa.glob("*qa*receipt*")) + sorted(qa.glob("*검수*")):
        items.append({"kind": "qa_receipt", "name": f.name, "size": f.stat().st_size,
                      "applied": True, "ticket": None})
    designs=[i for i in items if i["kind"]=="design"]; applied=sum(1 for i in designs if i["applied"]); rate=round(applied/len(designs)*100,1) if designs else 0; return {"apply_rate_pct": rate, "design_count": len(designs), "applied_count": applied, "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "count": len(items), "items": items}
if __name__ == "__main__":
    data = scan()
    cls_p = pathlib.Path.home() / ".hermes/state/gemini_classification.json"
    if cls_p.exists():
        cls = json.loads(cls_p.read_text())
        data["gemini_classification"] = cls
        data["apply_rate_pct"] = round(cls["already_applied"]/cls["to_apply"]*100,1) if cls.get("to_apply") else 0
        data["apply_basis"] = "분류표 기준 적용 확인 %d/%d" % (cls["already_applied"], cls["to_apply"])
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"등록 {data['count']}건 -> {OUT}")
