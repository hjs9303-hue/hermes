/* muse2 협업 동적 배치 (2026-12-13)
   실제 팀 알림과 작업판 기록에서만 가져온다. 없는 기록은 지어내지 않는다.
   총괄팀원 중 누가 실행팀·지원팀 누구에게 보냈는지 선과 화살표로 보여 준다. */
(function () {
  "use strict";

  var PEOPLE = {
    muse: ["뮤즈1", "총괄팀"], muse_2: ["뮤즈2", "총괄팀"],
    pickle: ["피클1", "총괄팀"], pickle_2: ["피클4", "실행팀"],
    pickle_3: ["피클3", "실행팀"], pickle_4: ["피클2", "총괄팀"],
    cue: ["큐잉", "지원팀"], queing_2: ["큐잉2", "지원팀"],
    keyring: ["키링1", "실행팀"], keyring_2: ["키링2", "실행팀"],
    keyring_3: ["키링3", "실행팀"], keyring_4: ["키링4", "실행팀"],
    keyring_5: ["키링5", "실행팀"],
    hermes: ["헤르메스", "지원팀"], hermes_2: ["헤르메스 2", "지원팀"]
    /* 2026-12-14 지우님 지시: 제미나이는 인원 집계에서 뺀다(한도 초과로 쉬는 중). */
  };
  /* 제미나이는 명부에서 빼되, 이미 남은 옛 기록의 이름 변환은 되게 남긴다. */
  var HIDDEN_IDS = ["gemini", "gemini_2", "gemini_3", "gemini_4", "gemini_5"];
  /* 팀 주소와 옛 아이디는 사람이 아니다. 명단에 넣지 않고 이름 변환에만 쓴다. */
  var ALIASES = {
    coord_team: ["총괄팀", "총괄팀"], "총괄팀": ["총괄팀", "총괄팀"], "조율팀": ["총괄팀", "총괄팀"],
    dev_team: ["실행팀", "실행팀"], task_team: ["실행팀", "실행팀"], "실행팀": ["실행팀", "실행팀"],
    support_team: ["지원팀", "지원팀"], "지원팀": ["지원팀", "지원팀"],
    queing: ["큐잉", "지원팀"]
  };
  var TEAM_ORDER = ["총괄팀", "실행팀", "지원팀"];
  var TEAM_MISSION = {
    "총괄팀": "순서 정하기, 막힌 일 풀기, 결재 검토, 빈틈 확인이에요. 뮤즈가 주업무로 맡고 피클은 예비예요.",
    "실행팀": "티켓을 가져가 만들기, 버그 고치기, 화면과 코드 작업이에요.",
    "지원팀": "조사, 문서 정리, 반복 확인, 증거 남기기예요."
  };
  var STATUS_KR = {
    doing: "진행 알림", assigned: "배정", done: "완료 보고", blocked: "막힘",
    failed: "실패", info: "알림", teach: "배움 공유", held: "보류", waiting: "대기"
  };

  function clean(s) { return String(s || "").replace(/\s+/g, " ").trim(); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function nameOf(id) { var p = PEOPLE[id] || ALIASES[id]; return p ? p[0] : ""; }
  function teamOf(id) { var p = PEOPLE[id] || ALIASES[id]; return p ? p[1] : ""; }
  function timeLabel(ts) {
    var d = new Date(ts);
    if (isNaN(d)) return "시각 기록 없음";
    var p = function (n) { return (n < 10 ? "0" : "") + n; };
    return p(d.getHours()) + ":" + p(d.getMinutes());
  }
  /* 이름은 다 한글로 표기한다 */
  function koreanNames(t) {
    return String(t || "")
      .replace(/muse_2/g, "뮤즈2").replace(/muse/g, "뮤즈1")
      .replace(/pickle_4/g, "피클2").replace(/pickle_3/g, "피클3")
      .replace(/pickle_2/g, "피클4").replace(/pickle/g, "피클1")
      .replace(/keyring_2/g, "키링2").replace(/keyring_3/g, "키링3")
      .replace(/keyring_5/g, "키링5").replace(/keyring_4/g, "키링4").replace(/keyring/g, "키링1")
      .replace(/hermes_2/g, "헤르메스2").replace(/hermes/g, "헤르메스")
      .replace(/queing_2/g, "큐잉2").replace(/queing/g, "큐잉").replace(/\bcue\b/g, "큐잉")
      .replace(/gemini_2/g, "제미나이2").replace(/gemini_3/g, "제미나이3")
      .replace(/gemini_4/g, "제미나이4").replace(/gemini_5/g, "제미나이5")
      .replace(/gemini/g, "제미나이");
  }
  /* 선으로 그린 작은 그림 (이모티콘 아님) */
  var ICONS = {
    "총괄팀": '<circle cx="12" cy="12" r="9"/><path d="M15.5 8.5 13 13l-4.5 2.5L11 11z"/>',
    "실행팀": '<path d="m8 7-5 5 5 5M16 7l5 5-5 5"/>',
    "지원팀": '<circle cx="12" cy="12" r="9"/><circle cx="12" cy="12" r="4"/><path d="m5.5 5.5 3.7 3.7M14.8 14.8l3.7 3.7M18.5 5.5l-3.7 3.7M9.2 14.8l-3.7 3.7"/>',
    "실행팀": '<path d="M13 2 4.5 13.5H11L9.5 22 19 10h-6.5z"/>',
    "한도 초과": '<circle cx="12" cy="12" r="9" stroke-dasharray="3 3"/><path d="M8 14h8M9.5 10.5h.01M14.5 10.5h.01"/>',
    "일 들어옴": '<path d="M4 13h4l2 3h4l2-3h4M5 6h14a1 1 0 0 1 1 1v11a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1z"/>',
    "조율 배정": '<circle cx="6" cy="12" r="3"/><circle cx="18" cy="6" r="3"/><circle cx="18" cy="18" r="3"/><path d="M8.7 10.8 15.3 7.2M8.7 13.2l6.6 3.6"/>',
    "팀 실행": '<circle cx="12" cy="12" r="9"/><path d="m10 8.5 6 3.5-6 3.5z"/>',
    "막힘·결정": '<path d="M12 3 2.5 20h19z"/><path d="M12 10v4M12 17.2v.3"/>',
    "완료 보고": '<circle cx="12" cy="12" r="9"/><path d="m8.5 12.5 2.5 2.5 4.5-5"/>'
  };
  function icon(key, cls) {
    return '<svg class="dyn-icon ' + (cls || "") + '" viewBox="0 0 24 24" fill="none" ' +
      'stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" ' +
      'aria-hidden="true">' + (ICONS[key] || ICONS["총괄팀"]) + "</svg>";
  }
  function avatar(id) {
    var n = nameOf(id) || "?";
    return '<span class="dyn-avatar dyn-avatar-' + esc(teamOf(id)) + '" aria-hidden="true">' +
      esc(n.slice(0, 1)) + "</span>";
  }

  /* 내부번호·파일 자리·주소는 빼고 쉬운 말만 남긴다 */
  function plain(s, max) {
    var t = koreanNames(clean(s))
      .replace(/https?:\/\/\S+/g, "")
      .replace(/\[[^\]]*\]/g, "")
      .replace(/\b\d{6}-\d+\b/g, "")
      .replace(/#\d+/g, "")
      .replace(/[\w.-]+\/[\w./-]+/g, "")
      .replace(/\s+/g, " ").trim();
    if (t.length > (max || 72)) t = t.slice(0, max || 72) + "…";
    return t;
  }

  /* 총괄팀원이 실제로 누구에게 보냈는지 기록에서만 모은다 */
  function buildEdges(messages) {
    var map = {}, broadcast = 0, coordTotal = 0;
    (messages || []).forEach(function (m) {
      if (!m || teamOf(m.source) !== "총괄팀") return;
      coordTotal++;
      var list = (m.to_list && m.to_list.length) ? m.to_list : [m.to];
      list.forEach(function (to) {
        if (!to || to === "all" || to === "any") { broadcast++; return; }
        if (!nameOf(to)) return;
        var key = m.source + ">" + to;
        if (!map[key]) map[key] = { from: m.source, to: to, count: 0, latest: "", task: "", status: "" };
        var e = map[key];
        e.count++;
        if (!e.latest || String(m.ts) > e.latest) {
          e.latest = m.ts; e.task = plain(m.task || m.summary, 400); e.status = m.status || "";
        }
      });
    });
    var edges = Object.keys(map).map(function (k) { return map[k]; })
      .sort(function (a, b) { return String(b.latest).localeCompare(String(a.latest)); });
    return { edges: edges, broadcast: broadcast, coordTotal: coordTotal };
  }

  function boardCounts(backlog) {
    var items = [], byCol = {};
    ((backlog && backlog.columns) || []).forEach(function (col) {
      byCol[col.key] = col.items || [];
      (col.items || []).forEach(function (x) { items.push(x); });
    });
    var blocked = items.filter(function (x) { return x.lifecycle === "보류"; });
    var working = items.filter(function (x) {
      return x.where === "진행중" && x.lifecycle !== "보류";
    });
    var waiting = items.filter(function (x) {
      return x.where === "대기" && x.lifecycle !== "보류";
    });
    return {
      working: working, waiting: waiting, blocked: blocked,
      recentDone: byCol["완료"] || [],
      doneTotal: (backlog && backlog.done_total) ||
        ((backlog && backlog.counts && backlog.counts["완료"]) || 0)
    };
  }

  if (typeof module !== "undefined" && module.exports) {
    module.exports = { buildEdges: buildEdges, boardCounts: boardCounts, plain: plain, teamOf: teamOf, koreanNames: koreanNames };
    return;
  }

  var filter = "전체";
  var lastData = null;

  function personBox(id, workers, board) {
    var w = null;
    (workers || []).forEach(function (x) { if (x.worker === id) w = x; });
    var mine = [];
    board.working.concat(board.blocked).forEach(function (x) {
      if (x.owner === id || x.claimed_by === id) mine.push(x);
    });
    var state = w ? clean(w.state_kr || w.text || "") : "기록 없음";
    var tone = /작업 중|조율 중|검토 중|조사 중|검증 중/.test(state) ? "is-on" : (/쉬는|휴면|휴먼|한도|기록 끊김/.test(state) ? "is-rest" : "is-wait");
    var job = mine.length
      ? mine.map(function (x) {
          return "<span class=\"dyn-job\">" + esc(plain(x.title, 42)) +
            (x.lifecycle === "보류" ? " · 막힘" : "") + "</span>";
        }).join("")
      : "<span class=\"dyn-job is-none\">들고 있는 일 기록 없음</span>";
    return "<div class=\"dyn-person " + tone + "\"><div class=\"dyn-person-head\">" +
      "<b>" + avatar(id) + esc(nameOf(id)) + "</b><span class=\"dyn-state\"><i class=\"dyn-pulse\"></i>" +
      esc(koreanNames(state)) + "</span></div>" + job + "</div>";
  }

  function teamColumn(team, workers, board) {
    var ids = Object.keys(PEOPLE).filter(function (id) {
      return PEOPLE[id][1] === team && ["queing","coord_team","총괄팀"].indexOf(id) < 0;
    });
    var on = ids.filter(function (id) {
      var w = null;
      (workers || []).forEach(function (x) { if (x.worker === id) w = x; });
      return w && w.working;
    }).length;
    return "<div class=\"dyn-team dyn-team-" + esc(team) + "\">" +
      "<div class=\"dyn-team-head\"><b>" + icon(team) + esc(team) + "</b><span>일하는 중 " + on + " / " + ids.length + "명</span></div>" +
      (TEAM_MISSION[team] ? "<p class=\"dyn-mission\">" + esc(TEAM_MISSION[team]) + "</p>" : "") +
      ids.map(function (id) { return personBox(id, workers, board); }).join("") + "</div>";
  }

  function edgeRows(edges) {
    var shown = edges.filter(function (e) {
      return filter === "전체" || teamOf(e.to) === filter;
    }).slice(0, 10);
    if (!shown.length) {
      return "<div class=\"dyn-empty\">최근 기록 안에 " + esc(filter === "전체" ? "총괄팀원이 특정 사람에게 보낸" : "총괄팀원이 " + filter + "에 보낸") +
        " 기록이 없어요. 없는 기록은 만들지 않아요.</div>";
    }
    return shown.map(function (e) {
      return "<div class=\"dyn-edge\">" +
        "<span class=\"dyn-from\">" + avatar(e.from) + esc(nameOf(e.from)) + "</span>" +
        "<span class=\"dyn-arrow\" aria-hidden=\"true\"><i></i><u></u></span>" +
        "<span class=\"dyn-to\"><b>" + avatar(e.to) + esc(nameOf(e.to)) + "</b>" +
        "<em>" + esc(teamOf(e.to)) + "</em></span>" +
        "<span class=\"dyn-edge-meta\">" + e.count + "번 · 최근 " + esc(timeLabel(e.latest)) +
        (STATUS_KR[e.status] ? " · " + esc(STATUS_KR[e.status]) : "") + "</span>" +
        (e.task ? "<span class=\"dyn-edge-task\">" + esc(e.task) + "</span>" : "") +
        "</div>";
    }).join("");
  }

  function timeline(messages) {
    var rows = (messages || []).filter(function (m) {
      return m && (teamOf(m.source) === "총괄팀" ||
        ["assigned", "blocked", "done", "failed"].indexOf(m.status) > -1);
    }).slice(-8).reverse();
    if (!rows.length) return "<div class=\"dyn-empty\">최근 과정 기록이 없어요.</div>";
    return rows.map(function (m) {
      var list = (m.to_list && m.to_list.length) ? m.to_list : [m.to];
      var toNames = list.map(function (to) {
        return to === "all" || to === "any" ? "팀 전체" : (nameOf(to) || "");
      }).filter(Boolean).join("·") || "받는 사람 기록 없음";
      var fromName = nameOf(m.source) || "감독관·시스템";
      return "<li><span class=\"dyn-time\">" + esc(timeLabel(m.ts)) + "</span>" +
        "<span class=\"dyn-who\">" + esc(fromName) + " → " + esc(toNames) + "</span>" +
        "<span class=\"dyn-what\">" + esc(STATUS_KR[m.status] || "알림") +
        (plain(m.task || m.summary, 56) ? " · " + esc(plain(m.task || m.summary, 56)) : "") + "</span></li>";
    }).join("");
  }

  function teamStats(team, workers) {
    var ids = Object.keys(PEOPLE).filter(function (id) {
      return PEOPLE[id][1] === team && ["queing","coord_team","총괄팀"].indexOf(id) < 0;
    });
    if (team === "총괄팀") ids = ["pickle", "pickle_4", "muse", "muse_2"];
    if (team === "실행팀") ids = ["keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "pickle_3", "pickle_2"];
    if (team === "지원팀") ids = ["hermes", "hermes_2", "cue", "queing_2"];
    var on = ids.filter(function (id) {
      var w = null;
      (workers || []).forEach(function (x) { if (x.worker === id) w = x; });
      return w && w.working;
    }).length;
    return { ids: ids, on: on };
  }

  /* 3팀 구조 그림 (2026-12-14 지우님 지시)
     총괄팀을 위에 두고, 실행팀과 지원팀을 그 아래 나란히 놓는다.
     총괄팀에서 두 팀으로 일이 내려가는 점선과 움직이는 점을 그린다. */
  function heroDiagram(workers, built) {
    var coord = teamStats("총괄팀", workers);
    var targets = ["실행팀", "지원팀"];
    var sentTo = {};
    built.edges.forEach(function (e) {
      var tt = teamOf(e.to);
      sentTo[tt] = (sentTo[tt] || 0) + e.count;
    });
    var coordNames = coord.ids.map(function (id) { return nameOf(id); }).join("·");
    if (coordNames.length > 18) coordNames = coordNames.slice(0, 17) + "…";
    var xs = [16, 258];
    var W = 226;
    var paths = targets.map(function (tt, i) {
      var x = xs[i] + W / 2;
      var d = "M250 124 C 250 168, " + x + " 168, " + x + " 196";
      var dur = (2.8 + i * 0.6).toFixed(1);
      return '<path class="dyn-wire" d="' + d + '"/>' +
        '<circle class="dyn-dot" r="4"><animateMotion dur="' + dur + 's" repeatCount="indefinite" path="' + d + '"/></circle>' +
        '<circle class="dyn-dot is-soft" r="2.6"><animateMotion dur="' + dur + 's" begin="-' + (dur / 2).toFixed(1) + 's" repeatCount="indefinite" path="' + d + '"/></circle>';
    }).join("");
    var boxes = targets.map(function (tt, i) {
      var s = teamStats(tt, workers);
      var x = xs[i];
      return '<g class="dyn-svg-box dyn-svg-' + tt + '">' +
        '<rect x="' + x + '" y="196" width="' + W + '" height="72" rx="15"/>' +
        '<text class="dyn-svg-team" x="' + (x + 18) + '" y="224">' + tt + "</text>" +
        '<text class="dyn-svg-sub" x="' + (x + 18) + '" y="246">' + s.ids.length + "명 중</text>" +
        '<text class="dyn-svg-on" x="' + (x + W - 16) + '" y="246" text-anchor="end">' +
        s.on + "/" + s.ids.length + " 작업 중</text>" +
        '<text class="dyn-svg-sent" x="' + (x + W - 16) + '" y="224" text-anchor="end">받은 알림 ' +
        (sentTo[tt] || 0) + "건</text></g>";
    }).join("");
    return '<div class="dyn-hero"><svg viewBox="0 0 500 286" role="img" ' +
      'aria-label="총괄팀이 위에서 실행팀과 지원팀으로 일을 내려보내는 그림">' +
      paths +
      '<g class="dyn-svg-box dyn-svg-coord"><rect x="136" y="52" width="228" height="72" rx="15"/>' +
      '<text class="dyn-svg-team" x="156" y="78">총괄팀</text>' +
      '<text class="dyn-svg-sub" x="156" y="100">' + esc(coordNames) + "</text>" +
      '<text class="dyn-svg-on" x="346" y="78" text-anchor="end">' + coord.on + "/" + coord.ids.length + " 작업 중</text></g>" +
      boxes + "</svg>" +
      /* 2026-12-14 지우님 지시: 총괄팀 상태를 실시간으로 보여 준다(사람마다 지금 무엇을 하는지). */
      '<div class="dyn-coord-live">' +
        '<span class="dcl-label">총괄팀 지금</span>' +
        coord.ids.map(function (id) {
          var w = null;
          (workers || []).forEach(function (x) { if (x.worker === id) w = x; });
          var st = w ? clean(w.state_kr || w.text || "") : "기록 없음";
          var tone = /작업 중|조율 중|검토 중|조사 중|검증 중/.test(st) ? "on"
            : (/쉬는|휴먼|한도|기록 끊김/.test(st) ? "rest" : "wait");
          return '<span class="dcl-person ' + tone + '"><i class="dyn-pulse"></i>' +
            esc(nameOf(id)) + '<em>' + esc(koreanNames(st)) + "</em></span>";
        }).join("") +
        '<span class="dcl-at">' + esc(timeLabel(new Date().toISOString())) + " 기준</span>" +
      "</div>" +
      '<div class="dyn-hero-legend">' + ["총괄팀", "실행팀", "지원팀"].map(function (tt) {
        return '<div class="dyn-legend-row">' + icon(tt) + "<b>" + tt + "</b><span>" +
          esc(TEAM_MISSION[tt]) + "</span></div>";
      }).join("") + "</div></div>";
  }

  /* 누가 어떻게 다음 순서를 정해서 넘겼는지, 기록에 남은 순서대로 */
  function sequence(messages) {
    var rows = (messages || []).filter(function (m) {
      return m && (teamOf(m.source) === "총괄팀" ||
        ["assigned", "blocked", "done"].indexOf(m.status) > -1);
    }).slice(-6);
    if (!rows.length) return '<div class="dyn-empty">넘긴 순서 기록이 아직 없어요.</div>';
    return '<ol class="dyn-seq">' + rows.map(function (m, i) {
      var list = (m.to_list && m.to_list.length) ? m.to_list : [m.to];
      var toNames = list.map(function (to) {
        return to === "all" || to === "any" ? "팀 전체" : (nameOf(to) || "");
      }).filter(Boolean).join("·") || "받는 사람 기록 없음";
      var fromName = nameOf(m.source) || "감독관";
      var how = teamOf(m.source) === "총괄팀" ? "순서를 정해 넘김" :
        (m.status === "done" ? "끝내고 보고함" : (m.status === "blocked" ? "막혀서 알림" : "배정 기록"));
      return '<li><span class="dyn-seq-num">' + (i + 1) + "</span>" +
        '<span class="dyn-seq-body"><b>' + esc(fromName) + " → " + esc(toNames) + "</b>" +
        "<em>" + esc(how) + " · " + esc(STATUS_KR[m.status] || "알림") + " · " + esc(timeLabel(m.ts)) + "</em>" +
        (plain(m.task || m.summary, 400) ? "<span>" + esc(plain(m.task || m.summary, 400)) + "</span>" : "") +
        "</span></li>";
    }).join("") + "</ol>" +
      '<p class="dyn-note">기록에 남은 순서대로예요. 기록에 없는 순서는 만들지 않아요.</p>';
  }

  function render(box, data, note) {
    var board = boardCounts(data.backlog);
    var built = buildEdges(data.messages);
    var workers = data.workers || [];
    var flow = [
      ["일 들어옴", board.waiting.length + "건 대기"],
      ["조율 배정", "최근 기록 " + built.coordTotal + "건"],
      ["팀 실행", board.working.length + "건 작업 중"],
      ["막힘·결정", board.blocked.length + "건"],
      ["완료 보고", "최근 " + board.recentDone.length + "건"]
    ];
    var kpis = [
      ["작업 중", board.working.length + "건"],
      ["대기 중", board.waiting.length + "건"],
      ["막힌 일", board.blocked.length + "건"],
      ["최근 완료", board.recentDone.length + "건"],
      ["완료 전체", board.doneTotal + "건"]
    ];
    var filters = ["전체", "총괄팀", "실행팀", "지원팀"].map(function (f) {
      return "<button type=\"button\" class=\"dyn-filter" + (filter === f ? " is-on" : "") +
        "\" data-filter=\"" + f + "\">" + f + "</button>";
    }).join("");

    var _body = box.querySelector(".dyn-body");
    _body.classList.add("dyn-swap");
    _body.innerHTML =
      "<div class=\"dyn-kpis\">" + kpis.map(function (k) {
        return "<div class=\"dyn-kpi\"><span>" + k[0] + "</span><b>" + k[1] + "</b></div>";
      }).join("") + "</div>" +

      heroDiagram(workers, built) +

      "<h3 class=\"dyn-h\">실시간 과정</h3>" +
      "<div class=\"dyn-flow\">" + flow.map(function (n, i) {
        return (i ? "<span class=\"dyn-flow-arrow\" aria-hidden=\"true\"><i></i></span>" : "") +
          "<div class=\"dyn-node\">" + icon(n[0]) + "<b>" + n[0] + "</b><span>" + n[1] + "</span></div>";
      }).join("") + "</div>" +
      "<div class=\"dyn-loop\">완료 보고와 막힘 기록이 총괄팀으로 돌아가 다음 배정을 정해요</div>" +

      "<h3 class=\"dyn-h\">동적 배치 — 누가 누구에게 보내나</h3>" +
      "<p class=\"dyn-note\">최근 팀 알림 " + (data.messages || []).length + "건에서 총괄팀원이 특정 사람에게 보낸 길만 그렸어요. " +
      "팀 전체 알림 " + built.broadcast + "건은 한 사람에게 보낸 것으로 세지 않았어요.</p>" +
      "<div class=\"dyn-filters\" role=\"group\" aria-label=\"받는 팀 고르기\">" + filters + "</div>" +
      "<div class=\"dyn-edges\">" + edgeRows(built.edges) + "</div>" +

      "<h3 class=\"dyn-h\">팀별 지금 상태</h3>" +
      "<div class=\"dyn-teams\">" + TEAM_ORDER.map(function (t) {
        return teamColumn(t, workers, board);
      }).join("") + "</div>" +

      "<h3 class=\"dyn-h\">넘기는 순서 — 누가 정해서 누구에게</h3>" +
      sequence(data.messages) +

      "<h3 class=\"dyn-h\">최근 과정 기록</h3>" +
      "<ul class=\"dyn-timeline\">" + timeline(data.messages) + "</ul>" +
      "<p class=\"dyn-note\">" + esc(note || "15초마다 실제 기록을 다시 읽어요.") + "</p>";

    box.querySelectorAll(".dyn-filter").forEach(function (btn) {
      btn.addEventListener("click", function () {
        filter = btn.getAttribute("data-filter");
        if (lastData) render(box, lastData);
      });
    });
  }

  function load(box) {
    if (document.hidden) return;
    Promise.all([
      fetch("/api/agent-chat?limit=120", { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error("bad"); return r.json();
      }),
      fetch("/api/backlog?compact=1", { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error("bad"); return r.json();
      }),
      fetch("/api/worker-status", { cache: "no-store" }).then(function (r) {
        if (!r.ok) throw new Error("bad"); return r.json();
      })
    ]).then(function (res) {
      lastData = {
        messages: res[0].messages || [],
        backlog: res[1],
        workers: res[2].workers || []
      };
      var at = box.querySelector(".dyn-at");
      if (at) at.textContent = "기록 기준 " + timeLabel(new Date().toISOString());
      render(box, lastData);
    }).catch(function () {
      if (lastData) {
        render(box, lastData, "지금은 새 기록을 불러오지 못해 이전 기록을 보여 줘요.");
      } else {
        var _body = box.querySelector(".dyn-body");
    _body.classList.add("dyn-swap");
    _body.innerHTML =
          "<div class=\"dyn-empty\">지금은 협업 기록을 불러오지 못했어요. 없는 숫자는 만들지 않아요.</div>";
      }
    });
  }

  function setup() {
    var pane = document.getElementById("pane-home");
    if (!pane || document.getElementById("collab-dynamic")) return;
    /* 2026-12-14 지우님: 화면이 길어지지 않게 기본은 접어 둔다 */
    var folded = true;
    try { var v = localStorage.getItem("collabDynamicFold"); if (v !== null) folded = v === "1"; } catch (e) {}
    var box = document.createElement("section");
    box.id = "collab-dynamic";
    box.className = "collab-dynamic";
    box.innerHTML =
      "<div class=\"dyn-head\"><h2>협업 동적 배치</h2>" +
      "<span class=\"dyn-at\">기록 불러오는 중</span>" +
      "<button type=\"button\" class=\"fold-btn dyn-fold\">" + (folded ? "펼치기" : "접기") + "</button></div>" +
      "<p class=\"dyn-sub\">총괄팀원 중 누가 실행팀·지원팀 누구에게 보내는지, 실시간 과정과 함께 보여 줘요.</p>" +
      "<div class=\"dyn-body\"" + (folded ? " hidden" : "") + ">" +
      "<div class=\"dyn-empty\">실제 기록을 불러오는 중이에요.</div></div>";
    var blocked = document.getElementById("blocked-line");
    if (blocked && blocked.parentNode === pane) {
      pane.insertBefore(box, blocked.nextSibling);
    } else {
      pane.insertBefore(box, pane.firstChild);
    }
    box.querySelector(".dyn-fold").addEventListener("click", function () {
      var body = box.querySelector(".dyn-body");
      body.hidden = !body.hidden;
      this.textContent = body.hidden ? "펼치기" : "접기";
      try { localStorage.setItem("collabDynamicFold", body.hidden ? "1" : "0"); } catch (e) {}
    });
    load(box);
    setInterval(function () { load(box); }, 15000);
  }

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", setup);
  } else { setup(); }
})();
