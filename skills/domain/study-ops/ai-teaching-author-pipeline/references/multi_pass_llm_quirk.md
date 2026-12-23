# Multi-pass LLM 호출 시 발견된 패턴

## 문제
`hermes chat -q` 로 LLM을 호출하면 모델이 자동 도구 호출/메타 반성/파일 쓰기를 시도하고, 그 과정 텍스트가 출력에 섞인다.

예:
```
방금 파일을 먼저 생성해버렸는데, 내용이 너무 얇다.
```

## 해결
모든 Pass 프롬프트 상단에 다음을 추가한다.

```
CRITICAL RULES:
- Do NOT use any tools.
- Do NOT write files.
- Do NOT mention file paths.
- Output ONLY the requested content.
- Use plain text or code blocks. No meta commentary.
```

## 추가 팁
- 프롬프트 끝에 `Output ONLY JSON` / `Output ONLY markdown` 을 명시
- 파싱할 때는 Hermes 박스 `╭─ ⚕ Hermes ─` ~ `╰─` 사이만 사용
- JSON 평가는 모델이 스키마를 자유롭게 해석할 수 있으므로, validator 후 필요시 retry
