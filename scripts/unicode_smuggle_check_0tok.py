#!/usr/bin/env python3
"""unicode_smuggle_check_0tok.py — 숨은 유니코드·태그 밀수 0토큰 검사기 (270102 ECC 알짜 TOP3 흡수).

사람 눈에 보이지 않는 문자로 지시문을 몰래 넣는 경로(제로폭·양방향 제어·유니코드 태그 블록·한글 채움)를
`파일:줄:열 kind U+코드` 로만 보고한다(밀수 원문은 출력하지 않는다). 읽기 전용·네트워크 0·LLM 0토큰.

ERROR (rc=1):
  zero_width   U+200B..U+200D, U+180E, U+2060..U+2064, U+FEFF(본문 중간만), U+115F, U+1160, U+3164
  bidi_control U+202A..U+202E, U+2066..U+206F
  unicode_tag  U+E0000..U+E007F (ASCII 태그 밀수 블록)
WARN (기본 rc에 영향 없음, --strict 면 ERROR 승격):
  variation_selector U+FE00..U+FE0F, U+E0100..U+E01EF (이모지·변형자에 흔해 문맥 확인용)

사용법:
  python3 unicode_smuggle_check_0tok.py [--json] [--strict] [PATH ...]
  경로를 안 주면 PLAYBOOK_CURRENT.md·DECISIONS_LATEST.md 를 검사한다.

롤백(1초): UNICODE_SMUGGLE_CHECK_V1=0 또는 ENV=0 → status DISABLED_BY_ENV, rc=0.
종료코드: 0 이상 없음/경고만 · 1 ERROR 검출 · 2 인자 오류.
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROLLBACK_ENV = "UNICODE_SMUGGLE_CHECK_V1"
MAX_BYTES = 4 * 1024 * 1024
TEXT_SUFFIXES = frozenset({
    ".md", ".txt", ".rst", ".py", ".json", ".jsonl", ".yaml", ".yml", ".toml",
    ".ini", ".cfg", ".sh", ".html", ".htm", ".js", ".ts", ".jsx", ".tsx",
    ".css", ".csv", ".tsv", ".xml", ".sql", ".env", ".log",
})
SKIP_DIRS = frozenset({
    ".git", "__pycache__", "node_modules", ".venv", "venv", ".mypy_cache",
    ".pytest_cache", ".cache", "backups", "trash_bak_archive",
})

# ERROR 코드포인트: (kind, lo, hi)
ERROR_RANGES = (
    ("unicode_tag", 0xE0000, 0xE007F),      # 유니코드 태그 블록 — ASCII 밀수·태그 밀수
    ("bidi_control", 0x202A, 0x202E),       # LRE/RLE/PDF/LRO/RLO — 양방향 지시 덮어쓰기
    ("bidi_control", 0x2066, 0x206F),       # LRI/RLI/FSI/PDI + 폐기 제어문자
    ("zero_width", 0x200B, 0x200D),         # ZWSP/ZWNJ/ZWJ
    ("zero_width", 0x2060, 0x2064),         # WJ + 보이지 않는 연산자
    ("zero_width", 0x180E, 0x180E),         # 몽골리안 모음 분리자 (제로폭)
    ("zero_width", 0xFEFF, 0xFEFF),         # 본문 중간 BOM (맨 앞 1개는 파일 BOM으로 허용)
    ("zero_width", 0x115F, 0x1160),         # 한글 채움/중성 채움
    ("zero_width", 0x3164, 0x3164),         # 한글 채움 문자 HANGUL FILLER
)

# WARN 코드포인트: 변형 선택자
WARN_RANGES = (
    ("variation_selector", 0xFE00, 0xFE0F),
    ("variation_selector", 0xE0100, 0xE01EF),
)


def rollback_on() -> bool:
    if os.environ.get("ENV", "").strip() == "0":
        return True
    val = os.environ.get(ROLLBACK_ENV, "1").strip().lower()
    return val in ("0", "false", "off", "no")


def classify(cp: int):
    """코드포인트 → (kind, severity) 또는 None."""
    for kind, lo, hi in ERROR_RANGES:
        if lo <= cp <= hi:
            return kind, "ERROR"
    for kind, lo, hi in WARN_RANGES:
        if lo <= cp <= hi:
            return kind, "WARN"
    return None


def scan_text(text: str, path_label: str, base_sev: str = "ERROR"):
    """텍스트에서 숨은 문자를 찾아 findings 리스트를 반환한다(원문은 담지 않는다)."""
    out = []
    for lineno, line in enumerate(text.splitlines(), 1):
        for col0, ch in enumerate(line):
            cp = ord(ch)
            if cp < 0x80:
                continue
            hit = classify(cp)
            if not hit:
                continue
            kind, sev = hit
            if sev == "WARN" and base_sev == "ERROR":
                sev = "ERROR"
            out.append({
                "file": path_label, "line": lineno, "col": col0 + 1,
                "kind": kind, "codepoint": "U+%04X" % cp, "severity": sev,
            })
    return out


def read_text_file(path: Path):
    """UTF-8 텍스트로 읽는다. 맨 앞 파일 BOM은 제거, 비텍스트/과대 파일은 None."""
    try:
        st = path.stat()
        if st.st_size > MAX_BYTES:
            return None, "too_large"
        raw = path.read_bytes()
    except OSError as exc:
        return None, "io_error:%s" % type(exc).__name__
    if b"\x00" in raw[:4096]:
        return None, "binary"
    if raw.startswith(b"\xef\xbb\xbf"):        # 파일 맨 앞 BOM 1개는 정상
        raw = raw[3:]
    try:
        return raw.decode("utf-8"), None
    except UnicodeDecodeError:
        return None, "non_utf8"


def collect_files(targets):
    files = []
    for raw in targets:
        p = Path(os.path.expanduser(raw))
        if p.is_file():
            files.append(p)
        elif p.is_dir():
            for root, dirs, names in os.walk(p):
                dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
                for nm in sorted(names):
                    fp = Path(root) / nm
                    if fp.suffix.lower() in TEXT_SUFFIXES and ".bak" not in nm:
                        files.append(fp)
    return files


def default_targets():
    home = Path.home()
    return [str(home / ".hermes/docs/PLAYBOOK_CURRENT.md"),
            str(home / ".hermes/docs/DECISIONS_LATEST.md")]


def run(targets, strict=False):
    files = collect_files(targets)
    findings, skipped = [], []
    counts = {}
    for fp in files:
        text, why = read_text_file(fp)
        if text is None:
            if why not in ("too_large", "non_utf8"):
                skipped.append({"file": str(fp), "why": why})
            continue
        for f in scan_text(text, str(fp), "ERROR" if strict else "WARN"):
            findings.append(f)
            counts[f["kind"]] = counts.get(f["kind"], 0) + 1
    hits = sum(1 for f in findings if f["severity"] == "ERROR")
    warn_hits = sum(1 for f in findings if f["severity"] == "WARN")
    return {
        "ok": hits == 0,
        "status": "PASS" if hits == 0 and warn_hits == 0 else ("WARN" if hits == 0 else "HITS"),
        "checked_files": len(files),
        "hits": hits,
        "warn_hits": warn_hits,
        "counts": counts,
        "findings": findings[:200],
        "findings_total": len(findings),
        "skipped": skipped[:20],
        "strict": bool(strict),
        "rollback": ROLLBACK_ENV + "=0",
        "token_cost": 0,
        "ts_kst": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
    }


def main(argv=None):
    ap = argparse.ArgumentParser(description="숨은 유니코드·태그 밀수 0토큰 검사기")
    ap.add_argument("paths", nargs="*", help="검사할 파일·폴더(없으면 PLAYBOOK·DECISIONS)")
    ap.add_argument("--json", action="store_true", help="JSON 요약 출력")
    ap.add_argument("--strict", action="store_true", help="변형 선택자(WARN)도 ERROR로 승격")
    ap.add_argument("--expect-hit", action="store_true", help="(자기시험용) 검출이 있어야 rc=0")
    ap.add_argument("--expect-clean", action="store_true", help="(자기시험용) 검출이 없어야 rc=0")
    args = ap.parse_args(argv)

    if rollback_on():
        payload = {"ok": True, "status": "DISABLED_BY_ENV", "rollback": True,
                   "component": "unicode_smuggle_check", "rollback_env": ROLLBACK_ENV + "=0",
                   "token_cost": 0, "ts_kst": time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}
        print(json.dumps(payload, ensure_ascii=False) if args.json
              else "[UNICODE_SMUGGLE] status=DISABLED_BY_ENV")
        return 0

    targets = args.paths or default_targets()
    res = run(targets, strict=args.strict)

    if args.json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        for f in res["findings"]:
            print("%s:%d:%d %s %s %s" % (f["file"], f["line"], f["col"],
                                         f["severity"], f["kind"], f["codepoint"]))
        print("[UNICODE_SMUGGLE] status=%s checked=%d hits=%d warn=%d" % (
            res["status"], res["checked_files"], res["hits"], res["warn_hits"]))

    if args.expect_hit:
        return 0 if res["hits"] > 0 else 3
    if args.expect_clean:
        return 0 if res["hits"] == 0 else 3
    return 0 if res["hits"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
