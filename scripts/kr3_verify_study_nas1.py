import json
p = "/home/fred9303/.hermes/services/runtime/dashboard/data/study_nas_appendix.json"
d = open(p, encoding="utf-8").read()
assert "코레일" not in d and "KORAIL" not in d.upper()
assert "한국철도" not in d and "서울교통" not in d
json.loads(d)
print("CLEAN_BUSAN_ONLY")
