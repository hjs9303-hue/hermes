/* 공부방 기록 한 흐름: 푼 기록, 오답노트, 최근 본 단원을 이어 보여 준다.
   기록을 만들지 않는다. 있는 기록만 읽어 한 자리에서 보여 준다. */
(function () {
  "use strict";
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function base() {
    /* 공부방(/study-app) 안에서는 API 도 그 앞자리를 붙여야 관문을 지난다 (261216-84) */
    return "/study-app"; /* 261221 공개 루트에서도 API는 /study-app 아래로 */
  }
  function get(path) {
    var url = base() + path;
    /* AA027: 홈이 이미 받은 통계·오답노트·최근 본 단원은 공용 캐시에서 나눠 씁니다. */
    if (typeof window.getJSONFast === "function") {
      return window.getJSONFast(url, 45000).catch(function () { return { __error: "조회 실패" }; });
    }
    return fetch(url, { credentials: "same-origin" })
      .then(function (r) {
        return r.json().then(function (d) {
          if (!r.ok || !d || d.ok === false) return { __error: (d && d.error) || "조회 실패" };
          return d;
        });
      })
      .catch(function () { return { __error: "조회 실패" }; });
  }
  function box(label, count, note) {
    return '<div style="flex:1;min-width:0;border:1px solid var(--line,#e3ddd2);border-radius:14px;padding:10px 8px;text-align:center;background:var(--card,#fff)">' +
      '<div style="font-size:.8rem;color:var(--muted,#777)">' + esc(label) + '</div>' +
      '<div style="font-size:1.25rem;font-weight:800;line-height:1.3">' + count + '건</div>' +
      '<div style="font-size:.74rem;color:var(--muted,#777)">' + esc(note) + '</div></div>';
  }
  function arrow() {
    return '<div aria-hidden="true" style="align-self:center;color:var(--muted,#999);font-weight:700">→</div>';
  }
  function paint() {
    var anchor = document.getElementById("homeStats");
    if (!anchor || document.getElementById("studyFlow")) return;
    var host = document.createElement("div");
    host.id = "studyFlow";
    host.style.marginTop = "14px";
    anchor.parentNode.insertBefore(host, anchor.nextSibling);
    Promise.all([get("/api/study/stats"), get("/api/study/wrong-notes"), get("/api/study/recent")])
      .then(function (res) {
        var stats = res[0] || {}, wrong = res[1] || {}, recent = res[2] || {};
        var wrongErr = wrong.__error || "";
        var solved = stats.total || 0;
        var wrongItems = wrong.items || [];
        var recentItems = recent.items || [];
        var wrongCount = wrong.total != null ? wrong.total : wrongItems.length;
        var recentCount = recent.count != null ? recent.count : recentItems.length;
        var html = '<div class="sect"><span class="t">공부 기록 한 흐름</span>' +
          '<span class="n">본 단원 → 오답 → 복습 → 푼 기록</span></div>';
        html += '<div style="display:flex;gap:6px;align-items:stretch">' +
          box("최근 본 단원", recentCount, "이어보기") + arrow() +
          box("오답노트", wrongErr ? "조회 실패" : wrongCount, wrongErr ? "기록 없음이 아니에요" : "다시 풀기") + arrow() +
          box("푼 기록", solved, solved ? "정답률 계산" : "아직 없어요") +
          '</div>';
        if (wrongErr) {
          html += '<p class="sm" style="margin-top:8px">오답노트 조회에 실패했어요. 오답이 없는 것이 아니니 잠시 뒤 다시 열어 주세요.</p>';
        }
        if (!solved && !wrongErr && (wrongCount || recentCount)) {
          html += '<p class="sm" style="margin-top:8px">푼 기록은 아직 0건이라 정답률 통계는 비어 있어요. ' +
            '대신 오답노트 ' + wrongCount + '건과 최근 본 단원 ' + recentCount + '건이 복습으로 이어져요. ' +
            '문제를 풀면 푼 기록이 쌓이고 정답률이 여기에 함께 나와요.</p>';
        }
        if (wrongItems.length) {
          html += '<div class="sect" style="margin-top:12px"><span class="t" style="font-size:.94rem">복습할 오답 단원</span></div>' +
            wrongItems.slice(0, 5).map(function (it) {
              return '<button type="button" class="weak-row" data-act="nav" data-view="wrong" style="width:100%">' +
                '<span class="wr-bd"><div class="wr-t">' + esc(it.section || it.source || "오답") + '</div>' +
                '<div class="wr-s">틀린 횟수 ' + (it.wrong_count || 1) + '회</div></span>' +
                '<span class="wr-go">복습 →</span></button>';
            }).join("");
        }
        if (recentItems.length) {
          html += '<div class="sect" style="margin-top:12px"><span class="t" style="font-size:.94rem">최근 본 단원 이어보기</span></div>' +
            recentItems.slice(0, 3).map(function (x) {
              return '<button class="continue" style="margin-bottom:8px;width:100%" data-act="resume-recent" data-kind="' +
                esc(x.kind) + '" data-ref="' + esc(x.ref) + '">' +
                '<div class="bd"><span class="nm">' + esc(x.title || x.ref) + '</span>' +
                '<span class="mt">' + esc(x.meta || x.date || "") + '</span></div>' +
                '<span class="pill hl">이어보기</span></button>';
            }).join("");
        }
        host.innerHTML = html;
      });
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", paint);
  } else {
    paint();
  }
})();

/* 261220 표 행카드 머리글 이름표 */
(function(){function label(){document.querySelectorAll('table:not([data-tbl-labeled])').forEach(function(tb){var rows=tb.querySelectorAll('tr');if(!rows.length)return;var heads=[];rows[0].querySelectorAll('th,td').forEach(function(c){heads.push((c.textContent||'').trim())});var hasHead=!!tb.querySelector('thead')||!!rows[0].querySelector('th');if(hasHead)rows[0].dataset.header='1';rows.forEach(function(r,i){if(hasHead&&i===0)return;r.querySelectorAll('td').forEach(function(c,j){if(heads[j]&&j>0)c.dataset.label=heads[j]})});tb.dataset.tblLabeled='1'})}var queued=false;function queue(){if(queued)return;queued=true;setTimeout(function(){queued=false;label()},60)}if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',label);else label();new MutationObserver(queue).observe(document.documentElement,{childList:true,subtree:true})})();
