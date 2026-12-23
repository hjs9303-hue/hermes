/* 261217-IB08 — 투자 기록 백업 카드 (화면)
   · 서버 백업: localStorage 투자 키 + 서버 기록(매매 일지 등)을 /api/investment/backup/save 로 올려
     NAS 와 로컬 미러 두 곳에 저장(공통 모듈 invest_backup.py 가 처리).
   · JSON 내보내기/가져오기: 기기 간 이동용 수동 파일.
   · 복원: 서버 백업의 keys 를 localStorage 에 되돌리고 새로 고친다.
   다른 화면·다른 모듈을 건드리지 않고 #tab-investment 안에 카드 하나만 넣는다. */
(function () {
  "use strict";
  if (window.__investBackupCard) return;
  window.__investBackupCard = true;

  var KEYS = ["mw_invest_v1", "hermes_infinite_inputs", "hermes_vr_inputs",
              "hermes_pf_custom_rows", "hermes_fav_channels", "investChecklist261213159"];
  var DATA_FILES = ["invest_journal.json", "invest_daily_guide.json", "invest_backtest.json"];

  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function collectLocal() {
    var keys = {};
    try {
      for (var i = 0; i < localStorage.length; i++) {
        var k = localStorage.key(i);
        if (!k) continue;
        var ok = false;
        for (var j = 0; j < KEYS.length; j++) {
          if (k === KEYS[j] || k.indexOf(KEYS[j]) === 0) { ok = true; break; }
        }
        if (ok) keys[k] = localStorage.getItem(k) || "";
      }
    } catch (e) {}
    return keys;
  }

  function fetchServerData() {
    return Promise.all(DATA_FILES.map(function (name) {
      return fetch("/data/" + name, { cache: "no-store" })
        .then(function (r) { return r.ok ? r.json() : null; })
        .then(function (j) { return j ? [name, j] : null; })
        .catch(function () { return null; });
    })).then(function (arr) {
      var out = {};
      arr.forEach(function (p) { if (p) out[p[0]] = p[1]; });
      return out;
    });
  }

  function payload() {
    return fetchServerData().then(function (data) {
      return { app: "invest", version: 1, savedAt: new Date().toISOString(),
               keys: collectLocal(), data: data };
    });
  }

  function msg(text) {
    var m = document.getElementById("ibv-msg");
    if (m) m.textContent = text || "";
  }

  function renderList(res) {
    var box = document.getElementById("ibv-list");
    if (!box) return;
    var items = (res && res.items) || [];
    if (!items.length) { box.innerHTML = '<div class="ibv-empty">저장된 백업이 없어요.</div>'; return; }
    var h = "";
    items.slice(0, 8).forEach(function (it) {
      h += '<div class="ibv-item"><span>' + esc((it.at || "").slice(5, 16).replace("T", " ")) +
           " · " + esc(Math.round((it.bytes || 0) / 1024) + "KB") + " · " + esc(it.where || "") +
           '</span><button type="button" data-ibv-restore="' + esc(it.backupId) + '">복원</button></div>';
    });
    box.innerHTML = h;
  }

  function loadList() {
    return fetch("/api/investment/backup/list", { cache: "no-store" })
      .then(function (r) { return r.json(); })
      .then(function (d) { if (d && d.ok) renderList(d); else msg((d && d.error) || "목록을 읽지 못했어요."); })
      .catch(function () { msg("목록을 읽지 못했어요."); });
  }

  function doServerBackup() {
    msg("백업하는 중…");
    payload().then(function (p) {
      return fetch("/api/investment/backup/save", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p)
      }).then(function (r) { return r.json(); });
    }).then(function (d) {
      if (d && d.ok) { msg("백업했어요 (" + Math.round((d.bytes || 0) / 1024) + "KB, 확인됨)"); loadList(); }
      else msg((d && d.error) || "백업하지 못했어요.");
    }).catch(function () { msg("백업하지 못했어요."); });
  }

  function doExport() {
    payload().then(function (p) {
      var blob = new Blob([JSON.stringify(p, null, 2)], { type: "application/json" });
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "invest-backup-" + new Date().toISOString().slice(0, 10) + ".json";
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(function () { URL.revokeObjectURL(a.href); }, 1500);
      msg("파일로 내보냈어요.");
    });
  }

  function applyKeys(keys) {
    var n = 0;
    Object.keys(keys || {}).forEach(function (k) {
      try { localStorage.setItem(k, keys[k]); n++; } catch (e) {}
    });
    return n;
  }

  function doRestore(id) {
    if (!confirm("이 백업으로 되돌릴까요? 지금 브라우저에 저장된 투자 입력값이 백업 값으로 바뀌어요.")) return;
    msg("복원하는 중…");
    fetch("/api/investment/backup/restore", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id: id })
    }).then(function (r) { return r.json(); }).then(function (d) {
      if (d && d.ok) {
        var n = applyKeys(d.keys);
        msg("복원했어요 (" + n + "개 항목). 새로 고칠게요.");
        setTimeout(function () { location.reload(); }, 900);
      } else msg((d && d.error) || "복원하지 못했어요.");
    }).catch(function () { msg("복원하지 못했어요."); });
  }

  function doImportFile(file) {
    var rd = new FileReader();
    rd.onload = function () {
      try {
        var j = JSON.parse(rd.result);
        var keys = j && j.keys ? j.keys : (j && j.mw_invest_v1 ? { mw_invest_v1: JSON.stringify(j) } : null);
        if (!keys) throw new Error("백업 형식이 아니에요");
        var n = applyKeys(keys);
        msg("가져왔어요 (" + n + "개 항목). 새로 고칠게요.");
        setTimeout(function () { location.reload(); }, 900);
      } catch (e) { msg("가져오지 못했어요: " + String(e.message || e).slice(0, 60)); }
    };
    rd.readAsText(file);
  }

  function buildCard() {
    var host = document.getElementById("tab-investment");
    if (!host || document.getElementById("invest-backup-card")) return;
    var c = document.createElement("div");
    c.id = "invest-backup-card";
    c.className = "card";
    c.style.cssText = "margin:10px 0 14px;padding:12px 14px;border:1px solid rgba(56,189,248,.25);border-radius:12px;background:rgba(15,23,42,.55)";
    c.innerHTML =
      '<div style="display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap">' +
      '<b style="font-size:.95rem">기록 백업</b>' +
      '<span style="font-size:.75rem;color:#93a4bf">NAS 자동 보관 · JSON 파일</span></div>' +
      '<div style="font-size:.82rem;color:#93a4bf;margin:6px 0 10px;line-height:1.5">' +
      "브라우저에 저장된 투자 입력값과 매매 일지를 서버(NAS)에 백업하거나, 파일로 내보내 다른 기기에서 가져올 수 있어요.</div>" +
      '<div style="display:flex;gap:6px;flex-wrap:wrap">' +
      '<button type="button" class="pill-btn" id="ibv-save" style="padding:8px 12px">서버에 백업</button>' +
      '<button type="button" class="pill-btn" id="ibv-listbtn" style="padding:8px 12px">백업 목록</button>' +
      '<button type="button" class="pill-btn" id="ibv-export" style="padding:8px 12px">파일로 내보내기</button>' +
      '<button type="button" class="pill-btn" id="ibv-import" style="padding:8px 12px">파일에서 가져오기</button>' +
      '<input type="file" id="ibv-file" accept="application/json" style="display:none">' +
      "</div>" +
      '<div id="ibv-msg" style="font-size:.78rem;color:#93a4bf;margin-top:8px"></div>' +
      '<div id="ibv-list" style="margin-top:6px"></div>';
    // pills 아래·온도계 카드 위가 아니라 맨 위에 둔다(설정을 찾아 헤매지 않게)
    host.insertBefore(c, host.firstChild);
    document.getElementById("ibv-save").onclick = doServerBackup;
    document.getElementById("ibv-listbtn").onclick = function () { msg(""); loadList(); };
    document.getElementById("ibv-export").onclick = doExport;
    document.getElementById("ibv-import").onclick = function () { document.getElementById("ibv-file").click(); };
    document.getElementById("ibv-file").onchange = function (e) {
      var f = e.target.files && e.target.files[0]; if (f) doImportFile(f);
    };
    document.getElementById("ibv-list").onclick = function (e) {
      var b = e.target.closest ? e.target.closest("[data-ibv-restore]") : null;
      if (b) doRestore(b.getAttribute("data-ibv-restore"));
    };
  }

  function styles() {
    if (document.getElementById("ibv-style")) return;
    var st = document.createElement("style");
    st.id = "ibv-style";
    st.textContent = ".ibv-item{display:flex;justify-content:space-between;align-items:center;gap:8px;" +
      "padding:6px 0;border-top:1px solid rgba(148,163,184,.18);font-size:.78rem;color:#cbd5e1}" +
      ".ibv-item button{padding:5px 10px;border-radius:8px;border:1px solid rgba(56,189,248,.45);" +
      "background:rgba(56,189,248,.12);color:#7dd3fc;font-size:.75rem;cursor:pointer}" +
      ".ibv-empty{font-size:.78rem;color:#93a4bf;padding:4px 0}";
    document.head.appendChild(st);
  }

  function doAutoBackup() {
    var local = collectLocal();
    if (!Object.keys(local).length) return;
    payload().then(function (p) {
      var sig = JSON.stringify(p.keys || {});
      try { if (localStorage.getItem("ibv_last_auto_sig") === sig) return; } catch (e) {}
      p.if_changed = true;
      return fetch("/api/investment/backup/save", {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(p)
      }).then(function (r) { return r.json(); }).then(function (d) {
        if (d && d.ok) {
          try { localStorage.setItem("ibv_last_auto_sig", sig); } catch (e) {}
          if (!d.skipped) msg("NAS 자동 백업됨 (" + Math.round((d.bytes || 0) / 1024) + "KB)");
        }
      });
    }).catch(function () {});
  }

  function init() { styles(); buildCard(); }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init);
  else init();
  // 탭이 나중에 그려지거나 다시 그려질 때도 카드가 남도록 한 번 더
  setTimeout(init, 800);
  setTimeout(init, 2500);
  setTimeout(doAutoBackup, 3500);
  document.addEventListener("visibilitychange", function () { if (document.hidden) doAutoBackup(); });
})();
