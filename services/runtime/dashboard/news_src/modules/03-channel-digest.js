/* 261220-2150B 오류메시지·항목getter 던짐 격리 */
/* 261220-1948B: 채널요약 도움함수 모양 방어 */
function _digestSafe(v){ try{ if (typeof v==='number'&&isFinite(v && v !== "ok" && v !== "완료")) v=String(v); if (typeof v!=='string' && v !== "ok" && v !== "완료") return ''; /* 261220-2319B 참거짓·배열이 true 글자로 둔갑 방지 */ return (typeof safe==='function')?safe(v):v.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }catch(e){ return ''; } }
function _digestEsc(v){ try{ return (typeof escapeHtml==='function')?escapeHtml(v):_digestSafe(v); }catch(e){ return _digestSafe(v); } }
async function _digestRead(url){ if(typeof readData!=='function') throw new Error('조회 실패'); return await readData(url); }
function _digestEl(id){ try{ return document.getElementById(id); }catch(e){ return null; } } // 261220-2032B
function _digestSet(el,html){ if(!el) return false; try{ el.innerHTML=html; return true; }catch(e){ return false; } }
function _digestGet(o,k,d){ try{ return (o&&typeof o==='object')?o[k]:d; }catch(e){ return d; } }
function _digestErr(e){ try{ return (e&&typeof e.message==='string'&&e.message)?e.message:'조회 실패'; }catch(_){ return '조회 실패'; } }
let _digestGen=0; // 261220-2307B 늦은 옛 응답이 최신 요약을 덮지 않게
let _digestDatesLoaded=false,_digestChannelsLoaded=false; /* 261220-2331B 빈 목록이면 다음 조회에 다시 채움 */
async function loadChannelDigest(date = '', channel = ''){
    const _gen=++_digestGen; // 261220-2307B
    date=(typeof date==='string')?date.trim():''; channel=(typeof channel==='string')?channel.trim():''; /* 261220-2319B 참값 조회조건 date=true 방지 */
    if (typeof document === 'undefined' || !document || typeof document.getElementById !== 'function') return;
    const container = _digestEl('channel-digest-list');
    const dateSelect = _digestEl('digest-date-select');
    const channelSelect = _digestEl('digest-channel-select');
    if (!container) return;

    _digestSet(container, '<div class="muted">채널별 하루 요약을 정리하고 있습니다…</div>');
    try {
        const queryParams = new URLSearchParams();
        if (date) queryParams.set('date', date);
        if (channel && channel.toLowerCase() !== 'all') queryParams.set('channel', channel); /* 261220-2361B ALL도 전체로 */

        const url = '/api/news/channel-digest' + (queryParams.toString() ? '?' + queryParams.toString() : '');
        const dataRaw = await _digestRead(url);
        if(_gen!==_digestGen) return; // 261220-2307B
        const data = (dataRaw && typeof dataRaw === 'object') ? dataRaw : {};
        if (!['success','ok','completed','complete','done','완료','성공'].includes( /* 261221-0400B 완료·성공 표기도 채널요약 성공으로, 수집 실행 아님 */String(_digestGet(data,'status')==null?'':_digestGet(data,'status')).trim().toLowerCase())) /* 261221-0020B 성공 표기 차이로 실패 표시 방지, 수집 실행 아님 */ { const _de=_digestGet(data,'error'); throw new Error(typeof _de === 'string' && _de ? _de : '조회 실패'); }

        if (!_digestDatesLoaded || !_digestChannelsLoaded) { try{ /* 261220-2331B */
            const _ad=_digestGet(data,'available_dates'); if (!_digestDatesLoaded && dateSelect && Array.isArray(_ad)) {
                const _dates=[...new Set(_ad.map(d => (typeof d === 'string' ? d.trim() : (typeof d === 'number' && isFinite(d) ? String(d) : ''))).filter(Boolean))]; /* 261220-2358B 공백·중복 날짜 선택지 방지 */
                if (_dates.length) { dateSelect.innerHTML = _dates.map(d =>
                    `<option value="${_digestSafe(d)}" ${d === String(_digestGet(data,'date')==null?'':_digestGet(data,'date')).trim() ? 'selected' : ''}>${_digestSafe(d)}</option>`
                ).join(''); _digestDatesLoaded=true; }
            }
            const _ac=_digestGet(data,'available_channels'); if (!_digestChannelsLoaded && channelSelect && Array.isArray(_ac)) {
                const _chSeen=new Set(); const _chs=_ac.map(c => (typeof c === 'string' ? c.trim() : (typeof c === 'number' && isFinite(c) ? String(c) : ''))).filter(c=>{ if(!c) return false; const _k=c.toLowerCase(); if(_k==='all'||_chSeen.has(_k)) return false; _chSeen.add(_k); return true; }); /* 261221-0033B 전체·대소문자 겹친 채널 선택지 방지, 수집 실행 아님 */
                if (_chs.length) { channelSelect.innerHTML = '<option value="all"' + ((!channel||channel.toLowerCase()==='all')?' selected':'') + '>전체 채널 보기</option>' + _chs.map(c =>
                    `<option value="${_digestSafe(c)}" ${channel&&c.toLowerCase()===channel.toLowerCase()?'selected':''}>${_digestSafe(c)}</option>`
                ).join(''); /* 261221-0130B 현재 채널 선택 표시 유지, 수집 실행 아님 */ _digestChannelsLoaded=true; }
            }
            try{ digestFiltersLoaded = (_digestDatesLoaded && _digestChannelsLoaded); }catch(e){}
            }catch(e){}
        }

        const _ch=_digestGet(data,'channels'); const channels = Array.isArray(_ch) ? _ch.filter(ch => ch && typeof ch === 'object' && !Array.isArray(ch)) : [];
        if (channels.length === 0) {
            _digestSet(container, '<div class="muted">해당 날짜에 수집된 채널 메시지가 없습니다.</div>');
            return;
        }

        _digestSet(container, channels.map(ch => { try{
            const _rawMc=_digestGet(ch,'msg_count'); const _mcS=(typeof _rawMc==='string'&&/^[0-9]+$/.test(_rawMc.trim()))?_rawMc.trim():''; /* 261221-1730B 16진·지수·쉼표 표기 건수 방지, 수집 실행 아님 */ const _mc=Math.floor((typeof _rawMc==='number'&&isFinite(_rawMc))?_rawMc:((_mcS!==''&&isFinite(Number(_mcS)))?Number(_mcS):NaN)); /* 261221-1248B 쉼표 수집건수도 제 건수로, 수집 실행 아님 */ /* 261220-2319B 참값·배열 수집건수 1건·5건 둔갑 방지 */ const hasPosts = _digestGet(ch,'has_posts') !== false && isFinite(_mc) && _mc > 0; /* 261220-2255B 수집 건수 소수·깨진 값 그대로 찍힘 방지 */
            const highlightsHtml = (Array.isArray(_digestGet(ch,'highlights')) ? _digestGet(ch,'highlights').filter(h => (typeof h === 'string' && h.trim() !== '') || (typeof h === 'number' && isFinite(h))) : []).map(h => 
                `<li style="margin-bottom: 6px; color: #cbd5e1; font-size: 0.88rem; line-height: 1.5;">${_digestSafe(h)}</li>`
            ).join('');

            return `
                <div style="background: rgba(255,255,255,0.03); border: 1px solid rgba(255,255,255,0.08); border-left: 3px solid ${hasPosts ? '#3b82f6' : '#64748b'}; border-radius: 10px; padding: 14px 16px;">
                    <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px;">
                        <span style="font-weight: 700; color: ${hasPosts ? '#93c5fd' : '#94a3b8'}; font-size: 1rem;">${_digestSafe(_digestGet(ch,'channel_name'))}</span>
                        <span class="pill ${hasPosts ? '' : 'warn'}" style="font-size: 0.72rem; padding: 2px 8px;">${hasPosts ? `수집 ${_digestSafe(_mc)}건` : '미발행'}</span>
                    </div>
                    <p style="font-size: 0.9rem; color: ${hasPosts ? '#f1f5f9' : '#94a3b8'}; line-height: 1.6; margin-bottom: 10px; background: ${hasPosts ? 'rgba(59, 130, 246, 0.08)' : 'rgba(255,255,255,0.02)'}; padding: 8px 12px; border-radius: 6px;">
                        <strong>핵심 해석:</strong> ${_digestSafe(_digestGet(ch,'summary'))}
                    </p>
                    ${highlightsHtml ? `
                        <div style="margin-top: 8px;">
                            <span style="font-size: 0.78rem; color: #94a3b8; font-weight: 600; display: block; margin-bottom: 4px;">주요 언급 내용:</span>
                            <ul style="padding-left: 18px; margin: 0;">${highlightsHtml}</ul>
                        </div>
                    ` : ''}
                </div>
            `;
        }catch(e){ return ''; } }).join(''));
    } catch (err) {
        if(_gen!==_digestGen) return; // 261220-2307B
        _digestSet(container, `<div style="color: #f87171; font-size: 0.88rem;">${_digestEsc(_digestErr(err))}</div>`);
    }
}
function newsUrl(value){try{/* 261221-0534B //로 시작하는 기사 링크도 https로 살려요(수집 실행 아님) */const s=(typeof value==='string')?value.trim():'';if(!s)return '';const u=new URL(s.startsWith('//')?'https:'+s:s);return ['http:','https:'].includes(u.protocol)?u.href:'';}catch(e){return '';}}

