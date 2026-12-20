#!/usr/bin/env python3
"""투자 지표 데이터 품질 검수 (무토큰).

값 튐, 결측, 단위 오류를 탐지한다. 투자 판단은 하지 않는다.
입력 JSON은 레코드 목록이거나 {"records": [...]} 형태다.
각 레코드: name, value, previous, unit, expected_unit, source, as_of,
선택 max_change_pct(기본 20).
"""
import argparse
import datetime
import json
import math
import sys


def _is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def check_records(records):
    issues = []
    for record in records:
        name = str(record.get("name") or "이름없음")
        # 261220-1840A: 출처 없음·미래/깨진 날짜를 정상으로 통과시키지 않는다
        source = record.get("source")
        if not isinstance(source, str) or not source.strip():
            issues.append({"name": name, "type": "출처없음", "detail": "source가 비어 있음",
                           "source": source, "as_of": record.get("as_of")})
        as_of = record.get("as_of")
        parsed = None
        if isinstance(as_of, str) and as_of.strip():
            try:
                parsed = datetime.date.fromisoformat(as_of.strip()[:10])
            except ValueError:
                parsed = None
        if parsed is None:
            issues.append({"name": name, "type": "날짜오류", "detail": f"as_of 날짜 모양 깨짐: {as_of!r}",
                           "source": source, "as_of": as_of})
        elif parsed > datetime.date.today():
            issues.append({"name": name, "type": "날짜오류", "detail": f"as_of가 미래 날짜: {as_of}",
                           "source": source, "as_of": as_of})
        value = record.get("value")
        previous = record.get("previous")
        unit = record.get("unit")
        expected_unit = record.get("expected_unit")

        if value is None or value == "" or not _is_number(value):
            issues.append({"name": name, "type": "결측", "detail": "현재 값이 없거나 숫자가 아님",
                           "source": record.get("source"), "as_of": record.get("as_of")})
            continue
        if expected_unit and unit != expected_unit:
            issues.append({"name": name, "type": "단위오류",
                           "detail": f"단위 {unit!r} != 기대 단위 {expected_unit!r}",
                           "source": record.get("source"), "as_of": record.get("as_of")})
        if _is_number(previous) and previous == 0 and value != 0:
            # 261220-1411: 이전값 0이면 변화율을 계산할 수 없어 값튐으로 잡는다
            issues.append({"name": name, "type": "값튐",
                           "detail": f"이전값 0에서 {value}로 변화 (변화율 계산 불가)",
                           "source": record.get("source"), "as_of": record.get("as_of")})
        elif _is_number(previous) and previous != 0:
            change_pct = abs((value - previous) / previous * 100)
            limit = record.get("max_change_pct", 20)
            if _is_number(limit) and change_pct > limit:
                issues.append({"name": name, "type": "값튐",
                               "detail": f"전일 대비 {change_pct:.2f}% 변화 (한계 {limit}%)",
                               "source": record.get("source"), "as_of": record.get("as_of")})
    return issues


def self_test():
    normal = [{"name": "정상", "value": 101, "previous": 100, "unit": "%",
               "expected_unit": "%", "source": "합성시험", "as_of": "2026-12-19"}]
    bad = [
        {"name": "튐", "value": 150, "previous": 100, "unit": "%", "expected_unit": "%", "source": "합성시험", "as_of": "2026-12-19"},
        {"name": "결측", "value": None, "previous": 100, "unit": "%", "expected_unit": "%", "source": "합성시험", "as_of": "2026-12-19"},
        {"name": "단위", "value": 3.2, "previous": 3.1, "unit": "bp", "expected_unit": "%", "source": "합성시험", "as_of": "2026-12-19"},
        {"name": "이전0튐", "value": 100000, "previous": 0, "unit": "%", "expected_unit": "%", "source": "합성시험", "as_of": "2026-12-19"},
    ]
    normal_issues = check_records(normal)
    bad_issues = check_records(bad)
    kinds = sorted(issue["type"] for issue in bad_issues)
    ok = normal_issues == [] and set(kinds) == {"결측", "단위오류", "값튐"} and len(kinds) == 4
    print(json.dumps({"ok": ok, "normal_issues": len(normal_issues),
                      "anomaly_kinds": kinds, "issues": bad_issues}, ensure_ascii=False))
    return 0 if ok else 1


def validate_records(records):
    """입력 모양 검사. 잘못됐으면 사유 문자열, 정상이면 None."""
    if not isinstance(records, list) or not records:
        return "records는 비어 있지 않은 목록이어야 합니다"
    for record in records:
        if not isinstance(record, dict):
            return "각 레코드는 객체여야 합니다"
        previous = record.get("previous")
        if previous is not None and not _is_number(previous):
            return "previous는 숫자여야 합니다"
        if "max_change_pct" in record:
            limit = record["max_change_pct"]
            if not _is_number(limit) or limit < 0:
                return "max_change_pct는 0 이상 숫자여야 합니다"
    return None


def main():
    parser = argparse.ArgumentParser(description="투자 지표 값 튐·결측·단위 오류 검수")
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--self-test", action="store_true", help="이상값 3종 합성시험")
    group.add_argument("--input", help="레코드 JSON 파일 경로")
    args = parser.parse_args()
    if args.self_test:
        return self_test()
    if not args.input:
        parser.error("--self-test 또는 --input 중 하나가 필요합니다")
    try:
        with open(args.input, encoding="utf-8") as fh:
            data = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        parser.error(f"입력 파일을 읽을 수 없습니다: {exc}")
    records = data.get("records", []) if isinstance(data, dict) else data
    error = validate_records(records)
    if error:
        parser.error(error)
    issues = check_records(records)
    print(json.dumps({"ok": not issues, "checked": len(records), "issues": issues},
                     ensure_ascii=False))
    return 0 if not issues else 2


if __name__ == "__main__":
    sys.exit(main())
