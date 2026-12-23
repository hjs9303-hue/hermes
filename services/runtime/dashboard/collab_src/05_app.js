
(function(){
  if (window.__dataFreshness) return; window.__dataFreshness = true;
  var el = document.getElementById('data-freshness'); if (!el) return;
  var KEY = 'dataFreshnessLastGoodV1', STALE_MS = 180000, lastGood = null, timer = null;
  try { lastGood = JSON.parse(localStorage.getItem(KEY) || 'null'); } catch(e) {}
  function pad(n){ return (n < 10 ? '0' : '') + n; }
  function hhmmss(ms){ var d = new Date(ms); return pad(d.getHours()) + ':' + pad(d.getMinutes()) + ':' + pad(d.getSeconds()); }
  function ageText(ms){
    var s = Math.max(0, Math.round((Date.now() - ms) / 1000));
    if (s < 10) return '방금';
    if (s < 60) return s + '초 전';
    if (s < 3600) return Math.floor(s / 60) + '분 전';
    if (s < 86400) return Math.floor(s / 3600) + '시간 전';
    return Math.floor(s / 86400) + '일 전';
  }
  function countsText(c){
    if (!c) return '';
    return '전체 진행중 ' + c['진행중'] + '건 · 전체 대기 ' + c['대기'] + '건 · 전체 마감 ' + c['완료'] + '건';
  }
  function show(state, text){ el.setAttribute('data-state', state); el.textContent = text; }
  function showLastGood(prefix){
    if (lastGood && lastGood.at && lastGood.counts) {
      show('failed', prefix + ' 마지막 정상 자료는 ' + hhmmss(lastGood.at) + ' (' + ageText(lastGood.at) + ') 기준이에요. ' + countsText(lastGood.counts) + ' (옛 숫자예요).');
    } else {
      show('failed', prefix + ' 보여줄 마지막 정상 자료가 없어 숫자를 0건으로 표시하지 않아요.');
    }
  }
  if (lastGood && lastGood.at && lastGood.counts) {
    show('stale', '작업 자료를 다시 읽는 중이에요. 마지막 정상 자료는 ' + hhmmss(lastGood.at) + ' (' + ageText(lastGood.at) + ') 기준이에요. ' + countsText(lastGood.counts) + ' (확인 전 옛 숫자예요).');
  }
  function load(){
    var ctrl = ('AbortController' in window) ? new AbortController() : null;
    var kill = ctrl ? setTimeout(function(){ ctrl.abort(); }, 8000) : null;
    fetch('/api/backlog?compact=1', {cache:'no-store', signal: ctrl ? ctrl.signal : undefined})
      .then(function(r){ if (!r.ok) throw new Error('bad'); return r.json(); })
      .then(function(d){
        if (kill) clearTimeout(kill);
        var c = d && d.counts;
        var atRaw = d && (d.read_at || (d.measure && d.measure.read_at) || d.measured_at || d.ts);
        var at = atRaw ? Date.parse(atRaw) : NaN;
        if (!d || d.ok === false || !c || c['진행중'] == null || c['대기'] == null || (c['완료'] == null && d.done_total == null) || !isFinite(at)) {
          showLastGood('작업 자료를 제대로 읽지 못했어요.'); return;
        }
        var counts = {'진행중': c['진행중'], '대기': c['대기'], '완료': (c['완료'] != null ? c['완료'] : d.done_total)};
        lastGood = {at: at, counts: counts};
        try { localStorage.setItem(KEY, JSON.stringify(lastGood)); } catch(e) {}
        var age = Date.now() - at;
        var serverStale = !!(d.measure && d.measure.stale) || d.loading === true || (d.refreshing === true && age > 60000);
        if (age > STALE_MS || serverStale) {
          show('stale', '낡은 자료예요. 마지막으로 제대로 읽은 시각은 ' + hhmmss(at) + ' (' + ageText(at) + ')예요. ' + countsText(counts) + ' (옛 숫자예요).');
        } else {
          show('fresh', '현재 자료예요. 마지막으로 제대로 읽은 시각은 ' + hhmmss(at) + ' (' + ageText(at) + ')예요. ' + countsText(counts) + '.');
        }
      })
      .catch(function(){ if (kill) clearTimeout(kill); showLastGood('작업 자료 읽기에 실패했어요.'); });
  }
  load();
  timer = setInterval(function(){ if (!document.hidden) load(); }, 20000);
  document.addEventListener('visibilitychange', function(){ if (!document.hidden) load(); });
})();
