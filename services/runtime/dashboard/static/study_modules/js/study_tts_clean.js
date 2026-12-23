/* tts_clean.js — 261221-STUDY-CONTENT-4SLOT: TTS 낭독 발음 정규화 (TTS_CLEAN_V1)
   설계 원문 §2-2 의 표(σ→응력 시그마, ε→변형률 입실론, Fe-C→철 탄소, HRC→로크웰 경도,
   MPa→메가파스칼, ①~④→1번~4번, P/A→에이 분의 피)를 낭독 직전에 적용한다.
   window.TTS_CLEAN_V1 === 0 이면 즉시 OFF(원문 그대로). 기존 함수는 감싸기만 한다. */
"use strict";

function _ttsCleanOff() {
  try {
    if (window.TTS_CLEAN_V1 === 0 || window.TTS_CLEAN_V1 === "0") return true;
  } catch (e) {}
  try { return localStorage.getItem("TTS_CLEAN_V1") === "0"; } catch (e) { return false; }
}

/* 긴 것부터 먼저: 단위·복합기호가 낱개 문자 치환보다 앞서야 한다 */
var _TTS_CLEAN_MAP = [
  [/MPa/g, "메가파스칼"],
  [/kPa/g, "킬로파스칼"],
  [/GPa/g, "기가파스칼"],
  [/HRC/g, "로크웰 경도"],
  [/HB/g, "브리넬 경도"],
  [/HV/g, "비커스 경도"],
  [/\bFe\s*[-–]\s*C\b/g, "철 탄소"],
  [/\bN\/mm²/g, "뉴턴 퍼 제곱밀리미터"],
  [/\bP\s*\/\s*A\b/g, "에이 분의 피"],
  [/\bM\s*\/\s*Z\b/g, "제트 분의 엠"],
  [/\bσ\b/g, "응력 시그마"],
  [/σ/g, "응력 시그마"],
  [/ε/g, "변형률 입실론"],
  [/δ/g, "변형량 델타"],
  [/τ/g, "전단응력 타우"],
  [/π/g, "파이"],
  [/α/g, "알파"],
  [/β/g, "베타"],
  [/θ/g, "세타"],
  [/λ/g, "람다"],
  [/①/g, "1번 "], [/②/g, "2번 "], [/③/g, "3번 "], [/④/g, "4번 "],
  [/⑤/g, "5번 "], [/⑥/g, "6번 "], [/⑦/g, "7번 "], [/⑧/g, "8번 "],
  [/℃/g, "도씨"],
  [/×/g, " 곱하기 "],
  [/÷/g, " 나누기 "],
  [/[=＝]/g, " 는 "],
  [/→/g, " 에서 "]
];

/* 낭독용 정리: 마크다운 표시·괄호 기호 제거 + 발음 치환 + 공백 정리 */
function _ttsCleanText(s) {
  if (typeof s !== "string") s = (s === null || s === undefined) ? "" : String(s);
  if (_ttsCleanOff()) return s;
  var out = s.replace(/\*\*/g, "").replace(/[#>`_~]/g, " ");
  for (var i = 0; i < _TTS_CLEAN_MAP.length; i++) {
    out = out.replace(_TTS_CLEAN_MAP[i][0], _TTS_CLEAN_MAP[i][1]);
  }
  out = out.replace(/\s+/g, " ").trim();
  return out;
}

/* 261221-STUDY-LOOP-C 의 _slTtsClean 이 있으면 그 결과 뒤에 발음 치환을 덧붙인다 */
function _ttsCleanInstall() {
  try {
    if (window.__ttsCleanInstalled) return;
    window.__ttsCleanInstalled = true;
    if (typeof window._slTtsClean === "function" && !window._slTtsClean.__ttsWrapped) {
      var orig = window._slTtsClean;
      window._slTtsClean = function (s) {
        var base = orig(s);
        return _ttsCleanOff() ? base : _ttsCleanText(base);
      };
      window._slTtsClean.__ttsWrapped = true;
    }
  } catch (e) {}
}

if (typeof window !== "undefined") {
  window._ttsCleanText = _ttsCleanText;
  window._ttsCleanOff = _ttsCleanOff;
  try {
    if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", _ttsCleanInstall);
    else _ttsCleanInstall();
  } catch (e) {}
}
