#!/usr/bin/env python3
import sys
import argparse, json, pymupdf as fitz
def main():
    ap = argparse.ArgumentParser(description="Check Hancom HyhwpEQ PUA chars in PDF")
    ap.add_argument("pdf")
    args = ap.parse_args()
    doc = fitz.open(args.pdf)
    pua = sum(sum(1 for c in page.get_text() if 0xE000 <= ord(c) <= 0xF8FF) for page in doc)
    print(json.dumps({"pdf": args.pdf, "pages": len(doc), "hancom_pua_chars": pua, "needs_restore": pua > 0}, ensure_ascii=False))
if __name__ == "__main__": sys.exit(main())
