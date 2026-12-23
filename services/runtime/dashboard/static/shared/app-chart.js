(function(global){
  'use strict';
  var AppShared = global.AppShared = global.AppShared || {};

  function bar(el, items, opts){
    var target = typeof el === 'string' ? document.querySelector(el) : el;
    if (!target) return;
    var list = Array.isArray(items) ? items : [];
    if (!list.length){ target.innerHTML = ''; return; }
    var o = opts || {};
    var maxVal = Math.max.apply(null, list.map(function(x){ return Math.max(0, Number(x.value) || 0); }).concat([1]));
    var color = o.color || 'var(--accent, #2f6b4f)';
    var html = '<div class="shared-bars" style="display:flex;align-items:flex-end;gap:6px;height:' + (o.height || 96) + 'px;padding-top:12px">';
    list.forEach(function(item){
      var v = Math.max(0, Number(item.value) || 0);
      var pct = Math.max(4, Math.round((v / maxVal) * 100));
      var lbl = AppShared.esc ? AppShared.esc(item.label || '') : String(item.label || '');
      html += '<div style="flex:1;min-width:0;display:flex;flex-direction:column;align-items:center;gap:4px;height:100%">' +
        '<div style="flex:1;width:100%;display:flex;align-items:flex-end;justify-content:center">' +
        '<div title="' + lbl + ': ' + v + '" style="width:100%;max-width:28px;height:' + pct + '%;background:' + color + ';border-radius:6px 6px 2px 2px"></div>' +
        '</div>' +
        '<span style="font-size:11px;color:var(--muted,#6f6b62);white-space:nowrap;overflow:hidden;text-overflow:ellipsis;max-width:100%">' + lbl + '</span>' +
      '</div>';
    });
    html += '</div>';
    target.innerHTML = html;
  }

  function line(el, points, opts){
    var target = typeof el === 'string' ? document.querySelector(el) : el;
    if (!target) return;
    var pts = (Array.isArray(points) ? points : []).map(function(p){ return Number(p) || 0; });
    if (pts.length < 2){ target.innerHTML = ''; return; }
    var o = opts || {};
    var w = o.width || 300, h = o.height || 80, pad = 6;
    var min = Math.min.apply(null, pts), max = Math.max.apply(null, pts);
    var span = (max - min) || 1;
    var coords = pts.map(function(v, i){
      var x = pad + (i * (w - pad * 2)) / (pts.length - 1);
      var y = h - pad - ((v - min) / span) * (h - pad * 2);
      return x.toFixed(1) + ',' + y.toFixed(1);
    }).join(' ');
    var stroke = o.color || 'var(--accent, #2f6b4f)';
    target.innerHTML = '<svg viewBox="0 0 ' + w + ' ' + h + '" style="width:100%;height:' + h + 'px;display:block">' +
      '<polyline fill="none" stroke="' + stroke + '" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" points="' + coords + '"/>' +
      '</svg>';
  }

  AppShared.chart = { bar: bar, line: line };
})(window);
