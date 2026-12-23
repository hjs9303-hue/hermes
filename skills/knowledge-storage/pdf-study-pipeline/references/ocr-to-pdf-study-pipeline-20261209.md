# OCR 출력 텍스트를 pdf-study-pipeline 입력으로 활용 (2026-12-09)

## 배경
NAS OCR 파이프라인(`nas_ocr_pipeline_v3.py`)이 PDF에서 텍스트를 추출하여 `/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/OCR텍스트/`에 `.txt` 파일로 저장함.

이 텍스트 파일들을 `pdf-study-pipeline`의 입력 소스로 활용하여 마크다운 노트 + 개념카드 변환 파이프라인으로 연결 가능.

## 연계 워크플로

### 1. OCR 완료 확인
```bash
# 상태 파일에서 대상 파일 처리 완료 확인
python3 -c "
import json
from pathlib import Path
st = Path('/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/연결정보/ocr_pipeline_v3_state.json')
d = json.loads(st.read_text())
for k in d.get('processed', {}):
    if '기계자료' in k:
        print(k)
"
```

### 2. OCR 텍스트 → 마크다운 노트 변환
OCR 결과 `.txt` 파일을 `pdf-study-pipeline`의 노트 형식으로 변환:

```python
from pathlib import Path

ocr_dir = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/헤르메스 처리자료/투자자료/OCR텍스트")
note_dir = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/기계자료_기계의진리/노트")
note_dir.mkdir(parents=True, exist_ok=True)

for txt_file in sorted(ocr_dir.glob("*기계*.txt")):
    # 이미 노트가 있으면 스킵
    md_name = txt_file.name.replace(".txt", ".md")
    target_file = note_dir / md_name
    if target_file.exists():
        continue
    
    text = txt_file.read_text(encoding="utf-8")
    if not text.strip():
        continue
    
    # 노트 형식으로 저장
    target_file.write_text(
        f"# {txt_file.stem}\n\n"
        f"> 원본: `{txt_file}`\n"
        f"> OCR 일자: {__import__('datetime').datetime.now().strftime('%Y-%m-%d')}\n"
        f"> 상태: 완료\n\n"
        f"---\n\n"
        f"{text.strip()}\n\n",
        encoding="utf-8"
    )
```

### 3. 개념카드 추출 (선택)
노트에서 핵심 용어 추출 → 개념카드 생성 (pdf-study-pipeline 6절 참조)

### 4. 로컬 동기화
```bash
cp -r "/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/기계자료_기계의진리/노트/" \
      "/home/fred9303/.hermes/nas_learnings/study/투자자료/기계자료_기계의진리/노트/"
```

## 핵심 포인트
- **이중 처리 방지**: OCR로 이미 텍스트 추출된 파일을 `pdftotext`로 재처리하지 않음
- **원본 경로 기록**: 노트 메타에 OCR 원본 txt 경로 명시
- **NAS 양쪽 저장**: NAS에 원본 PDF + OCR 텍스트 + 마크다운 노트 + 개념카드 모두 공존
- **5년 뒤 열람 가능**: NAS 경로만 알면 별도 도구 없이 바로 열람

## 적용 대상 (이번 세션)
기계자료_기계의진리 폴더의 8개 파일 OCR 완료 → 노트 변환 대기 중