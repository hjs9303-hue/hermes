#!/usr/bin/env python3
import argparse, json, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
H = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
def main():
    ap = argparse.ArgumentParser(description="Extract date, amount, merchant, medical claim eligibility from receipt/bill image")
    ap.add_argument("image")
    args = ap.parse_args()
    req = urllib.request.Request("http://127.0.0.1:8090/vision", data=json.dumps({"image_path": args.image, "prompt": "이 영수증/서류에서 날짜, 상호/병원명, 총액, 품목, 실손보험 청구 가능 여부를 JSON 형식으로만 답해줘."}).encode(), headers=H)
    print(urllib.request.urlopen(req, timeout=60).read().decode())
if __name__ == "__main__": main()
