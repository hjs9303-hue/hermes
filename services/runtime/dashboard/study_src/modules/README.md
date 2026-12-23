# study_src/modules — 공부앱 화면 정본

- 화면을 고칠 때는 study.html 을 직접 고치지 말고 이 폴더의 기능별 모듈을 고친 뒤
  build.py --write 로 조립한다. build.py --check 는 라이브와 같은지 검사만 한다.
- 모듈: 00-head / 01-header / 02-view-home / 03-view-hub / 04-view-units /
  05-view-wrong / 06-view-planner / 07-view-exam-nav / 08-focus / 09-reader /
  10-run / 11-exam-overlay / 12-settings / 13-scripts-tail
- JS 로직 정본은 static/study_modules/js/ 기능별 파일이다. 13-scripts-tail 은 로딩 순서만 담는다.
- 과목·진행률 추가는 해당 view 모듈만 고치면 돼서 다른 화면과 충돌이 줄어든다.
