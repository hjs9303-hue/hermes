(() => {
  const qs = new URLSearchParams(window.location.search);
  if (qs.get('drawer') === '0') {
    document.body.setAttribute('data-drawer', '0');
  }
  const hideExceptions = qs.get('exception') === '0';

  const byId = (id) => document.getElementById(id);

  function setText(el, text) {
    if (el) el.textContent = text;
  }

  function clearEl(el) {
    while (el && el.firstChild) el.removeChild(el.firstChild);
  }

  function showDetail(title, lines) {
    const dt = byId('drawer-title');
    const db = byId('drawer-body');
    setText(dt, title);
    clearEl(db);
    lines.forEach((line) => {
      const p = document.createElement('div');
      p.style.marginBottom = '6px';
      p.textContent = line;
      db.appendChild(p);
    });

    const mCard = byId('mobile-core-detail');
    const mt = byId('mobile-detail-title');
    const mb = byId('mobile-detail-body');
    if (mCard && mt && mb) {
      mCard.hidden = false;
      setText(mt, title);
      clearEl(mb);
      lines.forEach((line) => {
        const p = document.createElement('div');
        p.style.marginBottom = '4px';
        p.textContent = line;
        mb.appendChild(p);
      });
    }
  }

  function switchTab(tab) {
    document.body.setAttribute('data-tab', tab);
    document.querySelectorAll('[data-panel]').forEach((el) => {
      el.classList.toggle('active', el.getAttribute('data-panel') === tab);
    });
    document.querySelectorAll('[data-tab-target]').forEach((btn) => {
      btn.classList.toggle('active', btn.getAttribute('data-tab-target') === tab);
    });
  }

  document.querySelectorAll('[data-tab-target]').forEach((btn) => {
    btn.addEventListener('click', () => switchTab(btn.getAttribute('data-tab-target')));
  });

  async function approveItem(item) {
    if (!window.confirm(`승인 처리할까요?\n${item.title}`)) return;
    try {
      const resp = await fetch('/api/debates/decide', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ file: item.file, decision: 'approve' }),
      });
      if (!resp.ok) {
        window.alert(`승인 요청 실패 (HTTP ${resp.status})`);
        return;
      }
      await loadSnapshot();
    } catch (err) {
      window.alert('승인 요청 중 오류가 발생했습니다.');
    }
  }

  function renderMetrics(m, etaLine, promoted) {
    const aEl = byId('m-alerts');
    const lEl = byId('m-load');
    const rEl = byId('m-ram');
    const nEl = byId('m-nvme');

    const alerts = Number(m.alerts || 0);
    setText(aEl, `${alerts}건`);
    aEl.className = `metric-val ${alerts > 0 ? 'err' : 'ok'}`;

    const load = m.load_1m !== null && m.load_1m !== undefined ? m.load_1m : '-';
    setText(lEl, String(load));
    lEl.className = `metric-val ${typeof load === 'number' && load > 5 ? 'warn' : 'ok'}`;

    const ram = m.ram_pct !== null && m.ram_pct !== undefined ? `${m.ram_pct}%` : '-';
    setText(rEl, ram);
    rEl.className = `metric-val ${typeof m.ram_pct === 'number' && m.ram_pct > 85 ? 'warn' : 'ok'}`;

    const nvme = m.nvme_pct !== null && m.nvme_pct !== undefined ? `${m.nvme_pct}%` : '-';
    setText(nEl, nvme);
    nEl.className = `metric-val ${typeof m.nvme_pct === 'number' && m.nvme_pct > 85 ? 'warn' : 'ok'}`;

    const det = byId('summary-details');
    const detBody = byId('summary-details-body');
    if (det) {
      if (alerts > 0) det.setAttribute('open', '');
      else det.removeAttribute('open');
    }
    setText(detBody, etaLine || (alerts > 0 ? `경보 ${alerts}건 확인 필요` : '이상 없음'));

    const excBar = byId('exception-bar');
    const excList = byId('exception-list');
    clearEl(excList);
    if (!hideExceptions && Array.isArray(promoted) && promoted.length > 0) {
      excBar.hidden = false;
      promoted.forEach((p) => {
        const row = document.createElement('div');
        row.className = 'list-item';
        const left = document.createElement('span');
        left.className = 'list-title';
        left.textContent = `${p.rule_id} · ${p.key}`;
        const right = document.createElement('span');
        right.className = 'topbar-meta';
        right.textContent = p.ts || '';
        row.appendChild(left);
        row.appendChild(right);
        excList.appendChild(row);
      });
    } else if (excBar) {
      excBar.hidden = true;
    }
  }

  function renderApprovals(approvals) {
    const bar = byId('approval-bar');
    const list = byId('approval-list');
    const cnt = byId('approval-count');
    clearEl(list);
    if (hideExceptions || !Array.isArray(approvals) || approvals.length === 0) {
      if (bar) bar.hidden = true;
      setText(cnt, '0');
      return;
    }
    bar.hidden = false;
    setText(cnt, String(approvals.length));
    approvals.forEach((item) => {
      const row = document.createElement('div');
      row.className = 'list-item';
      const title = document.createElement('span');
      title.className = 'list-title';
      title.textContent = item.title;
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'btn btn-warn';
      btn.textContent = '승인';
      btn.addEventListener('click', () => approveItem(item));
      row.appendChild(title);
      row.appendChild(btn);
      list.appendChild(row);
    });
  }

  function renderAxes(axes) {
    const grid = byId('axes-grid');
    clearEl(grid);
    (axes || []).forEach((ax) => {
      const row = document.createElement('div');
      row.className = 'axis-row';
      row.setAttribute('role', 'button');
      row.setAttribute('tabindex', '0');

      const name = document.createElement('span');
      name.className = 'axis-name';
      name.textContent = ax.axis;

      const members = document.createElement('span');
      members.className = 'axis-members';
      const working = (ax.members || []).filter((m) => m.count > 0).map((m) => `${m.name}(${m.count})`);
      members.textContent = working.length ? working.join(' · ') : '대기 중';

      const pill = document.createElement('span');
      pill.className = `pill ${ax.task_count > 0 ? 'pill-ok' : ''}`;
      pill.textContent = `${ax.task_count}건`;

      row.appendChild(name);
      row.appendChild(members);
      row.appendChild(pill);

      const openAxis = () => {
        const lines = (ax.members || []).map((m) => `${m.name}: ${m.count}건${m.top_task ? ` - ${m.top_task}` : ''}`);
        showDetail(`${ax.axis} 축 상세`, lines.length ? lines : ['현역 구성원 없음']);
      };
      row.addEventListener('click', openAxis);
      row.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') openAxis();
      });
      grid.appendChild(row);
    });
  }

  function renderCores(cores, complaintOpen) {
    setText(byId('complaint-badge'), `고충처리함 ${complaintOpen || 0}건`);
    const grid = byId('cores-grid');
    clearEl(grid);
    (cores || []).forEach((c) => {
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className = 'core-tile';

      const left = document.createElement('div');
      left.style.display = 'flex';
      left.style.alignItems = 'center';
      left.style.gap = '8px';

      const dot = document.createElement('span');
      dot.className = `core-dot ${c.status}`;

      const label = document.createElement('span');
      label.className = 'core-name';
      label.textContent = c.label;

      left.appendChild(dot);
      left.appendChild(label);

      const cnt = document.createElement('span');
      cnt.className = 'core-cnt';
      cnt.textContent = `${c.count}건`;

      btn.appendChild(left);
      btn.appendChild(cnt);
      btn.addEventListener('click', () => {
        showDetail(`${c.label} 검사 코어`, [
          `상태: ${c.status}`,
          `감지 건수: ${c.count}건`,
          `최근 시각: ${c.ts || '-'}`,
          `요약: ${c.detail || '-'}`,
        ]);
      });
      grid.appendChild(btn);
    });
  }

  function renderQueueList(containerId, pillId, items) {
    const el = byId(containerId);
    clearEl(el);
    setText(byId(pillId), `${(items || []).length}건`);
    if (!items || items.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'topbar-meta';
      empty.textContent = '항목 없음';
      el.appendChild(empty);
      return;
    }
    items.forEach((it) => {
      const row = document.createElement('div');
      row.className = 'list-item';
      const title = document.createElement('span');
      title.className = 'list-title';
      title.textContent = it.title;
      const pill = document.createElement('span');
      pill.className = 'pill';
      pill.textContent = `P${it.priority || '2'}`;
      row.appendChild(title);
      row.appendChild(pill);
      el.appendChild(row);
    });
  }

  function renderAdvisor(items) {
    const el = byId('advisor-list');
    clearEl(el);
    if (!items || items.length === 0) {
      const empty = document.createElement('div');
      empty.className = 'topbar-meta';
      empty.textContent = '표시할 자문 항목이 없습니다.';
      el.appendChild(empty);
      return;
    }
    items.forEach((it) => {
      const row = document.createElement('div');
      row.className = 'list-item';
      const title = document.createElement('span');
      title.className = 'list-title';
      title.textContent = it.label;
      row.appendChild(title);
      el.appendChild(row);
    });
  }

  async function loadSnapshot() {
    try {
      const resp = await fetch('/api/team/v2-snapshot', { cache: 'no-store' });
      if (!resp.ok) throw new Error(`HTTP ${resp.status}`);
      const payload = await resp.json();
      const data = payload.data && payload.data.metrics ? payload.data : payload;

      setText(byId('top-meta'), `${data.generated_at || '-'} 기준`);
      renderMetrics(data.metrics || {}, data.eta_line || '', data.promoted_alerts || []);
      renderApprovals(data.approvals || []);

      const qc = data.queue_counts || {};
      setText(byId('q-wait'), String(qc['대기'] ?? 0));
      setText(byId('q-doing'), String(qc['진행중'] ?? 0));
      setText(byId('q-held'), String(qc['보류'] ?? 0));
      setText(byId('q-done'), String(qc['완료'] ?? 0));

      renderAxes(data.axes || []);
      renderCores(data.cores || [], data.complaint_open_count || 0);
      renderQueueList('wait-list', 'wait-pill', data.wait_items || []);
      renderQueueList('held-list', 'held-pill', data.held_items || []);
      renderAdvisor(data.advisor_pipeline || []);
    } catch (err) {
      setText(byId('top-meta'), '데이터를 불러오지 못했습니다.');
    }
  }

  const refreshBtn = byId('btn-refresh');
  if (refreshBtn) refreshBtn.addEventListener('click', loadSnapshot);

  loadSnapshot();
})();
