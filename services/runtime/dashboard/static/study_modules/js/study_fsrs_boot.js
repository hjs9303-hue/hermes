/* study_fsrs_boot.js — study_fsrs.js 싱글턴 초기화(DOMContentLoaded)
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
/* AP051: study_fsrs.js 싱글턴 활성화 — defer 스크립트가 끝난 뒤(initStudyFsrs 정의 후) 호출 */
window.addEventListener("DOMContentLoaded", function () {
  try {
    if (window.initStudyFsrs && !(window.StudyFsrs && typeof window.StudyFsrs.sort === "function")) {
      /* AA027: 오답노트 주소를 공부앱 기준(/study-app/api/...)으로 맞춰 같은 응답을 나눠 씁니다. */
      var _wn = (typeof api === "function") ? api("/api/study/wrong-notes") : "/api/study/wrong-notes";
      window.initStudyFsrs({ api: _wn });
    }
  } catch (e) { /* 복습 스케줄러가 없어도 앱은 그대로 동작 */ }
});
