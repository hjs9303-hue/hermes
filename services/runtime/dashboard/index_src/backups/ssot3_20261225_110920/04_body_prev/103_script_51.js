<script>
/* 오늘 배운 것 카드 — dashboard/today-learned.json 을 읽어 홈 탭에 보여 준다. 파일이 없으면 카드를 숨긴다. */
(function(){
  var card = document.getElementById('today-learned-card');
  if (!card) return;
  var body = document.getElementById('tl-body');
  var madeEl = document.getElementById('tl-made');

  function addRow(label, cls, text){
    var li = document.createElement('li');
    li.className = 'tl-row';
    var b = document.createElement('span');
    b.className = 'tl-lab ' + cls;
    b.textContent = label;
    var t = document.createElement('span');
    t.className = 'tl-txt';
    t.textContent = text;
    li.appendChild(b);
    li.appendChild(t);
    body.appendChild(li);
  }

  function render(d){
    if (!body || !d || d.ok === false) return;
    var rows = 0;
    var done = Array.isArray(d.done) ? d.done : [];
    var doneN = (typeof d.done_count === 'number') ? d.done_count : done.length;
    var doneText = doneN + '건';
    if (done[0] && done[0].title) doneText += ' · 최근 ' + done[0].title;
    body.textContent = '';
    addRow('완료', 'done', doneText); rows++;
    var blocked = Array.isArray(d.blocked) ? d.blocked : [];
    if (blocked[0] && blocked[0].title){
      var btxt = blocked[0].title;
      if (blocked[0].reason && blocked[0].reason !== '이유 미기재') btxt += ' — ' + blocked[0].reason;
      addRow('막힘', 'block', btxt); rows++;
    }
    var rules = Array.isArray(d.rules) ? d.rules : (d.rule ? [d.rule] : []);
    var r0 = rules[0];
    if (r0 && typeof r0 === 'object') r0 = r0.text || r0.title || '';
    if (r0 && rows < 5){ addRow('규칙', 'rule', String(r0)); rows++; }
    var nx = Array.isArray(d.next) ? d.next : [];
    if (nx[0] && (nx[0].unit || nx[0].title) && rows < 5){
      var nt = nx[0].unit || nx[0].title;
      if (nx[0].at) nt += ' · ' + nx[0].at;
      addRow('다음', 'next', nt); rows++;
    }
    if (!rows) return;
    if (madeEl && d.made) madeEl.textContent = d.made + ' 기준';
    card.style.display = 'block';
    checkStale(d);
  }

  /* 261213-168: 내용이 10분 넘게 안 바뀌면 화면에 알린다. */
  var STALE_MIN = 10;
  function madeAt(d){
    if (!d || !d.made) return null;
    var m = String(d.made).match(/^(\d{1,2}):(\d{2})/);
    if (!m) return null;
    var day = d.date ? String(d.date) : '';
    var dm = day.match(/^(\d{4})-(\d{2})-(\d{2})$/);
    var now = new Date();
    var t;
    if (dm) t = new Date(+dm[1], +dm[2] - 1, +dm[3], +m[1], +m[2], 0);
    else t = new Date(now.getFullYear(), now.getMonth(), now.getDate(), +m[1], +m[2], 0);
    if (isNaN(t.getTime())) return null;
    return t;
  }
  function checkStale(d){
    var banner = document.getElementById('tl-stale-banner');
    var ageEl = document.getElementById('tl-stale-age');
    var t = madeAt(d);
    if (!banner) return;
    if (!t) { banner.style.display = 'none'; return; }
    var mins = Math.floor((Date.now() - t.getTime()) / 60000);
    window.__tlStaleMin = mins;
    if (mins >= STALE_MIN) {
      if (ageEl) ageEl.textContent = (mins >= 120 ? Math.floor(mins / 60) + '시간 ' + (mins % 60) + '분' : mins + '분') + '째';
      banner.style.display = 'block';
      if (madeEl) { madeEl.textContent = d.made + ' 기준 · 오래됨'; madeEl.style.color = '#B3261E'; }
    } else {
      banner.style.display = 'none';
      if (madeEl) { madeEl.textContent = d.made + ' 기준'; madeEl.style.color = ''; }
    }
  }

  function load(){
    fetch('/today-learned.json', {cache: 'no-store'})
      .then(function(r){ if (!r.ok) throw new Error('no data'); return r.json(); })
      .then(render)
      .catch(function(){ card.style.display = 'none'; });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', load);
  else load();
  /* 261213-168: 새로고침 없이도 오래됨을 알아채도록 2분마다 다시 읽는다. */
  setInterval(load, 2 * 60 * 1000);
})();
</script>
