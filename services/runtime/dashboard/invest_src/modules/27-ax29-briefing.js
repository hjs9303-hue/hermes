/* ===== 27-ax29-briefing.js — 오늘 시장 한줄 브리핑 (261217-AX29) =====
   변화 큰 지표 5개를 골라 한 문장으로 만든다. 매매 판단 표현은 넣지 않고,
   숫자는 출처·기준일과 함께, 없는 값은 미확인으로 둔다. */
(function () { /* 261220-2012A: 모양 깨져도 타이머가 죽지 않게 */
  if (typeof window === "undefined" || !window || typeof window !== "object") return;
  if (window.__ax29BriefingLoaded) return;
  window.__ax29BriefingLoaded = true;
  var BLOCKED = ["사라", "팔라", "목표가", "매수 추천", "매도 추천"];
  function num(v) { if (typeof v === 'number') return Number.isFinite(v) ? v : null; if (typeof v !== 'string') return null; var s = v.trim(); return /^-?\d+(\.\d+)?$/.test(s) ? Number(s) : null; } /* 261221-1455A 빈값·참거짓·배열·16진 지표가 0·1·엉뚱한 값으로 보임 방지, 매매판단 아님 */
  function items(macro) {
    var risk = (macro && macro.risk && macro.risk.items) || {};
    var fx = (macro && macro.fx && macro.fx.live) || {};
    var kospi = (macro && macro.kr_market && macro.kr_market.items && macro.kr_market.items.kospi) || {};
    var raw = [
      { label: "S&P 500", value: num((risk.sp500 || {}).value), change: num((risk.sp500 || {}).change_pct), date: (risk.sp500 || {}).date, unit: "" },
      { label: "나스닥", value: num((risk.nasdaq || {}).value), change: num((risk.nasdaq || {}).change_pct), date: (risk.nasdaq || {}).date, unit: "" },
      { label: "코스피", value: num(kospi.value), change: num(kospi.change_pct), date: kospi.date, unit: "" },
      { label: "환율 USD/KRW", value: num(fx.rate), change: num(fx.change_pct), date: fx.date, unit: "원" },
      { label: "VIX", value: num((risk.vix || {}).value), change: num((risk.vix || {}).change_pct), date: (risk.vix || {}).date, unit: "" },
      { label: "공포탐욕", value: num((risk.fear_greed || {}).value), change: num((risk.fear_greed || {}).change_pct), date: (risk.fear_greed || {}).date, unit: "" }
    ];
    return raw.filter(function (x) { return x.value !== null; });
  }
  function make(macro) {
    var list = items(macro).sort(function (a, b) {
      return Math.abs(b.change || 0) - Math.abs(a.change || 0);
    }).slice(0, 5);
    if (!list.length) return "오늘 시장 한줄: 지표 자료가 없어 미확인입니다.";
    var parts = list.map(function (x) {
      var chg = x.change === null ? "변화 미확인" : ((x.change > 0 ? "+" : "") + x.change.toFixed(2) + "%");
      return x.label + " " + x.value.toLocaleString("en-US", { maximumFractionDigits: 2 }) + x.unit + " (" + chg + ", " + (x.date || "기준일 미확인") + ")";
    });
    var sentence = "오늘 시장 한줄: " + parts.join(" · ") + ". 출처 Yahoo Finance·Alternative.me·Frankfurter(ECB), 매매 판단이 아닌 참고용입니다.";
    for (var i = 0; i < BLOCKED.length; i++) {
      if (sentence.indexOf(BLOCKED[i]) >= 0) return "오늘 시장 한줄: 검수에서 막힌 표현이 있어 표시하지 않습니다.";
    }
    return sentence;
  }

  // 261220-APP2: 아침 30초 1장 브리핑 3단 JSON 스키마 (결론→이유→상세)
  // 금액 소수2자리·비율 소수4자리 문자열, 결측은 0으로 바꾸지 않고 null+MISSING.
  function dec(v, places, zeroMissing) {
    if (v === null || v === undefined || v === "" || typeof v === "boolean") return null; /* 261221-1554A 16진·지수·배열·공백 숫자값이 엉뚱하게 보임 방지, 투자 판단 아님 */
    if (typeof v === "string" && !/^-?\d+(\.\d+)?$/.test(v.trim())) return null;
    if (typeof v !== "number" && typeof v !== "string") return null;
    var n = Number(v);
    if (!Number.isFinite(n)) return null;
    if (zeroMissing && n === 0) return null;
    return n.toFixed(places);
  }
  function field(v, places, zeroMissing) {
    var s = dec(v, places, zeroMissing);
    return s === null ? { value: null, status: "MISSING" } : { value: s, status: "OK" };
  }
  function schema(macro, extra) {
    extra = (extra && typeof extra === "object") ? extra : {};
    var fx = (macro && macro.fx && macro.fx.live) || {};
    var rate = field(fx.rate, 2, true);
    var reasons = [];
    if (rate.status === "MISSING") reasons.push({ code: "MISSING_ZERO_GUARD", severity: "WARN", summary: "환율 결측이라 0으로 계산하지 않고 미확인으로 둬요." });
    var news = Array.isArray(extra.news) ? extra.news.slice(0, 3).map(function (x) {
      x = (x && typeof x === "object") ? x : {};
      return { topic: String(x.topic || "미확인"), fact_summary: String(x.fact_summary || "미확인"), verification_status: String(x.verification_status || "원문 대조 필요") };
    }) : [];
    return {
      schema_version: "1.0.0", mode: "READ_ONLY_CALC_ALERT", order_execution_enabled: false,
      freshness_status: rate.status === "OK" ? "OK" : "PARTIAL",
      tier1_conclusion: { headline: make(macro), read_time_target_sec: 30, active_alert_count: reasons.length, data_integrity: rate.status === "OK" ? "OK" : "PARTIAL_OK" },
      tier2_reasons: reasons,
      tier3_details: {
        fx: { pair: "USD/KRW", rate: rate.value, daily_change_ratio: field(fx.change_pct == null ? null : Number(fx.change_pct) / 100, 4, false).value, source: fx.date ? "기준일 " + fx.date : "미확인", status: rate.status },
        calculators: {
          infinite_buy_mumae: { cycle_progress_ratio: field((extra.mumae || {}).cycle_progress_ratio, 4, false).value, avg_cost_usd: field((extra.mumae || {}).avg_cost_usd, 2, true).value, status: (extra.mumae && dec(extra.mumae.avg_cost_usd, 2, true) !== null) ? "OK" : "MISSING" },
          value_rebalancing_vr: { target_v_usd: field((extra.vr || {}).target_v_usd, 2, true).value, pool_usd: field((extra.vr || {}).pool_usd, 2, true).value, band_status: String((extra.vr || {}).band_status || "MISSING") },
          dividend: { estimated_annual_div_usd: field((extra.dividend || {}).estimated_annual_div_usd, 2, true).value, yield_on_cost_ratio: field((extra.dividend || {}).yield_on_cost_ratio, 4, false).value, next_ex_date: String((extra.dividend || {}).next_ex_date || "미확인") }
        },
        telegram_news_signals: news,
        outcome_tracking_refs: { horizons_days: [3, 7, 30], tracker_module: "decision_outcome_tracker.py", last_logged_at: "미확인" }
      }
    };
  }
  window.AX29Briefing = { make: make, items: items, schema: schema };
  function _ax29Note(card, txt) { try { var n = (card && typeof card.querySelector === "function") ? card.querySelector(".note") : null; if (n) n.textContent = txt; } catch (e) {} }
  function paint() { /* 261220-2012A */
    try {
      if (typeof document === "undefined" || !document || typeof document.getElementById !== "function" || typeof document.querySelectorAll !== "function" || typeof document.createElement !== "function") return;
      if (document.getElementById("ax29-briefing")) return;
      var heads = document.querySelectorAll("h2");
      if (!heads || typeof heads.length !== "number") return;
      var anchor = null;
      for (var i = 0; i < heads.length; i++) {
        var h = heads[i];
        if (h && /시장 요약/.test(h.textContent || "") && typeof h.closest === "function") { try { anchor = h.closest(".card"); } catch (e) { anchor = null; } break; }
      }
      if (!anchor || !anchor.parentNode || typeof anchor.parentNode.insertBefore !== "function") return;
      var card = document.createElement("div");
      if (!card || typeof card !== "object") return;
      card.className = "card"; card.id = "ax29-briefing";
      card.innerHTML = "<h2>오늘 시장 한줄</h2><div class=\"note\">지표를 읽는 중이에요.</div>";
      anchor.parentNode.insertBefore(card, anchor.nextSibling);
      if (typeof fetch !== "function") { _ax29Note(card, "오늘 시장 한줄: 지표 자료를 못 불러와 미확인입니다."); return; }
      var _p = fetch("/api/investment/macro", { cache: "no-store" });
      if (!_p || typeof _p.then !== "function") { _ax29Note(card, "오늘 시장 한줄: 지표 자료를 못 불러와 미확인입니다."); return; }
      _p.then(function (r) { return r.json(); })
        .then(function (d) { _ax29Note(card, make(d)); })
        .catch(function () { _ax29Note(card, "오늘 시장 한줄: 지표 자료를 못 불러와 미확인입니다."); });
    } catch (e) {}
  }
  var timer = (typeof setInterval === "function") ? setInterval(function () { paint(); try { if (typeof document !== "undefined" && document && typeof document.getElementById === "function" && document.getElementById("ax29-briefing")) clearInterval(timer); } catch (e) {} }, 1500) : null;
  if (typeof setTimeout === "function") setTimeout(function () { if (timer !== null && typeof clearInterval === "function") clearInterval(timer); }, 60000);
})();
