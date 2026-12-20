import pathlib, json, sys
dash=pathlib.Path.home()/".hermes/services/runtime/dashboard"
idx=json.loads((dash/"data/study_diagram_wave_index.json").read_text())
items=idx["items"]
missing=[i["file"] for i in items if not (dash/"study-app/diagrams"/i["file"]).exists()]
law=[i for i in items if i.get("domain")=="법령"]
assert len(law)==8, len(law)
assert not missing, missing
assert "study_diagrams.js" in (dash/"study.html").read_text(errors="ignore")
print(f"VERIFY_1118_OK index={len(items)} law={len(law)} missing=0")
