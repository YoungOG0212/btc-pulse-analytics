/* BTC Pulse Analytics — generic Canvas charts: LineChart (crosshair) and BarChart (per-mark hover). */
(function (global) {
  'use strict';

  var BP = global.BP;

  /* ================================================================ Base */
  function BaseChart(host, opts) {
    this.host = host;
    this.opts = opts || {};
    this.data = null;
    this.hover = -1;
    this.geo = null;

    host.innerHTML = '';
    var c = document.createElement('canvas');
    c.setAttribute('role', 'img');
    c.tabIndex = 0;
    if (this.opts.ariaLabel) c.setAttribute('aria-label', this.opts.ariaLabel);
    host.appendChild(c);
    this.canvas = c;

    var self = this;
    this._raf = 0;
    this.ro = new ResizeObserver(function () { self.render(); });
    this.ro.observe(host);

    c.addEventListener('pointermove', function (e) { self._pointer(e); });
    c.addEventListener('pointerleave', function () { self._leave(); });
    c.addEventListener('blur', function () { self._leave(); });
    c.addEventListener('keydown', function (e) { self._key(e); });
    BP.onTheme(function () { self.render(); });
  }

  BaseChart.prototype.setData = function (data) {
    this.data = data;
    this.hover = -1;
    this.render();
  };

  BaseChart.prototype.render = function () {
    var w = this.host.clientWidth;
    if (!w || !this.data) return;
    var h = typeof this.opts.height === 'function' ? this.opts.height(w) : (this.opts.height || 240);
    this.w = w; this.h = h;
    var ctx = BP.fitCanvas(this.canvas, w, h);
    this.draw(ctx, w, h, BP.tokens());
  };

  BaseChart.prototype._schedule = function () {
    var self = this;
    if (this._raf) return;
    this._raf = requestAnimationFrame(function () { self._raf = 0; self.render(); });
  };

  BaseChart.prototype._leave = function () {
    if (this.hover !== -1) { this.hover = -1; this._schedule(); }
    BP.tip.hide();
  };

  BaseChart.prototype._pointer = function (e) {
    if (!this.geo || !this.data) return;
    var r = this.canvas.getBoundingClientRect();
    var i = this.indexAt(e.clientX - r.left, e.clientY - r.top);
    if (i !== this.hover) { this.hover = i; this._schedule(); }
    if (i >= 0 && this.opts.tooltip) BP.tip.show(this.opts.tooltip(i, this.data), e.clientX, e.clientY);
    else BP.tip.hide();
  };

  BaseChart.prototype._key = function (e) {
    if (!this.geo || !this.data) return;
    var n = this.count();
    if (!n) return;
    var i = this.hover;
    if (e.key === 'ArrowRight') i = i < 0 ? 0 : Math.min(n - 1, i + 1);
    else if (e.key === 'ArrowLeft') i = i < 0 ? n - 1 : Math.max(0, i - 1);
    else if (e.key === 'Home') i = 0;
    else if (e.key === 'End') i = n - 1;
    else if (e.key === 'Escape') { this._leave(); return; }
    else return;
    e.preventDefault();
    this.hover = i;
    this.render();
    var r = this.canvas.getBoundingClientRect();
    var p = this.anchorOf(i);
    if (this.opts.tooltip) BP.tip.show(this.opts.tooltip(i, this.data), r.left + p.x, r.top + p.y);
  };

  function drawYGrid(ctx, t, ticks, y, left, right, fmt) {
    ctx.font = '11px ' + t.font;
    ctx.textBaseline = 'middle';
    ctx.textAlign = 'right';
    ticks.forEach(function (v) {
      var yy = Math.round(y(v)) + 0.5;
      ctx.strokeStyle = t.grid;
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(left, yy); ctx.lineTo(right, yy); ctx.stroke();
      ctx.fillStyle = t.ink3;
      ctx.fillText(fmt(v), left - 8, yy);
    });
  }

  function niceDomain(lo, hi, count) {
    if (!(hi > lo)) { lo -= 1; hi += 1; }
    var nt = BP.niceTicks(lo, hi, count);
    var step = nt.step;
    var a = Math.floor(lo / step + 1e-9) * step;
    var b = Math.ceil(hi / step - 1e-9) * step;
    if (a === b) b = a + step;
    var ticks = [];
    for (var v = a; v <= b + step * 1e-9; v += step) ticks.push(Number(v.toFixed(10)));
    return { lo: a, hi: b, ticks: ticks, step: step };
  }
  BP.niceDomain = niceDomain;

  /* ================================================================ LineChart
     data: { labels: [], values: [], color: token name, yFmt(v), refLines: [{v,label}],
             zeroLine: bool, yMin, yMax, bands: [{from,to,token,alpha}], lastLabel(v) } */
  function LineChart(host, opts) { BaseChart.call(this, host, opts); }
  LineChart.prototype = Object.create(BaseChart.prototype);
  LineChart.prototype.constructor = LineChart;

  LineChart.prototype.count = function () { return this.data ? this.data.values.length : 0; };

  LineChart.prototype.indexAt = function (mx) {
    var g = this.geo, n = this.count();
    if (!n || mx < g.l - 10 || mx > g.r + 10) return -1;
    if (n === 1) return 0;
    return BP.clamp(Math.round((mx - g.l) / g.dx), 0, n - 1);
  };
  LineChart.prototype.anchorOf = function (i) {
    var v = this.data.values[i];
    return { x: this.geo.x(i), y: BP.isNum(v) ? this.geo.y(v) : this.geo.t + 20 };
  };

  LineChart.prototype.draw = function (ctx, w, h, t) {
    var d = this.data;
    var vals = d.values;
    var n = vals.length;
    var color = t.get(d.color || '--series-1') || t.s1;
    var yFmt = d.yFmt || function (v) { return BP.fmt.num(v, 0); };

    var pad = { l: d.padLeft || 46, r: 18, t: 16, b: 28 };
    var L = pad.l, R = w - pad.r, T = pad.t, B = h - pad.b;
    var valid = vals.filter(BP.isNum);
    if (!valid.length) {
      ctx.fillStyle = t.ink3; ctx.font = '13px ' + t.font; ctx.textAlign = 'center';
      ctx.fillText('尚無資料', w / 2, h / 2);
      this.geo = null;
      return;
    }
    var lo = Math.min.apply(null, valid), hi = Math.max.apply(null, valid);
    (d.refLines || []).forEach(function (r) { lo = Math.min(lo, r.v); hi = Math.max(hi, r.v); });
    if (d.zeroLine) { lo = Math.min(lo, 0); hi = Math.max(hi, 0); }
    var span = (hi - lo) || Math.abs(hi) || 1;
    lo -= span * 0.06; hi += span * 0.06;
    if (BP.isNum(d.yMin)) lo = d.yMin;
    if (BP.isNum(d.yMax)) hi = d.yMax;
    var dom = niceDomain(lo, hi, 4);
    if (BP.isNum(d.yMin)) dom.lo = d.yMin;
    if (BP.isNum(d.yMax)) dom.hi = d.yMax;
    dom.ticks = dom.ticks.filter(function (v) { return v >= dom.lo - 1e-9 && v <= dom.hi + 1e-9; });

    var dx = n > 1 ? (R - L) / (n - 1) : 0;
    var x = function (i) { return n > 1 ? L + i * dx : (L + R) / 2; };
    var y = function (v) { return T + (dom.hi - v) / (dom.hi - dom.lo) * (B - T); };
    this.geo = { l: L, r: R, t: T, b: B, dx: dx, x: x, y: y };

    // bands
    (d.bands || []).forEach(function (b) {
      var y1 = y(Math.min(dom.hi, b.to)), y2 = y(Math.max(dom.lo, b.from));
      ctx.fillStyle = BP.alpha(t.get(b.token), b.alpha || 0.07);
      ctx.fillRect(L, y1, R - L, y2 - y1);
    });

    drawYGrid(ctx, t, dom.ticks, y, L, R, yFmt);

    // zero baseline (solid axis rule)
    if (d.zeroLine && dom.lo < 0 && dom.hi > 0) {
      ctx.strokeStyle = t.axis; ctx.lineWidth = 1;
      var zy = Math.round(y(0)) + 0.5;
      ctx.beginPath(); ctx.moveTo(L, zy); ctx.lineTo(R, zy); ctx.stroke();
    }

    // reference lines (thresholds → dashed)
    ctx.font = '11px ' + t.font;
    (d.refLines || []).forEach(function (r) {
      var ry = Math.round(y(r.v)) + 0.5;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = BP.alpha(t.ink2, 0.7);
      ctx.lineWidth = 1;
      ctx.beginPath(); ctx.moveTo(L, ry); ctx.lineTo(R, ry); ctx.stroke();
      ctx.restore();
      if (r.label) {
        ctx.fillStyle = t.ink2;
        ctx.textAlign = 'left';
        ctx.textBaseline = 'bottom';
        ctx.fillText(r.label, L + 6, ry - 3);
      }
    });

    // x labels
    ctx.fillStyle = t.ink3;
    ctx.textAlign = 'center';
    ctx.textBaseline = 'top';
    ctx.font = '11px ' + t.font;
    var every = Math.max(1, Math.ceil(n / Math.max(1, Math.floor((R - L) / 64))));
    for (var i = 0; i < n; i += every) {
      var lx = x(i);
      ctx.fillText(d.labels[i] || '', BP.clamp(lx, L + 14, R - 14), B + 8);
    }
    ctx.strokeStyle = t.axis;
    ctx.beginPath(); ctx.moveTo(L, Math.round(B) + 0.5); ctx.lineTo(R, Math.round(B) + 0.5); ctx.stroke();

    // area
    var base = d.zeroLine ? y(BP.clamp(0, dom.lo, dom.hi)) : B;
    var grad = ctx.createLinearGradient(0, T, 0, B);
    grad.addColorStop(0, BP.alpha(color, 0.20));
    grad.addColorStop(1, BP.alpha(color, 0.0));
    ctx.fillStyle = grad;
    var seg = [];
    var flush = function () {
      if (seg.length > 1) {
        ctx.beginPath();
        ctx.moveTo(x(seg[0]), base);
        seg.forEach(function (j) { ctx.lineTo(x(j), y(vals[j])); });
        ctx.lineTo(x(seg[seg.length - 1]), base);
        ctx.closePath();
        ctx.fill();
      }
      seg = [];
    };
    for (i = 0; i < n; i++) { if (BP.isNum(vals[i])) seg.push(i); else flush(); }
    flush();

    // line
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.lineJoin = 'round';
    ctx.lineCap = 'round';
    ctx.beginPath();
    var started = false;
    for (i = 0; i < n; i++) {
      if (!BP.isNum(vals[i])) { started = false; continue; }
      if (!started) { ctx.moveTo(x(i), y(vals[i])); started = true; }
      else ctx.lineTo(x(i), y(vals[i]));
    }
    ctx.stroke();

    // endpoint: marker + selective direct label
    var last = -1;
    for (i = n - 1; i >= 0; i--) if (BP.isNum(vals[i])) { last = i; break; }
    if (last >= 0) {
      var ex = x(last), ey = y(vals[last]);
      ctx.beginPath(); ctx.arc(ex, ey, 4.5, 0, Math.PI * 2);
      ctx.fillStyle = color; ctx.fill();
      ctx.lineWidth = 2; ctx.strokeStyle = t.surface; ctx.stroke();
      if (this.hover < 0) {
        var txt = d.lastLabel ? d.lastLabel(vals[last]) : yFmt(vals[last]);
        ctx.font = '600 12px ' + t.font;
        ctx.fillStyle = t.ink;
        ctx.textAlign = 'right';
        ctx.textBaseline = ey - T < 22 ? 'top' : 'bottom';
        ctx.fillText(txt, ex - 2, ey + (ey - T < 22 ? 9 : -9));
      }
    }

    // hover crosshair
    if (this.hover >= 0 && this.hover < n) {
      var hx = Math.round(x(this.hover)) + 0.5;
      ctx.save();
      ctx.strokeStyle = BP.alpha(t.ink2, 0.6);
      ctx.setLineDash([3, 3]);
      ctx.beginPath(); ctx.moveTo(hx, T); ctx.lineTo(hx, B); ctx.stroke();
      ctx.restore();
      var hv = vals[this.hover];
      if (BP.isNum(hv)) {
        ctx.beginPath(); ctx.arc(x(this.hover), y(hv), 5, 0, Math.PI * 2);
        ctx.fillStyle = color; ctx.fill();
        ctx.lineWidth = 2; ctx.strokeStyle = t.surface; ctx.stroke();
      }
    }
  };

  /* ================================================================ BarChart
     data: { labels: [], sublabels: [], values: [], color(v,i,t) → css color,
             yFmt(v), valueFmt(v), refLines: [{v,label}] } */
  function BarChart(host, opts) { BaseChart.call(this, host, opts); }
  BarChart.prototype = Object.create(BaseChart.prototype);
  BarChart.prototype.constructor = BarChart;

  BarChart.prototype.count = function () { return this.data ? this.data.values.length : 0; };
  BarChart.prototype.indexAt = function (mx, my) {
    var g = this.geo, n = this.count();
    if (!n || mx < g.l || mx > g.r || my < g.t - 10 || my > g.b + 40) return -1;
    return BP.clamp(Math.floor((mx - g.l) / g.band), 0, n - 1);
  };
  BarChart.prototype.anchorOf = function (i) {
    var v = this.data.values[i];
    return { x: this.geo.l + (i + 0.5) * this.geo.band, y: BP.isNum(v) ? this.geo.y(v) : this.geo.b };
  };

  BarChart.prototype.draw = function (ctx, w, h, t) {
    var d = this.data;
    var vals = d.values, n = vals.length;
    var yFmt = d.yFmt || function (v) { return BP.fmt.num(v, 1); };
    var valueFmt = d.valueFmt || yFmt;
    var pad = { l: 48, r: 12, t: 24, b: 46 };
    var L = pad.l, R = w - pad.r, T = pad.t, B = h - pad.b;
    var valid = vals.filter(BP.isNum);
    var lo = Math.min.apply(null, valid.concat([0])), hi = Math.max.apply(null, valid.concat([0]));
    (d.refLines || []).forEach(function (r) { lo = Math.min(lo, r.v); hi = Math.max(hi, r.v); });
    var span = (hi - lo) || 1;
    if (lo < 0) lo -= span * 0.12;
    if (hi > 0) hi += span * 0.12;
    if (BP.isNum(d.yMin)) lo = d.yMin;
    if (BP.isNum(d.yMax)) hi = d.yMax;
    var dom = niceDomain(lo, hi, 4);
    if (BP.isNum(d.yMin)) dom.lo = d.yMin;
    if (BP.isNum(d.yMax)) dom.hi = d.yMax;
    dom.ticks = dom.ticks.filter(function (v) { return v >= dom.lo - 1e-9 && v <= dom.hi + 1e-9; });

    var y = function (v) { return T + (dom.hi - v) / (dom.hi - dom.lo) * (B - T); };
    var band = (R - L) / Math.max(1, n);
    var bw = Math.max(8, Math.min(56, band * 0.56));
    this.geo = { l: L, r: R, t: T, b: B, band: band, y: y };

    // hover wash
    if (this.hover >= 0) {
      ctx.fillStyle = BP.alpha(t.ink, 0.045);
      ctx.fillRect(L + this.hover * band + 2, T - 8, band - 4, B - T + 8);
    }

    drawYGrid(ctx, t, dom.ticks, y, L, R, yFmt);

    var y0 = y(BP.clamp(0, dom.lo, dom.hi));
    for (var i = 0; i < n; i++) {
      var v = vals[i];
      if (!BP.isNum(v)) continue;
      var bx = L + i * band + (band - bw) / 2;
      var ye = y(v);
      if (Math.abs(ye - y0) < 1.5) ye = y0 + (v >= 0 ? -1.5 : 1.5);
      ctx.fillStyle = d.color ? d.color(v, i, t) : t.s1;
      BP.barPath(ctx, bx, y0, ye, bw, 4);
      ctx.fill();

      // value label at bar end (5 bars → every value labelled; table carries the rest)
      ctx.font = '600 11.5px ' + t.font;
      ctx.fillStyle = t.ink;
      ctx.textAlign = 'center';
      ctx.textBaseline = v >= 0 ? 'bottom' : 'top';
      ctx.fillText(valueFmt(v), bx + bw / 2, v >= 0 ? ye - 4 : ye + 4);
    }

    // baseline
    ctx.strokeStyle = t.axis; ctx.lineWidth = 1;
    ctx.beginPath(); ctx.moveTo(L, Math.round(y0) + 0.5); ctx.lineTo(R, Math.round(y0) + 0.5); ctx.stroke();

    // reference lines
    (d.refLines || []).forEach(function (r) {
      var ry = Math.round(y(r.v)) + 0.5;
      ctx.save();
      ctx.setLineDash([4, 4]);
      ctx.strokeStyle = BP.alpha(t.ink2, 0.75);
      ctx.beginPath(); ctx.moveTo(L, ry); ctx.lineTo(R, ry); ctx.stroke();
      ctx.restore();
      if (r.label) {
        ctx.font = '11px ' + t.font;
        ctx.fillStyle = t.ink2;
        ctx.textAlign = 'right';
        ctx.textBaseline = 'bottom';
        ctx.fillText(r.label, R - 2, ry - 3);
      }
    });

    // x labels (two lines)
    for (i = 0; i < n; i++) {
      var cx = L + (i + 0.5) * band;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'top';
      ctx.font = (i === this.hover ? '600 ' : '') + '12px ' + t.font;
      ctx.fillStyle = i === this.hover ? t.ink : t.ink2;
      ctx.fillText(d.labels[i] || '', cx, B + 8);
      if (d.sublabels && d.sublabels[i]) {
        ctx.font = '10.5px ' + t.font;
        ctx.fillStyle = t.ink3;
        ctx.fillText(d.sublabels[i], cx, B + 25);
      }
    }
  };

  /* ================================================================ Factories (one chart per host) */
  BP.lineChart = function (host, opts) {
    if (!host._bpChart) host._bpChart = new LineChart(host, opts);
    else host._bpChart.opts = opts || host._bpChart.opts;
    return host._bpChart;
  };
  BP.barChart = function (host, opts) {
    if (!host._bpChart) host._bpChart = new BarChart(host, opts);
    else host._bpChart.opts = opts || host._bpChart.opts;
    return host._bpChart;
  };
  BP.BaseChart = BaseChart;
})(window);
