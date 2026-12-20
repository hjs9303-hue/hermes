#!/usr/bin/env python3
"""N100 문서 도구 직결 헬퍼 (Stirling-PDF + Paperless)

파이썬으로 PDF 병합·압축·OCR을 직접 짜지 말고 이미 떠 있는 컨테이너를 쓴다.

  stirling  http://127.0.0.1:8081   (무인증, /api/v1/...)
  paperless http://127.0.0.1:8000   (API 토큰 필요 — 없으면 consume 폴더 투입)

사용 예
  pdf_helper.py status
  pdf_helper.py merge  out.pdf  a.pdf b.pdf c.pdf
  pdf_helper.py compress out.pdf in.pdf --level 3
  pdf_helper.py ocr out.pdf in.pdf --lang kor+eng
  pdf_helper.py paperless in.pdf              # consume 폴더로 투입(토큰 불필요)

토큰은 환경변수 PAPERLESS_TOKEN 또는 ~/.hermes/paperless_token 에서만 읽는다.
값을 화면에 찍지 않는다.
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import urllib.error
import urllib.request
from pathlib import Path

STIRLING = os.environ.get("STIRLING_URL", "http://127.0.0.1:8081")
PAPERLESS = os.environ.get("PAPERLESS_URL", "http://127.0.0.1:8000")
CONSUME = Path(os.environ.get("PAPERLESS_CONSUME", "/opt/stacks/paperless/consume"))


def _multipart(fields: dict[str, str], files: list[tuple[str, Path]]) -> tuple[bytes, str]:
    """multipart/form-data 본문을 만든다. 필드 이름은 Stirling 규격 그대로."""
    boundary = "----n100helper7f3a91c2"
    out = bytearray()
    for name, value in fields.items():
        out += f"--{boundary}\r\n".encode()
        out += f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode()
        out += f"{value}\r\n".encode()
    for name, path in files:
        out += f"--{boundary}\r\n".encode()
        out += (
            f'Content-Disposition: form-data; name="{name}"; '
            f'filename="{path.name}"\r\n'
        ).encode()
        out += b"Content-Type: application/pdf\r\n\r\n"
        out += path.read_bytes()
        out += b"\r\n"
    out += f"--{boundary}--\r\n".encode()
    return bytes(out), f"multipart/form-data; boundary={boundary}"


def _post(path: str, body: bytes, ctype: str, timeout: int = 180) -> bytes:
    req = urllib.request.Request(STIRLING + path, data=body, method="POST")
    req.add_header("Content-Type", ctype)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def cmd_status(_args) -> int:
    ok = True
    for name, url in (
        ("stirling", f"{STIRLING}/api/v1/info/status"),
        ("paperless", f"{PAPERLESS}/api/"),
        ("n8n", "http://127.0.0.1:5678/healthz"),
    ):
        try:
            with urllib.request.urlopen(url, timeout=8) as r:
                print(f"{name:10s} {r.status} {url}")
        except urllib.error.HTTPError as e:
            # paperless /api/ 는 미인증이면 302/403 — 살아 있다는 뜻
            print(f"{name:10s} {e.code} {url} (인증 필요 = 살아 있음)")
        except Exception as e:
            ok = False
            print(f"{name:10s} FAIL {url} :: {e}")
    return 0 if ok else 1


def cmd_merge(args) -> int:
    inputs = [Path(p) for p in args.inputs]
    for p in inputs:
        if not p.is_file():
            print(f"없는 파일: {p}", file=sys.stderr)
            return 2
    body, ctype = _multipart({}, [("fileInput", p) for p in inputs])
    data = _post("/api/v1/general/merge-pdfs", body, ctype)
    Path(args.output).write_bytes(data)
    print(f"merged {len(inputs)}개 -> {args.output} ({len(data)} bytes)")
    return 0


def cmd_compress(args) -> int:
    src = Path(args.input)
    body, ctype = _multipart({"optimizeLevel": str(args.level)}, [("fileInput", src)])
    data = _post("/api/v1/misc/compress-pdf", body, ctype)
    Path(args.output).write_bytes(data)
    before, after = src.stat().st_size, len(data)
    print(f"compressed {before} -> {after} bytes ({100 * (1 - after / before):.1f}% 감소) -> {args.output}")
    return 0


def cmd_ocr(args) -> int:
    src = Path(args.input)
    body, ctype = _multipart(
        {"languages": args.lang, "ocrType": "skip-text", "sidecar": "false"},
        [("fileInput", src)],
    )
    data = _post("/api/v1/misc/ocr-pdf", body, ctype, timeout=600)
    Path(args.output).write_bytes(data)
    print(f"ocr({args.lang}) {src.name} -> {args.output} ({len(data)} bytes)")
    return 0


def cmd_paperless(args) -> int:
    src = Path(args.input)
    token = os.environ.get("PAPERLESS_TOKEN", "").strip()
    if not token:
        tf = Path.home() / ".hermes" / "paperless_token"
        if tf.is_file():
            token = tf.read_text(encoding="utf-8").strip()
    if token:
        body, ctype = _multipart({"title": src.stem}, [("document", src)])
        req = urllib.request.Request(PAPERLESS + "/api/documents/post_document/", data=body, method="POST")
        req.add_header("Content-Type", ctype)
        req.add_header("Authorization", f"Token {token}")
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                print(f"paperless 업로드 {r.status} {r.read().decode()[:120]}")
            return 0
        except urllib.error.HTTPError as e:
            print(f"paperless API 실패 {e.code} — consume 폴더 방식으로 넘어갑니다", file=sys.stderr)
    # 토큰이 없으면 consume 폴더에 복사만 한다(paperless 컨테이너가 집어간다)
    if not CONSUME.is_dir():
        print(f"consume 폴더 없음: {CONSUME}", file=sys.stderr)
        return 2
    dst = CONSUME / src.name
    shutil.copy2(src, dst)
    print(f"consume 폴더로 투입: {dst}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="N100 문서 도구 직결 헬퍼")
    sub = ap.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status").set_defaults(fn=cmd_status)

    p = sub.add_parser("merge")
    p.add_argument("output")
    p.add_argument("inputs", nargs="+")
    p.set_defaults(fn=cmd_merge)

    p = sub.add_parser("compress")
    p.add_argument("output")
    p.add_argument("input")
    p.add_argument("--level", type=int, default=3, choices=range(1, 10))
    p.set_defaults(fn=cmd_compress)

    p = sub.add_parser("ocr")
    p.add_argument("output")
    p.add_argument("input")
    # Stirling 3.5 는 다국어를 쉼표로 받는다 (kor+eng 는 400).
    p.add_argument("--lang", default="kor,eng")
    p.set_defaults(fn=cmd_ocr)

    p = sub.add_parser("paperless")
    p.add_argument("input")
    p.set_defaults(fn=cmd_paperless)

    args = ap.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
