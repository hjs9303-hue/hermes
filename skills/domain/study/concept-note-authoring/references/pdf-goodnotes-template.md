# PDF Goodnotes Template

Tested Goodnotes-optimized HTML/CSS for Markdown-to-PDF conversion using weasyprint.

## Install

```bash
sudo apt-get install -y weasyprint python3-markdown fonts-nanum
```

## Flow

Markdown -> HTML -> PDF

## Requirements

- Font: NanumGothic / Apple SD Gothic Neo fallback
- Page: A4, 20mm margins
- Heading 1: 20pt, bottom border
- Heading 2: 15pt, left accent bar
- Body: 11pt, line-height 1.7
- Code/pre: 9-9.5pt, light background
- Lists: comfortable padding for handwritten notes

## Notes

- Korean font fallback: NanumGothic, Nanum Gothic, Apple SD Gothic Neo
- One concept file per PDF is recommended for iPad study
- Output 레지스트리 path: `study/output_registry.yaml`
