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
            if f.name.endswith(".md.md"): continue  # 갈래A: 복제본이 설계 문서 수를 2배로 부풀리던 누수
            items.append({"kind": "design", "name": f.name, "size": f.stat().st_size,
                          "applied": None, "ticket": None})
    qa = pathlib.Path.home() / ".hermes/state"
    for f in sorted(qa.glob("*qa*receipt*")) + sorted(qa.glob("*검수*")):
        items.append({"kind": "qa_receipt", "name": f.name, "size": f.stat().st_size,
                      "applied": True, "ticket": None})
    designs=[i for i in items if i["kind"]=="design"]
    # 갈래A 정본 단일화: 설계 적용률은 decision_design_metrics(queue.db) 한 곳에서만 계산한다.
    # 여기는 설계 문서 수만 세고, 적용률은 정본 값을 인용한다(다른 분모로 다시 계산 금지).
    canon_rate = None
    _da = pathlib.Path.home() / ".hermes/state/design_adoption.json"
    if _da.exists():
        try:
            _d = json.loads(_da.read_text())
            if _d.get("설계적용률_실측") is not None:
                canon_rate = round(_d["설계적용률_실측"] * 100, 1)
        except Exception: pass
    return {"schema_version": 2, "source": "artifact_registry",
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "apply_rate_pct": canon_rate,
            "apply_basis": "정본 인용: queue.db 설계 티켓 완료/분모 (decision_design_metrics/metrics_canon)",
            "design_count": len(designs), "design_count_basis": "제미나이_함 상위 .md (.md.md 복제 제외)",
            "applied_count": None,
            "updated": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "count": len(items), "items": items}
if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    data = scan()
    cls_p = pathlib.Path.home() / ".hermes/state/gemini_classification.json"
    if cls_p.exists():
        cls = json.loads(cls_p.read_text())
        data["gemini_classification"] = cls
        # 분류표 비율은 설계 적용률과 다른 지표다. 이름을 분리해 섞지 않는다.
        data["분류표적용률_pct"] = round(cls["already_applied"]/cls["to_apply"]*100,1) if cls.get("to_apply") else None
        data["분류표기준"] = "분류표(%s) 적용확인 %d/%d 부분확인 %s 미확인 %s (갱신 %s)" % (cls.get("source", ""), cls["already_applied"], cls["to_apply"], cls.get("partial"), cls.get("unconfirmed"), cls.get("ts", ""))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print(f"등록 {data['count']}건 -> {OUT}")
