/* BTC Pulse Analytics — application wiring: tabs, header, KPI strip, and the five panels. */
(function (global) {
  'use strict';

  var BP = global.BP;
  var $ = BP.$, $$ = BP.$$, esc = BP.esc, fmt = BP.fmt;

  var TABS = ['market', 'sentiment', 'quant', 'guardrails', 'sql'];

  var state = {
    tab: 'market',
    loaded: {},            // tab → true once rendered with fresh data
    overview: null,
    market: { interval: '4h', fibMode: 'auto', lookback: 100, fibStart: null, fibEnd: null, lastAutoFib: null, data: null, req: 0 },
    ind: { ema: true, fib: true, volume: true, macd: true, rsi: true },
    senti: { channel: 'all', topic: 'all', sentiment: 'all', q: '', optionsReady: false, req: 0 },
    guard: { baseline: null, defaults: null, current: null, mode: 'balanced', appliedMode: 'balanced', req: 0 },
    sql: { queries: [], activeId: null, result: null }
  };

  /* ================================================================ helpers */
  function setSeg(group, value) {
    $$('button[role="radio"]', group).forEach(function (b) {
      var on = b.getAttribute('data-value') === String(value);
      b.setAttribute('aria-checked', on ? 'true' : 'false');
      b.tabIndex = on ? 0 : -1;
    });
  }

  function bindSeg(group, onChange) {
    group.addEventListener('click', function (e) {
      var b = e.target.closest('button[role="radio"]');
      if (!b || !group.contains(b)) return;
      var v = b.getAttribute('data-value');
      if (b.getAttribute('aria-checked') === 'true') return;
      setSeg(group, v);
      onChange(v);
    });
    group.addEventListener('keydown', function (e) {
      if (['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].indexOf(e.key) < 0) return;
      var btns = $$('button[role="radio"]', group);
      var i = btns.indexOf(document.activeElement);
      if (i < 0) return;
      e.preventDefault();
      var j = (i + (e.key === 'ArrowLeft' || e.key === 'ArrowUp' ? -1 : 1) + btns.length) % btns.length;
      btns[j].focus();
      btns[j].click();
    });
  }

  function emptyState(msg) { return '<div class="empty-state">' + esc(msg) + '</div>'; }

  function errorBlock(err, title) {
    return '<div class="sql-error"><strong>✕ ' + esc(title || '資料載入失敗') + '</strong><p>' + esc(err && err.message ? err.message : String(err)) + '</p></div>';
  }

  function showInlineError(el, msg) {
    if (!el) return;
    if (msg) { el.textContent = msg; el.hidden = false; }
    else { el.textContent = ''; el.hidden = true; }
  }

  function num(v) { return v === null || v === undefined || v === '' ? null : Number(v); }

  /** SQLite booleans arrive as 0/1; JSON booleans as true/false. */
  function truthy(v) { return v === true || v === 1 || v === '1' || v === 'true'; }

  /** "p = 0.034" / "p < 0.001" with an optional label (e.g. p_adj). */
  function pText(p, label) {
    var k = label || 'p';
    var v = num(p);
    if (!BP.isNum(v)) return k + ' = —';
    return v < 0.001 ? k + ' < 0.001' : k + ' = ' + fmt.num(v, 3);
  }

  /** Signed percentage-point gap chip, e.g. "+11.6 pp". Positive = 外媒＋社群 heavier. */
  function gapChip(pp, title) {
    var v = num(pp);
    if (!BP.isNum(v)) return '';
    var cls = Math.abs(v) < 0.05 ? 'gap-zero' : (v > 0 ? 'gap-pos' : 'gap-neg');
    return '<span class="gap-chip ' + cls + '" title="' + esc(title || '群組內佔比差（外媒＋社群 − 台媒）') + '">' +
      (v > 0 ? '+' : (v < 0 ? '−' : '±')) + fmt.num(Math.abs(v), 1) + ' pp</span>';
  }

  /** "近 7 日滾動視窗：YYYY-MM-DD ~ YYYY-MM-DD・n = XX 篇" */
  function windowText(w) {
    if (!w || !w.start_date) return '';
    return '近 ' + (w.window_days || 7) + ' 日滾動視窗：' + w.start_date + ' ~ ' + (w.end_date || '—') +
      '・n = ' + fmt.num(w.window_posts, 0) + ' 篇';
  }

  function renderWindowBadge(el, w, extraTitle) {
    if (!el) return;
    var txt = windowText(w);
    if (!txt) { el.hidden = true; el.textContent = ''; return; }
    el.innerHTML = '<i aria-hidden="true"></i>' + esc(txt);
    el.title = '統計僅採最新文章日往回 ' + (w.window_days || 7) + ' 日的樣本' + (extraTitle ? '；' + extraTitle : '');
    el.hidden = false;
  }

  function fmtDuration(sec) {
    sec = Math.max(0, Math.ceil(Number(sec) || 0));
    var m = Math.floor(sec / 60), s = sec % 60;
    return m ? m + ' 分 ' + (s < 10 ? '0' : '') + s + ' 秒' : s + ' 秒';
  }

  function sentiColor(v) {
    v = Number(v);
    if (!BP.isNum(v)) return 'var(--flat)';
    return v > 0.05 ? 'var(--up)' : (v < -0.05 ? 'var(--down)' : 'var(--flat)');
  }

  function sentiValue(v) {
    return '<span class="senti-val ' + BP.trendClass(Math.abs(Number(v)) <= 0.05 ? 0 : v) + '">' + fmt.signed(v, 2) + '</span>';
  }

  function channelShort(group) {
    for (var i = 0; i < BP.CHANNELS.length; i++) if (BP.CHANNELS[i].key === group) return BP.CHANNELS[i].short;
    return group || '—';
  }

  /* ================================================================ tabs */
  function activateTab(name, opts) {
    if (TABS.indexOf(name) < 0) name = 'market';
    opts = opts || {};
    state.tab = name;
    TABS.forEach(function (t) {
      var tab = $('#tab-' + t), panel = $('#panel-' + t);
      var on = t === name;
      tab.setAttribute('aria-selected', on ? 'true' : 'false');
      tab.tabIndex = on ? 0 : -1;
      panel.hidden = !on;
    });
    if (!opts.noHash) {
      try { history.replaceState(null, '', '#' + name); } catch (e) { /* ignore */ }
    }
    if (opts.focus) $('#tab-' + name).focus();
    BP.tip.hide();
    ensureTabLoaded(name);
  }

  function ensureTabLoaded(name, force) {
    if (state.loaded[name] && !force) return Promise.resolve();
    var p;
    switch (name) {
      case 'market': p = loadMarket(); break;
      case 'sentiment': p = loadSentiment(true); break;
      case 'quant': p = loadAnalytics(); break;
      case 'guardrails': p = loadGuardrails(); break;
      case 'sql': p = loadSqlQueries(); break;
      default: p = Promise.resolve();
    }
    return p;
  }

  function initTabs() {
    var list = $('.tabs');
    list.addEventListener('click', function (e) {
      var b = e.target.closest('.tab');
      if (b) activateTab(b.getAttribute('data-tab'));
    });
    list.addEventListener('keydown', function (e) {
      var i = TABS.indexOf(state.tab);
      if (e.key === 'ArrowRight') i = (i + 1) % TABS.length;
      else if (e.key === 'ArrowLeft') i = (i - 1 + TABS.length) % TABS.length;
      else if (e.key === 'Home') i = 0;
      else if (e.key === 'End') i = TABS.length - 1;
      else return;
      e.preventDefault();
      activateTab(TABS[i], { focus: true });
    });
    global.addEventListener('hashchange', function () {
      var h = location.hash.replace('#', '');
      if (TABS.indexOf(h) >= 0 && h !== state.tab) activateTab(h, { noHash: true });
    });
  }

  /* ================================================================ header: theme + scrape status */
  function initTheme() {
    $('#btn-theme').addEventListener('click', function () {
      BP.setTheme(BP.getTheme() === 'dark' ? 'light' : 'dark');
    });
  }

  var RUN_STATUS = {
    success: { label: '已同步', badge: 'badge-good' },
    partial: { label: '部分成功', badge: 'badge-warn' },
    failed: { label: '爬取失敗', badge: 'badge-crit' },
    running: { label: '爬取中', badge: 'badge-accent' }
  };

  function renderScrapeStatus(run, runningOverride) {
    var dot = $('#scrape-status .status-dot');
    var timeEl = $('#scrape-time');
    var badge = $('#scrape-badge');
    if (runningOverride) {
      dot.setAttribute('data-state', 'running');
      timeEl.textContent = '正在爬取各資料來源…';
      badge.className = 'badge badge-accent';
      badge.textContent = '爬取中';
      return;
    }
    if (!run) {
      dot.setAttribute('data-state', 'idle');
      timeEl.textContent = '尚無爬蟲紀錄';
      badge.className = 'badge';
      badge.textContent = '未同步';
      return;
    }
    var st = RUN_STATUS[run.status] || { label: run.status || '—', badge: '' };
    dot.setAttribute('data-state', run.status || 'idle');
    var when = run.finished_at || run.started_at;
    timeEl.textContent = when ? (BP.fmtTime(when) + '（' + BP.relTime(when) + '）') : '—';
    timeEl.title = '最後更新（台北時間）：' + BP.fmtTime(when);
    var extra = '';
    if (run.summary_json) {
      try {
        var s = typeof run.summary_json === 'string' ? JSON.parse(run.summary_json) : run.summary_json;
        if (s && BP.isNum(Number(s.sources_ok)) && BP.isNum(Number(s.sources_total))) extra = ' ' + s.sources_ok + '/' + s.sources_total;
      } catch (e) { /* ignore */ }
    }
    badge.className = 'badge ' + st.badge;
    badge.textContent = st.label + extra;
  }

  var REFRESH_LABEL = '即時爬取最新資料';
  var cooldownTimer = null;

  /** Keep the refresh button disabled with a live countdown after an HTTP 429. */
  function startRefreshCooldown(btn, label, seconds) {
    var until = Date.now() + Math.max(1, Math.ceil(seconds)) * 1000;
    clearInterval(cooldownTimer);
    btn.disabled = true;
    btn.title = '同步冷卻中，倒數結束後即可再次爬取';
    var tick = function () {
      var left = Math.ceil((until - Date.now()) / 1000);
      if (left <= 0) {
        clearInterval(cooldownTimer);
        cooldownTimer = null;
        btn.disabled = false;
        btn.removeAttribute('title');
        label.textContent = REFRESH_LABEL;
        return;
      }
      label.textContent = '冷卻中 ' + fmtDuration(left);
    };
    tick();
    cooldownTimer = setInterval(tick, 1000);
  }

  function initRefresh() {
    var btn = $('#btn-refresh');
    var label = $('.btn-label', btn);
    btn.addEventListener('click', function () {
      if (btn.getAttribute('aria-busy') === 'true' || cooldownTimer) return;
      btn.setAttribute('aria-busy', 'true');
      btn.disabled = true;
      label.textContent = '爬取中…';
      renderScrapeStatus(null, true);
      var pending = BP.toast('正在抓取 Binance 行情、Fear & Greed、資金費率與各媒體 RSS，約需數十秒…', { title: '即時爬取已啟動', type: 'info', timeout: 0 });
      var cooldown = 0;

      BP.api('/api/scrape/refresh', { method: 'POST' }).then(function (res) {
        pending.close();
        res = res || {};
        var partial = res.status === 'partial';
        var filtered = Number(res.filtered_out_total) || 0;
        var msg = '成功來源 ' + res.sources_ok + ' / ' + res.sources_total +
          (filtered > 0 ? '｜已自動濾除 ' + fmt.num(filtered, 0) + ' 篇非加密雜訊' : '') +
          (res.errors && res.errors.length ? '｜部分錯誤：' + res.errors.slice(0, 2).join('；') : '');
        BP.toast(msg, { title: partial ? '爬取部分完成' : '爬取完成，資料已更新', type: partial ? 'warning' : 'success', timeout: 7000 });
        return reloadAll();
      }).catch(function (err) {
        pending.close();
        var p = (err && err.payload) || {};
        if (err && err.status === 429) {
          cooldown = Number(p.retry_after_seconds) || 60;
          BP.toast('為保護資料來源 API，兩次同步之間需間隔一段時間。請於 ' + fmtDuration(cooldown) + '後再試，目前顯示的仍是最近一次同步的資料。',
            { title: '同步冷卻中', type: 'warning', timeout: 6500 });
        } else if (err && err.status === 409) {
          BP.toast('另一個同步作業正在執行中（可能由其他分頁或排程觸發），請稍候片刻再重新整理即可看到最新資料。',
            { title: '爬蟲忙碌中', type: 'info', timeout: 6500 });
        } else {
          var detail = BP.isNum(Number(p.sources_ok)) && p.sources_total !== undefined ? '成功來源 ' + p.sources_ok + ' / ' + p.sources_total + '。' : '';
          BP.toast(detail + ((err && err.message) || '未知錯誤'), { title: '爬取失敗', type: 'error', timeout: 9000 });
        }
        return loadOverview();
      }).then(function () {
        btn.removeAttribute('aria-busy');
        if (cooldown > 0) { startRefreshCooldown(btn, label, cooldown); return; }
        btn.disabled = false;
        label.textContent = REFRESH_LABEL;
      });
    });
  }

  function reloadAll() {
    state.loaded = {};
    state.senti.optionsReady = false;
    return loadOverview().then(function () { return ensureTabLoaded(state.tab, true); });
  }

  /* ================================================================ overview + KPI strip */
  function loadOverview() {
    return BP.api('/api/overview').then(function (ov) {
      state.overview = ov;
      renderScrapeStatus(ov.latest_scrape_run);
      renderKpis(ov);
      if (!state.guard.baseline && ov.guardrails) {
        state.guard.baseline = ov.guardrails;
        state.guard.defaults = Object.assign({}, ov.guardrails.thresholds || {});
      }
    }).catch(function (err) {
      renderScrapeStatus(null);
      $('#scrape-time').textContent = '後端連線失敗';
      var grid = $('#kpi-grid');
      grid.setAttribute('aria-busy', 'false');
      grid.innerHTML = '<div style="grid-column:1/-1">' + errorBlock(err, '總覽資料載入失敗') + '</div>';
      BP.toast(err.message, { title: '無法載入總覽', type: 'error' });
    });
  }

  function meter(value, lo, hi, marks, color) {
    var v = num(value);
    var pos = BP.isNum(v) ? BP.clamp((v - lo) / (hi - lo) * 100, 0, 100) : null;
    var html = '<div class="meter" aria-hidden="true">';
    (marks || []).forEach(function (m) { html += '<span class="meter-mark" style="left:' + ((m - lo) / (hi - lo) * 100) + '%"></span>'; });
    if (pos !== null) {
      html += '<span class="meter-fill" style="width:' + pos + '%;background:' + BP.alpha(color, 0.45) + '"></span>';
      html += '<span class="meter-pin" style="left:' + pos + '%;background:' + color + '"></span>';
    }
    html += '</div><div class="meter-scale"><span>' + lo + '</span>' +
      (marks || []).map(function (m) { return '<span>' + m + '</span>'; }).join('') + '<span>' + hi + '</span></div>';
    return html;
  }

  function renderKpis(ov) {
    var t = BP.tokens();
    var ms = ov.market_summary || {};
    var m4 = ov.intraday_4h_summary || {};
    var fg = ov.fear_greed;
    var fr = ov.funding_rate;
    var media = ov.media_summary || {};
    var g = ov.guardrails || {};
    var cards = [];

    // 1. price
    cards.push('<div class="kpi"><div class="kpi-label">BTC 最新收盤價<span class="tag">USDT · 1d</span></div>' +
      '<div class="kpi-value num">' + fmt.price(ms.latest_close) + '</div>' +
      '<div class="kpi-delta ' + BP.trendClass(ms.bar_change_pct) + '">' + BP.arrow(ms.bar_change_pct) + fmt.pct(ms.bar_change_pct) + '<span class="txt-dim">　較前日</span></div>' +
      '<div class="kpi-foot">4h 收盤 <b>' + fmt.price(m4.latest_close) + '</b>（<span class="' + BP.trendClass(m4.bar_change_pct) + '">' + fmt.pct(m4.bar_change_pct) + '</span>）<br>' +
      BP.fmtDay(ms.latest_open_date) + '</div></div>');

    // 2. EMA200
    cards.push('<div class="kpi"><div class="kpi-label">200 EMA 趨勢<span class="tag">1d</span></div>' +
      '<div class="kpi-value num">' + fmt.price(ms.ema200) + '</div>' +
      '<div class="kpi-delta ' + BP.trendClass(ms.price_vs_ema200_pct) + '">乖離 ' + fmt.pct(ms.price_vs_ema200_pct) + '</div>' +
      '<div class="kpi-foot"><b>' + esc(ms.trend_regime || '—') + '</b></div></div>');

    // 3. RSI + MACD
    var rsi = num(ms.rsi14);
    var rsiColor = !BP.isNum(rsi) ? t.ink3 : rsi >= 70 ? t.up : rsi <= 30 ? t.down : t.rsi;
    cards.push('<div class="kpi"><div class="kpi-label">RSI(14) ／ MACD<span class="tag">1d</span></div>' +
      '<div class="kpi-value num">' + fmt.num(rsi, 1) + '<small>' + (!BP.isNum(rsi) ? '' : rsi >= 70 ? '超買' : rsi <= 30 ? '超賣' : '中性') + '</small></div>' +
      meter(rsi, 0, 100, [30, 70], rsiColor) +
      '<div class="kpi-foot">MACD <b class="' + BP.trendClass(ms.macd_hist) + '">' + esc(ms.macd_state || '—') + '</b>（柱 ' + fmt.signed(ms.macd_hist, 1) + '）</div></div>');

    // 4. Fear & Greed
    var fgv = fg ? num(fg.value) : null;
    var fgColor = !BP.isNum(fgv) ? t.ink3 : fgv >= 55 ? t.up : fgv <= 45 ? t.down : t.flat;
    cards.push('<div class="kpi"><div class="kpi-label">Fear &amp; Greed<span class="tag">' + (fg ? esc(BP.fmtDay(fg.record_date, 'md')) : '—') + '</span></div>' +
      '<div class="kpi-value num">' + (fg ? fmt.num(fgv, 0) : '—') + '<small>' + esc(fg ? fg.classification : '') + '</small></div>' +
      meter(fgv, 0, 100, [25, 75], fgColor) +
      '<div class="kpi-foot">25 以下極度恐慌・75 以上極度貪婪</div></div>');

    // 5. funding
    var frv = fr ? num(fr.funding_rate_pct) : null;
    cards.push('<div class="kpi"><div class="kpi-label">永續合約資金費率<span class="tag">% / 8h</span></div>' +
      '<div class="kpi-value num ' + BP.trendClass(frv) + '">' + (fr ? fmt.signed(frv, 4) + '<small>%</small>' : '—') + '</div>' +
      '<div class="kpi-delta txt-dim">' + (BP.isNum(frv) ? '年化約 ' + fmt.pct(frv * 3 * 365, 1) : '') + '</div>' +
      '<div class="kpi-foot">' + (BP.isNum(frv) ? (frv > 0 ? '多方支付空方，槓桿偏多' : frv < 0 ? '空方支付多方，槓桿偏空' : '多空平衡') : '尚無資料') +
      (fr && fr.mark_price ? '<br>標記價 <b>' + fmt.price(fr.mark_price) + '</b>' : '') + '</div></div>');

    // 6. media sentiment + guardrail quick status
    var total = Number(media.total_posts) || 0;
    var bull = Number(media.bullish_count) || 0, neu = Number(media.neutral_count) || 0, bear = Number(media.bearish_count) || 0;
    var sum = bull + neu + bear || 1;
    cards.push('<button type="button" class="kpi" id="kpi-guard" title="前往推播紅綠燈閘門">' +
      '<div class="kpi-label">全通路輿情均分' + (g.overall_status ? BP.lightPill(g.overall_status) : '') + '</div>' +
      '<div class="kpi-value num ' + BP.trendClass(Math.abs(Number(media.avg_sentiment)) <= 0.05 ? 0 : media.avg_sentiment) + '">' + fmt.signed(media.avg_sentiment, 2) + '<small>' + fmt.num(total, 0) + ' 篇</small></div>' +
      '<div class="stackbar" aria-hidden="true"><span class="s-up" style="flex:' + bull + '"></span><span class="s-flat" style="flex:' + neu + '"></span><span class="s-down" style="flex:' + bear + '"></span></div>' +
      '<div class="kpi-foot"><span class="txt-up">偏多 ' + Math.round(bull / sum * 100) + '%</span>・中性 ' + Math.round(neu / sum * 100) + '%・<span class="txt-down">偏空 ' + Math.round(bear / sum * 100) + '%</span>' +
      '<br><span class="go">推播閘門：' + esc(g.overall_label || '—') + ' →</span></div></button>');

    var grid = $('#kpi-grid');
    grid.innerHTML = cards.join('');
    grid.setAttribute('aria-busy', 'false');
    $('#kpi-guard').addEventListener('click', function () { activateTab('guardrails'); });
  }

  /* ================================================================ Panel 1: market */
  var kline = null;

  function initMarket() {
    kline = BP.kline($('#kline-host'), { legendEl: $('#kline-legend') });
    kline.setIndicators(state.ind);

    setSeg($('#seg-interval'), state.market.interval);
    setSeg($('#seg-fibmode'), state.market.fibMode);
    setSeg($('#seg-lookback'), state.market.lookback);

    bindSeg($('#seg-interval'), function (v) { state.market.interval = v; loadMarket(); });
    bindSeg($('#seg-lookback'), function (v) { state.market.lookback = Number(v); loadMarket(true); });
    bindSeg($('#seg-fibmode'), function (v) {
      state.market.fibMode = v;
      var manual = v === 'manual';
      $('#fib-auto').hidden = manual;
      $('#fib-manual').hidden = !manual;
      showInlineError($('#fib-error'), null);
      if (manual) {
        if (!$('#fib-start').value && !$('#fib-end').value) fillFibFromAuto();
        $('#fib-start').focus();
      } else {
        loadMarket(true);
      }
    });

    $('#fib-manual').addEventListener('submit', function (e) {
      e.preventDefault();
      var s = $('#fib-start').value.trim(), en = $('#fib-end').value.trim();
      state.market.fibStart = s;
      state.market.fibEnd = en;
      loadMarket(true, true);
    });
    $('#fib-fill').addEventListener('click', fillFibFromAuto);

    $('#ind-toggles').addEventListener('click', function (e) {
      var b = e.target.closest('.chip-toggle');
      if (!b) return;
      var key = b.getAttribute('data-ind');
      var on = b.getAttribute('aria-pressed') !== 'true';
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      state.ind[key] = on;
      var patch = {}; patch[key] = on;
      kline.setIndicators(patch);
    });

    $$('.chart-zoom [data-zoom]').forEach(function (b) {
      b.addEventListener('click', function () { kline.zoom(b.getAttribute('data-zoom')); });
    });
  }

  function fillFibFromAuto() {
    var f = state.market.lastAutoFib;
    if (!f) { showInlineError($('#fib-error'), '目前尚無自動斐波那契數值可帶入。'); return; }
    $('#fib-start').value = f.start_price;
    $('#fib-end').value = f.end_price;
    showInlineError($('#fib-error'), null);
  }

  function loadMarket(keepView, announce) {
    var m = state.market;
    var params = { interval: m.interval, fib_mode: m.fibMode, fib_lookback: m.lookback };
    if (m.fibMode === 'manual') { params.fib_start = m.fibStart || ''; params.fib_end = m.fibEnd || ''; }
    var req = ++m.req;
    if (kline) kline.setLoading(true);
    return BP.api('/api/market?' + BP.qs(params)).then(function (data) {
      if (req !== m.req) return;
      showInlineError($('#fib-error'), null);
      m.data = data;
      if (data.fibonacci && data.fibonacci.mode !== 'manual' && data.fibonacci.levels && data.fibonacci.levels.length) m.lastAutoFib = data.fibonacci;
      kline.setData(data, keepView);
      renderTechSummary(data);
      renderFibLadder(data);
      state.loaded.market = true;
      if (announce && m.fibMode === 'manual') BP.toast('已套用手動斐波那契：' + fmt.price(data.fibonacci.start_price) + ' → ' + fmt.price(data.fibonacci.end_price), { type: 'success', timeout: 3000 });
    }).catch(function (err) {
      if (req !== m.req) return;
      if (err.status === 400) {
        showInlineError($('#fib-error'), err.message);
      } else {
        showInlineError($('#fib-error'), null);
        if (!m.data) $('#kline-host').innerHTML = errorBlock(err, 'K 線資料載入失敗');
        BP.toast(err.message, { title: 'K 線資料載入失敗', type: 'error' });
      }
    }).then(function () {
      if (req === m.req && kline) kline.setLoading(false);
    });
  }

  function statRow(k, v, sub) {
    return '<div><dt>' + esc(k) + '</dt><dd>' + v + (sub ? '<small>' + sub + '</small>' : '') + '</dd></div>';
  }

  function renderTechSummary(data) {
    var s = data.summary || {};
    $('#tech-interval').textContent = (data.interval || state.market.interval) + '・' + BP.fmtTime(s.latest_open_time, 'mdhm');
    var rsi = num(s.rsi14);
    $('#tech-summary').innerHTML = [
      statRow('最新收盤', '<span class="num">' + fmt.price(s.latest_close) + '</span>', '<span class="' + BP.trendClass(s.bar_change_pct) + '">' + BP.arrow(s.bar_change_pct) + fmt.pct(s.bar_change_pct) + '</span>'),
      statRow('200 EMA', fmt.price(s.ema200), '乖離 <span class="' + BP.trendClass(s.price_vs_ema200_pct) + '">' + fmt.pct(s.price_vs_ema200_pct) + '</span>'),
      statRow('趨勢判定', esc(s.trend_regime || '—')),
      statRow('RSI(14)', fmt.num(rsi, 2), !BP.isNum(rsi) ? '' : rsi >= 70 ? '<span class="txt-up">超買區</span>' : rsi <= 30 ? '<span class="txt-down">超賣區</span>' : '中性區間'),
      statRow('MACD 動能', '<span class="' + BP.trendClass(s.macd_hist) + '">' + esc(s.macd_state || '—') + '</span>',
        'MACD ' + fmt.num(s.macd, 1) + '・Signal ' + fmt.num(s.macd_signal, 1)),
      statRow('14 期波動度', BP.isNum(num(s.volatility_14_pct)) ? fmt.num(s.volatility_14_pct, 2) + '%' : '—', '對數報酬標準差'),
      statRow('斐波那契位置', esc(s.fib_zone || '—'), '目前比例 ' + fmt.num(s.fib_current_ratio, 3))
    ].join('');
  }

  function renderFibLadder(data) {
    var f = data.fibonacci || {};
    var host = $('#fib-ladder');
    if (!f.levels || !f.levels.length) {
      host.innerHTML = emptyState(f.error || '尚無斐波那契資料');
      $('#fib-meta').textContent = '—';
      return;
    }
    $('#fib-meta').textContent = (f.mode === 'manual' ? '手動' : '自動・回看 ' + f.lookback + ' 根') + '・' + (f.direction === 'uptrend' ? '上升段' : '下降段');
    var close = data.summary ? num(data.summary.latest_close) : null;
    var levels = f.levels.slice().sort(function (a, b) { return b.price - a.price; });
    var rows = [], nowPlaced = !BP.isNum(close);
    var nowRow = '<div class="fib-now"><span class="ratio">' + fmt.num(f.current_ratio, 3) + '</span><span>目前價格</span><span class="price num">' + fmt.price(close) + '</span></div>';
    levels.forEach(function (lv) {
      if (!nowPlaced && close >= lv.price) { rows.push(nowRow); nowPlaced = true; }
      var golden = Math.abs(lv.ratio - 0.618) < 1e-6;
      rows.push('<div class="fib-row' + (golden ? ' is-golden' : '') + '"><span class="ratio">' + esc(lv.label || lv.ratio) + '</span>' +
        '<span class="bar" aria-hidden="true"><i style="width:' + BP.clamp(lv.ratio * 100, 2, 100) + '%"></i></span>' +
        '<span class="price num">' + fmt.price(lv.price) + '</span></div>');
    });
    if (!nowPlaced) rows.push(nowRow);
    host.innerHTML = '<div class="fib-ladder">' + rows.join('') + '</div>' +
      '<div class="fib-zone">目前位於 <b>' + esc(f.zone || '—') + '</b><br><span class="txt-dim">0 起點 ' + fmt.price(f.start_price) + '（' + BP.fmtTime(f.start_time, 'mdhm') +
      '）→ 1 終點 ' + fmt.price(f.end_price) + '（' + BP.fmtTime(f.end_time, 'mdhm') + '）</span></div>';
  }

  /* ================================================================ Panel 2: sentiment */
  function initSentiment() {
    setSeg($('#f-sentiment'), 'all');
    bindSeg($('#f-sentiment'), function (v) { state.senti.sentiment = v; loadSentiment(false); });
    $('#f-channel').addEventListener('change', function (e) { state.senti.channel = e.target.value; loadSentiment(false); });
    $('#f-topic').addEventListener('change', function (e) { state.senti.topic = e.target.value; loadSentiment(false); });
    var deb = BP.debounce(function () { loadSentiment(false); }, 320);
    $('#f-q').addEventListener('input', function (e) { state.senti.q = e.target.value.trim(); updateExportLink(); deb(); });
    renderChannelLegend();
    updateExportLink();
  }

  function filterParams() {
    var s = state.senti;
    return { channel: s.channel, topic: s.topic, sentiment: s.sentiment, q: s.q };
  }

  function updateExportLink() {
    $('#btn-export-posts').href = '/api/export/posts.csv?' + BP.qs(filterParams());
  }

  function renderChannelLegend() {
    $('#channel-legend').innerHTML = BP.CHANNELS.map(function (c) {
      return '<span><i style="background:var(' + c.token + ')"></i>' + esc(c.short) + '</span>';
    }).join('');
  }

  function loadSentiment(full) {
    var s = state.senti;
    var req = ++s.req;
    updateExportLink();
    $('#posts').classList.add('is-loading');
    var params = filterParams();
    params.limit = 80;
    return BP.api('/api/sentiment?' + BP.qs(params)).then(function (d) {
      if (req !== s.req) return;
      if (full || !state.loaded.sentiment) {
        renderWindowBadge($('#senti-window'), d.media_window,
          '資料庫累積共 ' + fmt.num(d.media_window && d.media_window.all_time_posts, 0) + ' 篇，跨通路對比與主題 SOV 只取視窗內樣本');
        renderWindowBadge($('#topic-window'), d.media_window);
        renderChannelComparison(d.channel_comparison || []);
        renderTopicSov(d.topic_sov || []);
        renderSentiCharts(d);
      }
      if (!s.optionsReady) populateFilterOptions(d);
      renderPosts(d.posts || [], d.filtered_count);
      state.loaded.sentiment = true;
    }).catch(function (err) {
      if (req !== s.req) return;
      $('#posts').innerHTML = errorBlock(err, '輿情資料載入失敗');
      BP.toast(err.message, { title: '輿情資料載入失敗', type: 'error' });
    }).then(function () { if (req === s.req) $('#posts').classList.remove('is-loading'); });
  }

  function populateFilterOptions(d) {
    var sel = $('#f-channel');
    var groups = {};
    (d.channel_comparison || []).forEach(function (r) {
      (groups[r.channel_group] = groups[r.channel_group] || []).push(r.source);
    });
    var html = '<option value="all">全部通路</option>';
    var order = BP.CHANNELS.map(function (c) { return c.key; });
    Object.keys(groups).forEach(function (g) { if (order.indexOf(g) < 0) order.push(g); });
    order.forEach(function (g) {
      if (!groups[g]) return;
      html += '<optgroup label="' + esc(g) + '"><option value="' + esc(g) + '">' + esc(g) + '（全部）</option>';
      groups[g].forEach(function (src) { html += '<option value="' + esc(src) + '">' + esc(src) + '</option>'; });
      html += '</optgroup>';
    });
    sel.innerHTML = html;
    sel.value = state.senti.channel;
    if (sel.value !== state.senti.channel) { sel.value = 'all'; state.senti.channel = 'all'; }

    var tsel = $('#f-topic');
    var th = '<option value="all">全部主題</option>';
    (d.topic_sov || []).forEach(function (t) { th += '<option value="' + esc(t.primary_topic) + '">' + esc(t.primary_topic) + '</option>'; });
    tsel.innerHTML = th;
    tsel.value = state.senti.topic;
    if (tsel.value !== state.senti.topic) { tsel.value = 'all'; state.senti.topic = 'all'; }
    state.senti.optionsReady = true;
  }

  function renderChannelComparison(rows) {
    var tiles = $('#group-tiles'), table = $('#channel-table');
    if (!rows.length) {
      tiles.innerHTML = '';
      table.innerHTML = '<tbody><tr><td>' + emptyState('尚無媒體資料，請先執行即時爬取。') + '</td></tr></tbody>';
      return;
    }
    var agg = {};
    rows.forEach(function (r) {
      var a = agg[r.channel_group] = agg[r.channel_group] || { posts: 0, sov: 0, sentW: 0, bull: 0, bear: 0, sources: [] };
      var n = Number(r.post_count) || 0;
      a.posts += n;
      a.sov += Number(r.share_of_voice_pct) || 0;
      a.sentW += (Number(r.avg_sentiment) || 0) * n;
      a.bull += Number(r.bullish_count) || 0;
      a.bear += Number(r.bearish_count) || 0;
      a.sources.push(r);
    });
    var order = BP.CHANNELS.map(function (c) { return c.key; });
    Object.keys(agg).forEach(function (g) { if (order.indexOf(g) < 0) order.push(g); });

    tiles.innerHTML = order.filter(function (g) { return agg[g]; }).map(function (g) {
      var a = agg[g];
      var avg = a.posts ? a.sentW / a.posts : 0;
      return '<div class="group-tile" style="--c:var(' + BP.channelToken(g) + ')">' +
        '<div class="gt-name">' + esc(g) + '</div>' +
        '<div class="gt-main"><strong class="num">' + fmt.num(a.posts, 0) + '</strong><span>篇・SOV ' + fmt.num(a.sov, 1) + '%</span></div>' +
        '<div class="gt-foot">情緒 ' + BP.sentiScale(avg, 90) + sentiValue(avg) + '</div>' +
        '<div class="gt-foot"><span class="txt-up">多 ' + (a.posts ? Math.round(a.bull / a.posts * 100) : 0) + '%</span>・<span class="txt-down">空 ' + (a.posts ? Math.round(a.bear / a.posts * 100) : 0) + '%</span></div></div>';
    }).join('');

    var maxSov = Math.max.apply(null, rows.map(function (r) { return Number(r.share_of_voice_pct) || 0; }).concat([1]));
    var body = '';
    order.forEach(function (g) {
      if (!agg[g]) return;
      body += '<tr class="group-row"><td colspan="6"><span class="dot" style="background:var(' + BP.channelToken(g) + ')"></span>' + esc(g) + '</td></tr>';
      agg[g].sources.forEach(function (r) {
        var bull = Number(r.bullish_count) || 0, neu = Number(r.neutral_count) || 0, bear = Number(r.bearish_count) || 0;
        body += '<tr><td><b>' + esc(r.source) + '</b> <span class="txt-dim">' + esc(r.language || '') + '</span></td>' +
          '<td class="n">' + fmt.num(r.post_count, 0) + '</td>' +
          '<td><div class="inline-bar"><div class="track"><i style="width:' + ((Number(r.share_of_voice_pct) || 0) / maxSov * 100) + '%;background:var(' + BP.channelToken(g) + ')"></i></div><span>' + fmt.num(r.share_of_voice_pct, 1) + '%</span></div></td>' +
          '<td>' + BP.sentiScale(r.avg_sentiment, 100) + sentiValue(r.avg_sentiment) + '</td>' +
          '<td><div class="stackbar" style="width:110px" title="偏多 ' + fmt.num(r.bullish_pct, 1) + '%・偏空 ' + fmt.num(r.bearish_pct, 1) + '%"><span class="s-up" style="flex:' + bull + '"></span><span class="s-flat" style="flex:' + neu + '"></span><span class="s-down" style="flex:' + bear + '"></span></div>' +
          '<span class="txt-up">' + fmt.num(r.bullish_pct, 0) + '%</span> / <span class="txt-down">' + fmt.num(r.bearish_pct, 0) + '%</span></td>' +
          '<td class="txt-dim">' + esc(BP.relTime(r.latest_post_at)) + '</td></tr>';
      });
    });
    table.innerHTML = '<thead><tr><th>來源</th><th class="n">篇數</th><th>SOV</th><th>平均情緒</th><th>多 / 空比例</th><th>最新貼文</th></tr></thead><tbody>' + body + '</tbody>';
  }

  function renderTopicSov(rows) {
    var host = $('#topic-sov');
    if (!rows.length) { host.innerHTML = emptyState('尚無主題資料'); return; }
    var maxSov = Math.max.apply(null, rows.map(function (r) { return Number(r.sov_pct) || 0; }).concat([1]));
    // One shared scale for all within-group bars so topics stay comparable to each other.
    var maxShare = Math.max.apply(null, rows.map(function (r) {
      return Math.max(Number(r.tw_share_pct) || 0, Number(r.global_share_pct) || 0);
    }).concat([1]));
    host.innerHTML = rows.map(function (r) {
      var tw = Number(r.tw_media_count) || 0, gl = Number(r.global_media_count) || 0, cm = Number(r.community_count) || 0;
      var tot = tw + gl + cm;
      var twS = Number(r.tw_share_pct) || 0, glS = Number(r.global_share_pct) || 0;
      var gap = num(r.share_gap_pp);
      if (!BP.isNum(gap)) gap = glS - twS;
      var shareTitle = '群組內佔比：台媒 ' + fmt.num(twS, 1) + '%（' + tw + ' 篇）vs 外媒＋社群 ' + fmt.num(glS, 1) + '%（' + (gl + cm) + ' 篇）';
      return '<div class="topic-row">' +
        '<div class="topic-top"><span class="topic-name">' + esc(r.primary_topic) + '<small>' + fmt.num(r.post_count, 0) + ' 篇</small></span><span class="topic-sov" title="整體聲量佔比 SOV">' + fmt.num(r.sov_pct, 1) + '%</span></div>' +
        '<div class="topic-bar" aria-hidden="true"><i style="width:' + ((Number(r.sov_pct) || 0) / maxSov * 100) + '%"></i></div>' +
        '<div class="share-cmp" title="' + esc(shareTitle) + '">' +
        '<div class="share-cmp-head"><span>群組內佔比</span><span class="share-cmp-txt"><b class="c1">台媒 ' + fmt.num(twS, 1) + '%</b> vs <b class="c2">外媒 ' + fmt.num(glS, 1) + '%</b></span>' + gapChip(gap) + '</div>' +
        '<div class="share-line"><span class="lbl">台媒</span><span class="track"><i style="width:' + (twS / maxShare * 100) + '%;background:var(--series-1)"></i></span><span class="val">' + fmt.num(twS, 1) + '%</span></div>' +
        '<div class="share-line"><span class="lbl">外媒＋社群</span><span class="track"><i style="width:' + (glS / maxShare * 100) + '%;background:var(--series-2)"></i></span><span class="val">' + fmt.num(glS, 1) + '%</span></div>' +
        '</div>' +
        '<div class="topic-meta"><span>情緒</span><span>' + BP.sentiScale(r.avg_sentiment, 120) + sentiValue(r.avg_sentiment) + '</span>' +
        '<span>篇數</span><span class="topic-split" title="台媒 ' + tw + '・外媒 ' + gl + '・社群 ' + cm + '">' +
        (tot ? '<span style="flex:' + tw + ';background:var(--series-1)"></span><span style="flex:' + gl + ';background:var(--series-2)"></span><span style="flex:' + cm + ';background:var(--series-3)"></span>' : '<span style="flex:1;background:var(--surface-3)"></span>') +
        '</span><span></span><span class="txt-dim">原始篇數：台媒 ' + tw + '・外媒 ' + gl + '・社群 ' + cm + '</span></div></div>';
    }).join('');
  }

  function renderSentiCharts(d) {
    var fgs = (d.fear_greed_series || []).slice(-60);
    var fgHost = $('#fg-chart');
    if (!fgs.length) fgHost.innerHTML = emptyState('尚無 Fear & Greed 資料');
    else {
      if (fgHost.querySelector('.empty-state')) fgHost.innerHTML = '';
      BP.lineChart(fgHost, {
        height: 230,
        ariaLabel: 'Fear & Greed 近 60 日走勢',
        tooltip: function (i) {
          var r = fgs[i];
          return '<div class="tt-head">' + esc(BP.fmtDay(r.record_date)) + '</div>' +
            BP.tipRow('指數', fmt.num(r.value, 0), BP.tokens().s1) + BP.tipRow('分級', esc(r.classification || '—'));
        }
      }).setData({
        labels: fgs.map(function (r) { return BP.fmtDay(r.record_date, 'md'); }),
        values: fgs.map(function (r) { return num(r.value); }),
        color: '--series-1', yMin: 0, yMax: 100,
        refLines: [{ v: 25, label: '25 極度恐慌' }, { v: 75, label: '75 極度貪婪' }],
        yFmt: function (v) { return fmt.num(v, 0); }
      });
    }

    var frs = (d.funding_rate_series || []).slice(-60);
    var frHost = $('#funding-chart');
    if (!frs.length) frHost.innerHTML = emptyState('尚無資金費率資料');
    else {
      if (frHost.querySelector('.empty-state')) frHost.innerHTML = '';
      BP.lineChart(frHost, {
        height: 230,
        ariaLabel: '永續合約資金費率近 60 日走勢',
        tooltip: function (i) {
          var r = frs[i];
          return '<div class="tt-head">' + esc(BP.fmtDay(r.funding_date)) + '</div>' +
            BP.tipRow('日均費率', fmt.signed(r.avg_funding_rate_pct, 4) + '%', BP.tokens().s2, BP.trendClass(r.avg_funding_rate_pct));
        }
      }).setData({
        labels: frs.map(function (r) { return BP.fmtDay(r.funding_date, 'md'); }),
        values: frs.map(function (r) { return num(r.avg_funding_rate_pct); }),
        color: '--series-2', zeroLine: true, padLeft: 58,
        yFmt: function (v) { return fmt.num(v, 3) + '%'; },
        lastLabel: function (v) { return fmt.signed(v, 4) + '%'; }
      });
    }
  }

  function splitKeywords(k) {
    if (!k) return [];
    if (Array.isArray(k)) return k;
    return String(k).split(/[,，;；|]/).map(function (s) { return s.trim(); }).filter(Boolean);
  }

  function renderPosts(posts, count) {
    var host = $('#posts');
    var total = BP.isNum(Number(count)) ? Number(count) : posts.length;
    $('#posts-count').textContent = '共 ' + fmt.num(total, 0) + ' 篇符合篩選條件' + (total > posts.length ? '（顯示最新 ' + posts.length + ' 篇，完整結果請匯出 CSV）' : '');
    if (!posts.length) { host.innerHTML = '<div style="grid-column:1/-1">' + emptyState('沒有符合條件的文章，請調整篩選條件。') + '</div>'; return; }
    host.innerHTML = posts.map(function (p) {
      var url = BP.safeUrl(p.url);
      var title = esc(p.title || '（無標題）');
      var kws = splitKeywords(p.matched_keywords).slice(0, 5);
      return '<article class="post">' +
        '<div class="post-top"><span class="post-src"><i style="background:var(' + BP.channelToken(p.channel_group) + ')"></i>' + esc(p.source) + '</span>' +
        '<span>' + esc(channelShort(p.channel_group)) + '</span>' + BP.sentiBadge(p.sentiment_label) +
        '<span class="post-time" title="' + esc(BP.fmtTime(p.published_at)) + '">' + esc(BP.relTime(p.published_at)) + '</span></div>' +
        '<h4 class="post-title">' + (url ? '<a href="' + esc(url) + '" target="_blank" rel="noopener noreferrer">' + title + '<span class="ext" aria-hidden="true">↗</span></a>' : title) + '</h4>' +
        (p.summary ? '<p class="post-summary">' + esc(p.summary) + '</p>' : '') +
        '<div class="post-foot">' + (p.primary_topic ? '<span class="topic-tag">' + esc(p.primary_topic) + '</span>' : '') +
        BP.sentiScale(p.sentiment_score, 80) + sentiValue(p.sentiment_score) +
        kws.map(function (k) { return '<span class="kw">' + esc(k) + '</span>'; }).join('') + '</div></article>';
    }).join('');
  }

  /* ================================================================ Panel 3: quant */
  function loadAnalytics() {
    return BP.api('/api/analytics').then(function (d) {
      renderRegime(d.regime_matrix || []);
      renderCorrelations(d.correlations || []);
      renderOpportunities(d.content_opportunities || [], d.media_window);
      renderValidation(d.sentiment_validation);
      state.loaded.quant = true;
    }).catch(function (err) {
      $('#regime-table').innerHTML = '<tbody><tr><td>' + errorBlock(err, '統計資料載入失敗') + '</td></tr></tbody>';
      BP.toast(err.message, { title: '統計資料載入失敗', type: 'error' });
    });
  }

  function renderRegime(rows) {
    var retHost = $('#regime-return-chart'), winHost = $('#regime-win-chart');
    if (!rows.length) {
      retHost.innerHTML = emptyState('樣本不足');
      winHost.innerHTML = emptyState('樣本不足');
      $('#regime-table').innerHTML = '';
      return;
    }
    var LOW_TIP = '樣本少於 10 天，平均值容易被單日極端行情拉動，解讀宜保守';
    var isLow = function (r) { return truthy(r.low_sample_flag); };
    var labels = rows.map(function (r) { return r.sentiment_regime; });
    var sub = rows.map(function (r) { return 'n = ' + r.sample_days + ' 天' + (isLow(r) ? ' ⚠' : ''); });
    var tip = function (i) {
      var r = rows[i];
      return '<div class="tt-head">' + esc(r.sentiment_regime) + (isLow(r) ? '<span class="low-pill">⚠ 低樣本</span>' : '') + '</div>' +
        BP.tipRow('樣本天數', fmt.num(r.sample_days, 0)) +
        BP.tipRow('平均 F&G', fmt.num(r.avg_fg_index, 1)) +
        BP.tipRow('平均隔日報酬', fmt.pct(r.avg_next_day_return_pct, 3), null, BP.trendClass(r.avg_next_day_return_pct)) +
        BP.tipRow('隔日勝率', fmt.num(r.next_day_win_rate_pct, 1) + '%') +
        (isLow(r) ? '<div class="tt-sep"></div><div class="tt-note">' + esc(LOW_TIP) + '</div>' : '');
    };
    if (retHost.querySelector('.empty-state')) retHost.innerHTML = '';
    if (winHost.querySelector('.empty-state')) winHost.innerHTML = '';
    BP.barChart(retHost, { height: 250, tooltip: tip, ariaLabel: '各情緒區間平均隔日報酬率' }).setData({
      labels: labels, sublabels: sub,
      values: rows.map(function (r) { return num(r.avg_next_day_return_pct); }),
      color: function (v, i, t) { return v >= 0 ? t.up : t.down; },
      yFmt: function (v) { return fmt.num(v, 2) + '%'; },
      valueFmt: function (v) { return fmt.pct(v, 2); }
    });
    BP.barChart(winHost, { height: 250, tooltip: tip, ariaLabel: '各情緒區間隔日勝率' }).setData({
      labels: labels, sublabels: sub,
      values: rows.map(function (r) { return num(r.next_day_win_rate_pct); }),
      color: function (v, i, t) { return v >= 50 ? t.up : t.down; },
      yMin: 0, yMax: 100,
      refLines: [{ v: 50, label: '50% 基準' }],
      yFmt: function (v) { return fmt.num(v, 0) + '%'; },
      valueFmt: function (v) { return fmt.num(v, 1) + '%'; }
    });

    var td = function (v, d, signed, pct) {
      var s = signed ? fmt.signed(v, d, pct ? '%' : '') : fmt.num(v, d) + (pct ? '%' : '');
      return '<td class="n' + (signed ? ' ' + BP.trendClass(v) : '') + '">' + s + '</td>';
    };
    $('#regime-table').innerHTML = '<thead><tr><th>情緒區間</th><th class="n">樣本天數</th><th class="n">平均 F&amp;G</th><th class="n">平均當日報酬</th><th class="n">平均隔日報酬</th><th class="n">平均日內振幅</th><th class="n">隔日勝率</th></tr></thead><tbody>' +
      rows.map(function (r) {
        var low = isLow(r);
        return '<tr' + (low ? ' class="is-low-sample" title="' + esc(LOW_TIP) + '"' : '') + '><td><b>' + esc(r.sentiment_regime) + '</b>' +
          (low ? ' <span class="low-pill" title="' + esc(LOW_TIP) + '">⚠ 低樣本</span>' : '') + '</td>' + td(r.sample_days, 0) + td(r.avg_fg_index, 1) +
          td(r.avg_daily_return_pct, 3, true, true) + td(r.avg_next_day_return_pct, 3, true, true) +
          td(r.avg_intraday_range_pct, 2, false, true) + td(r.next_day_win_rate_pct, 1, false, true) + '</tr>';
      }).join('') + '</tbody>';
  }

  function corrAxis(r, rho) {
    var pos = function (v) { return (BP.clamp(Number(v), -1, 1) + 1) / 2 * 100; };
    var html = '<div class="corr-axis" aria-hidden="true"><span class="track"></span>';
    [-1, -0.5, 0, 0.5, 1].forEach(function (tk) {
      html += '<span class="tick" style="left:' + pos(tk) + '%"></span><span class="lbl" style="left:' + pos(tk) + '%">' + (tk > 0 ? '+' : '') + tk + '</span>';
    });
    if (BP.isNum(num(r))) html += '<span class="mk mk-r" style="left:' + pos(r) + '%" title="Pearson r"></span>';
    if (BP.isNum(num(rho))) html += '<span class="mk mk-rho" style="left:' + pos(rho) + '%" title="Spearman ρ"></span>';
    return html + '</div>';
  }

  function corrBadge(c) {
    if (truthy(c.significant_holm_05)) return '<span class="badge badge-good" title="Holm-Bonferroni 校正後 p_adj < 0.05">✓ 通過 Holm 校正</span>';
    if (truthy(c.significant_raw_05)) return '<span class="badge badge-warn" title="單次檢定 p < 0.05，但經多重檢定校正後 p_adj ≥ 0.05">△ 單次邊際顯著</span>';
    return '<span class="badge">未達顯著</span>';
  }

  function renderCorrelations(rows) {
    var host = $('#corr-grid');
    if (!rows.length) { host.innerHTML = emptyState('樣本不足，無法進行統計檢定'); return; }
    host.innerHTML = rows.map(function (c) {
      var n = Number(c.sample_size) || 0;
      var minN = Number(c.min_sample_size) || 14;

      if (c.insufficient_sample === true || truthy(c.insufficient_sample)) {
        var prog = BP.clamp(n / minN * 100, 0, 100);
        return '<article class="card corr-card is-pending">' +
          '<header class="card-head"><h4 class="card-title">' + esc(c.name) + '</h4>' +
          '<span class="badge badge-muted">樣本累積中 (n &lt; ' + minN + ')</span></header>' +
          '<p class="corr-hyp">' + esc(c.hypothesis || '') + '</p>' +
          '<div class="sample-progress"><div class="sp-head"><span>樣本累積進度</span><b class="num">' + fmt.num(n, 0) + ' / ' + minN + ' 天</b></div>' +
          '<div class="sp-track" role="progressbar" aria-valuemin="0" aria-valuemax="' + minN + '" aria-valuenow="' + n + '" aria-label="已累積樣本天數"><i style="width:' + prog + '%"></i></div></div>' +
          '<p class="corr-interp corr-interp-muted">' + esc(c.interpretation || ('樣本累積觀察中（n=' + n + ' < ' + minN + '），統計檢定力不足，暫不做推論檢定。')) + '</p></article>';
      }

      var m = c.tests_in_family;
      return '<article class="card corr-card">' +
        '<header class="card-head"><h4 class="card-title">' + esc(c.name) + '</h4>' + corrBadge(c) + '</header>' +
        '<p class="corr-hyp">' + esc(c.hypothesis || '') + '</p>' +
        '<div class="corr-primary">' +
        '<div class="cp-main"><div class="k">Spearman ρ<span class="tag">主檢定</span></div><div class="v ' + BP.trendClass(c.spearman_rho) + '">' + fmt.signed(c.spearman_rho, 3) + '</div></div>' +
        '<div class="cp-ps">' +
        '<div><span>原始</span><b>' + esc(pText(c.spearman_p)) + '</b></div>' +
        '<div title="Holm-Bonferroni 逐步校正後的 p 值' + (m ? '（同組 m = ' + m + ' 項檢定）' : '') + '"><span>Holm 校正' + (m ? '・m = ' + m : '') + '</span><b class="' + (truthy(c.significant_holm_05) ? 'txt-good' : '') + '">' + esc(pText(c.spearman_p_adj, 'p_adj')) + '</b></div>' +
        '</div></div>' +
        '<div class="corr-secondary">' +
        '<span><span class="k">Pearson r（參考）</span><b class="num">' + fmt.signed(c.pearson_r, 3) + '</b><span class="txt-dim">' + esc(pText(c.pearson_p)) + '</span></span>' +
        '<span><span class="k">樣本數</span><b class="num">n = ' + fmt.num(n, 0) + '</b><span class="txt-dim">天</span></span>' +
        '</div>' + corrAxis(c.pearson_r, c.spearman_rho) +
        '<div class="corr-legend"><span><i class="rho"></i>Spearman ρ（主）</span><span><i></i>Pearson r（參考）</span></div>' +
        '<p class="corr-interp">' + esc(c.interpretation || '') + '</p></article>';
    }).join('');
  }

  function renderOpportunities(rows, w) {
    var host = $('#opp-grid');
    if (!rows.length) { host.innerHTML = emptyState('尚無內容機會資料'); return; }
    host.innerHTML = rows.map(function (o) {
      var tw = Number(o.tw_count) || 0, gl = Number(o.global_and_community_count) || 0;
      var twS = Number(o.tw_share_pct) || 0, glS = Number(o.global_share_pct) || 0;
      var mx = Math.max(twS, glS, 1);
      var gap = num(o.share_gap_pp);
      if (!BP.isNum(gap)) gap = glS - twS;
      var lift = num(o.relative_lift);
      return '<article class="card opp-card">' +
        '<header class="card-head"><div class="opp-head-l"><span class="badge badge-accent">' + esc(o.opportunity_type) + '</span>' +
        '<h4 class="card-title">' + esc(o.topic) + '</h4></div>' +
        '<div class="opp-sov"><strong class="num">' + fmt.num(o.sov_pct, 1) + '%</strong><span>整體聲量 SOV</span></div></header>' +
        '<div class="vs">' +
        '<div class="vs-head"><span>群組內版面佔比（Within-group Share）</span>' + gapChip(gap) +
        (BP.isNum(lift) ? '<span class="txt-dim" title="外媒＋社群佔比 ÷ 台媒佔比">' + fmt.num(lift, 2) + 'x</span>' : '') + '</div>' +
        '<div class="vs-row"><span>台灣繁中媒體</span><span class="track"><i style="width:' + (twS / mx * 100) + '%;background:var(--series-1)"></i></span><b>' + fmt.num(twS, 1) + '%<small>（' + tw + '篇）</small></b></div>' +
        '<div class="vs-row"><span>外媒＋社群</span><span class="track"><i style="width:' + (glS / mx * 100) + '%;background:var(--series-2)"></i></span><b>' + fmt.num(glS, 1) + '%<small>（' + gl + '篇）</small></b></div>' +
        '<div class="vs-row"><span>平均情緒</span><span>' + BP.sentiScale(o.avg_sentiment, 140) + '</span><b class="' + BP.trendClass(Math.abs(Number(o.avg_sentiment)) <= 0.05 ? 0 : o.avg_sentiment) + '">' + fmt.signed(o.avg_sentiment, 2) + '</b></div>' +
        '</div><p class="opp-action">' + esc(o.recommended_action) + '</p></article>';
    }).join('') + (windowText(w) ? '<p class="opp-foot txt-dim">' + esc(windowText(w)) + '・佔比＝該主題篇數 ÷ 該群組視窗內總篇數</p>' : '');
  }

  /* ---------------------------------------------------------------- Golden Set validation */
  var VAL_LABELS = ['bullish', 'neutral', 'bearish'];
  var LANG_LABEL = { en: '英文', 'zh-TW': '繁中' };

  function pct1(v) { return BP.isNum(num(v)) ? fmt.num(Number(v) * 100, 1) + '%' : '—'; }

  function renderValidation(v) {
    var host = $('#senti-validation');
    if (!host) return;
    if (!v || !v.total) {
      host.innerHTML = emptyState('尚未找到黃金驗證集檔案（data/sentiment_golden_set.json），暫無法顯示模型驗證結果。');
      return;
    }
    var neg = v.negation_subset;
    var langs = v.by_language || {};
    var langHtml = Object.keys(langs).map(function (k) {
      var l = langs[k];
      return '<span class="val-lang"><b>' + esc(LANG_LABEL[k] || k) + '</b> ' + pct1(l.accuracy) + '<span class="txt-dim">（n = ' + fmt.num(l.total, 0) + '・F1 ' + fmt.num(l.macro_f1, 3) + '）</span></span>';
    }).join('');

    var kpi = function (k, val, sub) {
      return '<div class="val-kpi"><div class="k">' + esc(k) + '</div><div class="v num">' + val + '</div>' + (sub ? '<div class="s">' + sub + '</div>' : '') + '</div>';
    };
    var kpis = '<div class="val-kpis">' +
      kpi('驗證樣本數', fmt.num(v.total, 0), '答對 ' + fmt.num(v.correct, 0) + ' 篇・誤判 ' + fmt.num(v.error_count, 0) + ' 篇') +
      kpi('Accuracy', pct1(v.accuracy), '整體分類準確率') +
      kpi('Macro-F1', fmt.num(v.macro_f1, 3), '三類 F1 等權平均') +
      kpi('否定句子集 Accuracy', neg ? pct1(neg.accuracy) : '—', neg ? 'n = ' + fmt.num(neg.total, 0) + '（例：「不會崩盤」）' : '驗證集未標註否定句') +
      '</div>';

    var pc = v.per_class || {};
    var prf = '<table class="data-table val-table"><thead><tr><th>類別</th><th class="n">Precision</th><th class="n">Recall</th><th class="n">F1</th><th class="n">樣本</th></tr></thead><tbody>' +
      VAL_LABELS.map(function (lb) {
        var r = pc[lb] || {};
        return '<tr><td>' + BP.sentiBadge(lb) + ' <span class="txt-dim mono">' + lb + '</span></td>' +
          '<td class="n">' + fmt.num(r.precision, 3) + '</td><td class="n">' + fmt.num(r.recall, 3) + '</td>' +
          '<td class="n"><b>' + fmt.num(r.f1, 3) + '</b></td><td class="n">' + fmt.num(r.support, 0) + '</td></tr>';
      }).join('') + '</tbody></table>';

    var cm = v.confusion_matrix || {};
    var cmMax = 1;
    VAL_LABELS.forEach(function (a) { VAL_LABELS.forEach(function (b) { cmMax = Math.max(cmMax, Number((cm[a] || {})[b]) || 0); }); });
    var cmHtml = '<table class="cm-table"><caption class="sr-only">混淆矩陣：列＝人工標註，欄＝模型預測</caption><thead><tr><th class="cm-corner">標註 ＼ 預測</th>' +
      VAL_LABELS.map(function (b) { return '<th scope="col">' + esc(BP.SENTI[b].label) + '</th>'; }).join('') + '</tr></thead><tbody>' +
      VAL_LABELS.map(function (a) {
        return '<tr><th scope="row">' + esc(BP.SENTI[a].label) + '</th>' + VAL_LABELS.map(function (b) {
          var n = Number((cm[a] || {})[b]) || 0;
          var diag = a === b;
          var strength = n ? Math.round(12 + n / cmMax * 48) : 0;
          var bg = n ? 'background:color-mix(in srgb, var(' + (diag ? '--accent' : '--crit') + ') ' + strength + '%, transparent)' : '';
          return '<td class="' + (diag ? 'is-diag' : 'is-off') + (n ? '' : ' is-zero') + '" style="' + bg + '" title="標註 ' + BP.SENTI[a].label + ' → 預測 ' + BP.SENTI[b].label + '：' + n + ' 篇">' + n + '</td>';
        }).join('') + '</tr>';
      }).join('') + '</tbody></table>';

    var errs = v.error_samples || [];
    var errHtml = errs.length ? '<details class="val-errors"><summary>檢視誤判樣本（顯示 ' + errs.length + ' / ' + fmt.num(v.error_count, 0) + ' 筆）</summary>' +
      '<ul>' + errs.map(function (e) {
        var kws = splitKeywords(e.matched_keywords).slice(0, 4);
        return '<li><div class="ve-top"><span class="kw">' + esc(LANG_LABEL[e.language] || e.language || '—') + '</span>' +
          (e.category ? '<span class="topic-tag">' + esc(e.category) + '</span>' : '') +
          '<span class="ve-flow">標註 ' + BP.sentiBadge(e.expected) + ' → 預測 ' + BP.sentiBadge(e.predicted) + '</span>' +
          '<span class="txt-dim num">score ' + fmt.signed(e.score, 2) + '</span></div>' +
          '<div class="ve-title">' + esc(e.title || '（無標題）') + '</div>' +
          '<div class="ve-kw">' + (kws.length ? '命中詞：' + kws.map(function (k) { return '<span class="kw">' + esc(k) + '</span>'; }).join('') : '<span class="txt-dim">未命中任何詞典關鍵字 → 預設判為中性</span>') + '</div></li>';
      }).join('') + '</ul>' +
      '<p class="val-limit"><b>詞典法限制（誠實揭露）</b>：本模型依中英文關鍵字權重加總並處理常見否定詞，屬可解釋、零延遲的規則式方法；' +
      '但無法理解反諷、條件句（「若跌破…才會」）、多重否定、比較句與新興幣圈用語，未收錄詞彙也會被判為中性。' +
      '誤判樣本會持續回填詞典，並以本驗證集做回歸測試。</p></details>'
      : '<p class="val-limit txt-dim">驗證集中沒有誤判樣本。</p>';

    host.innerHTML = '<header class="card-head"><div><h3 class="card-title">情緒模型驗證結果</h3>' +
      '<p class="card-sub">資料集 <span class="mono">' + esc(v.dataset_path || 'golden set') + '</span>・中英雙語人工標註・三分類（偏多／中性／偏空）</p></div>' +
      (langHtml ? '<div class="val-langs">' + langHtml + '</div>' : '') + '</header>' +
      kpis +
      '<div class="val-grid">' +
      '<figure class="val-fig"><figcaption>各類別 Precision／Recall／F1</figcaption><div class="table-wrap">' + prf + '</div></figure>' +
      '<figure class="val-fig"><figcaption>混淆矩陣（列＝人工標註・欄＝模型預測）</figcaption>' + cmHtml + '</figure>' +
      '</div>' + errHtml;
  }

  /* ================================================================ Panel 4: guardrails */
  var TH_GROUPS = [
    { title: 'RSI(14) 動能', note: '5 ~ 95', fields: [
      { key: 'rsi_overbought', label: '超買門檻', unit: '', step: '1' },
      { key: 'rsi_oversold', label: '超賣門檻', unit: '', step: '1' }] },
    { title: 'Fear & Greed 極端情緒', note: '1 ~ 99', fields: [
      { key: 'fg_greed_red', label: '貪婪紅燈', unit: '', step: '1' },
      { key: 'fg_fear_red', label: '恐慌紅燈', unit: '', step: '1' }] },
    { title: '資金費率槓桿過熱', note: '黃 < 紅', fields: [
      { key: 'funding_yellow_pct', label: '黃燈門檻', unit: '% / 8h', step: '0.001' },
      { key: 'funding_red_pct', label: '紅燈門檻', unit: '% / 8h', step: '0.001' }] },
    { title: '14 期實現波動度', note: '黃 < 紅', fields: [
      { key: 'volatility_yellow_pct', label: '黃燈門檻', unit: '%', step: '0.1' },
      { key: 'volatility_red_pct', label: '紅燈門檻', unit: '%', step: '0.1' }] },
    { title: '台外媒情緒落差', note: '0.05 ~ 1.5', wide: true, fields: [
      { key: 'media_divergence_yellow', label: '落差黃燈門檻', unit: '分', step: '0.01' }] }
  ];

  var DEFAULT_POLICY = 'balanced';
  var POLICY_SHORT = {
    balanced: '平衡抗疲乏模式（預設・≥2紅才紅）',
    strict: '嚴格合規模式（任1紅即紅）'
  };

  function setPolicyMode(mode) {
    state.guard.mode = mode;
    setSeg($('#seg-policy'), mode);
  }

  /** Re-enable the evaluate controls; called by whichever request (or reset) wins. */
  function settleEvaluateUi() {
    var btn = $('#btn-evaluate');
    btn.disabled = false;
    btn.removeAttribute('aria-busy');
    $('#backtest').classList.remove('is-loading');
  }

  function initGuardrails() {
    var form = $('#threshold-form');
    setPolicyMode(DEFAULT_POLICY);
    bindSeg($('#seg-policy'), function (v) {
      state.guard.mode = v;
      evaluateThresholds();
    });
    form.addEventListener('submit', function (e) { e.preventDefault(); evaluateThresholds(); });
    form.addEventListener('input', function (e) {
      if (e.target.matches('input[data-key]')) markModified();
    });
    $('#btn-reset-th').addEventListener('click', function () {
      state.guard.req++; // drop any in-flight evaluation
      settleEvaluateUi();
      fillThresholds(state.guard.defaults || {});
      setPolicyMode(DEFAULT_POLICY);
      state.guard.appliedMode = DEFAULT_POLICY;
      state.guard.current = null;
      showInlineError($('#threshold-error'), null);
      var b = state.guard.baseline;
      if (b && b.backtest) renderGuardrails(b, false);
      else loadGuardrails();
      $('#threshold-status').textContent = '已重設為預設模式（平衡）與預設門檻';
    });
  }

  function loadGuardrails() {
    var req = ++state.guard.req;
    return BP.api('/api/guardrails?' + BP.qs({ policy_mode: DEFAULT_POLICY })).then(function (g) {
      if (req !== state.guard.req) return;
      state.guard.baseline = g;
      state.guard.defaults = Object.assign({}, g.thresholds || {});
      state.guard.current = null;
      setPolicyMode(g.policy_mode || DEFAULT_POLICY);
      state.guard.appliedMode = state.guard.mode;
      buildThresholdFields();
      fillThresholds(state.guard.defaults);
      renderGuardrails(g, false);
      state.loaded.guardrails = true;
    }).catch(function (err) {
      if (req !== state.guard.req) return;
      $('#checks-grid').innerHTML = errorBlock(err, '閘門資料載入失敗');
      $('#backtest').innerHTML = errorBlock(err, '歷史回測載入失敗');
      BP.toast(err.message, { title: '閘門資料載入失敗', type: 'error' });
    }).then(function () {
      if (req === state.guard.req) settleEvaluateUi();
    });
  }

  function buildThresholdFields() {
    var defs = state.guard.defaults || {};
    $('#threshold-fields').innerHTML = TH_GROUPS.map(function (g) {
      return '<div class="th-group' + (g.wide ? ' wide' : '') + '" role="group" aria-label="' + esc(g.title) + '"><h4>' + esc(g.title) + '<span>' + esc(g.note) + '</span></h4><div class="th-fields">' +
        g.fields.map(function (f) {
          var id = 'th-' + f.key;
          return '<div class="th-field" data-field="' + f.key + '"><label for="' + id + '"><span class="mod" aria-hidden="true"></span>' + esc(f.label) + '</label>' +
            '<div class="th-input"><input type="number" inputmode="decimal" step="' + f.step + '" id="' + id + '" data-key="' + f.key + '" />' +
            (f.unit ? '<span class="unit">' + esc(f.unit) + '</span>' : '') + '</div>' +
            '<span class="def">預設 ' + esc(defs[f.key] !== undefined ? String(defs[f.key]) : '—') + '</span></div>';
        }).join('') + '</div></div>';
    }).join('');
  }

  function fillThresholds(th) {
    $$('#threshold-fields input[data-key]').forEach(function (inp) {
      var k = inp.getAttribute('data-key');
      inp.value = th[k] !== undefined && th[k] !== null ? th[k] : '';
    });
    markModified();
  }

  function readThresholds() {
    var out = {};
    $$('#threshold-fields input[data-key]').forEach(function (inp) {
      var v = inp.value.trim();
      out[inp.getAttribute('data-key')] = v === '' ? null : Number(v);
    });
    return out;
  }

  function markModified() {
    var defs = state.guard.defaults || {};
    var count = 0;
    $$('#threshold-fields .th-field').forEach(function (f) {
      var inp = $('input', f);
      var k = inp.getAttribute('data-key');
      var mod = inp.value.trim() !== '' && Number(inp.value) !== Number(defs[k]);
      f.classList.toggle('is-mod', mod);
      if (mod) count++;
    });
    $('#threshold-status').textContent = count ? '已修改 ' + count + ' 項門檻（尚未評估）' : '';
  }

  /** True when any threshold input differs from the server defaults. */
  function thresholdsCustomized(th) {
    var defs = state.guard.defaults || {};
    return Object.keys(th).some(function (k) { return th[k] !== null && defs[k] !== undefined && Number(th[k]) !== Number(defs[k]); });
  }

  function evaluateThresholds() {
    var btn = $('#btn-evaluate');
    var th = readThresholds();
    var mode = state.guard.mode || DEFAULT_POLICY;
    var bad = Object.keys(th).filter(function (k) { return th[k] !== null && !isFinite(th[k]); });
    if (bad.length) {
      showInlineError($('#threshold-error'), '請輸入有效數字：' + bad.join('、'));
      setPolicyMode(state.guard.appliedMode); // keep the switch in sync with what is rendered
      return;
    }
    Object.keys(th).forEach(function (k) { if (th[k] === null) delete th[k]; });
    var custom = thresholdsCustomized(th);
    var req = ++state.guard.req;
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    $('#backtest').classList.add('is-loading');
    $('#threshold-status').textContent = '正在以「' + POLICY_SHORT[mode] + '」重新評估並回測…';
    BP.api('/api/guardrails/evaluate', { method: 'POST', body: { policy_mode: mode, thresholds: th } }).then(function (g) {
      if (req !== state.guard.req) return;
      showInlineError($('#threshold-error'), null);
      state.guard.current = g;
      state.guard.appliedMode = g.policy_mode || mode;
      setPolicyMode(state.guard.appliedMode);
      renderGuardrails(g, custom);
      var changed = diffCount(g);
      $('#threshold-status').textContent = POLICY_SHORT[state.guard.appliedMode] + '・' +
        (custom ? '自訂門檻・' + (changed ? changed + ' 條規則燈號與預設不同' : '燈號與預設門檻一致') : '預設門檻');
      BP.toast('綜合狀態：' + (g.overall_label || '—'), { title: '閘門已重新評估・' + (state.guard.appliedMode === 'strict' ? '嚴格模式' : '平衡模式'), type: g.overall_status === 'red' ? 'warning' : 'success', timeout: 3500 });
    }).catch(function (err) {
      if (req !== state.guard.req) return;
      showInlineError($('#threshold-error'), err.message);
      setPolicyMode(state.guard.appliedMode);
      $('#threshold-status').textContent = '';
    }).then(function () {
      if (req === state.guard.req) settleEvaluateUi();
    });
  }

  function baselineStatus(id) {
    var b = state.guard.baseline;
    if (!b || !b.checks) return null;
    for (var i = 0; i < b.checks.length; i++) if (b.checks[i].id === id) return b.checks[i].status;
    return null;
  }

  function diffCount(g) {
    return (g.checks || []).filter(function (c) { var b = baselineStatus(c.id); return b && b !== c.status; }).length;
  }

  function renderGuardrails(g, compare) {
    var st = g.overall_status || 'idle';
    var banner = $('#signal-banner');
    banner.setAttribute('data-status', st);
    banner.innerHTML =
      '<div class="traffic" aria-hidden="true"><span class="bulb r' + (st === 'red' ? ' on' : '') + '"></span><span class="bulb y' + (st === 'yellow' ? ' on' : '') + '"></span><span class="bulb g' + (st === 'green' ? ' on' : '') + '"></span></div>' +
      '<div><div class="signal-eyebrow">Overall Push Signal・' + esc((BP.STATUS[st] || {}).label || st) + '</div>' +
      '<div class="signal-label">' + esc(g.overall_label || '—') + '</div>' +
      '<div class="signal-note">' +
      '<span class="policy-chip" data-mode="' + esc(g.policy_mode || '') + '">' + esc(g.policy_mode === 'strict' ? '嚴格模式' : '平衡模式') + '</span>' +
      esc(g.policy_label || '') +
      (compare ? '<span class="sep">・</span>以自訂門檻模擬（與預設門檻差異已標示於下方規則卡片）' : '<span class="sep">・</span>預設門檻') + '</div>' +
      (windowText(g.media_window) ? '<div class="signal-note signal-window">輿情分歧規則採' + esc(windowText(g.media_window)) + '</div>' : '') +
      '</div>' +
      '<div class="signal-counts">' +
      '<div class="signal-count c-red"><strong>' + (g.red_count || 0) + '</strong><span>紅燈</span></div>' +
      '<div class="signal-count c-yellow"><strong>' + (g.yellow_count || 0) + '</strong><span>黃燈</span></div>' +
      '<div class="signal-count c-green"><strong>' + (g.green_count || 0) + '</strong><span>綠燈</span></div></div>';

    var checks = g.checks || [];
    $('#checks-grid').innerHTML = checks.length ? checks.map(function (c) {
      var base = compare ? baselineStatus(c.id) : null;
      var changed = base && base !== c.status;
      return '<article class="card check-card' + (changed ? ' changed' : '') + '" data-status="' + esc(c.status) + '">' +
        '<div>' + BP.lightPill(c.status) + '</div>' +
        '<div class="check-name">' + esc(c.name) + '</div>' +
        '<div class="check-value">' + esc(c.current_value === null || c.current_value === undefined ? '—' : c.current_value) + '</div>' +
        '<div class="check-th">' + esc(c.threshold_text || '') + '</div>' +
        '<p class="check-exp">' + esc(c.explanation || '') + '</p>' +
        (changed ? '<div class="check-diff">預設門檻：' + esc((BP.STATUS[base] || {}).label || base) + ' → 自訂門檻：' + esc((BP.STATUS[c.status] || {}).label || c.status) + '</div>' : '') +
        '</article>';
    }).join('') : emptyState('尚無規則檢查結果');

    renderPlaybook(g);
    renderBacktest(g.backtest, g.policy_mode);
  }

  /* ---------------------------------------------------------------- 180-day guardrail backtest */
  var BT_ORDER = ['red', 'yellow', 'green'];
  var FATIGUE = {
    healthy: { label: '低疲乏風險', badge: 'badge-good' },
    moderate: { label: '中度警戒頻率', badge: 'badge-warn' },
    high: { label: '易引發告警疲乏', badge: 'badge-crit' }
  };

  function btStack(regimes) {
    regimes = regimes || {};
    var seg = BT_ORDER.map(function (k) {
      var s = Number((regimes[k] || {}).share_pct) || 0;
      return s > 0 ? '<span class="bt-seg bt-' + k + '" style="flex:' + s + '" title="' + BP.STATUS[k].label + ' ' + fmt.num(s, 1) + '%"></span>' : '';
    }).join('');
    return '<div class="bt-stack" aria-hidden="true">' + (seg || '<span class="bt-seg" style="flex:1;background:var(--surface-3)"></span>') + '</div>' +
      '<div class="bt-shares">' + BT_ORDER.map(function (k) {
        var r = regimes[k] || {};
        return '<span class="bt-share s-' + k + '"><i></i>' + BP.STATUS[k].label + ' <b class="num">' + fmt.num(r.share_pct, 1) + '%</b><small>' + fmt.num(r.days, 0) + ' 天</small></span>';
      }).join('') + '</div>';
  }

  function btPolicyCol(sum, key, active) {
    if (!sum) return '';
    var fat = FATIGUE[sum.fatigue_level] || { label: sum.fatigue_level || '—', badge: '' };
    return '<div class="bt-col' + (active ? ' is-active' : '') + '">' +
      '<div class="bt-col-head"><span class="bt-col-name">' + esc(POLICY_SHORT[key] || key) + '</span>' +
      (active ? '<span class="badge badge-accent">● 目前模式</span>' : '') + '</div>' +
      btStack(sum.regimes) +
      '<div class="bt-fatigue"><span class="badge ' + fat.badge + '">' + esc(fat.label) + '</span><span>' + esc(sum.fatigue_note || '') + '</span></div></div>';
  }

  function mwBadge(p) {
    var v = num(p);
    if (!BP.isNum(v)) return '<span class="badge">樣本不足</span>';
    return v < 0.05 ? '<span class="badge badge-good">✓ p &lt; 0.05 顯著</span>' : '<span class="badge">未達顯著</span>';
  }

  function renderBacktest(bt, mode) {
    var host = $('#backtest');
    if (!host) return;
    if (!bt) { host.innerHTML = emptyState('歷史回測資料載入中…'); return; }
    if (!bt.total_days) {
      host.innerHTML = '<header class="card-head"><div><h3 class="card-title">近 180 天歷史回測與告警疲乏檢驗（Guardrail Backtest）</h3></div></header>' +
        emptyState('尚無足夠的已收盤日 K 與 Fear & Greed 歷史資料可供回測。');
      return;
    }
    var activeKey = bt.active_mode || mode || DEFAULT_POLICY;
    var comp = bt.comparison || {};
    var act = bt.active || comp[activeKey] || {};
    var regimes = act.regimes || {};
    var mw = act.mann_whitney || {};

    var cell = function (v, d, suffix) { return '<td class="n">' + (BP.isNum(num(v)) ? fmt.num(v, d) + (suffix || '') : '—') + '</td>'; };
    var table = '<div class="table-wrap"><table class="data-table bt-table"><thead><tr>' +
      '<th>燈號</th><th class="n">觸發天數</th><th class="n">佔比</th><th class="n">隔日平均絕對報酬</th><th class="n">隔日 |報酬| ≥ 4% 機率</th><th class="n">隔日平均日內振幅</th>' +
      '</tr></thead><tbody>' + BT_ORDER.map(function (k) {
        var r = regimes[k] || {};
        return '<tr data-status="' + k + '"><td>' + BP.lightPill(k) + '</td>' +
          '<td class="n">' + fmt.num(r.days, 0) + (BP.isNum(num(r.eval_days)) && r.eval_days !== r.days ? '<small class="txt-dim">（可評估 ' + r.eval_days + '）</small>' : '') + '</td>' +
          cell(r.share_pct, 1, '%') + cell(r.avg_next_abs_return_pct, 2, '%') + cell(r.tail_move_4pct_rate, 1, '%') + cell(r.avg_next_range_pct, 2, '%') + '</tr>';
      }).join('') + '</tbody></table></div>';

    var mwHtml = '<div class="bt-mw">' +
      '<div class="bt-mw-head"><strong>Mann-Whitney U 單尾檢定</strong><span class="txt-dim">H₁：紅燈日的隔日波動 &gt; 非紅燈日・紅燈 n = ' + fmt.num(mw.n_red, 0) + '／非紅燈 n = ' + fmt.num(mw.n_non_red, 0) + '</span></div>' +
      '<div class="bt-mw-tests">' +
      '<div class="bt-mw-test"><span class="k">隔日絕對報酬</span><b class="num">' + esc(pText(mw.p_value_abs_return)) + '</b>' + mwBadge(mw.p_value_abs_return) + '</div>' +
      '<div class="bt-mw-test"><span class="k">隔日日內振幅</span><b class="num">' + esc(pText(mw.p_value_range)) + '</b>' + mwBadge(mw.p_value_range) + '</div>' +
      '</div>' +
      (mw.interpretation ? '<p class="bt-mw-interp">' + esc(mw.interpretation) + '</p>' : '') + '</div>';

    host.innerHTML = '<header class="card-head"><div><h3 class="card-title">近 180 天歷史回測與告警疲乏檢驗（Guardrail Backtest）</h3>' +
      '<p class="card-sub">' + esc(bt.coverage_note || '') + '</p></div>' +
      '<span class="window-badge window-badge-sm"><i aria-hidden="true"></i>' + esc((bt.start_date || '—') + ' ~ ' + (bt.end_date || '—')) + '・' + fmt.num(bt.total_days, 0) + ' 個已收盤日</span></header>' +
      '<h4 class="bt-sub">平衡 vs 嚴格模式：燈號觸發率比較<span>同一組門檻、同一段歷史，只差在整體燈號的彙總規則</span></h4>' +
      '<div class="bt-compare">' + btPolicyCol(comp.balanced, 'balanced', activeKey === 'balanced') + btPolicyCol(comp.strict, 'strict', activeKey === 'strict') + '</div>' +
      '<h4 class="bt-sub">紅／黃／綠燈隔日風險實測表<span>目前模式：' + esc(POLICY_SHORT[activeKey] || activeKey) + '</span></h4>' +
      table + mwHtml;
  }

  function renderPlaybook(g) {
    var pb = g.marketing_playbook || {};
    var host = $('#playbook');
    var items = [
      ['內容切角', pb.recommended_angle],
      ['敘事語氣', pb.recommended_tone],
      ['優先通路', pb.priority_channel],
      ['推播節奏', pb.push_cadence]
    ];
    host.innerHTML = '<header class="card-head"><div><h3 class="card-title">內容行銷作戰手冊</h3><p class="card-sub">依目前閘門燈號自動產生的推播建議</p></div>' + BP.lightPill(g.overall_status) + '</header>' +
      '<div class="pb-focus"><div class="k">建議主打話題</div><div class="v">' + esc(pb.top_topic_focus || '—') + '</div></div>' +
      '<div class="pb-items">' + items.map(function (it) {
        return '<div class="pb-item"><div class="k">' + esc(it[0]) + '</div><div class="v">' + esc(it[1] || '—') + '</div></div>';
      }).join('') + '</div>' +
      '<div class="disclaimer"><div class="disclaimer-head"><strong>⚠ 合規風險警語</strong>' +
      '<button class="btn btn-sm btn-ghost" type="button" id="btn-copy-disclaimer">一鍵複製警語</button></div>' +
      '<p id="disclaimer-text">' + esc(pb.compliance_disclaimer || '本內容僅供資訊參考，不構成任何投資建議。') + '</p></div>';
    $('#btn-copy-disclaimer').addEventListener('click', function () {
      var btn = this;
      BP.copyText($('#disclaimer-text').textContent).then(function () {
        btn.textContent = '已複製 ✓';
        BP.toast('合規警語已複製到剪貼簿', { type: 'success', timeout: 2500 });
        setTimeout(function () { btn.textContent = '一鍵複製警語'; }, 1800);
      }, function () {
        BP.toast('無法存取剪貼簿，請手動選取文字複製。', { type: 'error' });
      });
    });
  }

  /* ================================================================ Panel 5: SQL inspector */
  var GUARD_DEMO_SQL = '-- 示範：非唯讀語句將被後端安全機制攔截\nDELETE FROM media_posts WHERE sentiment_label = \'bearish\';';

  function initSql() {
    var ta = $('#sql-input');
    ta.addEventListener('input', function () { updateGutter(); syncActiveQuery(); });
    ta.addEventListener('scroll', function () { $('#sql-gutter').scrollTop = ta.scrollTop; });
    ta.addEventListener('keydown', function (e) {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); runSql(); }
    });
    $('#btn-sql-run').addEventListener('click', function () { runSql(); });
    $('#btn-sql-guard').addEventListener('click', function () {
      setActiveQuery(null);
      ta.value = GUARD_DEMO_SQL;
      updateGutter();
      $('#sql-title').textContent = '安全攔截示範';
      $('#sql-desc').textContent = '後端僅允許單一 SELECT / WITH 語句，任何寫入或結構變更都會被拒絕。';
      runSql();
    });
    $('#btn-sql-copy').addEventListener('click', function () {
      BP.copyText(ta.value).then(function () { BP.toast('SQL 已複製到剪貼簿', { type: 'success', timeout: 2200 }); },
        function () { BP.toast('無法存取剪貼簿', { type: 'error' }); });
    });
    $('#btn-sql-csv').addEventListener('click', function () {
      var r = state.sql.result;
      if (!r || !r.columns) return;
      BP.downloadCsv('sql_result_' + (state.sql.activeId || 'custom') + '.csv', r.columns, r.rows || []);
    });
    $('#sql-queries').addEventListener('click', function (e) {
      var b = e.target.closest('.sql-q');
      if (!b) return;
      var q = findQuery(b.getAttribute('data-id'));
      if (!q) return;
      setActiveQuery(q.id);
      ta.value = q.sql || '';
      ta.scrollTop = 0;
      updateGutter();
      $('#sql-title').textContent = q.title;
      $('#sql-desc').textContent = q.description || '';
      runSql();
    });
    updateGutter();
  }

  function findQuery(id) {
    for (var i = 0; i < state.sql.queries.length; i++) if (state.sql.queries[i].id === id) return state.sql.queries[i];
    return null;
  }

  function setActiveQuery(id) {
    state.sql.activeId = id;
    $$('#sql-queries .sql-q').forEach(function (b) {
      b.setAttribute('aria-current', b.getAttribute('data-id') === id ? 'true' : 'false');
    });
  }

  /** Once the user edits a preset, treat it as custom SQL. */
  function syncActiveQuery() {
    var q = findQuery(state.sql.activeId);
    if (q && $('#sql-input').value !== q.sql) {
      setActiveQuery(null);
      $('#sql-title').textContent = '自訂查詢（由「' + q.title + '」修改）';
    }
  }

  function updateGutter() {
    var lines = ($('#sql-input').value.match(/\n/g) || []).length + 1;
    var out = [];
    for (var i = 1; i <= lines; i++) out.push(i);
    $('#sql-gutter').textContent = out.join('\n');
    $('#sql-gutter').scrollTop = $('#sql-input').scrollTop;
  }

  function loadSqlQueries() {
    var host = $('#sql-queries');
    host.innerHTML = '<div class="empty-state">載入預置查詢…</div>';
    return BP.api('/api/sql-queries').then(function (d) {
      state.sql.queries = d.queries || [];
      host.innerHTML = state.sql.queries.length ? state.sql.queries.map(function (q) {
        return '<button type="button" class="sql-q" data-id="' + esc(q.id) + '" aria-current="false">' +
          '<span class="fn">' + esc(q.filename || q.id) + '</span><span class="t">' + esc(q.title) + '</span>' +
          '<span class="d">' + esc(q.description || '') + '</span></button>';
      }).join('') : emptyState('尚無預置查詢');
      if (state.sql.activeId) setActiveQuery(state.sql.activeId);
      state.loaded.sql = true;
    }).catch(function (err) {
      host.innerHTML = errorBlock(err, '預置查詢載入失敗');
    });
  }

  function runSql() {
    var ta = $('#sql-input');
    var sql = ta.value.trim();
    var meta = $('#sql-meta'), out = $('#sql-result'), btn = $('#btn-sql-run');
    if (!sql) {
      out.innerHTML = '<div class="sql-error"><strong>✕ 查詢內容為空</strong><p>請輸入一段 SELECT / WITH 唯讀查詢，或從左側選擇預置查詢。</p></div>';
      return;
    }
    var active = findQuery(state.sql.activeId);
    var body = active && active.sql === ta.value ? { query_id: active.id } : { sql: sql };
    btn.disabled = true;
    btn.setAttribute('aria-busy', 'true');
    meta.innerHTML = '<span class="badge">執行中…</span>';
    BP.api('/api/sql-queries/run', { method: 'POST', body: body }).then(function (r) {
      state.sql.result = r;
      $('#btn-sql-csv').disabled = !(r.rows && r.rows.length);
      meta.innerHTML = '<span class="badge badge-good">✓ ' + fmt.num(r.execution_ms, 1) + ' ms</span>' +
        '<span class="badge">' + fmt.num(r.row_count, 0) + ' 筆</span>' +
        (r.truncated ? '<span class="badge badge-warn">已截斷至前 ' + fmt.num(r.row_count, 0) + ' 筆</span>' : '');
      renderSqlTable(r);
    }).catch(function (err) {
      state.sql.result = null;
      $('#btn-sql-csv').disabled = true;
      var blocked = err.status === 400;
      meta.innerHTML = '<span class="badge badge-crit">' + (blocked ? '已攔截／錯誤' : '連線失敗') + '</span>';
      out.innerHTML = '<div class="sql-error"><strong>✕ ' + (blocked ? '查詢未執行：後端安全檢查或 SQL 錯誤' : '無法連線至後端') + '</strong><p>' + esc(err.message) + '</p></div>';
    }).then(function () {
      btn.disabled = false;
      btn.removeAttribute('aria-busy');
    });
  }

  function renderSqlTable(r) {
    var out = $('#sql-result');
    var cols = r.columns || [];
    var rows = r.rows || [];
    if (!cols.length) { out.innerHTML = emptyState('查詢成功，但沒有回傳任何欄位。'); return; }
    if (!rows.length) { out.innerHTML = emptyState('查詢成功，回傳 0 筆資料。'); return; }
    var isNumCol = cols.map(function (c) {
      return rows.every(function (row) { var v = row[c]; return v === null || v === undefined || typeof v === 'number'; });
    });
    var html = '<div class="table-wrap"><table class="data-table"><thead><tr><th class="n">#</th>' +
      cols.map(function (c, i) { return '<th' + (isNumCol[i] ? ' class="n"' : '') + '>' + esc(c) + '</th>'; }).join('') + '</tr></thead><tbody>';
    rows.forEach(function (row, ri) {
      html += '<tr><td class="n txt-dim">' + (ri + 1) + '</td>' + cols.map(function (c, i) {
        var v = row[c];
        if (v === null || v === undefined) return '<td class="null">NULL</td>';
        var s = String(v);
        return '<td' + (isNumCol[i] ? ' class="n"' : '') + ' title="' + esc(s.length > 60 ? s : '') + '">' + esc(s) + '</td>';
      }).join('') + '</tr>';
    });
    out.innerHTML = html + '</tbody></table></div>';
  }

  /* ================================================================ boot */
  function boot() {
    initTheme();
    initTabs();
    initRefresh();
    initMarket();
    initSentiment();
    initGuardrails();
    initSql();

    var h = location.hash.replace('#', '');
    var first = TABS.indexOf(h) >= 0 ? h : 'market';
    loadOverview().then(function () { activateTab(first, { noHash: !h }); });
    // Show the panel immediately while the overview is in flight.
    TABS.forEach(function (t) { $('#panel-' + t).hidden = t !== first; $('#tab-' + t).setAttribute('aria-selected', t === first ? 'true' : 'false'); });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot);
  else boot();
})(window);
