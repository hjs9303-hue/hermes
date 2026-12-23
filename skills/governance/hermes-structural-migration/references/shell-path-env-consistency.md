# Shell Path / Env Consistency

스크립트 내부 경로는 exported HERMES_HOME과 일치시킬 것.
하드코딩 /home/fred9303/.hermes와 셸 exported HERMES_HOME이 불일치하면 검증 실패.

내부 경로는 항상 os.environ.get() 또는 Path.home()/.hermes 로 재구성.
