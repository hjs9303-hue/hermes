#!/usr/bin/env python3
import argparse, json, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
H = {"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"}
def main():
    ap = argparse.ArgumentParser(description="Extract table/chart image to Markdown table via /vision")
    ap.add_argument("image")
    args = ap.parse_args()
    req = urllib.request.Request("http://127.0.0.1:8090/vision", data=json.dumps({"image_path": args.image, "prompt": "이 이미지 속 표나 데이터를 누락 없이 깔끔한 마크다운 표(| 열 |)로 변환해줘."}).encode(), headers=H)
    print(urllib.request.urlopen(req, timeout=60).read().decode())
if __name__ == "__main__": main()
