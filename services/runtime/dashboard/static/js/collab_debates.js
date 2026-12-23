/* 협업관제 · 📋 결재함(전자결재 품의서) — 2026-12-14 pickle_4
   이미 된 일은 증거 확인 후 자동 닫기, 당연한 일은 실행팀 검토만으로 자동 진행, 구조 일은 총괄팀 결정, 돈·삭제·보안만 사장님.
   API: GET /api/debates · POST /api/debates/decide   (routes/collab.py)
   이 파일은 collab.js를 건드리지 않고 탭·패널을 스스로 붙인다. */
(function () {
  if (window.__collabDebates) return;
  window.__collabDebates = true;

  var $ = function (id) { return document.getElementById(id); };
  function plain(t) {
    return String(t || "")
      .replace(/`+/g, "").replace(/\|/g, " ")
      .replace(/\*\*/g, "")
      .replace(/^#{1,6}\s*/gm, "")
      .replace(/^\s*[>\-\*]\s+/gm, "")
      .replace(/\s+/g, " ")
      .trim();
  }

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  var css = ""
    + "#pane-debates{max-width:100%;overflow-x:hidden}"
    + ".db-wrap{display:flex;flex-direction:column;gap:10px;padding:2px 0 24px}"
    + ".db-hint{font-size:12.5px;color:#7a7264;line-height:1.5}"
    + ".db-card{position:relative;box-sizing:border-box;max-width:100%;background:#fffdf6;"
    + "border:1px solid #e7dfcd;border-radius:14px;padding:14px 14px 12px;"
    + "box-shadow:0 1px 2px rgba(90,70,30,.06);overflow:hidden}"
    + "html[data-theme='dark'] .db-card{background:#20201d;border-color:#3a3833}"
    + ".db-card>header{display:flex;justify-content:space-between;gap:8px;font-size:11.5px;color:#8b8271;"
    + "letter-spacing:.02em;margin-bottom:6px}"
    + ".db-card h3{margin:0 0 6px;font-size:15.5px;line-height:1.35;word-break:keep-all}"
    + ".db-sum{margin:0 0 10px;font-size:13px;line-height:1.55;color:#4b463c;word-break:keep-all;display:-webkit-box;-webkit-line-clamp:5;-webkit-box-orient:vertical;overflow:hidden}"
    + "html[data-theme='dark'] .db-sum{color:#cfc9bb}"
    + ".db-line{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin:0 0 10px}"
    + ".db-step{position:relative;min-width:0;border:1px dashed #d8cfba;border-radius:10px;"
    + "padding:6px 4px;text-align:center;font-size:10.5px;color:#8b8271;line-height:1.35}"
    + ".db-step b{display:block;font-size:11px;color:#3f3a31;font-weight:600;margin-top:2px;"
    + "overflow:hidden;text-overflow:ellipsis;white-space:nowrap}"
    + "html[data-theme='dark'] .db-step b{color:#e6e0d2}"
    + ".db-step.on{border-style:solid;border-color:#c9b98e;background:#fbf4e2}"
    + "html[data-theme='dark'] .db-step.on{background:#2c2a24;border-color:#6a5f43}"
    + ".db-step.on::after{content:'✓';position:absolute;top:-7px;right:-4px;width:15px;height:15px;"
    + "border-radius:50%;background:#c0392b;color:#fff;font-size:10px;line-height:15px}"
    + ".db-bubble{margin:0 0 6px;padding:7px 10px;border-radius:10px;font-size:12.5px;line-height:1.45;"
    + "word-break:keep-all;max-width:100%}"
    + ".db-bubble.pro{background:#eef4fd;color:#1f3f6d;border:1px solid #d5e3f7}"
    + ".db-bubble.con{background:#fdf1e9;color:#7a4520;border:1px solid #f6ddc9}"
    + ".db-chair{margin:8px 0 10px;padding:9px 11px;border-left:3px solid #c0392b;background:#fdf8ef;"
    + "font-size:12.5px;line-height:1.5;border-radius:6px;word-break:keep-all}"
    + "html[data-theme='dark'] .db-chair{background:#26241f;color:#ded8c9}"
    + ".db-actions{display:flex;gap:8px;flex-wrap:wrap}"
    + ".db-btn{flex:1 1 140px;min-width:0;border:0;border-radius:10px;padding:11px 10px;"
    + "font-size:13.5px;font-weight:600;cursor:pointer;transition:transform .12s ease}"
    + ".db-btn:active{transform:scale(.97)}"
    + ".db-btn.stamp{background:#c0392b;color:#fff}"
    + ".db-btn.reject{background:#efe9dc;color:#6b6151}.db-btn.delete{background:#f7e4e2;color:#a32c22;flex:0 1 90px}"
    + ".db-btn.restore{background:#eef1f6;color:#3b4a63;flex:0 1 auto;margin-top:6px}"
    + ".db-done{display:inline-block;font-size:12px;font-weight:700;padding:6px 10px;border-radius:8px}"
    + ".db-done.ok{background:#eaf5ec;color:#1f6b3a}"
    + ".db-done.no{background:#f5ecec;color:#8a3b3b}"
    + ".db-stamp{position:absolute;right:16px;top:44px;width:78px;height:78px;border:3px solid #c0392b;border-radius:50%;display:flex;align-items:center;justify-content:center;"
    + "color:#c0392b;font-weight:800;font-size:13px;letter-spacing:.06em;opacity:0;"
    + "transform:rotate(-14deg) scale(1.8);pointer-events:none}"
    + ".db-card.stamping .db-stamp{opacity:.92;transform:rotate(-14deg) scale(1);"
    + "transition:opacity .12s ease,transform .32s cubic-bezier(.2,1.4,.5,1)}"
    + ".db-toast{position:fixed;left:50%;bottom:26px;transform:translateX(-50%);background:#2f2b25;"
    + "color:#fff;font-size:13px;padding:10px 16px;border-radius:999px;z-index:9999;max-width:90vw}"
    + ".db-review{display:flex;align-items:center;gap:6px;margin:0 0 9px;max-width:100%;overflow:hidden}"
    + ".db-badge{flex:0 0 auto;font-size:11px;font-weight:700;line-height:1.4;padding:2px 8px;border-radius:999px;white-space:nowrap}"
    + ".db-badge.good{background:#eaf5ec;color:#1f6b3a;border:1px solid #cfe6d6}"
    + ".db-badge.warn{background:#fdf1e9;color:#8a4b17;border:1px solid #f2d9c2}"
    + ".db-badge.mute{background:#efece4;color:#7a7264;border:1px solid #e2dccd}"
    + ".db-why{flex:1 1 auto;min-width:0;font-size:12px;color:#8b8271;line-height:1.45;word-break:keep-all}"
    + "html[data-theme='dark'] .db-why{color:#a9a294}"
    + ".db-explain{display:grid;gap:7px;margin:0 0 10px}"
    + ".db-sec{border:1px solid #e7dfcd;border-radius:10px;padding:8px 10px;background:#fffefa}"
    + "html[data-theme='dark'] .db-sec{background:#24231f;border-color:#3a3833}"
    + ".db-sec b{display:block;font-size:12px;margin-bottom:3px;color:#6b5d3f}"
    + "html[data-theme='dark'] .db-sec b{color:#d8c690}"
    + ".db-sec p{margin:0;font-size:13px;line-height:1.55;color:#4b463c;word-break:keep-all}"
    + "html[data-theme='dark'] .db-sec p{color:#d8d2c2}"
    + ".db-op{margin:4px 0 0;padding-left:16px;font-size:12.5px;line-height:1.5}"
    + ".db-two{display:grid;grid-template-columns:1fr 1fr;gap:7px}"
    + "@media(max-width:430px){.db-two{grid-template-columns:1fr}}"
    + "@media(max-width:430px){.db-card h3{font-size:15px}.db-step{font-size:10px}"
    + ".db-btn{flex:1 1 100%}}"
    /* 2026-12-14: 갱신할 때 보던 내용이 사라지지 않고 부드럽게 자리만 바뀐다 */
    + ".db-wrap{transition:opacity .22s ease}"
    + ".db-wrap.db-refreshing{opacity:.82}"
    + ".db-card{transition:opacity .25s ease,transform .25s ease,box-shadow .25s ease}"
    + ".db-wrap.db-fresh .db-card{animation:dbRise .42s cubic-bezier(.2,.9,.3,1) both}"
    + "@keyframes dbRise{from{opacity:.55;transform:translateY(6px)}to{opacity:1;transform:none}}"
    + "@media(prefers-reduced-motion:reduce){.db-wrap.db-fresh .db-card{animation:none}.db-card{transition:none}}"
    + ".db-sec{transition:border-color .2s ease,background .2s ease}"
    + ".db-ops2 .db-sec{min-height:64px}"
    + "#pane-debates.db-enter{animation:dbFade .26s ease both}"
    + "@keyframes dbFade{from{opacity:.6}to{opacity:1}}"
    /* 2026-12-15 (261215-49): 내 결정함 묶음 제목·접힌 기록 */
    + ".db-group{margin:14px 0 2px;font-size:14px;font-weight:700;word-break:keep-all}"
    + ".db-group small{display:block;margin-top:2px;font-size:12px;font-weight:400;color:#8b8271;line-height:1.45}"
    + "html[data-theme='dark'] .db-group small{color:#a9a294}"
    + ".db-fold{border:1px solid #e7dfcd;border-radius:14px;padding:10px 12px;background:#fffdf6;max-width:100%;box-sizing:border-box}"
    + "html[data-theme='dark'] .db-fold{background:#20201d;border-color:#3a3833}"
    + ".db-fold>summary{cursor:pointer;font-size:13.5px;font-weight:700;padding:4px 2px;word-break:keep-all}"
    + ".db-fold .db-wrap{padding-top:10px}"
    + ".db-opsline{margin:0 0 10px;font-size:12.5px;color:#7a7264;word-break:keep-all}"
    + "html[data-theme='dark'] .db-opsline{color:#a9a294}";

  function addStyle() {
    if ($("db-style")) return;
    var st = document.createElement("style");
    st.id = "db-style";
    st.textContent = css;
    document.head.appendChild(st);
  }

  function inject() {
    var tabs = $("tabs");
    if (!tabs) return false;
    /* 2026-12-14: 결재함은 별도 탭이 아니라 「작업」 탭 안 세그먼트다.
       탭 버튼은 만들지 않는다(collab.js 의 TABGROUPS 가 그린다). */
    if (!$("pane-debates")) {
      var sys = $("pane-system");
      var pane = document.createElement("div");
      pane.className = "pane";
      pane.id = "pane-debates";
      pane.innerHTML = "<div class=\"db-wrap\" id=\"db-wrap\"><div class=\"db-hint\">불러오는 중…</div></div>";
      if (sys && sys.parentNode) sys.parentNode.appendChild(pane);
      else document.body.appendChild(pane);
    }
    addStyle();
    return true;
  }

  function toast(msg) {
    var t = document.createElement("div");
    t.className = "db-toast";
    t.textContent = msg;
    document.body.appendChild(t);
    setTimeout(function () { t.remove(); }, 2600);
  }

  function restoreBtn(it) {
    return "<div class=\"db-actions\"><button class=\"db-btn restore\" data-file=\"" + esc(it.file)
      + "\" data-decision=\"restore\">↩ 아카이브에서 되돌리기</button></div>";
  }

  function step(label, value, on) {
    return "<div class=\"db-step" + (on ? " on" : "") + "\">" + esc(label)
      + "<b>" + esc(value) + "</b></div>";
  }

  var LIVE = true;

  var KR={keyring:"키링1",keyring_2:"키링2",keyring_3:"키링3",keyring_4:"키링4",keyring_5:"키링5",pickle_3:"피클3",pickle_2:"피클4",pickle:"피클1",pickle_4:"피클2",muse:"뮤즈1",muse_2:"뮤즈2",hermes:"헤르메스",hermes_2:"헤르메스2",cue:"큐잉",queing:"큐잉",queing_2:"큐잉2",queuing_3:"큐잉3",muse_3:"뮤즈3",gemini:"제미나이",gemini_2:"제미나이2",gemini_3:"제미나이3",gemini_4:"제미나이4",gemini_5:"제미나이5"};
  /* 담당만 붙고 의견이 비어 있는 채로 얼마나 지났는지 한눈에 보이게 한다(2026-12-15 261215-104).
     assigned_at 기준 경과를 '3일째'·'5시간째'로 붙인다. 의견(verdict)이 붙으면 시간 표시를 뺀다. */
  function ageLabel(ms){
    if(!ms)return "";
    var h=(Date.now()-ms)/3600000;
    if(h<1)return "방금";
    if(h<24)return Math.floor(h)+"시간째";
    return Math.floor(h/24)+"일째";
  }
  function flowName(it,stage){var f=it.flow||{},e=f[stage]||{};
    var age=e.reviewer&&!e.verdict?ageLabel(Number(e.assigned_at||0)*1000):"";
    var ageTag=age?" ("+age+")":"";
    if(e.verdict==="approve")return (KR[e.reviewer]||e.reviewer||"")+" 승인";
    if(e.reviewer)return (KR[e.reviewer]||e.reviewer)+(e.role==="예비"?" 예비":"")+" 검토 중"+ageTag;
    if(stage==="dev"&&((it.pros||[]).length||(it.cons||[]).length))return "검토 있음";
    return "대기";}
  function flowDone(it,stage){var f=it.flow||{},e=f[stage]||{};
    return e.verdict==="approve"||(stage==="dev"&&((it.pros||[]).length||(it.cons||[]).length)>0);}
  function card(it) {
    /* 찬성/주의/반대 말풍선은 두지 않는다(2026-12-14). 의견은 실행팀·총괄팀 두 칸으로만 본다. */
    var ex = it.explain || {};
    var ops = ex.opinions || { "찬성": it.pros || [], "주의": it.cons || [], "반대": [] };
    function sec(label, text) {
      return "<div class=\"db-sec\"><b>" + esc(label) + "</b><p>" + esc(plain(text || "")) + "</p></div>";
    }
    function opList(label, arr) {
      arr = arr || [];
      var body = arr.length
        ? "<ul class=\"db-op\">" + arr.map(function (x) { return "<li>" + esc(plain(x)) + "</li>"; }).join("") + "</ul>"
        : "<p>아직 적힌 의견이 없어요.</p>";
      return "<div class=\"db-sec\"><b>" + esc(label) + " " + arr.length + "건</b>" + body + "</div>";
    }
    var teamOps = it.team_opinions || { dev: [], coord: [] };
    function teamSec(label, stage, arr, emptyText) {
      arr = arr || [];
      var f = (it.flow || {})[stage] || {};
      var who = f.reviewer ? ((KR[f.reviewer] || f.reviewer) + (f.role === "예비" ? " 예비" : "") + (f.verdict === "approve" ? " 승인" : " 검토 중")) : "";
      var body = arr.length
        ? "<ul class=\"db-op\">" + arr.map(function (x) { return "<li>" + esc(plain(x)) + "</li>"; }).join("") + "</ul>"
        : "<p>" + esc(emptyText) + (who ? " (" + esc(who) + ")" : "") + "</p>";
      return "<div class=\"db-sec\"><b>" + esc(label) + "</b>" + body + "</div>";
    }
    /* 2026-12-14 지우님 지시: 찬성·주의·반대 대신 실행팀 의견과 총괄팀 의견 두 칸만 보여 준다.
       실행팀은 '만들 수 있는지', 총괄팀은 '지금 해야 하는지'를 적는 자리다. 반대 제안은 화면에서 내린다. */
    var explain = "<div class=\"db-explain\">"
      + sec("무엇인지", ex.what || it.summary || it.title)
      + sec("왜 하는지", ex.why || "문서에 이유가 따로 적혀 있지 않아요. 기안자에게 쉽게 적어 달라고 해야 판단할 수 있어요.")
      + "<div class=\"db-two db-ops2\">"
      + teamSec("실행팀 의견 · 만들 수 있나", "dev", teamOps.dev,
          "아직 실행팀 의견이 없어요. 실행팀 중 남는 사람이 '만들 수 있는지'를 봅니다.")
      + teamSec("총괄팀 의견 · 지금 해야 하나", "coord", teamOps.coord,
          "아직 총괄팀 의견이 없어요. 뮤즈1·뮤즈2가 주업무로 '지금 해야 하는지'를 먼저 보고, 피클1·피클2는 예비로만 붙습니다.")
      + "</div>"
      + "<div class=\"db-two\">"
      + sec("결정하면", ex.if_approve || "결재하면 이 제안이 티켓으로 넘어가 담당자가 실제로 진행합니다.")
      + sec("안 하면", ex.if_not || "결정하지 않으면 지금 상태가 그대로 남습니다.")
      + "</div></div>"
      + (function () {
          var a = (ops["찬성"] || []).length, b = (ops["주의"] || []).length, c = (ops["반대"] || []).length;
          return "<p class=\"db-opsline\">" + ((a + b + c)
            ? ("의견은 찬성 " + a + "건 · 주의 " + b + "건 · 반대 " + c + "건이에요. 자세한 내용은 위 실행팀·총괄팀 칸에 있어요.")
            : "찬성·주의·반대 의견이 아직 없어요.") + "</p>";
        })();
    var rv = it.review || {};
    var rcls = rv.verdict === "찍을 만함" ? "good"
      : (rv.verdict === "이미 된 일로 보임" ? "mute" : (rv.verdict ? "warn" : ""));
    var review = rcls ? "<div class=\"db-review\"><span class=\"db-badge " + rcls + "\">"
      + esc(rv.route_label || rv.verdict) + "</span>"
      + (rv.why ? "<span class=\"db-why\">" + esc(rv.why) + "</span>" : "") + "</div>" : "";
    var chair = it.chair ? "<div class=\"db-chair\"><b>총괄팀</b> · " + esc(plain(it.chair)) + "</div>" : "";
    var acts;
    if (it.status === "대기" && !LIVE) {
      acts = "<div class=\"db-hint\">지금은 읽기 전용입니다 — 화면 서버가 새 결재 API를 아직 읽지 않아 도장을 찍을 수 없습니다.</div>";
    } else if (it.status === "대기") {
      acts = "<div class=\"db-actions\">"
        + "<button class=\"db-btn stamp\" data-file=\"" + esc(it.file) + "\" data-decision=\"approve\">✅ 승인</button>"
        + "<button class=\"db-btn reject\" data-file=\"" + esc(it.file) + "\" data-decision=\"reject\">❌ 반려</button>"
        + "<button class=\"db-btn delete\" data-file=\"" + esc(it.file) + "\" data-decision=\"delete\">🗑 삭제</button>"
        + "</div>";
    } else if (it.status === "대기") {
      acts = "<div class=\"db-hint\">" + ((rv.route || "") === "coord" ? "총괄팀이 결정해 자동으로 진행합니다. 사장님 도장은 필요 없어요." : "인공지능 검토로 자동 진행합니다. 사장님 도장은 필요 없어요.") + "</div>";
    } else if (it.status === "처리됨") {
      acts = "<span class=\"db-done ok\">✔ 티켓까지 끝나 결과가 제안서에 붙었습니다</span>";
    } else if (it.status === "승인") {
      acts = "<span class=\"db-done ok\">✔ 결재 완료 — 티켓으로 넘겼습니다</span>" + restoreBtn(it);
    } else if (it.status === "삭제됨") {
      acts = "<span class=\"db-done no\">🗑 삭제 — 아카이브(삭제됨)에 보관 중</span>" + restoreBtn(it);
    } else {
      acts = "<span class=\"db-done no\">반려해서 아카이브했습니다</span>" + restoreBtn(it);
    }
    return "<article class=\"db-card\" data-card=\"" + esc(it.file) + "\">"
      + "<div class=\"db-stamp\">결재 완료</div>"
      + "<header><span>" + esc(it.doc_no || ("제안 " + (it.proposal_no || "?") + "번")) + (it.order_label ? " · " + esc(it.order_label) : "") + "</span><span>" + esc(it.date || "") + "</span></header>"
      + "<h3>" + esc(it.title) + "</h3>"
      + "<p class=\"db-friendly\">아래를 눌러 펼치면 무엇인지, 왜 하는지, 결정하면 어떻게 되는지 친절하게 설명해 드려요. 승인·반려 버튼은 접지 않고 바로 보여요.</p>"
      + "<details class=\"db-fold\"><summary>자세히 보기 · 친절한 설명 펼치기</summary>"
      + explain
      + review
      + "</details>"
      + "<div class=\"db-line\">"
      + step("기안", it.drafter || "-", true)
      + step("실행팀", flowName(it,"dev"), flowDone(it,"dev"))
      + ((rv.route || "") === "auto" ? step("자동 진행", it.status === "대기" ? "검토 뒤 바로" : it.status, it.status !== "대기")
         : step("총괄팀", flowName(it,"coord"), flowDone(it,"coord")))
      + ((rv.route || "") === "boss" ? step("사장님", it.status === "대기" ? "대기" : it.status, it.status !== "대기") : "")
      + "</div>" + chair + acts + "</article>";
  }

  /* 2026-12-15 (261215-49): 내 결정함 하나로 모으기.
     지우님만 정할 일(돈·삭제·열쇠·보안 결재와 보류 결정)을 맨 위에 모으고,
     인공지능끼리 끝낼 일과 이미 끝난 기록은 접어 둬 섞이지 않게 한다. */
  function isMine(it) {
    return it.status === "대기" && (((it.review || {}).route || "") === "boss"
      || ((it.flow || {}).stage || "") === "boss");
  }
  function isReady(it) { return isMine(it) && it.order_rank === 0; }
  function myCount(data) {
    var items = (data && data.items) || [], held = (data && data.held) || [];
    return items.filter(isReady).length + held.filter(function (h) { return h.mine; }).length;
  }
  function heldCard(h) {
    function sec(label, text) {
      return "<div class=\"db-sec\"><b>" + esc(label) + "</b><p>" + esc(plain(text || "")) + "</p></div>";
    }
    return "<article class=\"db-card\">"
      + "<header><span>보류 결정" + (h.mine ? " · 내가 정할 일" : "") + "</span><span>"
      + esc(h.resume ? ("다시 여는 날 " + h.resume) : "") + "</span></header>"
      + "<h3>" + esc(h.title) + "</h3>"
      + "<div class=\"db-explain\">"
      + sec("왜 멈춰 있나", h.reason || "멈춘 이유가 적혀 있지 않아요. 담당에게 이유를 적어 달라고 해야 판단할 수 있어요.")
      + "<div class=\"db-two\">"
      + sec("결정할 사람", h.decision_owner || "적혀 있지 않아요.")
      + sec("결정하면", "결정이 정해지면 보류를 풀고 담당이 이어서 진행합니다. 안 정하면 지금처럼 멈춰 있어요.")
      + "</div></div>"
      + "<div class=\"db-hint\">" + (h.mine
          ? "이건 지우님이 정해 주셔야 풀립니다. 대화로 정해 주시면 총괄팀이 보류를 풀고 이어갑니다."
          : "이건 인공지능끼리 정해 풀 일이라 지우님 결정은 필요 없어요.") + "</div>"
      + "</article>";
  }
  function groupTitle(title, sub) {
    return "<div class=\"db-group\">" + esc(title) + "<small>" + esc(sub) + "</small></div>";
  }
  function fold(title, sub, inner) {
    if (!inner) return "";
    return "<details class=\"db-fold\"><summary>" + esc(title) + "</summary>"
      + "<div class=\"db-hint\" style=\"margin-top:6px\">" + esc(sub) + "</div>"
      + "<div class=\"db-wrap\">" + inner + "</div></details>";
  }

  function render(data, live) {
    LIVE = live !== false;
    var wrap = $("db-wrap");
    if (!wrap) return;
    var items = (data && data.items) || [];
    var held = (data && data.held) || [];
    var ready = items.filter(isReady);
    var mineWait = items.filter(function (i) { return isMine(i) && !isReady(i); });
    var heldMine = held.filter(function (h) { return h.mine; });
    var heldOther = held.filter(function (h) { return !h.mine; });
    var aiWait = items.filter(function (i) { return i.status === "대기" && !isMine(i); });
    var doneItems = items.filter(function (i) { return i.status !== "대기"; });
    var counter = $("n-debates");
    var mineN = ready.length + heldMine.length;
    if (counter) counter.textContent = mineN ? mineN : "";
    if (!items.length && !held.length) {
      wrap.innerHTML = "<div class=\"db-hint\">결정할 일이 없습니다. 제안함에 문서가 올라오거나 보류 결정이 생기면 여기에 모입니다.</div>";
      return;
    }
    /* 2026-12-15 261215-104: 담당만 붙고 의견이 빈 건을 숫자로 따로 보여 준다. */
    var _pendDev = 0, _pendCoord = 0, _oldest = 0;
    items.forEach(function (it) {
      ["dev", "coord"].forEach(function (k) {
        var e = (it.flow || {})[k] || {};
        if (!e.reviewer || e.verdict) return;
        if (k === "dev") _pendDev++; else _pendCoord++;
        var ms = Number(e.assigned_at || 0) * 1000;
        if (ms) _oldest = Math.max(_oldest, ms);
      });
    });
    var _pendLine = (_pendDev + _pendCoord)
      ? ("<div class=\"db-hint\">담당만 붙고 의견이 아직 빈 제안: 실행팀 " + _pendDev + "건 · 총괄팀 " + _pendCoord
         + "건" + (_oldest ? (" · 가장 오래 " + ageLabel(_oldest)) : "") + ". 의견이 한 번 비면 담당에게 한 번 알리고, 계속 비면 다음 사람에게 넘깁니다.</div>")
      : "";
    var html = _pendLine + "<div class=\"db-hint\">" + (LIVE ? "" : "읽기 전용 · ")
      + "지우님이 정할 일만 맨 위에 모았습니다. 의견 검토가 끝나 결정만 남은 것이 먼저 오고, "
      + "아직 검토 중인 내 결정과 보류 결정이 그다음입니다. 인공지능끼리 끝낼 일과 끝난 기록은 아래에 접어 두었습니다. "
      + "제안 번호는 들어온 순서를 그대로 유지합니다."
      + " (내 결정 " + mineN + "건 · 검토 중인 내 결정 " + mineWait.length + "건 · 인공지능끼리 "
      + aiWait.length + "건 · 끝난 기록 " + doneItems.length + "건)</div>";
    html += groupTitle("내 결정함 · 지금 정하면 되는 것 " + mineN + "건",
      "의견 검토가 끝나 결정만 남은 결재와, 내가 정해야 풀리는 보류입니다.");
    html += (ready.length || heldMine.length)
      ? ready.map(card).join("") + heldMine.map(heldCard).join("")
      : "<div class=\"db-hint\">지금 지우님이 정할 일은 없어요.</div>";
    if (mineWait.length) {
      html += groupTitle("내 결정이 될 것 · 아직 의견 검토 중 " + mineWait.length + "건",
        "돈·삭제·열쇠·보안이라 마지막 결정은 지우님 몫이지만, 실행팀·총괄팀 의견이 먼저 붙어야 합니다.");
      html += mineWait.map(card).join("");
    }
    html += fold("인공지능끼리 끝낼 일 " + (aiWait.length + heldOther.length) + "건 — 접힌 기록",
      "실행팀 검토로 자동 진행되거나 총괄팀이 정하는 일과, 총괄팀이 풀 보류입니다. 지우님 결정은 필요 없어요.",
      aiWait.map(card).join("") + heldOther.map(heldCard).join(""));
    html += fold("이미 끝난 기록 " + doneItems.length + "건 — 접힌 기록",
      "결재가 끝나 티켓으로 넘어갔거나, 처리까지 끝나 결과가 붙었거나, 반려된 제안입니다.",
      doneItems.map(card).join(""));
    wrap.innerHTML = html;
  }

  function load() {
    /* 2026-12-14 지우님 지시: 버튼을 눌러도 보던 내용이 사라지지 않게 한다.
       이미 카드가 떠 있으면 '불러오는 중'으로 덮지 않고, 새 내용이 왔을 때만 부드럽게 갈아 끼운다. */
    var wrap = $("db-wrap");
    var had = !!(wrap && wrap.querySelector(".db-card"));
    if (wrap && !had) wrap.innerHTML = "<div class=\"db-hint\">불러오는 중…</div>";
    if (wrap && had) wrap.classList.add("db-refreshing");
    fetch("/api/debates", { cache: "no-store" })
      .then(function (r) { if (!r.ok) throw new Error("noapi"); return r.json(); })
      .then(function (d) {
        if (!d || d.ok === false) throw new Error("noapi");
        render(d, true);
        if (wrap) { wrap.classList.remove("db-refreshing"); wrap.classList.add("db-fresh"); setTimeout(function(){ wrap.classList.remove("db-fresh"); }, 480); }
      })
      .catch(function () {
        // 화면 서버가 아직 새 API를 안 읽었을 때: 5분마다 갱신되는 스냅샷을 읽기 전용으로 보여준다
        fetch("/static/data/debates.json", { cache: "no-store" })
          .then(function (r) { if (!r.ok) throw new Error("목록을 읽지 못했습니다"); return r.json(); })
          .then(function (d) { render(d, false); })
          .catch(function (e) {
            if (wrap) wrap.innerHTML = "<div class=\"db-hint\">목록을 불러오지 못했습니다: " + esc(e.message) + "</div>";
          });
      });
  }

  function decide(btn) {
    var file = btn.dataset.file, decision = btn.dataset.decision;
    var cardEl = btn.closest(".db-card");
    if (btn.disabled) return;
    btn.disabled = true;
    var _reason = "";
    if (decision === "delete" && !window.confirm("이 제안 문서를 삭제할까요? 아카이브(삭제됨)로 옮겨 두어 되돌릴 수 있습니다.")) { btn.disabled = false; return; }
    if (decision === "restore" && !window.confirm("아카이브에서 제안함으로 되돌릴까요?")) { btn.disabled = false; return; }
    if (decision === "reject") {
      var _r = window.prompt("거절 사유를 입력해 주세요 (비워도 됩니다):", "");
      if (_r === null) { btn.disabled = false; return; }
      _reason = String(_r).trim();
    }
    btn.textContent = decision === "approve" ? "발주 중…" : (decision === "delete" ? "이동 중…" : (decision === "restore" ? "되돌리는 중…" : "정리 중…"));
    var _ctl=("AbortController" in window)?new AbortController():null;
    var _tm=setTimeout(function(){if(_ctl)_ctl.abort();},8000);
    fetch("/api/debates/decide", {signal:_ctl?_ctl.signal:undefined,
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ file: file, decision: decision, reason: _reason })
    }).then(function (r) { clearTimeout(_tm);
      return r.json().catch(function () { return {}; }).then(function (d) {
        if (r.status === 401) throw new Error("잠금을 풀어야 결정할 수 있어요 — 화면 위쪽 자물쇠에서 비밀번호를 넣어 주세요");
        if (!r.ok && d && d.error) throw new Error(d.error);
        return d;
      });
    }).then(function (d) {
      if (!d || d.ok === false) throw new Error((d && d.error) || "처리하지 못했습니다");
      if (decision === "approve" && cardEl) {
        cardEl.classList.add("stamping");
        toast(d.ticket ? ("결재 완료 · 티켓 " + d.ticket + " 발주") : "결재 완료");
        setTimeout(load, 900);
      } else {
        toast(decision === "delete" ? "아카이브(삭제됨)로 옮겼습니다" : (decision === "restore" ? "제안함으로 되돌렸습니다" : "반려해서 아카이브했습니다"));
        setTimeout(load, 500);
      }
    }).catch(function (e) { clearTimeout(_tm);
      btn.disabled = false;
      btn.textContent = decision === "approve" ? "✅ 승인" : (decision === "delete" ? "🗑 삭제" : (decision === "restore" ? "↩ 아카이브에서 되돌리기" : "❌ 반려"));
      toast(e&&e.name==="AbortError"?"서버 답이 늦어 멈췄어요. 버튼을 다시 눌러 주세요.":("처리 실패: " + e.message));
    });
  }

  function activateDebates(e) {
    /* 탭/세그먼트 그리기는 collab.js 의 activate 가 맡는다 */
    if (typeof activate === "function") {
      try { activate("debates"); } catch (err) {}
    } else {
      document.querySelectorAll(".pane").forEach(function (p) {
        p.classList.toggle("on", p.id === "pane-debates");
      });
    }
    var pane = $("pane-debates");
    if (pane) { pane.classList.remove("db-enter"); void pane.offsetWidth; pane.classList.add("db-enter"); }
    load();
  }

  function hook() {
    var tabs = $("tabs");
    if (!tabs) return;
    document.addEventListener("click", function (e) {
      var s = e.target.closest('.seg[data-sub="debates"]');
      if (!s) return;
      /* collab.js 가 activate("debates") 를 먼저 처리한다. 여기서는 목록만 새로 읽는다. */
      setTimeout(function () { load(); }, 0);
    }, true);
    document.addEventListener("click", function (e) {
      var btn = e.target.closest(".db-btn");
      if (btn) { e.preventDefault(); decide(btn); }
    });
    if (location.hash === "#debates") setTimeout(activateDebates, 60);
  }

  function boot() {
    if (!inject()) { setTimeout(boot, 200); return; }
    hook();
    // 개수 배지는 목록을 한 번 조용히 읽어 채운다(탭을 열지 않아도 보이게)
    fetch("/api/debates", { cache: "no-store" }).then(function (r) { return r.json(); })
      .then(function (d) {
        var c = $("n-debates");
        var pend = myCount(d);
        if (c) c.textContent = pend ? pend : "";
      }).catch(function () { });
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot);
  else boot();
})();
