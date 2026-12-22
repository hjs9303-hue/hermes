#!/usr/bin/env python3
"""evid_gate_selftest.py — 261222-EVID-GATE1 자체시험 (keyring_3).

우회 4경로를 각각 시험 티켓으로 확인한다.
  1) --no-gate 사유 없으면 완료 거부 / 사유 있으면 통과 + 티켓에 사유·시각 기록
  2) 증거 경로 없이 검사만 통과한 완료는 검사 결과(명령·rc·출력)를 증거 칸에 자동 기록
  3) 다섯 줄 자동 채움 줄에 〔자동 채움〕 표시 — 실제 기록과 구분
  4) 완료/ 직접 이동으로 증거 없이 닫힌 건을 목록으로 보고(되돌리지 않음)

실행: python3 ~/.hermes/scripts/evid_gate_selftest.py   (rc 0 = 전부 통과)
"""
import argparse
import json
import pathlib
import shutil
import sys
import tempfile

S = "/home/fred9303/.hermes/scripts"
sys.path.insert(0, S)

import queue_board as qb            # noqa: E402
import queue_board_verify as qv     # noqa: E402
import completion_five as cf        # noqa: E402

TICKET = """---
id: "TEST-EVID-1"
title: "시험 티켓"
status: "진행중"
owner: "any"
claimed_by: "keyring_3"
claimed_at: "2026-12-22T03:00:00+09:00"
priority: 1
files: ""
verify_cmd: "echo hi"
---
본문 시험.

## 진행 기록
"""


def new_root():
    root = pathlib.Path(tempfile.mkdtemp(prefix="kr3_evid_"))
    for sub in ("대기", "진행중/keyring_3", "완료/기타", "보류"):
        (root / sub).mkdir(parents=True, exist_ok=True)
    return root


def mk(root, extra=""):
    p = root / "진행중/keyring_3" / "TEST-EVID-1_a.md"
    p.write_text(TICKET + extra, encoding="utf-8")
    return p


def args_for(root):
    return argparse.Namespace(root=root, id="TEST-EVID-1", who="keyring_3", summary="",
                              files="", no_gate=True, no_evidence="")


def main():
    results = {}

    # 1-a) 사유 없음 → 거부
    r = new_root(); mk(r)
    results["1a --no-gate 사유없음 거부"] = (qv._check_evidence_for_done(args_for(r)) is False)
    shutil.rmtree(r, ignore_errors=True)

    # 1-b) 사유 있음 → 통과 + 티켓에 사유·시각 기록
    r = new_root()
    p = mk(r, 'no_gate_reason: "긴급 복구 — 대시보드 전체 정지, 원인 확인 뒤 게이트 다시 켬"\n')
    ok = qv._check_evidence_for_done(args_for(r))
    m, _b = qb.parse(p)
    results["1b --no-gate 사유있음 통과"] = (ok is True)
    results["1b 사유가 티켓에 기록"] = str(m.get("no_gate_reason") or "").startswith("긴급 복구")
    results["1b 사용 시각 기록"] = bool(m.get("no_gate_used_at"))
    shutil.rmtree(r, ignore_errors=True)

    # 2) 검사 결과 자동 증거 기록
    r = new_root(); p = mk(r)
    rec = qv._record_verify_evidence(p, {"id": "TEST-EVID-1"}, "echo hi", 0, "hi\n")
    m, _b = qb.parse(p)
    results["2 검사결과 자동기록"] = (rec is True and "echo hi" in str(m.get("verify_evidence") or ""))
    p2 = r / "진행중/keyring_3/TEST-EVID-1_b.md"
    p2.write_text(TICKET, encoding="utf-8")
    rec2 = qv._record_verify_evidence(p2, {}, "echo hi", 0, "hi",
                                      summary="/home/fred9303/.hermes/scripts/queue_board.py")
    results["2 실재 증거 있으면 미기록"] = (rec2 is False)
    shutil.rmtree(r, ignore_errors=True)

    # 3) 다섯 줄 자동 채움 표시
    nb, filled = cf.autofill_five({"id": "TEST-EVID-1", "title": "시험", "files": ""},
                                  TICKET, summary="요약", files="")
    results["3 자동채움 발생"] = bool(filled)
    results["3 자동채움 표시"] = ("〔자동 채움〕" in nb and "실제 기록 아님" in nb)

    # 4) 증거 없는 완료 스캔
    r = new_root()
    (r / "완료/기타/TEST-EVID-9_none.md").write_text(
        '---\nid: "TEST-EVID-9"\nstatus: "완료"\ncompleted_at: "2026-12-22T03:30:00+09:00"\n'
        '---\n아무 증거 없음\n', encoding="utf-8")
    (r / "완료/기타/TEST-EVID-10_ok.md").write_text(
        '---\nid: "TEST-EVID-10"\nstatus: "완료"\ncompleted_at: "2026-12-22T03:30:00+09:00"\n'
        'verify_evidence: "x"\n---\n증거 있음\n', encoding="utf-8")
    (r / "완료/기타/TEST-EVID-11_path.md").write_text(
        '---\nid: "TEST-EVID-11"\nstatus: "완료"\ncompleted_at: "2026-12-22T03:30:00+09:00"\n'
        '---\n증거 자리: /home/fred9303/.hermes/scripts/queue_board.py\n', encoding="utf-8")
    (r / "완료/기타/TEST-EVID-12_old.md").write_text(
        '---\nid: "TEST-EVID-12"\nstatus: "완료"\ncompleted_at: "2026-12-01T03:30:00+09:00"\n'
        '---\n옛 완료\n', encoding="utf-8")
    ids = [t for _p, t in qv.scan_completed_without_evidence(r, since="2026-12-22")]
    results["4 증거없는 완료 감지"] = ("TEST-EVID-9" in ids)
    results["4 증거있는 완료 제외"] = ("TEST-EVID-10" not in ids and "TEST-EVID-11" not in ids)
    results["4 옛 완료 제외"] = ("TEST-EVID-12" not in ids)
    shutil.rmtree(r, ignore_errors=True)

    print(json.dumps(results, ensure_ascii=False, indent=1))
    bad = [k for k, v in results.items() if not v]
    print("합계 %d항목 · 실패 %d건%s" % (len(results), len(bad), (": " + ", ".join(bad)) if bad else " — 전부 통과"))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
