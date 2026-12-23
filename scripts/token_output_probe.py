#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""token_output_probe.py — 261217-106 토큰 절감 시험(rtk 방식 흡수, 설치 아님)

rtk(Rust Token Killer)의 'bash 출력 필터' 방식을 우리 실제 출력에만
작게 적용해, 출력 길이가 몇 % 줄고 필요한 정보가 남는지 잰다.

  python3 token_output_probe.py FILE [ls|grep|generic] [--show] [--max N]

필터 (rtk 필터 분류를 그대로 가져온 것):
  ls    : 권한·소유자·시각 열 제거, .bak / .__smb / __pycache__ 줄 제거,
          'total N' 줄 제거. 파일 이름과 크기는 남긴다.
  grep  : '파일:줄:내용' 에서 경로만 파일별로 묶어 한 번만 쓰고, 같은 내용
          중복 줄을 접는다. 적중 수는 헤더로 남긴다.
          줄 내용은 --max 자에서 자른다(기본 160, 0 이면 안 자름) — 잘린 양은 loss 에 센다.
  generic: 빈 줄 3연속 이상을 1개로, 줄마다 앞뒤 공백을 떼어낸다.

정보 손실 판정: '남겨야 할 것'(백업이 아닌 항목·적중 (파일,줄)·잘린 글자)을 원본과
직접 맞춰 세어 loss 한 줄로 찍는다. 출력 형식이 필터와 다르면(예: ls 출력에 grep
필터) 내용을 전부 버리므로 WARN 을 찍고 종료코드 3 으로 끝난다.
"""
import re
import sys

DEFAULT_MAX = 160


def est_tokens(text):
    # 우리 로그(in/out)와 같은 셈법은 없다. 흔한 근사: 영문 4문자=1토큰.
    # (한글은 1~2자당 1토큰이라 이 근사보다 실제가 많다 → 토큰 수는 참고치, 글자·줄 수가 확정치)
    return max(1, round(len(text) / 4))


def filt_ls(text):
    out, kept, dropped_bak, dropped_meta, entries = [], 0, 0, 0, 0
    for line in text.splitlines():
        if line.startswith("total "):
            dropped_meta += 1
            continue
        m = re.match(r"^([-dl])[rwxstST-]{9}[.+@]?\s+\d+\s+\S+\s+\S+\s+([\d,]+)\s+(\w{3}\s+\d+\s+[\d:]+)\s+(.+)$", line)
        if not m:
            continue
        name = m.group(4)
        if name in (".", ".."):
            continue
        entries += 1
        if ".bak" in name or name.startswith("__pycache__") or name.startswith(".__smb"):
            dropped_bak += 1
            continue
        out.append("%s%s  %s" % ("/" if m.group(1) == "d" else " ", name.rstrip("/"), m.group(2)))
        kept += 1
    return "\n".join(out), {"entries": kept, "input_entries": entries,
                           "hidden_backup_or_meta": dropped_bak, "dropped_header": dropped_meta}


def filt_grep(text, maxlen=DEFAULT_MAX):
    hits, seen, order = {}, set(), []
    total = 0
    cut_lines = cut_chars = 0
    for line in text.splitlines():
        # '파일:줄:내용' 또는(한 파일만 grepping 한 경우) '줄:내용'
        m = re.match(r"^([^:]+):(\d+):(.*)$", line)
        single = False
        if not m:
            m = re.match(r"^(\d+):(.*)$", line)
            if not m:
                continue
            single = True
            total += 1
            path, no, body = "(해당 파일)", m.group(1), m.group(2).strip()
        else:
            total += 1
            path, no, body = m.group(1), m.group(2), m.group(3).strip()
        if maxlen and len(body) > maxlen:
            cut_lines += 1
            cut_chars += len(body) - maxlen
            body_out = body[:maxlen]
        else:
            body_out = body
        key = (path, body_out)
        if key in seen:
            continue
        seen.add(key)
        hits.setdefault(path, []).append("%s:%s" % (no, body_out))
        if path not in order:
            order.append(path)
    out = ["# %d줄 적중 → %d파일 · 중복 %d줄 접음" % (total, len(order), total - len(seen))]
    for p in order:
        out.append("%s (%d)" % (p, len(hits[p])))
        out.extend("  " + h for h in hits[p])
    return "\n".join(out), {"raw_hits": total, "kept_unique": len(seen), "files": len(order),
                            "folded_duplicates": total - len(seen),
                            "truncated_lines": cut_lines, "truncated_chars": cut_chars,
                            "max_len": maxlen}


def filt_generic(text):
    lines = [ln.rstrip() for ln in text.splitlines()]
    out, blank = [], 0
    for ln in lines:
        if not ln.strip():
            blank += 1
            if blank > 1:
                continue
        else:
            blank = 0
        out.append(ln)
    return "\n".join(out), {"lines_in": len(lines), "lines_out": len(out)}


def loss_line(kind, info, raw_nonempty):
    """원본과 맞춰 본 정보 손실 — 전부 버림(형식 불일치)과 잘림을 여기서 밝힌다."""
    if kind == "ls":
        if info["input_entries"] == 0 and raw_nonempty:
            return "전부 버림 — 'ls -la' 형식이 아님(원본 %d줄)" % raw_nonempty
        return "없음 — 백업/메타 %d개만 지움, 남긴 항목 %d개(이름·크기 유지)" % (
            info["hidden_backup_or_meta"], info["entries"])
    if kind == "grep":
        if info["raw_hits"] == 0 and raw_nonempty:
            return "전부 버림 — '파일:줄:내용' 형식이 아님(원본 %d줄)" % raw_nonempty
        parts = []
        if info["folded_duplicates"]:
            parts.append("같은 내용 %d줄 접음(그 줄번호는 사라짐)" % info["folded_duplicates"])
        if info["truncated_lines"]:
            parts.append("%d줄을 %d자에서 잘라 %d자 손실" % (
                info["truncated_lines"], info["max_len"], info["truncated_chars"]))
        return " · ".join(parts) if parts else "없음 — 적중 %d줄 그대로(파일·줄번호·내용)" % info["raw_hits"]
    return "generic 은 줄 앞뒤 공백만 정리(내용 손실 없음)"


def main():
    argv = sys.argv[1:]
    if not argv:
        print(__doc__)
        return 2
    show = "--show" in argv
    maxlen = DEFAULT_MAX
    if "--max" in argv:
        i = argv.index("--max")
        try:
            maxlen = int(argv[i + 1])
        except (IndexError, ValueError):
            print("--max 뒤에 숫자를 주세요(0 이면 안 자름)")
            return 2
        del argv[i:i + 2]
    argv = [a for a in argv if a != "--show"]
    if len(argv) < 1:
        print(__doc__)
        return 2
    path = argv[0]
    kind = argv[1] if len(argv) > 1 else "generic"
    if kind not in ("ls", "grep", "generic"):
        print("필터는 ls|grep|generic 중 하나입니다.")
        return 2
    text = open(path, encoding="utf-8", errors="replace").read()
    raw_nonempty = len([ln for ln in text.splitlines() if ln.strip()])
    if kind == "grep":
        out, info = filt_grep(text, maxlen)
    else:
        out, info = {"ls": filt_ls, "generic": filt_generic}[kind](text)
    a, b = len(text), len(out)
    print("kind=%s  before=%d자(%d토큰)  after=%d자(%d토큰)  줄어듦=%.1f%%  줄수 %d→%d"
          % (kind, a, est_tokens(text), b, est_tokens(out), (1 - b / a) * 100 if a else 0,
             len(text.splitlines()), len(out.splitlines())))
    print("info:", info)
    loss = loss_line(kind, info, raw_nonempty)
    print("loss:", loss)
    if show:
        print("--- filtered ---")
        print(out)
    if loss.startswith("전부 버림"):
        print("WARN: 이 출력은 %s 필터와 형식이 다릅니다. 필터를 쓰면 내용이 사라집니다 — 원본을 쓰세요." % kind)
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main())
