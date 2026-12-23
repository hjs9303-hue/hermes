/* study_view.js — 보기 설정: 테마·글자 크기·글꼴·줄간격·여백 저장/복원
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
var VIEW = { theme: "white", size: "3", font: "sans", lh: "normal", blue: false, pad: "normal", design: "claude" };

function _viewFix() {
  if (!VIEW || typeof VIEW !== "object" || Array.isArray(VIEW)) VIEW = {};
  /* 261221-S0008A: 보기 설정값 앞뒤 공백·대문자는 떼고 맞춰 본다 */
  ["theme", "font", "lh", "pad", "design"].forEach(function (k) { if (typeof VIEW[k] === "string") VIEW[k] = VIEW[k].trim().toLowerCase(); });
  /* 261221-S1217A: 배열·참값이 글자크기로 둔갑하지 않게 글자·정상 숫자만 본다 */
  if (typeof VIEW.size === "string") VIEW.size = VIEW.size.trim();
  else if (typeof VIEW.size === "number" && isFinite(VIEW.size)) VIEW.size = String(VIEW.size);
  else VIEW.size = "";
  if (["white", "ivory", "dark", "sepia"].indexOf(VIEW.theme) < 0) VIEW.theme = "white";
  if (["1", "2", "3", "4", "5"].indexOf(VIEW.size) < 0) VIEW.size = "3";
  if (["sans", "serif"].indexOf(VIEW.font) < 0) VIEW.font = "sans";
  if (["normal", "wide"].indexOf(VIEW.lh) < 0) VIEW.lh = "normal";
  if (["normal", "narrow", "wide"].indexOf(VIEW.pad) < 0) VIEW.pad = "normal";
  if (["claude", "light", "dark", "glass", "minimal"].indexOf(VIEW.design) < 0) VIEW.design = "claude";
  VIEW.blue = !!VIEW.blue;
}
function applyView() {
  _viewFix();
  var b = document.body;
  if (!b || !b.classList) return;
  b.classList.remove("theme-white", "theme-ivory", "theme-dark", "theme-sepia");
  b.classList.add("theme-" + VIEW.theme);
  /* 261215-159: 디자인 종류 5가지 */
  b.classList.remove("design-claude", "design-light", "design-dark", "design-glass", "design-minimal");
  if (!VIEW.design || ["claude","light","dark","glass","minimal"].indexOf(VIEW.design) < 0) VIEW.design = "claude";
  /* 클로드형은 이 앱의 기본 종이빛 화면 그대로 — 기존 화면 테마(종이/세피아/다크)를 따라요 */
  if (VIEW.design !== "claude") b.classList.add("design-" + VIEW.design);
  b.classList.remove("pad-narrow", "pad-wide");
  if (VIEW.pad === "narrow") b.classList.add("pad-narrow");
  if (VIEW.pad === "wide") b.classList.add("pad-wide");
  b.classList.remove("fs1", "fs2", "fs3", "fs4", "fs5");
  b.classList.add("fs" + VIEW.size);
  b.classList.toggle("font-serif", VIEW.font === "serif");
  b.classList.toggle("lh-wide", VIEW.lh === "wide");
  b.classList.toggle("blue-on", !!VIEW.blue);
  var box = $("set-blue"); if (box) box.checked = !!VIEW.blue;
  [["set-theme", "theme"], ["set-size", "size"], ["set-font", "font"], ["set-lh", "lh"], ["set-pad", "pad"], ["set-design", "design"]].forEach(function (p) {
    var host = $(p[0]); if (!host) return;
    Array.prototype.forEach.call(host.querySelectorAll("button"), function (btn) {
      btn.classList.toggle("on", String(btn.dataset.v) === String(VIEW[p[1]]));
    });
  });
  try { localStorage.setItem("study.view", JSON.stringify(VIEW)); } catch (e) {}
}
function loadView() {
  try {
    var v = JSON.parse(localStorage.getItem("study.view") || "null");
    if (v && typeof v === "object" && !Array.isArray(v)) {
      ["theme", "size", "font", "lh", "blue", "pad", "design"].forEach(function (k) {
        if (Object.prototype.hasOwnProperty.call(v, k)) VIEW[k] = v[k];
      });
    }
  } catch (e) {}
  applyView();
}

