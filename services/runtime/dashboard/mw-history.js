(function () {
  var MIN_SEC = 30;
  var THROTTLE_MS = 10000;
  var sess = { key: "", id: "", title: "", artist: "", startedAt: "", listenedSec: 0, lastTickMs: 0, lastSentMs: 0 };

  function getUid() {
    if (window.MW_UID) return String(window.MW_UID);
    try {
      var u = localStorage.getItem("mw_uid") || "";
      if (!u) {
        u = "u_" + Math.random().toString(36).slice(2, 10) + "_" + Date.now().toString(36);
        localStorage.setItem("mw_uid", u);
      }
      window.MW_UID = u;
      return u;
    } catch (e) {
      return "anon";
    }
  }

  function curMeta() {
    var cur = window.__mwCurTrack || null;
    if (cur && cur.id) {
      return { id: String(cur.id), title: String(cur.title || cur.id), artist: String(cur.artist || "") };
    }
    var tEl = document.getElementById("mTitle");
    var aEl = document.getElementById("mSub");
    var title = (tEl && tEl.textContent || "").trim();
    var artist = (aEl && aEl.textContent || "").trim();
    if (!title || title === "재생 중인 곡 없음") return null;
    return { id: title + (artist ? " - " + artist : ""), title: title, artist: artist };
  }

  function sendHistory(s) {
    if (!s || !s.id || s.listenedSec <= MIN_SEC) return;
    fetch("/api/music/history", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        uid: getUid(),
        id: s.id,
        title: s.title,
        artist: s.artist,
        started_at: s.startedAt,
        listened_sec: Math.round(s.listenedSec)
      })
    }).catch(function () {});
  }

  function onTick(audio) {
    if (!audio || audio.paused || audio.ended) return;
    var meta = curMeta();
    if (!meta) return;
    var now = Date.now();
    var k = meta.id;
    if (sess.key !== k) {
      sess = {
        key: k,
        id: meta.id,
        title: meta.title,
        artist: meta.artist,
        startedAt: new Date(now).toISOString(),
        listenedSec: 0,
        lastTickMs: now,
        lastSentMs: 0
      };
      return;
    }
    var dt = (now - sess.lastTickMs) / 1000;
    sess.lastTickMs = now;
    if (dt > 0 && dt < 5) {
      sess.listenedSec += dt;
    }
    if (sess.listenedSec > MIN_SEC && (now - sess.lastSentMs >= THROTTLE_MS)) {
      sess.lastSentMs = now;
      sendHistory(sess);
    }
  }

  document.addEventListener("timeupdate", function (e) {
    if (e && e.target && e.target.tagName === "AUDIO") {
      onTick(e.target);
    }
  }, true);

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;" }[c];
    });
  }

  function renderServerHistory() {
    var activeBtn = document.querySelector("button[data-tab].on");
    if (!activeBtn || activeBtn.getAttribute("data-tab") !== "mymusic") return;
    var view = document.getElementById("view");
    if (!view) return;
    var box = document.getElementById("mwServerHistoryBox");
    if (!box) {
      box = document.createElement("div");
      box.id = "mwServerHistoryBox";
      box.style.marginTop = "16px";
      view.insertBefore(box, view.firstChild);
    }
    if (box.dataset.loading === "1") return;
    box.dataset.loading = "1";
    fetch("/api/music/history?uid=" + encodeURIComponent(getUid()))
      .then(function (r) { return r.json(); })
      .then(function (d) {
        box.dataset.loading = "0";
        if (!d || !d.ok) return;
        var tracks = Array.isArray(d.top_tracks) ? d.top_tracks : [];
        var hours = Array.isArray(d.top_hours) ? d.top_hours : [];
        var html = '<div class="sec-t">자주 듣는 곡 TOP 10 <span class="sec-sub">총 ' + (d.total || 0) + '회 기록</span></div>';
        if (!tracks.length) {
          html += '<div class="empty">30초 이상 들은 곡이 기록되면 TOP 10과 자주 듣는 시간대가 표시됩니다.</div>';
        } else {
          html += '<div class="list">' + tracks.map(function (t, i) {
            var mins = Math.max(1, Math.round((t.total_sec || 0) / 60));
            return '<div class="row"><div class="rk">' + (i + 1) + '</div><div class="meta"><div class="title">' + esc(t.title || t.id) + '</div><div class="sub">' + esc(t.artist || "") + (t.artist ? " · " : "") + t.plays + '회 · 약 ' + mins + '분</div></div></div>';
          }).join("") + '</div>';
        }
        if (hours.length) {
          html += '<div class="sec-t">자주 듣는 시간대</div><div class="chips">' + hours.map(function (h) {
            return '<span class="chip on">' + String(h.hour).padStart(2, "0") + '시 (' + h.count + '회)</span>';
          }).join("") + '</div>';
        }
        box.innerHTML = html;
      })
      .catch(function () { box.dataset.loading = "0"; });
  }

  document.addEventListener("click", function (e) {
    var b = e.target && e.target.closest ? e.target.closest("button[data-tab]") : null;
    if (b && b.getAttribute("data-tab") === "mymusic") {
      setTimeout(renderServerHistory, 80);
    }
  });
})();
