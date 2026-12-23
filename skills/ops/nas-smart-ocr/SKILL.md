---
name: nas-smart-ocr
description: "스캔 PDF(610제·고시넷 봉모·NCS 등)를 받으면 텍스트 PDF인지 먼저 판별하고, 스캔본이면 ocrmypdf/tesseract(kor+eng)로 텍스트를 뽑으면서 수식·표 페이지는 200dpi PNG로 함께 뽑아 사람이 바로 검수하게 하는 절차."
index_description: "스캔 PDF 판별 → ocrmypdf kor+eng OCR → 수식·표 페이지 200dpi PNG 추출 → report.md. smart_ocr.py 사용."
trigger:
  - "스캔 PDF OCR"
  - "PDF 글자 추출"
  - "봉투모의 OCR"
  - "610제 OCR"
  - "수식 페이지 이미지로 뽑아"
  - "scan pdf ocr"
category: study
status: active
metadata_version: "1.0"
related_skills:
  - nas-study-organizer
  - pdf-study-pipeline
  - pickle-keyring-collab
---

# nas-smart-ocr — 스캔 PDF는 "판별 → OCR → 검수용 PNG" 3단으로

## 왜 이렇게 하나

스캔본을 OCR만 돌리면 **수식·표가 조용히 깨진다.** 1502제·610제·고시넷 봉모에서 실제로 숫자가 사라지거나
`l`/`1`, `O`/`0` 이 뒤섞였다. 그래서 텍스트와 함께 **그 페이지를 200dpi PNG로 남겨** 사람이 3초 만에 대조하게 한다.

## 준비 (N100 기준, 이미 설치돼 있음)

| 도구 | 확인된 상태(2026-12-11) |
|---|---|
| `ocrmypdf` | 16.13.0 (`/usr/bin/ocrmypdf`) |
| `tesseract` | 5.5.0, 언어 `kor` `eng` `osd` |
| PyMuPDF(fitz) | `/usr/bin/python3` 에만 있음 — **반드시 `/usr/bin/python3` 로 실행** |
| poppler | `pdftotext` `pdfinfo` `pdftoppm` `pdfimages` |

> `python3`(헤르메스 venv)에는 `fitz`가 없다. 스크립트는 `/usr/bin/python3`로 부른다.

## 사용

```bash
S=~/.hermes/skills/ops/nas-smart-ocr/smart_ocr.py

# ① 판별만 (빠름, 파일 안 건드림) — 스캔인지 텍스트인지 먼저 확인
/usr/bin/python3 $S "/path/문서.pdf" --detect-only

# ② 표준: 판별 → 스캔이면 OCR → 수식·표 페이지 PNG
/usr/bin/python3 $S "/path/문서.pdf"

# ③ 일부만 먼저(비용·시간 확인용)
/usr/bin/python3 $S "/path/문서.pdf" --pages 1-10 --json

# ④ OCR 없이 검수용 이미지만
/usr/bin/python3 $S "/path/문서.pdf" --no-ocr --dpi 200
```
주요 옵션: `--outdir` `--dpi`(기본 200) `--lang`(기본 `kor+eng`) `--pages` `--max-pages`
`--detect-only` `--no-ocr` `--force-ocr` `--jobs` `--png-limit` `--json` `--quiet`

## 출력

```
<PDF폴더>/<이름>_ocr/
  <이름>_ocr.pdf     OCR 텍스트층이 입혀진 PDF (스캔 페이지가 있을 때만)
  text.txt           페이지 구분(===== p.N =====) 텍스트 — OCR 후 기준
  pages/p0012.png    검수 대상 페이지 200dpi 원본 (수식·표·그림·스캔)
  report.md          쪽별 표: 종류·글자수·수식·표·그림·PNG 경로 + 다음 단계
  meta.json          기계용: 스캔 쪽 목록, PNG 쪽 목록, 소요 시간, 쪽별 지표
```

## 판정 기준 (스크립트 내부)

| 판정 | 조건 |
|---|---|
| 스캔 페이지 | 텍스트 60자 미만 (`MIN_TEXT_CHARS`) |
| 표 | 이미지에서 긴 가로선 ≥4 **그리고** 세로선 ≥4, 또는 벡터 드로잉 ≥24 |
| 수식 | 수식기호(∑∫√±≤≥×÷πΔ…) ≥6, 또는 ≥3 + 숫자비율 18% 초과 |
| 그림 | 이미지가 페이지 면적의 25% 이상 |
| PNG 필요 | 표·수식·그림 중 하나, 또는 스캔 페이지(글자 200자 미만 포함) |

`--png-limit`(기본 120장)으로 폭주를 막는다. 400쪽 스캔본은 `--pages`로 나눠 돌린다.

## 시간·비용 (실측 기준으로 계획)

- 판별(`--detect-only`): 페이지당 0.05~0.15초. 400쪽 ≈ 30초.
- OCR: ocrmypdf가 페이지당 0.6~2초(`--jobs 2`). 72쪽 봉모 ≈ 1~3분, 400쪽 ≈ 6~15분.
- PNG: 200dpi A4 한 장 ≈ 250~600KB.

## 검증 (끝났다고 말하기 전에)

```bash
# 1) OCR이 실제로 들어갔나 — OCR PDF에서 글자가 나오는지
pdftotext "<outdir>/<이름>_ocr.pdf" - | head -20

# 2) 스캔으로 판정된 쪽이 정말 스캔이었나 — report.md의 'scan' 줄과 PNG를 눈으로 확인
grep -c '| scan |' "<outdir>/report.md"

# 3) 수식 페이지 PNG가 있나
ls "<outdir>/pages" | head
```
- 텍스트 PDF인데 OCR을 돌렸다면 판별이 틀린 것이다. `--detect-only` 결과(`chars`)를 먼저 본다.
- 한글 OCR 품질이 나쁘면 `--lang kor` 단독, 또는 300dpi PNG를 사람이 보고 수치를 원본에서 고친다.
- **OCR 결과를 곧바로 '신뢰'로 넘기지 않는다.** 확정 텍스트만 `clean_learning_materials/신뢰_가능` 규칙에 맞춰 넘긴다(`nas-study-organizer`).

## 함정

1. **Cloudflare 100초 제한** — 이 스크립트를 브리지 `/hermes`로 원격 실행하면 큰 PDF는 524로 끊긴다. N100 안에서 직접 돌리고 결과만 NAS로 넘긴다.
2. **NAS 경로에 공백·한글** — 인용부호 필수(`"/mnt/nas_10tb/hermes/헤르메스 학습 자료/..."`).
3. **ocrmypdf rc=6** — "이미 텍스트가 있어 건너뜀". 실패가 아니며 스크립트는 성공으로 처리한다.
4. **이미 OCR된 PDF에 또 돌리기** — `--force-ocr` 없이는 텍스트층을 유지한다(중복 레이어 방지).
5. **`/hermes` 응답을 그대로 믿지 않기** — 반복문·글로브가 들어간 프롬프트에서 없는 결과를 만들어낸 사례가 있다. 스크립트 1개 실행 → 산출물 파일로 확인이 원칙.
6. 원본 PDF는 **절대 덮어쓰지 않는다.** 출력은 항상 `<이름>_ocr/` 폴더 안.

## 다음 단계

- 텍스트 확정 → `pdf-study-pipeline`/`nas-telegram-knowledge-pipeline`으로 넘겨 노트·개념카드 생성.
- 학습자료 폴더 정리는 `nas-study-organizer` 규칙(한글 폴더명, `99_구판/YYYY-MM-DD`, `DOC-` 정규화)을 따른다.
- 작업 전후 기록은 `pickle-keyring-collab`(이벤트 + 04_에이전트_협업)으로 남긴다.
