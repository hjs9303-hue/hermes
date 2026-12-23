#!/usr/bin/env python3
"""261219-488 (keyring_2 2026-12-19): 실패 로그 Traceback 3줄 압축 (0원 전처리).

tb3(text) 는 여러 줄 Traceback 문자열에서
  "File <가장 깊은 파일>:<줄>, in <함수> / <마지막 실패 줄>" 두 줄로 줄이고
  세 번째 줄로 "<예외종류>: <메시지>" 만 남긴다(3줄).
"""
import re


def tb3(text):
    if not text:
        return ""
    lines = [l.rstrip() for l in str(text).splitlines() if l.strip()]
    if not lines:
        return ""
    exc = lines[-1][:300]
    files = [l.strip() for l in lines if l.strip().startswith('File "')]
    loc = files[-1][:300] if files else (lines[0][:200] if len(lines) > 1 else "")
    out = []
    if loc:
        out.append(loc)
    out.append(exc)
    if len(lines) > 2:
        out.append("… (%d줄 → 3줄)" % len(lines))
    return "\n".join(out)


if __name__ == "__main__":
    import sys
    print(tb3(sys.stdin.read()))
