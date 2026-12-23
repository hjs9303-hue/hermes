/* study_corp.js — 부교공 기업정보 허브: 카드형 문서 렌더·섹션 열기
   study.html 인라인 스크립트에서 줄 단위로 그대로 옮김 (261212-75). 코드 동일.
   다른 모듈과 같은 전역 이름을 함께 씁니다(원래 한 함수 안에 있던 코드). */
"use strict";
function _corpObj(x) { return !!x && typeof x === "object" && !Array.isArray(x) ? x : null; }
function _corpArr(x) { return Array.isArray(x) ? x : []; }
function _corpStr(x) { return typeof x === "string" ? x : (typeof x === "number" && isFinite(x) ? String(x) : ""); }
/* 261221-1311: 본문·표 칸이 덩어리(오브젝트)·참값·배열이면 [object Object]·true 글자로 새지 않게 막는다.
   글자와 유한한 숫자만 통과시키고 나머지는 빈 값으로 만든다. */
function _corpTxt(x) {
  if (typeof x === "string") return x;
  if (typeof x === "number") return isFinite(x) ? String(x) : "";
  return "";
}
/* 261220-S2138A: 불러오기·하단탭·뒤로가기 연결이 동기 던져도 기업정보 화면이 죽지 않게 */
function _corpEsc(x) { try { return String(esc(_corpStr(x))); } catch (e) { return _corpStr(x).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;"); } }
function _corpLoad() { try { return Promise.resolve(ensure("corp", api("/api/study/corp-info"))); } catch (e) { return Promise.reject(e); } }
function _corpCall(fn) { try { return fn(); } catch (e) { return undefined; } }
function renderCorpHub() {
  _corpLoad().then(function (d) {
    var _S = _corpObj(typeof S !== "undefined" ? S : null); if (!_S || _S.seg !== "study" || _S.subject !== "corp") return;
    var secs = _corpArr(_corpObj(d) ? d.sections : null), cards = [], folds = [], tbBtns = [], i, allText = "";
    for (i = 0; i < secs.length; i++) {
      if (!_corpObj(secs[i])) continue;
      if (corpIsFold(secs[i], i)) { folds.push(corpFoldHtml(secs[i], i)); continue; }
      allText += " " + (_corpStr(secs[i].body_md) || _corpStr(secs[i].body));
      var tt = _corpStr(secs[i].title).replace(/^\s*\d+\.\s*/, "");
      var parts = tt.split(/\s+—\s+/), sub = parts.slice(1).join(" — ");
      var meta = corpSecMeta(secs[i]);
      tbBtns.push('<button class="btn sm soft" data-act="corp-sec" data-idx="' + i + '">교재로 보기 · ' + _corpEsc(parts[0]) + "</button>");
      cards.push("<button class=vcard data-act=corp-sec data-idx=" + i + ">" +
        "<div class=vtop><span class=vno>" + (i + 1 < 10 ? "0" + (i + 1) : String(i + 1)) + "</span>" +
        "<span class=corp-count>항목 " + meta.paras + "개</span></div>" +
        "<div class=vname>" + _corpEsc(parts[0]) + "</div>" +
        (sub ? "<div class=corp-sum>" + _corpEsc(sub) + "</div>" : "") +
        (meta.summary ? "<div class=corp-sum>" + _corpEsc(meta.summary) + "</div>" : "") +
        corpChipsHtml(meta.chips) +
        "<div class=corp-open>교재로 보기 →</div></button>");
    }
    var _ht = document.getElementById("hubTop"), _hb = document.getElementById("hubBody");
    if (!_ht || !_hb) return;
    _ht.innerHTML = "<div class=kicker>부교공 기업정보</div>" +
      "<h1 class=h1>부산교통공사 한눈에</h1>" +
      "<p class=lead>인재상부터 회사 소개·노선·안전·서비스·최근 뉴스·채용 전략·면접 질문·답변 방향·함정까지 <b>10단원</b>으로 정리했습니다. 1단원부터 10단원까지 차례로 열면 면접 준비 한 바퀴입니다.</p>" +
      corpChipsHtml(corpChips(allText, 4)); /* 261221-STUDY-UI-CLEAN1 */
    _hb.innerHTML = (cards.length || folds.length ? "" : "<div class=empty>기업정보 단원이 없습니다.</div>") + "<div style=\"display:flex;flex-wrap:wrap;gap:6px;margin:10px 0 4px\" aria-label=\"단원별 교재로 보기\">" + tbBtns.join("") + "</div>" +
      "<div class=vgrid style=grid-template-columns:1fr>" + cards.join("") + "</div>" +
      "<div class=corp-body>" + folds.join("") + "</div>" +
      "<p class=corp-foot>확인 안 된 항목과 출처 목록은 접어 두었습니다. 숫자를 인용하기 전에 한 번 펴서 확인하세요.</p>";
  }).catch(function () { var _hb2 = document.getElementById("hubBody"); if (_hb2) _hb2.innerHTML = "<div class=err>기업정보를 불러오지 못했습니다.</div>"; });
}
/* ── 부교공 기업정보 카드형 렌더 (AP032) ── */
function corpInline(s) {
  var _in = ""; try { _in = String(inline(_corpStr(s)) || ""); } catch (e) { _in = _corpEsc(s); }
  return _in
    .replace(/(https?:\/\/[^\s<>"']+)/g, function (u) {
      return '<a href="' + u + '" target="_blank" rel="noopener">' + u.replace(/^https?:\/\//, "") + '</a>';
    })
    .replace(/\(출처:[^)]*\)/g, '<span class="corp-src">$&</span>');
}
function corpIsFold(sec, idx) {
  return /확인\s*안|미확인|출처/.test(_corpStr(_corpObj(sec) ? sec.title : ""));
}
function corpBlocks(md) {
  var lines = _corpStr(md).split("\n"), out = []; /* 261221-1311 */
  function isSep(l) { return /^[\s|:-]+$/.test(l) && l.indexOf("-") >= 0 && l.indexOf("|") >= 0; }
  function cells(r) {
    var x = r.trim();
    if (x.charAt(0) === "|") x = x.slice(1);
    if (x.charAt(x.length - 1) === "|") x = x.slice(0, x.length - 1);
    return x.split("|").map(function (c) { return c.trim(); });
  }
  for (var i = 0; i < lines.length; i++) {
    var s = lines[i].trim(), m;
    if (!s) continue;
    if (s.indexOf("|") >= 0 && i + 1 < lines.length && isSep(lines[i + 1].trim())) {
      var head = cells(s); i += 2;
      var rows = [];
      while (i < lines.length && lines[i].trim() && lines[i].indexOf("|") >= 0 && !isSep(lines[i].trim())) {
        rows.push(cells(lines[i])); i++;
      }
      i--;
      out.push({ t: "table", head: head, rows: rows });
      continue;
    }
    if ((m = s.match(/^#{2,4}\s+(.*)$/))) { out.push({ t: "h", text: m[1] }); continue; }
    var quote = false;
    if (/^>\s?/.test(s)) { s = s.replace(/^>\s?/, ""); quote = true; if (!s) continue; }
    if (/^---+$/.test(s)) { out.push({ t: "hr" }); continue; }
    if ((m = s.match(/^[-*]\s+(.*)$/))) {
      var kv = m[1].match(/^\*\*([^*]+)\*\*\s*[:：]?\s*([\s\S]*)$/);
      if (kv) out.push({ t: "kv", k: kv[1].replace(/\s*[:：]\s*$/, ""), v: kv[2] });
      else out.push({ t: "li", v: m[1] });
      continue;
    }
    if ((m = s.match(/^\d+[.)]\s+(.*)$/))) { out.push({ t: "li", v: m[1], num: true }); continue; }
    var lm = s.match(/^([^:：.]{2,26})[:：]\s+([\s\S]+)$/);
    if (lm && !/https?$/.test(lm[1])) { out.push({ t: "sec", k: lm[1].trim(), v: lm[2] }); continue; }
    var pm = s.match(/^\*\*([^*]+)\*\*\s*([\s\S]*)$/);
    if (pm) out.push({ t: "p", bold: pm[1], text: pm[2], quote: quote });
    else out.push({ t: "p", text: s, quote: quote });
  }
  return out;
}
function corpShort(h) {
  var s = _corpStr(h);
  if (/역 수/.test(s)) return "역";
  if (/영업거리/.test(s)) return "거리";
  if (/타는 사람|이용객/.test(s)) return "1일";
  if (/걸리는 시간|편도/.test(s)) return "소요";
  if (/운행 횟수|운행횟수/.test(s)) return "운행";
  if (/첫차/.test(s)) return "첫차~막차";
  if (/접수 경쟁률|경쟁률/.test(s)) return "경쟁률";
  if (/모집/.test(s)) return "모집";
  if (/위치/.test(s)) return "위치";
  if (/호선/.test(s)) return "호선";
  return s;
}
function corpTileGrid(rows, head) {
  return '<div class="corp-tiles">' + rows.map(function (x) {
    var inner = "";
    for (var c = 1; c < x.length; c++) {
      var val = _corpStr(x[c]);
      inner += '<div class="tr' + (val.length >= 14 ? " long" : "") + '"><span>' + corpInline(corpShort(head[c])) + '</span><b>' + corpInline(val) + '</b></div>';
    }
    return '<div class="corp-tile"><div class="th">' + corpInline(_corpTxt(x[0])) + '</div>' + inner + '</div>'; /* 261221-1311 */
  }).join("") + '</div>';
}
function corpLineTiles(rows, head) {
  var iSt = -1, iLen = -1, iOpen = -1, iCar = -1, iPax = -1;
  for (var c = 0; c < head.length; c++) {
    var h = _corpStr(head[c]);
    if (/역 수/.test(h)) iSt = c;
    else if (/영업거리|거리/.test(h)) iLen = c;
    else if (/개통/.test(h)) iOpen = c;
    else if (/전동차/.test(h)) iCar = c;
    else if (/타는 사람|이용객/.test(h)) iPax = c;
  }
  return '<div class="corp-tiles">' + rows.map(function (x) {
    var meta = [];
    /* 261221-1311: 칸이 덩어리·참값이면 [object Object]·true 로 새지 않게 글자만 쓴다 */
    var _openT = iOpen >= 0 ? _corpTxt(x[iOpen]) : "", _carT = iCar >= 0 ? _corpTxt(x[iCar]) : "";
    if (_openT) meta.push(_openT + " 개통");
    if (_carT) meta.push(_carT);
    return '<div class="corp-tile"><div class="th"><em>' + corpInline(_corpTxt(x[0])) + '</em>' + corpInline(_corpTxt(x[1])) + '</div>' +
      (iSt >= 0 ? '<div class="tr"><span>역</span><b>' + corpInline(_corpTxt(x[iSt])) + '</b></div>' : '') +
      (iLen >= 0 ? '<div class="tr"><span>거리</span><b>' + corpInline(_corpTxt(x[iLen])) + '</b></div>' : '') +
      (iPax >= 0 ? '<div class="tr"><span>1일</span><b>' + corpInline(_corpTxt(x[iPax])) + '</b></div>' : '') +
      (meta.length ? '<div class="meta">' + corpInline(meta.join(" · ")) + '</div>' : '') + '</div>';
  }).join("") + '</div>';
}
function corpTableHtml(tb) {
  var head = tb.head || [], rows = tb.rows || [], cols = head.length, i, r;
  if (cols === 2 && /경영목표/.test(head[0] || "")) {
    return '<div class="corp-tiles">' + rows.map(function (x) {
      return '<div class="corp-tile goal"><div class="g">' + corpInline(_corpTxt(x[0])) + '</div><div class="v">' + corpInline(_corpTxt(x[1])) + '</div></div>'; /* 261221-1311 */
    }).join("") + '</div>';
  }
  if (cols === 2) {
    return '<div class="corp-rows">' + rows.map(function (x) {
      return '<div class="corp-row"><span class="l">' + corpInline(_corpTxt(x[0])) + '</span><span class="r">' + corpInline(_corpTxt(x[1])) + '</span></div>'; /* 261221-1311 */
    }).join("") + '</div>';
  }
  var allLine = rows.length > 1;
  for (i = 0; i < rows.length; i++) {
    if (!/^\d호선$/.test(_corpStr(rows[i][0]).trim())) { allLine = false; break; }
  }
  if ((cols <= 4 && rows.length <= 7) || (allLine && cols <= 6)) return corpTileGrid(rows, head);
  if (allLine && /역 수/.test(head.join("|"))) return corpLineTiles(rows, head);
  if (rows.length <= 5 && cols <= 7) return corpTileGrid(rows, head);
  var th = head.map(function (h) { return '<th>' + corpInline(h) + '</th>'; }).join("");
  var tr = rows.map(function (x) {
    return '<tr>' + x.map(function (c) { return '<td>' + corpInline(c) + '</td>'; }).join("") + '</tr>';
  }).join("");
  return '<div class="corp-tbl"><table><thead><tr>' + th + '</tr></thead><tbody>' + tr + '</tbody></table></div>' +
    '<div class="corp-hint">← 옆으로 밀면 모든 칸이 보여요 →</div>';
}
function corpInnerHtml(blocks) {
  var html = "", tip = null, i, j;
  function closeTip() { if (tip) { html += "</div>"; tip = null; } }
  for (i = 0; i < blocks.length; i++) {
    var b = blocks[i];
    if (b.t === "kv" || b.t === "li") {
      var items = [b];
      for (j = i + 1; j < blocks.length && (blocks[j].t === "kv" || blocks[j].t === "li"); j++) items.push(blocks[j]);
      i = j - 1;
      var allKv = true, anyNum = false;
      for (j = 0; j < items.length; j++) { if (items[j].t !== "kv") allKv = false; if (items[j].num) anyNum = true; }
      if (allKv) {
        html += '<div class="corp-rows">' + items.map(function (x) {
          return '<div class="corp-row"><span class="l">' + corpInline(x.k) + '</span><span class="r">' + corpInline(x.v) + '</span></div>';
        }).join("") + '</div>';
      } else {
        var tag = anyNum ? "ol" : "ul";
        html += '<' + tag + ' class="corp-list">' + items.map(function (x) {
          return '<li>' + (x.t === "kv" ? '<b>' + corpInline(x.k) + '</b> ' + corpInline(x.v) : corpInline(x.v)) + '</li>';
        }).join("") + '</' + tag + '>';
      }
      continue;
    }
    closeTip();
    if (b.t === "sec") {
      var sents = corpSentences(b.v);
      html += corpChipsHtml(corpChips(b.v, 4));
      if (sents.length > 1) {
        html += "<ul class=corp-list>" + sents.map(function (x) {
          return "<li>" + corpInline(x) + "</li>";
        }).join("") + "</ul>";
      } else {
        html += "<p class=corp-p>" + corpInline(b.v) + "</p>";
      }
    }
    else if (b.t === "table") html += corpTableHtml(b);
    else if (b.t === "h") html += '<div class="corp-sub">' + corpInline(b.text) + '</div>';
    else if (b.t === "p") {
      var lead = _corpStr(b.bold);
      var isTip = /면접|주의|조심|함정|절대|실수/.test(lead) || (!lead && /^(면접|주의|조심|함정|절대)/.test(_corpStr(b.text)));
      var isNote = /목표|예상|참고|방법|재정|한 줄|정리|기억/.test(lead);
      if (isTip) {
        html += '<div class="corp-tip">' + (lead ? '<b>' + corpInline(lead) + '</b> ' : '') + corpInline(b.text || "");
        tip = true;
      } else if (lead && !_corpStr(b.text).trim()) {
        html += '<div class="corp-sub">' + corpInline(lead) + '</div>';
      } else if (isNote) {
        html += '<div class="corp-note">' + (lead ? '<b>' + corpInline(lead) + '</b> ' : '') + corpInline(b.text || "") + '</div>';
      } else {
        html += '<p class="corp-p">' + (lead ? '<b>' + corpInline(lead) + '</b> ' : '') + corpInline(b.text || "") + '</p>';
      }
    }
  }
  closeTip();
  return html;
}
function corpCardHtml(title, blocks) {
  var num = "", name = _corpStr(title);
  var m = name.match(/^(\d+[-–]\d+\.?)\s*(.*)$/);
  if (m) { num = m[1].replace(/\.$/, ""); name = m[2]; }
  return '<div class="corp-card">' + (name ? '<h3>' + (num ? '<span class="num">' + _corpEsc(num) + '</span>' : '') + corpInline(name) + '</h3>' : '') + corpInnerHtml(blocks) + '</div>';
}
function corpHeroHtml(secs) {
  var _h0 = _corpObj(secs[0]) || {}; /* 261221-1311: 덩어리 본문이 그대로 흘러가지 않게 */
  var bs = corpBlocks(_corpStr(_h0.body_md) || _corpStr(_h0.body)), mission = "", vision = "", slogan = "", i, j;
  for (i = 0; i < bs.length; i++) {
    if (bs[i].t !== "kv") continue;
    var k = _corpStr(bs[i].k);
    if (/^미션/.test(k)) mission = bs[i].v;
    else if (/^비전/.test(k)) vision = bs[i].v;
    else if (/^슬로건/.test(k)) slogan = bs[i].v;
  }
  var lines = 0, stations = 0, pax = "";
  for (i = 0; i < bs.length; i++) {
    var t = bs[i];
    if (t.t === "table" && /역 수/.test((t.head || []).join("|"))) {
      var ci = -1;
      for (j = 0; j < t.head.length; j++) if (/역 수/.test(t.head[j])) ci = j;
      for (j = 0; j < t.rows.length; j++) {
        if (!/^\d호선$/.test(_corpStr(t.rows[j][0]).trim())) continue;
        lines++;
        var n = parseInt(_corpStr(t.rows[j][ci]).replace(/[^\d]/g, ""), 10);
        if (!isNaN(n)) stations += n;
      }
    }
    if (t.t === "li" && /하루 평균 이용객/.test(t.v || "")) {
      var pm = _corpStr(t.v).match(/약\s*[\d,.]+\s*만(\s*[\d,]+\s*천)?\s*명/);
      if (pm) pax = pm[0];
    }
  }
  var chips = [];
  if (lines) chips.push(lines + "개 노선");
  if (stations) chips.push(stations + "개 역");
  if (pax) chips.push("1일 " + pax);
  var html = '<div class="corp-hero"><div class="hh">BUSAN TRANSPORTATION CORPORATION</div>' +
    '<div class="hv">' + _corpEsc(vision || "시민 중심의 안전하고 편리한 도시철도") + '</div>' +
    (mission ? '<div class="hm"><b>미션</b>' + _corpEsc(mission) + '</div>' : "") +
    (slogan ? '<div class="hm"><b>슬로건</b>' + _corpEsc(slogan) + '</div>' : "");
  if (chips.length) html += '<div class="hc">' + chips.map(function (c) { return "<span>" + _corpEsc(c) + "</span>"; }).join("") + '</div>';
  return html + '</div>';
}
function corpFoldHtml(sec, idx) {
  var bs = corpBlocks(_corpObj(sec) ? (_corpStr(sec.body_md) || _corpStr(sec.body)) : ""), n = 0, i;
  for (i = 0; i < bs.length; i++) if (bs[i].num || bs[i].t === "li") n++;
  var title = _corpStr(_corpObj(sec) ? sec.title : "") || "참고";
  var isSrc = /출처/.test(title);
  var st = isSrc ? (n + "개 링크") : (n ? n + "개 항목" : "");
  return '<details class="corp-fold"><summary><span>' + _corpEsc(title) + (st ? '<span class="st">' + _corpEsc(st) + '</span>' : '') + '</span><span class="fx">펼치기</span></summary><div class="in">' + corpInnerHtml(bs) + '</div></details>';
}
function corpSecHtml(sec, secs, idx) {
  if (corpIsFold(sec, idx)) return '<div class="corp-body">' + corpFoldHtml(sec, idx) + '</div>';
  if (!_corpObj(sec)) return '<div class="corp-body"><div class=empty>기업정보 단원이 없습니다.</div></div>';
  var blocks = corpBlocks(_corpStr(sec.body_md) || _corpStr(sec.body)), out = "", cur = { title: "", blocks: [] }, i;
  for (i = 0; i < blocks.length; i++) {
    var b = blocks[i];
    if (b.t === "h" || b.t === "sec") {
      if (cur.title || cur.blocks.length) { out += corpCardHtml(cur.title, cur.blocks); }
      cur = { title: b.t === "h" ? b.text : b.k, blocks: b.t === "sec" ? [b] : [] };
    } else if (b.t !== "hr") cur.blocks.push(b);
  }
  if (cur.title || cur.blocks.length) out += corpCardHtml(cur.title, cur.blocks);
  return '<div class="corp-body">' + (idx === 0 ? corpHeroHtml(secs) : "") + out + '</div>';
}
function openCorpSec(idx) {
  _corpLoad().then(function (d) {
    var secs = _corpArr(_corpObj(d) ? d.sections : null), sec = _corpObj(secs[idx]);
    if (!sec) return;
    _corpCall(function () { openReader(_corpStr(sec.title) || "부교공 정보", "부산교통공사 기업분석"); });
    var _rt = document.getElementById("rdTools"), _rb = document.getElementById("rdBody");
    if (!_rt || !_rb) return;
    _rt.innerHTML =
      "<button class=tbtn data-act=rd-close>← 부교공 목록</button>" +
      "<button class=tbtn data-act=rd-close>닫기</button>";
    _rb.innerHTML =
      "<div class=rd-wrap><div class=md>" + corpSecHtml(sec, secs, idx) + "</div></div>";
    _rb.scrollTop = 0;
    var reader = document.getElementById("reader");
    if (reader) {
      corpRemoveNav();
      _corpCall(function () { reader.classList.add("corp-reader"); });
      _corpCall(function () { reader.insertAdjacentHTML("beforeend", corpBottomNavHtml()); });
    }
    _corpOpen = true;
    if (!_corpPushed) {
      try { history.pushState({ corpSec: idx }, ""); _corpPushed = true; } catch (e) {}
    }
  }).catch(function () {
    var _rb2 = document.getElementById("rdBody"); if (_rb2) _rb2.innerHTML = "<div class=err>기업정보를 불러오지 못했습니다.</div>";
  });
}

/* 부교공 개편 261218-10149: 요약·핵심 숫자·하단 탭·뒤로가기 */
var _corpOpen = false, _corpPushed = false;
function corpPlain(s) { /* 261221-STUDY-UI-CLEAN1: 카드 미리보기 마크다운 원문(###·표·---) 누수 제거 */
  return _corpStr(s)
    .replace(/```[\s\S]*?```/g, " ")
    .replace(/^\s*\|?[\s:|-]+\|[\s:|-]*$/gm, " ")
    .replace(/^\s{0,3}#{1,6}\s+/gm, "")
    .replace(/^\s*-{3,}\s*$/gm, " ")
    .replace(/\|/g, " ")
    .replace(/\*\*([^*]+)\*\*/g, "$1").replace(/`([^`]+)`/g, "$1")
    .replace(/^\s*[-*+]\s+/gm, "").replace(/^\s*>\s?/gm, "")
    .replace(/\s+/g, " ").trim();
}
function corpSentences(s) {
  var t = corpPlain(s), out = [], cur = "";
  for (var i = 0; i < t.length; i++) {
    cur += t[i];
    if (t[i] === "." && i + 1 < t.length && t[i + 1] === " " && !/\d$/.test(cur.slice(0, -1))) {
      out.push(cur.trim()); cur = "";
    }
  }
  if (cur.trim()) out.push(cur.trim());
  return out.filter(function (x) { return x.length > 1; });
}
function corpChips(text, limit) {
  var seen = {}, out = [], m;
  var re = /(\d[\d,.]*\s*(?:억원|명|개 역|개|km|%|점|문항|배수|회|분|호선|건|쪽))/g;
  var t = corpPlain(text);
  while ((m = re.exec(t))) {
    var v = m[1].replace(/\s+/g, "");
    if (!seen[v]) { seen[v] = 1; out.push(v); }
  }
  var pri = ["억원", "km", "개역", "%", "점", "문항", "배수", "호선", "명", "개", "회", "분", "건", "쪽"];
  out.sort(function (a, b) {
    function rank(x) { for (var i = 0; i < pri.length; i++) if (x.indexOf(pri[i]) >= 0) return i; return 99; }
    return rank(a) - rank(b);
  });
  return out.slice(0, limit || 4);
}
function corpSecMeta(sec) {
  var body = _corpObj(sec) ? (_corpStr(sec.body_md) || _corpStr(sec.body)) : "";
  var paras = body.split(/\n\s*\n/).filter(function (x) { return x.trim(); });
  var first = corpSentences(paras[0] || "")[0] || "";
  if (first.length > 72) first = first.slice(0, 72) + "…";
  return { paras: paras.length, summary: first, chips: corpChips(body, 2) }; /* 261221-STUDY-UI-CLEAN1: 핵심 칩만 */
}
function corpChipsHtml(chips) {
  chips = _corpArr(chips).filter(function (c) { return _corpStr(c); });
  if (!chips.length) return "";
  return "<div class=corp-chips>" + chips.map(function (c) {
    return "<span>" + _corpEsc(_corpStr(c)) + "</span>";
  }).join("") + "</div>";
}
function corpBottomNavHtml() {
  var nav = null; try { nav = document.getElementById("nav"); } catch (e) { return ""; }
  if (!nav || typeof nav.cloneNode !== "function") return "";
  var clone = null; try { clone = nav.cloneNode(true); } catch (e) { return ""; }
  if (!clone) return "";
  clone.id = "corpNav";
  clone.className = "corp-bottomnav";
  _corpCall(function () {
    Array.prototype.forEach.call(clone.querySelectorAll("button"), function (b) {
      if (!b || !b.dataset) return;
      b.dataset.act = "corp-nav";
      _corpCall(function () { b.classList.toggle("on", b.dataset.view === "hub"); });
      if (b.dataset.view === "hub") _corpCall(function () { b.setAttribute("aria-current", "page"); });
      else _corpCall(function () { b.removeAttribute("aria-current"); });
    });
  });
  return _corpStr(clone.outerHTML);
}
function corpRemoveNav() {
  _corpCall(function () { var n = document.getElementById("corpNav"); if (n && n.parentNode) n.parentNode.removeChild(n); });
  _corpCall(function () { var r = document.getElementById("reader"); if (r && r.classList) r.classList.remove("corp-reader"); });
}
if (typeof document !== "undefined" && document && typeof document.addEventListener === "function") document.addEventListener("click", function (e) {
  var b = null; try { b = e && e.target && e.target.closest ? e.target.closest("#corpNav button") : null; } catch (err) { b = null; }
  if (!b) return;
  var v = (b.dataset && b.dataset.view) || "hub";
  _corpOpen = false;
  corpRemoveNav();
  _corpCall(function () { closeReader(); });
  if (_corpPushed) { _corpPushed = false; try { history.back(); } catch (err) {} }
  _corpCall(function () { setView(v); });
});
if (typeof window !== "undefined" && window && typeof window.addEventListener === "function") window.addEventListener("popstate", function () {
  if (!_corpOpen) return;
  _corpOpen = false; _corpPushed = false;
  corpRemoveNav();
  _corpCall(function () { closeReader(); });
});
