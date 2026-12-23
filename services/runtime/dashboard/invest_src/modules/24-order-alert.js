/* ===== 24-order-alert.js — 장 시작 전 오늘 주문 카드 한줄 요약 · 하루 1회 알림 (261217-IB17) ===== */

let _orderAlertCache = {
  loaded: false,
  busy: false,
  items: [],
  has_active: false,
  warnings: [],
  message: "",
  reason: "",
  status: { sent_today: false, last_sent_at: "", blocked_today: 0 },
  lastActionMsg: ""
};

function _oaCycles() {
  if (typeof ensureCyclesInitialized === "function") ensureCyclesInitialized();
  const list = Array.isArray(INV.S.cycles) ? INV.S.cycles : [];
  return list.filter((c) => c && ((typeof c.status==="string"&&c.status.trim())?c.status.trim():"진행중") === "진행중"); /* 261221-0014A 공백 상태값도 진행중으로, 알림 발송 아님 */
}

function buildLocalOrderSummary(cycles, calcRes) {
  const active = (cycles || []).filter((c) => c && ((typeof c.status==="string"&&c.status.trim())?c.status.trim():"진행중") === "진행중");
  if (!active.length) {
    return { has_active: false, items: [], warnings: [], reason: "진행 중인 사이클이 없어 알림을 보내지 않아요." };
  }
  const items = active.map((c) => {
    const ver = String(c.ver || "V4.0").trim().toUpperCase() || "V4.0";
    const ticker = String(c.ticker || "TQQQ").trim().toUpperCase() || "TQQQ";
    const split = Math.max(1, Math.round(N(c.split, ver === "V3.0" ? 20 : 40)));
    const seed = N(c.seed, 4000);
    const oneBuy = seed / split;
    const tVal = ((typeof c.tOverride === "number" && Number.isFinite(c.tOverride)) || (typeof c.tOverride === "string" && /^-?\d+(\.\d+)?$/.test(c.tOverride.trim()))) /* 261221-1549A 16진·지수 회차값이 소진으로 보임 방지, 알림 발송 아님 */
      ? N(c.tOverride, 0)
      : (oneBuy > 0 ? Math.round((N(c.invested, 0) / oneBuy) * 100) / 100 : 0);

    const matchedCalc = (calcRes && calcRes.ok && String(calcRes.ticker || "").trim().toUpperCase() === ticker && String(calcRes.ver || "").trim().toUpperCase() === ver) ? calcRes : null;
    const phase = matchedCalc ? String(matchedCalc.phase || "").trim() : (tVal >= split ? "사이클 소진" : (ver === "V4.0" && tVal > split - 1 ? "리버스모드" : (tVal < split / 2 ? "전반전" : "후반전")));
    const isExhausted = phase === "사이클 소진" || tVal >= split;
    const isReverse = phase === "리버스모드" || Boolean(matchedCalc && matchedCalc.reverse && matchedCalc.reverse.active);
    const isQuarter = phase === "쿼터모드" || phase === "쿼터손절";

    let warn_code = "NORMAL";
    let warn_tag = "";
    if (isExhausted) { warn_code = "EXHAUSTED"; warn_tag = "소진 경고"; }
    else if (isReverse) { warn_code = "REVERSE"; warn_tag = "리버스 경고"; }
    else if (isQuarter) { warn_code = "QUARTER"; warn_tag = "쿼터 경고"; }

    let detail = "단가 입력 필요";
    if (matchedCalc) {
      const bo = (matchedCalc.buy_orders || [])[0];
      const so = (matchedCalc.sell_orders || []).slice(-1)[0];
      const parts = [];
      if (bo && bo.price > 0) parts.push("매수 " + usdPrice(bo.price) + (bo.qty > 0 ? "×" + bo.qty + "주" : ""));
      else if (isReverse && matchedCalc.reverse && matchedCalc.reverse.star_level > 0) parts.push("5일평균 별지점 " + usdPrice(matchedCalc.reverse.star_level));
      else if (isExhausted) parts.push("분할 한도 도달(연장·정산 확인)");
      if (so && so.price > 0) parts.push("매도 " + usdPrice(so.price) + (so.qty > 0 ? "×" + so.qty + "주" : ""));
      if (parts.length) detail = parts.join(" / ");
    } else if (isExhausted) {
      detail = "분할 한도 도달(연장·정산 확인)";
    } else if (N(c.price, 0) > 0 || N(c.avgOverride, 0) > 0) {
      const ref = N(c.avgOverride, 0) > 0 ? N(c.avgOverride, 0) : N(c.price, 0);
      detail = "기준가 " + usdPrice(ref);
    }

    const prefix = warn_tag ? "⚠️ " + warn_tag + ": " : "";
    return {
      id: c.id || "",
      ticker,
      ver,
      T: tVal,
      split,
      phase,
      warn_code,
      warn_tag,
      line: `${prefix}${ticker} (${ver} · ${tVal}/${split}회) · ${detail}`
    };
  });

  return {
    has_active: true,
    items,
    warnings: items.filter((x) => x.warn_code !== "NORMAL").map((x) => x.warn_tag),
    reason: ""
  };
}

function orderAlertInnerHtml(calcRes) {
  const active = _oaCycles();
  const data = _orderAlertCache.loaded ? _orderAlertCache : buildLocalOrderSummary(active, calcRes);
  const st = _orderAlertCache.status || {};
  const sentToday = Boolean(st.sent_today);
  const statusTag = sentToday
    ? `<span class="tag ok">오늘 발송됨</span>`
    : `<span class="tag">하루 1회</span>`;

  let body = "";
  if (!data.has_active || !data.items.length) {
    body = `<div class="empty">진행 중인 사이클이 없어 알림을 보내지 않아요.</div>`;
  } else {
    body = data.items.map((it) => {
      const pillCls = it.warn_code === "NORMAL" ? "b" : "s";
      const badge = it.warn_tag ? `<span class="pill ${pillCls}" style="margin-right:6px">${esc(it.warn_tag)}</span>` : "";
      return `<div style="padding:7px 0;border-bottom:1px solid var(--line);font-size:12.5px;line-height:1.5">${badge}${esc(it.line)}</div>`;
    }).join("");
  }

  const actionNote = _orderAlertCache.lastActionMsg
    ? `<div class="warn" id="orderAlertMsg" style="margin-top:9px;margin-bottom:0">${esc(_orderAlertCache.lastActionMsg)}</div>`
    : (sentToday && st.last_sent_at
      ? `<div class="note" id="orderAlertMsg">오늘(${esc(st.last_sent_at.slice(11, 16))}) 이미 발송했어요. 같은 날 다시 눌러도 중복 차단됩니다.</div>`
      : `<div class="note" id="orderAlertMsg">진행 중인 사이클만 하루 1회 요약해 보내요. 매수·매도 추천이나 자동주문은 하지 않아요.</div>`);

  return `
  <h2>오늘 주문 카드 알림 ${statusTag}</h2>
  ${body}
  <div class="row" style="margin-top:10px">
    <button class="btn sm" data-act="sendOrderAlert" ${(!data.has_active || _orderAlertCache.busy) ? "disabled" : ""}>${_orderAlertCache.busy ? "처리 중…" : "오늘 요약 알림 보내기"}</button>
    <button class="btn sm ghost" data-act="refreshOrderAlert" ${_orderAlertCache.busy ? "disabled" : ""}>미리보기 새로고침</button>
  </div>
  ${actionNote}`;
}

function orderAlertCardHtml(calcRes) {
  return `<div class="card" id="orderAlertBox">${orderAlertInnerHtml(calcRes)}</div>`;
}

function _repaintOrderAlertBox() {
  const box = el("orderAlertBox");
  if (!box) return;
  box.innerHTML = orderAlertInnerHtml();
  if (typeof bindActions === "function") bindActions(box);
  else {
    box.querySelectorAll("[data-act]").forEach((b) => {
      b.onclick = () => {
        const _a=(b&&b.dataset&&typeof b.dataset.act==="string")?b.dataset.act:""; const k=_a.split(":")[0]; /* 261221-1807B 없는·상속 버튼값은 무시, 알림 발송 아님 */
        if (typeof ACT!=="undefined"&&ACT&&Object.prototype.hasOwnProperty.call(ACT,k)&&typeof ACT[k]==="function") ACT[k](b);
      };
    });
  }
}

async function _callOrderAlertApi(send) {
  if (_orderAlertCache.busy) return null;
  _orderAlertCache.busy = true;
  _repaintOrderAlertBox();
  try {
    if (typeof ensureCyclesInitialized === "function") ensureCyclesInitialized();
    const qs = new URLSearchParams({
      send: send ? "1" : "0",
      cycles: JSON.stringify(INV.S.cycles || [])
    });
    const r = await fetch("/api/investment/order-alert?" + qs.toString(), {
      headers: { "Accept": "application/json" }
    });
    const res = await r.json().catch(() => ({ ok: false, error: "응답 파싱 실패" }));
    if (res && res.ok) {
      _orderAlertCache.loaded = true;
      _orderAlertCache.items = res.items || [];
      _orderAlertCache.has_active = Boolean(res.has_active);
      _orderAlertCache.warnings = res.warnings || [];
      _orderAlertCache.message = res.message || "";
      _orderAlertCache.reason = res.reason || "";
      _orderAlertCache.status = res.status || _orderAlertCache.status;
      if (send) {
        if (res.sent) {
          _orderAlertCache.lastActionMsg = "오늘 주문 카드 알림을 1건 발송했어요.";
          toast("주문 카드 알림을 보냈어요");
        } else if (res.blocked) {
          _orderAlertCache.lastActionMsg = res.reason || "오늘 이미 발송해 반복 알림을 차단했어요.";
          toast("오늘 이미 보냈어요 (반복 차단)");
        } else {
          _orderAlertCache.lastActionMsg = res.reason || "발송할 진행 중 사이클이 없어요.";
        }
      }
    } else if (send) {
      _orderAlertCache.lastActionMsg = (res && (res.reason || res.error)) || "알림을 보내지 못했어요.";
      toast(_orderAlertCache.lastActionMsg);
    }
    return res;
  } catch (e) {
    if (send) {
      _orderAlertCache.lastActionMsg = "연결 오류: " + String(e && e.message || e).slice(0, 80);
    }
    return null;
  } finally {
    _orderAlertCache.busy = false;
    _repaintOrderAlertBox();
  }
}

Object.assign(ACT, {
  sendOrderAlert: () => _callOrderAlertApi(true),
  refreshOrderAlert: () => _callOrderAlertApi(false)
});
