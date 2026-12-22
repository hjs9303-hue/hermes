#!/usr/bin/env python3
"""YT 아카이브 차트 이미지 0토큰 OCR 백필 (keyring_4, 261221-YT-7DAY-ARCHIVE1)

- 대상: ~/.hermes/data/youtube_archive/{분류}/{채널}/images/*.jpg
- 산출: 같은 채널 폴더의 ocr/<이미지명>.ocr.md
- 재개 가능: 이미 ocr.md 가 있으면 건너뛴다(SKIPPED)
- 시간 예산: OCR_BUDGET_SEC (기본 240) 넘으면 남은 건 다음 회차로
- 저부하: OMP_THREAD_LIMIT=1, nice -n 19, 워커 1개(순차)
- 기록: ~/.hermes/state/yt_ocr_backfill_manifest.jsonl (1건 1줄)
"""
import json
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path.home() / ".hermes/data/youtube_archive"
MANIFEST = Path.home() / ".hermes/state/yt_ocr_backfill_manifest.jsonl"
BUDGET = int(os.environ.get("OCR_BUDGET_SEC", "240"))
MAX_IMAGES = int(os.environ.get("OCR_MAX_IMAGES", "400"))
PSM = os.environ.get("OCR_PSM", "6")
LANG = os.environ.get("OCR_LANG", "kor+eng")


def targets():
    out = []
    for cat_dir in sorted(ROOT.iterdir()):
        if not cat_dir.is_dir():
            continue
        for ch_dir in sorted(cat_dir.iterdir()):
            if not ch_dir.is_dir():
                continue
            img_dir = ch_dir / "images"
            ocr_dir = ch_dir / "ocr"
            if not img_dir.is_dir():
                continue
            for img in sorted(img_dir.glob("*.jpg")):
                out.append((cat_dir.name, ch_dir.name, img, ocr_dir / (img.stem + ".ocr.md")))
    return out


def ocr_one(img):
    env = dict(os.environ, OMP_THREAD_LIMIT="1")
    r = subprocess.run(
        ["nice", "-n", "19", "tesseract", str(img), "stdout", "-l", LANG, "--psm", PSM],
        capture_output=True, text=True, env=env, timeout=90,
    )
    return r.returncode, (r.stdout or ""), (r.stderr or "")


def main():
    t0 = time.time()
    items = targets()
    done = skipped = failed = 0
    touched = []
    MANIFEST.parent.mkdir(parents=True, exist_ok=True)
    with MANIFEST.open("a", encoding="utf-8") as mf:
        for cat, ch, img, ocr_path in items:
            if done >= MAX_IMAGES:
                break
            if time.time() - t0 > BUDGET:
                break
            if ocr_path.exists() and ocr_path.stat().st_size > 0:
                skipped += 1
                continue
            rc, txt, err = ocr_one(img)
            clean = " ".join(txt.split())
            if rc != 0 and not clean:
                failed += 1
                mf.write(json.dumps({"img": str(img), "status": "FAIL", "rc": rc,
                                     "err": err[-200:], "ts": int(time.time())},
                                    ensure_ascii=False) + "\n")
                continue
            ocr_path.parent.mkdir(parents=True, exist_ok=True)
            body = (
                f"# OCR — {img.name}\n"
                f"- 채널: {ch} ({cat})\n"
                f"- 원본: images/{img.name}\n"
                f"- 엔진: tesseract {LANG} psm{PSM} (0토큰)\n"
                f"- 글자수: {len(clean)}\n\n"
                f"## 본문\n{clean}\n"
            )
            tmp = ocr_path.with_suffix(".tmp")
            tmp.write_text(body, encoding="utf-8")
            os.replace(tmp, ocr_path)
            done += 1
            touched.append(str(ocr_path))
            mf.write(json.dumps({"img": str(img), "ocr": str(ocr_path), "status": "OK",
                                 "chars": len(clean), "ts": int(time.time())},
                                ensure_ascii=False) + "\n")
    print(json.dumps({
        "total_images": len(items), "ocr_done": done, "skipped_existing": skipped,
        "failed": failed, "elapsed_sec": round(time.time() - t0, 1),
        "budget_sec": BUDGET, "sample": touched[:3],
    }, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
