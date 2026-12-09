/* BTC Pulse Analytics — interactive Canvas K-line chart.
   紅漲綠跌 candles · 200 EMA · Fibonacci 0~1 (horizontal + oblique, right-axis tags) · volume ·
   MACD & RSI(14) sub-panels · wheel zoom / drag pan / dblclick reset · crosshair + tooltip · HiDPI. */
(function (global) {
  'use strict';

  var BP = global.BP;

  var MIN_VIS = 20;      // minimum bars in view
  var AXIS_W = 80;       // right price axis width
  var PAD_L = 8;
  var PANE_GAP = 10;
  var TIME_H = 26;
  var GOLDEN = { 0.5: true, 0.618: true };

  function KlineChart(host, opts) {
    this.host = host;
    this.opts = opts || {};
    this.candles = [];
    this.fib = null;
    this.interval = '4h';
    this.ind = { ema: true, fib: true, volume: true, macd: true, rsi: true };
    this.view = null;          // { count, end } — end is the (fractional) right-edge index
    this.hover = -1;
    this.pointerY = null;
    this.geo = null;
    this.drag = null;
    this._raf = 0;

    host.innerHTML = '';
    var c = document.createElement('canvas');
    c.tabIndex = 0;
    c.setAttribute('role', 'img');
    c.setAttribute('aria-label', 'BTC/USDT 互動式 K 線技術分析圖');
    host.appendChild(c);
    this.canvas = c;

    var self = this;
    this.ro = new ResizeObserver(function () { self._schedule(); });
    this.ro.observe(host);
    BP.onTheme(function () { self.render(); });

    c.addEventListener('pointerdown', function (e) { self._down(e); });
    c.addEventListener('pointermove', function (e) { self._move(e); });
    c.addEventListener('pointerup', function (e) { self._up(e); });
    c.addEventListener('pointercancel', function (e) { self._up(e); });
    c.addEventListener('pointerleave', function () { if (!self.drag) self._clearHover(); });
    c.addEventListener('blur', function () { self._clearHover(); });
    c.addEventListener('wheel', function (e) { self._wheel(e); }, { passive: false });
    c.addEventListener('dblclick', function () { self.resetView(); });
    c.addEventListener('keydown', function (e) { self._key(e); });
  }

  /* public API */
  KlineChart.prototype.setData = function (data, keepView) {
    data = data || {};
    var sameInterval = data.interval === this.interval;
    var prevN = this.candles.length;
    this.candles = data.candles || [];
    this.fib = data.fibonacci && data.fibonacci.levels && data.fibonacci.levels.length ? data.fibonacci : null;
    this.interval = data.interval || this.interval;
    this.hover = -1;
    this._timeIndex = null;
    if (!(keepView && sameInterval && this.view && prevN === this.candles.length)) this.view = null;
    this.render();
  };

  KlineChart.prototype.setIndicators = function (ind) {
    for (var k in ind) if (Object.prototype.hasOwnProperty.call(ind, k)) this.ind[k] = !!ind[k];
    this.render();
  };

  KlineChart.prototype.setLoading = function (on) { this.host.classList.toggle('is-loading', !!on); };

  KlineChart.prototype.zoom = function (dir) {
    if (dir === 'reset') { this.resetView(); return; }
    if (!this.geo) return;
    this._zoomAt((this.geo.L + this.geo.R) / 2, dir === 'in' ? 1 / 1.35 : 1.35);
  };

  KlineChart.prototype.resetView = function () {
    this.view = null;
    this.render();
  };

  /* view math */
  KlineChart.prototype._defaultView = function (plotW) {
    var n = this.candles.length;
    var want = BP.clamp(Math.round(plotW / 8), 40, 150);
    var count = Math.max(MIN_VIS, Math.min(n + 3, want));
    return { count: count, end: n + 3 };
  };

  KlineChart.prototype._clampView = function () {
    var v = this.view, n = this.candles.length;
    if (!v) return;
    v.count = BP.clamp(v.count, MIN_VIS, Math.max(MIN_VIS, n + 12));
    var minEnd = Math.min(n, v.count) * 0.35;
    var maxEnd = n + Math.max(3, v.count * 0.25);
    v.end = BP.clamp(v.end, minEnd, maxEnd);
  };

  KlineChart.prototype._zoomAt = function (mx, factor) {
    var g = this.geo, v = this.view;
    if (!g || !v) return;
    var anchor = (v.end - v.count) + (mx - g.L) / g.bw;
    var nc = BP.clamp(v.count * factor, MIN_VIS, Math.max(MIN_VIS, this.candles.length + 12));
    v.end = anchor + (v.end - anchor) * (nc / v.count);
    v.count = nc;
    this._clampView();
    this._schedule();
  };

  KlineChart.prototype._indexAt = function (mx) {
    var g = this.geo, v = this.view;
    if (!g || mx < g.L || mx > g.R) return -1;
    var i = Math.floor((v.end - v.count) + (mx - g.L) / g.bw);
    if (i < 0 || i >= this.candles.length) return -1;
    return i;
  };

  KlineChart.prototype._timeToIndex = function (t) {
    if (t === null || t === undefined) return -1;
    if (!this._timeIndex) {
      var m = {};
      this.candles.forEach(function (c, i) { m[String(c.open_time)] = i; });
      this._timeIndex = m;
    }
    var hit = this._timeIndex[String(t)];
    if (hit !== undefined) return hit;
    // fallback: nearest by parsed timestamp
    var d = BP.parseTime(t);
    if (!d) return -1;
    var ts = d.getTime(), best = -1, bestDiff = Infinity;
    for (var i = 0; i < this.candles.length; i++) {
      var cd = BP.parseTime(this.candles[i].open_time);
      if (!cd) continue;
      var diff = Math.abs(cd.getTime() - ts);
      if (diff < bestDiff) { bestDiff = diff; best = i; }
    }
    return best;
  };

  /* events */
  KlineChart.prototype._schedule = function () {
    var self = this;
    if (this._raf) return;
    this._raf = requestAnimationFrame(function () { self._raf = 0; self.render(); });
  };

  KlineChart.prototype._local = function (e) {
    var r = this.canvas.getBoundingClientRect();
    return { x: e.clientX - r.left, y: e.clientY - r.top };
  };

  KlineChart.prototype._down = function (e) {
    if (e.button !== 0 || !this.geo) return;
    this.drag = { x: e.clientX, end: this.view.end, moved: false, id: e.pointerId };
    try { this.canvas.setPointerCapture(e.pointerId); } catch (err) { /* ignore */ }
  };

  KlineChart.prototype._move = function (e) {
    if (!this.geo) return;
    var p = this._local(e);
    if (this.drag) {
      var dx = e.clientX - this.drag.x;
      if (!this.drag.moved && Math.abs(dx) > 3) {
        this.drag.moved = true;
        this.canvas.classList.add('dragging');
        BP.tip.hide();
      }
      if (this.drag.moved) {
        this.view.end = this.drag.end - dx / this.geo.bw;
        this._clampView();
        this.hover = -1;
        this._schedule();
        return;
      }
    }
    var i = this._indexAt(p.x);
    this.pointerY = p.y;
    this.hover = i;
    this._schedule();
    if (i >= 0) BP.tip.show(this._tooltip(i), e.clientX, e.clientY);
    else BP.tip.hide();
  };

  KlineChart.prototype._up = function (e) {
    if (!this.drag) return;
    try { this.canvas.releasePointerCapture(this.drag.id); } catch (err) { /* ignore */ }
    this.canvas.classList.remove('dragging');
    this.drag = null;
    if (e && e.type === 'pointerup') this._move(e);
  };

  KlineChart.prototype._clearHover = function () {
    BP.tip.hide();
    if (this.hover !== -1) { this.hover = -1; this.pointerY = null; this._schedule(); }
  };

  KlineChart.prototype._wheel = function (e) {
    if (!this.geo) return;
    e.preventDefault();
    var p = this._local(e);
    var delta = e.deltaY || e.deltaX;
    if (!delta) return;
    this._zoomAt(p.x, delta > 0 ? 1.12 : 1 / 1.12);
    BP.tip.hide();
  };

  KlineChart.prototype._key = function (e) {
    var n = this.candles.length;
    if (!n || !this.geo) return;
    var i = this.hover;
    var v = this.view;
    switch (e.key) {
      case 'ArrowRight': i = i < 0 ? n - 1 : Math.min(n - 1, i + 1); break;
      case 'ArrowLeft': i = i < 0 ? n - 1 : Math.max(0, i - 1); break;
      case 'Home': i = Math.max(0, Math.ceil(v.end - v.count)); break;
      case 'End': i = n - 1; break;
      case '+': case '=': this.zoom('in'); e.preventDefault(); return;
      case '-': case '_': this.zoom('out'); e.preventDefault(); return;
      case '0': this.resetView(); e.preventDefault(); return;
      case 'Escape': this._clearHover(); return;
      default: return;
    }
    e.preventDefault();
    // keep crosshair inside the view
    if (i < v.end - v.count) v.end = i + v.count - 0.5;
    if (i > v.end - 1) v.end = i + 1.5;
    this._clampView();
    this.hover = i;
    this.pointerY = null;
    this.render();
    var r = this.canvas.getBoundingClientRect();
    var g = this.geo;
    BP.tip.show(this._tooltip(i), r.left + g.x(i), r.top + g.py(this.candles[i].close));
  };

  /* text helpers */
  KlineChart.prototype._timeLabel = function (t, full) {
    if (full) return BP.fmtTime(t, this.interval === '1d' ? 'week' : 'full');
    return BP.fmtTime(t, this.interval === '1d' ? 'md' : 'mdhm');
  };

  function changePct(c, prev) {
    if (!prev || !prev.close) return null;
    return (c.close - prev.close) / prev.close * 100;
  }

  KlineChart.prototype._tooltip = function (i) {
    var c = this.candles[i], prev = this.candles[i - 1];
    var t = BP.tokens();
    var up = c.close >= c.open;
    var cls = up ? 'txt-up' : 'txt-down';
    var ch = changePct(c, prev);
    var html = '<div class="tt-head"><span>' + BP.esc(this._timeLabel(c.open_time, true)) + '</span><span class="txt-dim">' +
      BP.esc(this.interval) + '</span></div>';
    html += BP.tipRow('開盤', BP.fmt.price(c.open));
    html += BP.tipRow('最高', BP.fmt.price(c.high));
    html += BP.tipRow('最低', BP.fmt.price(c.low));
    html += BP.tipRow('收盤', BP.fmt.price(c.close), null, cls);
    html += BP.tipRow('漲跌幅', BP.arrow(ch) + BP.fmt.pct(ch), null, BP.trendClass(ch));
    html += BP.tipRow('成交量', BP.fmt.num(c.volume, 2) + ' BTC');
    html += '<div class="tt-sep"></div>';
    html += BP.tipRow('200 EMA', BP.fmt.price(c.ema200), t.s1);
    html += BP.tipRow('RSI(14)', BP.fmt.num(c.rsi14, 2), t.rsi);
    html += BP.tipRow('MACD', BP.fmt.num(c.macd, 2), t.s1);
    html += BP.tipRow('Signal', BP.fmt.num(c.macd_signal, 2), t.s2);
    html += BP.tipRow('Histogram', BP.fmt.signed(c.macd_hist, 2), null, BP.trendClass(c.macd_hist));
    return html;
  };

  KlineChart.prototype._legend = function () {
    var el = this.opts.legendEl;
    if (!el) return;
    var n = this.candles.length;
    if (!n) { el.innerHTML = ''; return; }
    var i = this.hover >= 0 ? this.hover : n - 1;
    var c = this.candles[i];
    var t = BP.tokens();
    var cls = c.close >= c.open ? 'txt-up' : 'txt-down';
    var ch = changePct(c, this.candles[i - 1]);
    var parts = [
      '<span class="lg">' + BP.esc(this._timeLabel(c.open_time, true)) + '</span>',
      '<span class="lg">開 <b>' + BP.fmt.price(c.open) + '</b></span>',
      '<span class="lg">高 <b>' + BP.fmt.price(c.high) + '</b></span>',
      '<span class="lg">低 <b>' + BP.fmt.price(c.low) + '</b></span>',
      '<span class="lg">收 <b class="' + cls + '">' + BP.fmt.price(c.close) + '</b></span>',
      '<span class="lg ' + BP.trendClass(ch) + '">' + BP.arrow(ch) + BP.fmt.pct(ch) + '</span>'
    ];
    if (this.ind.ema) {
      parts.push('<span class="lg"><i class="lg-line" style="background:' + t.s1 + '"></i>200 EMA <b>' + BP.fmt.price(c.ema200) + '</b></span>');
    }
    if (this.ind.fib && this.fib) {
      parts.push('<span class="lg"><i class="lg-dash" style="border-color:' + t.fib + '"></i>斐波那契 <b>' +
        BP.fmt.price(this.fib.start_price) + ' → ' + BP.fmt.price(this.fib.end_price) + '</b></span>');
    }
    el.innerHTML = parts.join('');
  };

  /* drawing helpers */
  function hline(ctx, x1, x2, y, color, dash, width) {
    ctx.save();
    if (dash) ctx.setLineDash(dash);
    ctx.strokeStyle = color;
    ctx.lineWidth = width || 1;
    var yy = Math.round(y) + 0.5;
    ctx.beginPath(); ctx.moveTo(x1, yy); ctx.lineTo(x2, yy); ctx.stroke();
    ctx.restore();
  }

  function roundRect(ctx, x, y, w, h, r) {
    ctx.beginPath();
    ctx.moveTo(x + r, y);
    ctx.lineTo(x + w - r, y); ctx.quadraticCurveTo(x + w, y, x + w, y + r);
    ctx.lineTo(x + w, y + h - r); ctx.quadraticCurveTo(x + w, y + h, x + w - r, y + h);
    ctx.lineTo(x + r, y + h); ctx.quadraticCurveTo(x, y + h, x, y + h - r);
    ctx.lineTo(x, y + r); ctx.quadraticCurveTo(x, y, x + r, y);
    ctx.closePath();
  }

  function axisTag(ctx, t, x, y, text, bg, fg) {
    ctx.font = '600 11px ' + t.font;
    var w = Math.min(AXIS_W - 6, ctx.measureText(text).width + 12);
    roundRect(ctx, x + 2, y - 9, w, 18, 4);
    ctx.fillStyle = t.surface; ctx.fill();
    ctx.fillStyle = bg; ctx.fill();
    ctx.fillStyle = fg;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ctx.fillText(text, x + 8, y + 0.5);
  }

  function linePath(ctx, i0, i1, x, y, get) {
    var started = false;
    ctx.beginPath();
    for (var i = i0; i <= i1; i++) {
      var v = get(i);
      if (!BP.isNum(v)) { started = false; continue; }
      if (!started) { ctx.moveTo(x(i), y(v)); started = true; } else ctx.lineTo(x(i), y(v));
    }
  }

  function priceFmtForStep(step) {
    var d = BP.stepDecimals(step);
    return function (v) { return BP.fmt.num(v, d); };
  }

  /* render */
  KlineChart.prototype.render = function () {
    var w = this.host.clientWidth;
    if (!w) return;
    var t = BP.tokens();
    var n = this.candles.length;
    var ind = this.ind;

    // ---- layout
    var narrow = w < 640;
    var mainH = narrow ? 260 : BP.clamp(Math.round(w * 0.38), 300, 440);
    var subH = narrow ? 86 : 104;
    var y = 8;
    var main = { t: y, b: y + mainH };
    y = main.b;
    var macdP = null, rsiP = null;
    if (ind.macd) { macdP = { t: y + PANE_GAP, b: y + PANE_GAP + subH }; y = macdP.b; }
    if (ind.rsi) { rsiP = { t: y + PANE_GAP, b: y + PANE_GAP + subH - 8 }; y = rsiP.b; }
    var h = y + TIME_H;
    var L = PAD_L, R = w - AXIS_W;

    var ctx = BP.fitCanvas(this.canvas, w, h);

    if (!n) {
      this.geo = null;
      ctx.fillStyle = t.ink3;
      ctx.font = '13px ' + t.font;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText('尚無 K 線資料，請先執行「即時爬取最新資料」。', w / 2, Math.min(h, 360) / 2);
      this._legend();
      return;
    }

    if (!this.view) this.view = this._defaultView(R - L);
    this._clampView();
    var v = this.view;
    var bw = (R - L) / v.count;
    var startF = v.end - v.count;
    var x = function (i) { return L + (i + 0.5 - startF) * bw; };
    var i0 = Math.max(0, Math.floor(startF));
    var i1 = Math.min(n - 1, Math.ceil(v.end));
    var C = this.candles;

    // ---- price domain (visible window)
    var lo = Infinity, hi = -Infinity, vmax = 0;
    for (var i = i0; i <= i1; i++) {
      var c = C[i];
      if (c.low < lo) lo = c.low;
      if (c.high > hi) hi = c.high;
      if (ind.ema && BP.isNum(c.ema200)) { lo = Math.min(lo, c.ema200); hi = Math.max(hi, c.ema200); }
      if (c.volume > vmax) vmax = c.volume;
    }
    if (!isFinite(lo)) { lo = C[n - 1].low; hi = C[n - 1].high; }
    var fib = ind.fib ? this.fib : null;
    if (fib) {
      var baseSpan = (hi - lo) || hi * 0.01 || 1;
      fib.levels.forEach(function (lv) {
        // include levels that are reasonably close; far-away manual levels are clipped instead of squashing candles
        if (lv.price >= lo - baseSpan * 0.8 && lv.price <= hi + baseSpan * 0.8) {
          lo = Math.min(lo, lv.price); hi = Math.max(hi, lv.price);
        }
      });
    }
    var span = (hi - lo) || hi * 0.01 || 1;
    lo -= span * 0.06; hi += span * 0.08;

    var volH = ind.volume ? Math.round(mainH * 0.2) : 0;
    var priceB = main.b - (ind.volume ? Math.round(mainH * 0.12) : 0) - 4;
    var priceT = main.t + 6;
    var py = function (p) { return priceT + (hi - p) / (hi - lo) * (priceB - priceT); };
    var pyInv = function (yy) { return hi - (yy - priceT) / (priceB - priceT) * (hi - lo); };

    this.geo = { L: L, R: R, bw: bw, x: x, py: py, main: main, macd: macdP, rsi: rsiP, h: h };

    var ticks = BP.niceTicks(lo, hi, narrow ? 4 : 6);
    var pFmt = priceFmtForStep(ticks.step);

    // ---- time grid (shared by all panes)
    var stepBars = Math.max(1, Math.ceil((narrow ? 80 : 96) / bw));
    var gridIdx = [];
    for (i = Math.ceil(i0 / stepBars) * stepBars; i <= i1; i += stepBars) gridIdx.push(i);
    var paneList = [main, macdP, rsiP].filter(Boolean);
    var bottom = paneList[paneList.length - 1].b;

    ctx.strokeStyle = t.grid;
    ctx.lineWidth = 1;
    gridIdx.forEach(function (gi) {
      var gx = Math.round(x(gi)) + 0.5;
      if (gx < L || gx > R) return;
      paneList.forEach(function (p) {
        ctx.beginPath(); ctx.moveTo(gx, p.t); ctx.lineTo(gx, p.b); ctx.stroke();
      });
    });

    // ---- price grid + axis labels
    ctx.font = '11px ' + t.font;
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'left';
    ticks.ticks.forEach(function (tv) {
      var ty = py(tv);
      if (ty < main.t + 4 || ty > main.b - 4) return;
      hline(ctx, L, R, ty, t.grid);
      ctx.fillStyle = t.ink3;
      ctx.fillText(pFmt(tv), R + 8, ty);
    });

    // pane frames
    paneList.forEach(function (p) {
      hline(ctx, L, R, p.b, t.axis);
      ctx.strokeStyle = t.axis;
      ctx.beginPath(); ctx.moveTo(Math.round(R) + 0.5, p.t); ctx.lineTo(Math.round(R) + 0.5, p.b); ctx.stroke();
    });

    // ================= main pane (clipped)
    ctx.save();
    ctx.beginPath(); ctx.rect(L, main.t, R - L, main.b - main.t); ctx.clip();

    // volume
    if (ind.volume && vmax > 0) {
      var vbw = Math.max(1, bw * 0.68);
      for (i = i0; i <= i1; i++) {
        c = C[i];
        var vh = c.volume / vmax * volH;
        ctx.fillStyle = BP.alpha(c.close >= c.open ? t.up : t.down, 0.28);
        ctx.fillRect(x(i) - vbw / 2, main.b - vh, vbw, vh);
      }
    }

    // fibonacci: golden zone wash, horizontal levels, oblique baseline
    var fibTags = [];
    if (fib) {
      var lv382 = null, lv618 = null;
      fib.levels.forEach(function (lv) {
        if (Math.abs(lv.ratio - 0.382) < 1e-6) lv382 = lv;
        if (Math.abs(lv.ratio - 0.618) < 1e-6) lv618 = lv;
      });
      if (lv382 && lv618) {
        var ya = py(lv382.price), yb = py(lv618.price);
        ctx.fillStyle = BP.alpha(t.fib, 0.06);
        ctx.fillRect(L, Math.min(ya, yb), R - L, Math.abs(yb - ya));
      }
      ctx.font = '600 10.5px ' + t.mono;
      fib.levels.forEach(function (lv) {
        var ly = py(lv.price);
        var golden = GOLDEN[lv.ratio];
        var edge = lv.ratio === 0 || lv.ratio === 1;
        hline(ctx, L, R, ly, BP.alpha(t.fib, golden || edge ? 0.9 : 0.55), edge ? null : [5, 4], golden ? 1.4 : 1);
        ctx.fillStyle = BP.alpha(t.fib, 0.95);
        ctx.textAlign = 'left';
        ctx.textBaseline = 'bottom';
        ctx.fillText(lv.label || String(lv.ratio), L + 6, ly - 2);
        if (ly >= main.t && ly <= main.b) fibTags.push({ y: ly, text: BP.fmt.price(lv.price), ratio: lv.ratio });
      });
      var si = this._timeToIndex(fib.start_time), ei = this._timeToIndex(fib.end_time);
      if (si >= 0 && ei >= 0) {
        var sx = x(si), sy = py(fib.start_price), ex = x(ei), ey = py(fib.end_price);
        ctx.save();
        ctx.strokeStyle = t.fib;
        ctx.lineWidth = 1.6;
        ctx.setLineDash([7, 4]);
        ctx.beginPath(); ctx.moveTo(sx, sy); ctx.lineTo(ex, ey); ctx.stroke();
        ctx.restore();
        [[sx, sy, '0'], [ex, ey, '1']].forEach(function (pt) {
          ctx.beginPath(); ctx.arc(pt[0], pt[1], 4.5, 0, Math.PI * 2);
          ctx.fillStyle = t.fib; ctx.fill();
          ctx.lineWidth = 2; ctx.strokeStyle = t.surface; ctx.stroke();
        });
      }
    }

    // candles — 紅漲綠跌
    var bodyW = Math.max(1, Math.min(bw * 0.68, 18));
    for (i = i0; i <= i1; i++) {
      c = C[i];
      var cx = Math.round(x(i)) + 0.5;
      var col = c.close >= c.open ? t.up : t.down;
      ctx.strokeStyle = col;
      ctx.fillStyle = col;
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(cx, py(c.high)); ctx.lineTo(cx, py(c.low)); ctx.stroke();
      if (bw >= 3) {
        var yo = py(c.open), yc = py(c.close);
        var top = Math.min(yo, yc), bh = Math.max(1, Math.abs(yc - yo));
        ctx.fillRect(Math.round(cx - bodyW / 2), top, Math.max(1, Math.round(bodyW)), bh);
      }
    }

    // 200 EMA
    if (ind.ema) {
      ctx.strokeStyle = t.s1;
      ctx.lineWidth = 1.8;
      ctx.lineJoin = 'round';
      linePath(ctx, Math.max(0, i0 - 1), Math.min(n - 1, i1 + 1), x, py, function (k) { return C[k].ema200; });
      ctx.stroke();
    }

    // last price line
    var last = C[n - 1];
    var lastCol = last.close >= last.open ? t.up : t.down;
    hline(ctx, L, R, py(last.close), BP.alpha(lastCol, 0.65), [2, 3]);

    ctx.restore();

    // pane title (main)
    ctx.font = '600 11px ' + t.font;
    ctx.fillStyle = t.ink3;
    ctx.textAlign = 'right';
    ctx.textBaseline = 'top';
    ctx.fillText('BTC/USDT · ' + this.interval, R - 8, main.t + 4);

    // ---- right-axis tags: fibonacci (de-overlapped) + last price
    if (fibTags.length) {
      fibTags.sort(function (a, b) { return a.y - b.y; });
      for (i = 1; i < fibTags.length; i++) {
        if (fibTags[i].y - fibTags[i - 1].y < 19) fibTags[i].y = fibTags[i - 1].y + 19;
      }
      fibTags.forEach(function (ft) {
        if (ft.y > main.b - 6) return;
        axisTag(ctx, t, R, ft.y, ft.text, BP.alpha(t.fib, GOLDEN[ft.ratio] ? 0.32 : 0.18), t.ink);
      });
    }
    var ly2 = py(last.close);
    if (ly2 >= main.t && ly2 <= main.b) axisTag(ctx, t, R, ly2, BP.fmt.price(last.close), lastCol, '#fff');

    // ================= MACD pane
    if (macdP) this._drawMacd(ctx, t, macdP, L, R, x, i0, i1, bw);

    // ================= RSI pane
    if (rsiP) this._drawRsi(ctx, t, rsiP, L, R, x, i0, i1);

    // ---- time axis
    ctx.font = '11px ' + t.font;
    ctx.fillStyle = t.ink3;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    var self = this;
    gridIdx.forEach(function (gi) {
      var gx = x(gi);
      if (gx < L + 20 || gx > R - 20) return;
      ctx.fillText(self._timeLabel(C[gi].open_time), gx, bottom + 7);
    });

    // ---- crosshair
    if (this.hover >= 0 && this.hover < n) {
      var hc = C[this.hover];
      var hx = Math.round(x(this.hover)) + 0.5;
      ctx.save();
      ctx.strokeStyle = BP.alpha(t.ink2, 0.7);
      ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(hx, main.t); ctx.lineTo(hx, bottom); ctx.stroke();
      ctx.restore();

      var cy = this.pointerY;
      var tagText = null, tagY = null;
      if (cy === null || cy === undefined) {
        cy = py(hc.close);
        tagText = BP.fmt.price(hc.close);
      }
      tagY = cy;
      if (cy >= main.t && cy <= main.b) {
        if (tagText === null) tagText = BP.fmt.price(pyInv(cy));
      } else if (macdP && cy >= macdP.t && cy <= macdP.b) {
        tagText = BP.fmt.num(macdP.inv(cy), 2);
      } else if (rsiP && cy >= rsiP.t && cy <= rsiP.b) {
        tagText = BP.fmt.num(rsiP.inv(cy), 1);
      } else {
        tagText = null;
      }
      if (tagText !== null) {
        ctx.save();
        ctx.strokeStyle = BP.alpha(t.ink2, 0.7);
        ctx.setLineDash([3, 3]);
        ctx.beginPath(); ctx.moveTo(L, Math.round(tagY) + 0.5); ctx.lineTo(R, Math.round(tagY) + 0.5); ctx.stroke();
        ctx.restore();
        axisTag(ctx, t, R, tagY, tagText, t.ink, t.surface);
      }
      // dot on close
      ctx.beginPath(); ctx.arc(x(this.hover), py(hc.close), 3.5, 0, Math.PI * 2);
      ctx.fillStyle = hc.close >= hc.open ? t.up : t.down; ctx.fill();
      ctx.lineWidth = 1.5; ctx.strokeStyle = t.surface; ctx.stroke();

      // time tag
      var tt = this._timeLabel(hc.open_time, true);
      ctx.font = '600 11px ' + t.font;
      var tw = ctx.measureText(tt).width + 14;
      var tx = BP.clamp(x(this.hover) - tw / 2, L, R - tw);
      roundRect(ctx, tx, bottom + 3, tw, 19, 4);
      ctx.fillStyle = t.ink; ctx.fill();
      ctx.fillStyle = t.surface;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(tt, tx + tw / 2, bottom + 12.5);
    }

    this.canvas.setAttribute('aria-label', 'BTC/USDT ' + this.interval + ' K 線圖，最新收盤 ' + BP.fmt.price(last.close) +
      ' USDT，顯示 ' + Math.max(0, i1 - i0 + 1) + ' 根 K 線');
    this._legend();
  };

  KlineChart.prototype._paneTitle = function (ctx, t, p, L, items) {
    var xx = L + 6;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'top';
    items.forEach(function (it) {
      ctx.font = (it.bold ? '600 ' : '') + '11px ' + t.font;
      ctx.fillStyle = it.color || t.ink3;
      ctx.fillText(it.text, xx, p.t + 4);
      xx += ctx.measureText(it.text).width + 10;
    });
  };

  KlineChart.prototype._drawMacd = function (ctx, t, p, L, R, x, i0, i1, bw) {
    var C = this.candles, n = C.length;
    var lo = 0, hi = 0;
    for (var i = i0; i <= i1; i++) {
      var c = C[i];
      [c.macd, c.macd_signal, c.macd_hist].forEach(function (vv) {
        if (BP.isNum(vv)) { lo = Math.min(lo, vv); hi = Math.max(hi, vv); }
      });
    }
    if (hi === lo) { hi += 1; lo -= 1; }
    var pad = (hi - lo) * 0.12;
    lo -= pad; hi += pad;
    var top = p.t + 18, bot = p.b - 4;
    var y = function (vv) { return top + (hi - vv) / (hi - lo) * (bot - top); };
    p.inv = function (yy) { return hi - (yy - top) / (bot - top) * (hi - lo); };

    // axis labels
    var ticks = BP.niceTicks(lo, hi, 3);
    var dec = BP.stepDecimals(ticks.step);
    ctx.font = '11px ' + t.font;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    ticks.ticks.forEach(function (tv) {
      var ty = y(tv);
      if (ty < top || ty > bot) return;
      hline(ctx, L, R, ty, t.grid);
      ctx.fillStyle = t.ink3;
      ctx.fillText(BP.fmt.num(tv, dec), R + 8, ty);
    });

    ctx.save();
    ctx.beginPath(); ctx.rect(L, p.t, R - L, p.b - p.t); ctx.clip();
    var y0 = y(0);
    hline(ctx, L, R, y0, t.axis);
    var hbw = Math.max(1, Math.min(bw * 0.62, 14));
    for (i = i0; i <= i1; i++) {
      var hv = C[i].macd_hist;
      if (!BP.isNum(hv)) continue;
      var pv = i > 0 ? C[i - 1].macd_hist : null;
      var growing = !BP.isNum(pv) || Math.abs(hv) >= Math.abs(pv);
      ctx.fillStyle = BP.alpha(hv >= 0 ? t.up : t.down, growing ? 0.85 : 0.42);
      var ye = y(hv);
      ctx.fillRect(x(i) - hbw / 2, Math.min(y0, ye), hbw, Math.max(1, Math.abs(ye - y0)));
    }
    var a = Math.max(0, i0 - 1), b = Math.min(n - 1, i1 + 1);
    ctx.lineWidth = 1.5;
    ctx.lineJoin = 'round';
    ctx.strokeStyle = t.s1;
    linePath(ctx, a, b, x, y, function (k) { return C[k].macd; });
    ctx.stroke();
    ctx.strokeStyle = t.s2;
    linePath(ctx, a, b, x, y, function (k) { return C[k].macd_signal; });
    ctx.stroke();
    ctx.restore();

    var c2 = C[this.hover >= 0 ? this.hover : n - 1];
    this._paneTitle(ctx, t, p, L, [
      { text: 'MACD (12, 26, 9)', bold: true, color: t.ink2 },
      { text: 'MACD ' + BP.fmt.num(c2.macd, 2), color: t.s1 },
      { text: 'Signal ' + BP.fmt.num(c2.macd_signal, 2), color: t.s2 },
      { text: 'Hist ' + BP.fmt.signed(c2.macd_hist, 2), color: BP.isNum(c2.macd_hist) && c2.macd_hist < 0 ? t.down : t.up }
    ]);
  };

  KlineChart.prototype._drawRsi = function (ctx, t, p, L, R, x, i0, i1) {
    var C = this.candles, n = C.length;
    var top = p.t + 18, bot = p.b - 4;
    var y = function (vv) { return top + (100 - vv) / 100 * (bot - top); };
    p.inv = function (yy) { return 100 - (yy - top) / (bot - top) * 100; };

    // 30~70 band + guides
    ctx.fillStyle = BP.alpha(t.rsi, 0.06);
    ctx.fillRect(L, y(70), R - L, y(30) - y(70));
    hline(ctx, L, R, y(70), BP.alpha(t.up, 0.75), [4, 4]);
    hline(ctx, L, R, y(30), BP.alpha(t.down, 0.75), [4, 4]);
    hline(ctx, L, R, y(50), t.grid);
    ctx.font = '11px ' + t.font;
    ctx.textAlign = 'left';
    ctx.textBaseline = 'middle';
    [[70, t.up], [50, t.ink3], [30, t.down]].forEach(function (g) {
      ctx.fillStyle = g[1];
      ctx.fillText(String(g[0]), R + 8, y(g[0]));
    });

    ctx.save();
    ctx.beginPath(); ctx.rect(L, p.t, R - L, p.b - p.t); ctx.clip();
    ctx.strokeStyle = t.rsi;
    ctx.lineWidth = 1.6;
    ctx.lineJoin = 'round';
    linePath(ctx, Math.max(0, i0 - 1), Math.min(n - 1, i1 + 1), x, y, function (k) { return C[k].rsi14; });
    ctx.stroke();
    ctx.restore();

    var c2 = C[this.hover >= 0 ? this.hover : n - 1];
    var rv = c2.rsi14;
    var state = !BP.isNum(rv) ? '' : rv >= 70 ? '超買' : rv <= 30 ? '超賣' : '中性';
    this._paneTitle(ctx, t, p, L, [
      { text: 'RSI (14)', bold: true, color: t.ink2 },
      { text: BP.fmt.num(rv, 2) + (state ? '・' + state : ''), color: t.rsi }
    ]);
  };

  /* factory */
  BP.KlineChart = KlineChart;
  BP.kline = function (host, opts) {
    if (!host._bpKline) host._bpKline = new KlineChart(host, opts);
    else if (opts) host._bpKline.opts = opts;
    return host._bpKline;
  };
})(window);
