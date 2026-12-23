# 프록시 사용 로그 추적

프록시(보통 18081)는 요청을 받을 때 사용 로그(~/.hermes/logs/llm-usage.jsonl)에 한 줄씩 남긴다. 필드: ts, model, provider, in, out, cached(있을 때). 비용은 기록하지 않는다.

추적 절차
1. 측정 시작 전 로그 줄 수를 기록한다.
2. 호출 후 최근 줄에서 model이 측정 모델과 같고 in/out이 응답 usage와 맞는 줄을 찾는다.
3. 시각·모델·토큰이 모두 맞는 줄을 그 호출의 증거로 쓴다. 같은 모델이 여러 번 나오면 시각과 토큰으로 구분한다.
4. provider 표기가 실제 업스트림과 다를 수 있다(무료 모델이 nvidia로 찍히는 경우). 모델 이름과 성공 여부로 판단하고 provider만 보고 경로/비용을 단정하지 않는다.
5. 비용이 필요하면 설정 단가를 따로 찾아 토큰에 곱한다. 로그에 비용이 없으면 0으로 단정하지 말고 미계산/설정 단가 0으로 구분한다.

복사용 확인
```python
import json
path = "/home/fred9303/.hermes/logs/llm-usage.jsonl"
model = "업스트림_모델_이름"
for line in open(path, encoding="utf-8"):
    d = json.loads(line)
    if d.get("model") == model:
        print(d["ts"], d.get("in"), d.get("out"))
```
