/* 투자 탭 흐름 도식 한 장 (2026-12-13)
   시장 → 종목 → 판단 → 복기. 이미 있으면 다시 만들지 않는다. */
(function () {
  "use strict";
  var panel = document.getElementById("tab-charts");
  if (!panel || panel.querySelector(".iv-flow")) return;
  var box = document.createElement("section");
  box.className = "iv-flow";
  box.innerHTML =
    "<h2>투자 흐름</h2>" +
    "<p>시장부터 보고, 종목을 고르고, 판단하고, 복기해요.</p>" +
    '<div class="iv-flow-row">' +
    '<div class="iv-node"><b>시장</b><span>온도와 방향</span></div>' +
    '<div class="iv-arrow">→</div>' +
    '<div class="iv-node"><b>종목</b><span>분석과 타점</span></div>' +
    '<div class="iv-arrow">→</div>' +
    '<div class="iv-node"><b>판단</b><span>살지 기다릴지</span></div>' +
    '<div class="iv-arrow">→</div>' +
    '<div class="iv-node"><b>복기</b><span>맞았는지 확인</span></div>' +
    "</div>" +
    '<div class="iv-loop">↩ 복기 결과가 다음 판단으로 돌아가요</div>';
  panel.insertBefore(box, panel.firstChild);
})();
