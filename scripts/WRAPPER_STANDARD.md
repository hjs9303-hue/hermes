# 크론 스크립트 래퍼 표준 (2026-12-11, 키링)
크론 잡은 .py를 직접 가리키지 말고, 프로필 scripts/ 아래 run_*.sh 래퍼를 가리킨다.
래퍼 형식:
  #!/bin/bash
  exec /home/fred9303/.hermes/hermes-agent/.venv/bin/python <절대경로 .py> "$@"
이유: 크론 스케줄러는 스크립트를 exec 방식으로 실행해 shebang을 무시한다.
venv 파이썬(psycopg2 보유)을 직접 지정해야 ImportError가 없다.
원본 .py는 전역 scripts/ 하나만 유지하고, 프로필 폴더에는 래퍼만 둔다.
