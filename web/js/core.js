/* BTC Pulse Analytics — core utilities (DOM, API, formatting, theme, canvas, tooltip, toast). */
(function (global) {
  'use strict';

  var BP = global.BP = global.BP || {};

  /* DOM */
  BP.$ = function (sel, root) { return (root || document).querySelector(sel); };
  BP.$$ = function (sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); };

  var ESC = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  BP.esc = function (v) {
    if (v === null || v === undefined) return '';
    return String(v).replace(/[&<>"']/g, function (c) { return ESC[c]; });
  };

  /** Only allow absolute http(s) links from scraped data. */
  BP.safeUrl = function (u) {
    if (!u) return null;
    try {
      var x = new URL(String(u), global.location.href);
      return (x.protocol === 'http:' || x.protocol === 'https:') ? x.href : null;
    } catch (e) { return null; }
  };

  BP.debounce = function (fn, ms) {
    var t = null;
    return function () {
      var args = arguments, self = this;
      clearTimeout(t);
      t = setTimeout(function () { fn.apply(self, args); }, ms);
    };
  };

  BP.clamp = function (v, lo, hi) { return Math.max(lo, Math.min(hi, v)); };
  BP.isNum = function (v) { return typeof v === 'number' && isFinite(v); };

  /* API */
  function ApiError(message, status, payload) {
    this.name = 'ApiError';
    this.message = message;
    this.status = status;
    this.payload = payload;
  }
  ApiError.prototype = Object.create(Error.prototype);
  ApiError.prototype.constructor = ApiError;
  BP.ApiError = ApiError;

  BP.api = function (path, opts) {
    opts = opts || {};
    var init = { method: opts.method || 'GET', headers: { Accept: 'application/json' } };
    if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    if (opts.signal) init.signal = opts.signal;
    return fetch(path, init).then(function (res) {
      return res.text().then(function (text) {
        var data = null;
        if (text) { try { data = JSON.parse(text); } catch (e) { data = null; } }
        if (!res.ok) {
          var msg = (data && data.error) ? data.error : ('伺服器回應錯誤（HTTP ' + res.status + '）');
          throw new ApiError(msg, res.status, data);
        }
        return data;
      });
    }, function (err) {
      if (err && err.name === 'AbortError') throw err;
      throw new ApiError('無法連線至後端服務，請確認 Flask 伺服器已啟動（http://127.0.0.1:5050）。', 0, null);
    });
  };

  BP.qs = function (params) {
    var parts = [];
    Object.keys(params).forEach(function (k) {
      var v = params[k];
      if (v === undefined || v === null) return;
      parts.push(encodeURIComponent(k) + '=' + encodeURIComponent(v));
    });
    return parts.join('&');
  };

  /* Format */
  var nfCache = {};
  function nf(d) {
    var key = 'f' + d;
    if (!nfCache[key]) nfCache[key] = new Intl.NumberFormat('zh-TW', { minimumFractionDigits: d, maximumFractionDigits: d });
    return nfCache[key];
  }
  var compactNf = new Intl.NumberFormat('zh-TW', { notation: 'compact', maximumFractionDigits: 1 });

  BP.fmt = {
    num: function (v, d) {
      if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return '—';
      return nf(d === undefined ? 2 : d).format(Number(v));
    },
    signed: function (v, d, suffix) {
      if (v === null || v === undefined || v === '' || !isFinite(Number(v))) return '—';
      v = Number(v);
      var sign = v > 0 ? '+' : (v < 0 ? '−' : '');
      return sign + nf(d === undefined ? 2 : d).format(Math.abs(v)) + (suffix || '');
    },
    pct: function (v, d) { return BP.fmt.signed(v, d === undefined ? 2 : d, '%'); },
    compact: function (v) {
      if (v === null || v === undefined || !isFinite(Number(v))) return '—';
      return compactNf.format(Number(v));
    },
    price: function (v) {
      if (v === null || v === undefined || !isFinite(Number(v))) return '—';
      var a = Math.abs(Number(v));
      return nf(a >= 1000 ? 2 : (a >= 1 ? 2 : 4)).format(Number(v));
    },
    pValue: function (p) {
      if (p === null || p === undefined || !isFinite(Number(p))) return '—';
      p = Number(p);
      if (p < 0.001) return '< 0.001';
      return nf(3).format(p);
    }
  };

  /* Time (Asia/Taipei) */
  var TZ = 'Asia/Taipei';
  BP.TZ = TZ;
  var dtf = new Intl.DateTimeFormat('zh-TW', {
    timeZone: TZ, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23'
  });
  var wdf = new Intl.DateTimeFormat('zh-TW', { timeZone: TZ, weekday: 'short' });

  BP.parseTime = function (v) {
    if (v === null || v === undefined || v === '') return null;
    if (typeof v === 'number') return new Date(v);
    var s = String(v).trim();
    if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return new Date(s + 'T00:00:00Z');
    if (/^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(:\d{2}(\.\d+)?)?$/.test(s)) s = s.replace(' ', 'T') + 'Z';
    var d = new Date(s);
    return isNaN(d.getTime()) ? null : d;
  };

  function parts(d) {
    var p = {};
    dtf.formatToParts(d).forEach(function (x) { p[x.type] = x.value; });
    if (p.hour === '24') p.hour = '00';
    return p;
  }

  /** style: 'full' (YYYY/MM/DD HH:mm) | 'date' (YYYY/MM/DD) | 'md' (MM/DD) | 'mdhm' (MM/DD HH:mm) | 'hm' */
  BP.fmtTime = function (v, style) {
    var d = BP.parseTime(v);
    if (!d) return '—';
    var p = parts(d);
    switch (style) {
      case 'date': return p.year + '/' + p.month + '/' + p.day;
      case 'md': return p.month + '/' + p.day;
      case 'mdhm': return p.month + '/' + p.day + ' ' + p.hour + ':' + p.minute;
      case 'hm': return p.hour + ':' + p.minute;
      case 'week': return p.year + '/' + p.month + '/' + p.day + '（' + wdf.format(d).replace('週', '') + '）';
      default: return p.year + '/' + p.month + '/' + p.day + ' ' + p.hour + ':' + p.minute;
    }
  };

  /** Plain calendar date strings (YYYY-MM-DD) are shown as-is to avoid TZ shifts. */
  BP.fmtDay = function (s, style) {
    if (!s) return '—';
    var m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(s));
    if (!m) return String(s);
    return style === 'md' ? (m[2] + '/' + m[3]) : (m[1] + '/' + m[2] + '/' + m[3]);
  };

  BP.relTime = function (v) {
    var d = BP.parseTime(v);
    if (!d) return '';
    var diff = (Date.now() - d.getTime()) / 1000;
    if (diff < 0) return '剛剛';
    if (diff < 60) return '剛剛';
    if (diff < 3600) return Math.floor(diff / 60) + ' 分鐘前';
    if (diff < 86400) return Math.floor(diff / 3600) + ' 小時前';
    if (diff < 86400 * 30) return Math.floor(diff / 86400) + ' 天前';
    return BP.fmtTime(d, 'date');
  };

  /* Domain dictionaries */
  BP.SENTI = {
    bullish: { label: '偏多', icon: '▲', cls: 'up' },
    neutral: { label: '中性', icon: '●', cls: 'flat' },
    bearish: { label: '偏空', icon: '▼', cls: 'down' }
  };
  BP.STATUS = {
    green: { label: '綠燈', icon: '✓', badge: 'badge-good' },
    yellow: { label: '黃燈', icon: '!', badge: 'badge-warn' },
    red: { label: '紅燈', icon: '✕', badge: 'badge-crit' }
  };
  /** Categorical identity for channel groups — fixed order, never cycled. */
  BP.CHANNELS = [
    { key: '台灣繁中媒體', short: '台媒', token: '--series-1' },
    { key: '國際加密媒體', short: '外媒', token: '--series-2' },
    { key: '科技社群討論', short: '社群', token: '--series-3' }
  ];
  BP.channelToken = function (group) {
    for (var i = 0; i < BP.CHANNELS.length; i++) if (BP.CHANNELS[i].key === group) return BP.CHANNELS[i].token;
    return '--ink-3';
  };

  BP.lightPill = function (status, text) {
    var s = BP.STATUS[status] || { label: status || '—', icon: '?' };
    return '<span class="light-pill" data-status="' + BP.esc(status) + '"><span class="lamp" aria-hidden="true">' +
      s.icon + '</span>' + BP.esc(text || s.label) + '</span>';
  };

  BP.sentiBadge = function (label) {
    var s = BP.SENTI[label] || { label: label || '—', icon: '' };
    return '<span class="senti-badge" data-label="' + BP.esc(label) + '"><span aria-hidden="true">' + s.icon + '</span>' + BP.esc(s.label) + '</span>';
  };

  /** Diverging −1…+1 scale with a dot. Red = bullish (+), green = bearish (−). */
  BP.sentiScale = function (score, width) {
    var v = BP.isNum(Number(score)) ? BP.clamp(Number(score), -1, 1) : 0;
    var pos = 50 + v * 50;
    var color = v > 0.05 ? 'var(--up)' : (v < -0.05 ? 'var(--down)' : 'var(--flat)');
    var left = Math.min(50, pos), w = Math.abs(pos - 50);
    return '<span class="senti-scale" style="width:' + (width || 120) + 'px" aria-hidden="true">' +
      '<i style="left:' + left + '%;width:' + w + '%;background:' + color + '"></i>' +
      '<b style="left:' + pos + '%;background:' + color + '"></b></span>';
  };

  BP.trendClass = function (v) {
    if (!BP.isNum(Number(v)) || Number(v) === 0) return 'txt-flat';
    return Number(v) > 0 ? 'txt-up' : 'txt-down';
  };
  BP.arrow = function (v) {
    if (!BP.isNum(Number(v)) || Number(v) === 0) return '';
    return Number(v) > 0 ? '▲ ' : '▼ ';
  };

  /* Theme */
  var themeListeners = [];
  var tokenCache = null;
  BP.onTheme = function (fn) { themeListeners.push(fn); };
  BP.tokens = function () {
    if (tokenCache) return tokenCache;
    var cs = getComputedStyle(document.documentElement);
    var g = function (n) { return cs.getPropertyValue(n).trim(); };
    tokenCache = {
      surface: g('--surface'), surface2: g('--surface-2'), surface3: g('--surface-3'),
      grid: g('--grid'), axis: g('--axis'),
      ink: g('--ink'), ink2: g('--ink-2'), ink3: g('--ink-3'),
      accent: g('--accent'),
      up: g('--up'), down: g('--down'), flat: g('--flat'),
      s1: g('--series-1'), s2: g('--series-2'), s3: g('--series-3'),
      rsi: g('--rsi'), fib: g('--fib'),
      good: g('--good'), warn: g('--warn'), crit: g('--crit'),
      font: g('--font-sans') || 'system-ui, sans-serif',
      mono: g('--font-mono') || 'monospace',
      get: g
    };
    return tokenCache;
  };
  BP.setTheme = function (t) {
    document.documentElement.setAttribute('data-theme', t);
    try { localStorage.setItem('bp-theme', t); } catch (e) { /* ignore */ }
    tokenCache = null;
    themeListeners.forEach(function (fn) { try { fn(t); } catch (e) { console.error(e); } });
  };
  BP.getTheme = function () { return document.documentElement.getAttribute('data-theme') || 'dark'; };

  /** Hex/rgb → rgba with alpha. */
  BP.alpha = function (color, a) {
    if (!color) return 'rgba(0,0,0,' + a + ')';
    color = color.trim();
    if (color[0] === '#') {
      var h = color.slice(1);
      if (h.length === 3) h = h[0] + h[0] + h[1] + h[1] + h[2] + h[2];
      var n = parseInt(h.slice(0, 6), 16);
      return 'rgba(' + ((n >> 16) & 255) + ',' + ((n >> 8) & 255) + ',' + (n & 255) + ',' + a + ')';
    }
    var m = /rgba?\(([^)]+)\)/.exec(color);
    if (m) {
      var c = m[1].split(',').slice(0, 3).join(',');
      return 'rgba(' + c + ',' + a + ')';
    }
    return color;
  };

  /* Canvas */
  BP.fitCanvas = function (canvas, w, h) {
    var dpr = Math.max(1, Math.min(3, global.devicePixelRatio || 1));
    var W = Math.round(w * dpr), H = Math.round(h * dpr);
    if (canvas.width !== W) canvas.width = W;
    if (canvas.height !== H) canvas.height = H;
    canvas.style.width = w + 'px';
    canvas.style.height = h + 'px';
    var ctx = canvas.getContext('2d');
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.clearRect(0, 0, w, h);
    return ctx;
  };

  BP.niceTicks = function (min, max, count) {
    if (!(max > min)) { var c = isFinite(min) ? min : 0; min = c - 1; max = c + 1; }
    var raw = (max - min) / Math.max(1, count || 5);
    var mag = Math.pow(10, Math.floor(Math.log10(raw)));
    var norm = raw / mag;
    var step = (norm < 1.5 ? 1 : norm < 3 ? 2 : norm < 7 ? 5 : 10) * mag;
    var ticks = [];
    var start = Math.ceil(min / step) * step;
    for (var v = start; v <= max + step * 1e-9; v += step) ticks.push(Number(v.toFixed(10)));
    return { ticks: ticks, step: step };
  };

  /** Decimal places that make a tick step readable. */
  BP.stepDecimals = function (step) {
    if (step >= 1) return 0;
    return Math.min(6, Math.ceil(-Math.log10(step) - 1e-9));
  };

  /** Rounded bar with only the data-end rounded (anchored to baseline). */
  BP.barPath = function (ctx, x, yBase, yEnd, w, r) {
    var up = yEnd < yBase;
    var h = Math.abs(yBase - yEnd);
    r = Math.min(r, w / 2, h);
    ctx.beginPath();
    if (up) {
      ctx.moveTo(x, yBase);
      ctx.lineTo(x, yEnd + r);
      ctx.quadraticCurveTo(x, yEnd, x + r, yEnd);
      ctx.lineTo(x + w - r, yEnd);
      ctx.quadraticCurveTo(x + w, yEnd, x + w, yEnd + r);
      ctx.lineTo(x + w, yBase);
    } else {
      ctx.moveTo(x, yBase);
      ctx.lineTo(x, yEnd - r);
      ctx.quadraticCurveTo(x, yEnd, x + r, yEnd);
      ctx.lineTo(x + w - r, yEnd);
      ctx.quadraticCurveTo(x + w, yEnd, x + w, yEnd - r);
      ctx.lineTo(x + w, yBase);
    }
    ctx.closePath();
  };

  /* Tooltip */
  var tipEl = null;
  BP.tip = {
    show: function (html, clientX, clientY) {
      if (!tipEl) tipEl = document.getElementById('tooltip');
      if (!tipEl) return;
      tipEl.innerHTML = html;
      tipEl.hidden = false;
      var pad = 14;
      var r = tipEl.getBoundingClientRect();
      var vw = global.innerWidth, vh = global.innerHeight;
      var x = clientX + pad, y = clientY + pad;
      if (x + r.width > vw - 8) x = clientX - r.width - pad;
      if (y + r.height > vh - 8) y = clientY - r.height - pad;
      tipEl.style.left = Math.max(8, x) + 'px';
      tipEl.style.top = Math.max(8, y) + 'px';
    },
    hide: function () {
      if (!tipEl) tipEl = document.getElementById('tooltip');
      if (tipEl) tipEl.hidden = true;
    }
  };

  BP.tipRow = function (label, value, color, cls) {
    return '<div class="tt-row"><span>' + (color ? '<i class="sw" style="background:' + color + '"></i>' : '') +
      BP.esc(label) + '</span><b class="' + (cls || '') + '">' + value + '</b></div>';
  };

  /* Toast */
  BP.toast = function (message, opts) {
    opts = opts || {};
    var host = document.getElementById('toasts');
    if (!host) return;
    var type = opts.type || 'info';
    var icons = { info: 'i', success: '✓', warning: '!', error: '✕' };
    var el = document.createElement('div');
    el.className = 'toast';
    el.setAttribute('data-type', type);
    el.setAttribute('role', type === 'error' ? 'alert' : 'status');
    el.innerHTML = '<span class="toast-icon" aria-hidden="true">' + icons[type] + '</span>' +
      '<div><div class="toast-title">' + BP.esc(opts.title || '') + '</div>' +
      '<div class="toast-msg">' + (opts.html ? message : BP.esc(message)) + '</div></div>' +
      '<button class="toast-close" type="button" aria-label="關閉通知">×</button>';
    var remove = function () {
      if (!el.parentNode) return;
      el.classList.add('leaving');
      setTimeout(function () { if (el.parentNode) el.parentNode.removeChild(el); }, 260);
    };
    el.querySelector('.toast-close').addEventListener('click', remove);
    host.appendChild(el);
    if (opts.timeout !== 0) setTimeout(remove, opts.timeout || 5200);
    return { close: remove };
  };

  /* Clipboard & download */
  BP.copyText = function (text) {
    if (navigator.clipboard && global.isSecureContext) {
      return navigator.clipboard.writeText(text);
    }
    return new Promise(function (resolve, reject) {
      var ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      try { document.execCommand('copy') ? resolve() : reject(new Error('copy failed')); }
      catch (e) { reject(e); }
      finally { document.body.removeChild(ta); }
    });
  };

  BP.downloadCsv = function (filename, columns, rows) {
    var cell = function (v) {
      if (v === null || v === undefined) return '';
      var s = String(v);
      return /[",\r\n]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
    };
    var lines = [columns.map(cell).join(',')];
    rows.forEach(function (r) { lines.push(columns.map(function (c) { return cell(r[c]); }).join(',')); });
    var blob = new Blob(['﻿' + lines.join('\r\n')], { type: 'text/csv;charset=utf-8' });
    var url = URL.createObjectURL(blob);
    var a = document.createElement('a');
    a.href = url;
    a.download = filename;
    document.body.appendChild(a);
    a.click();
    document.body.removeChild(a);
    setTimeout(function () { URL.revokeObjectURL(url); }, 1000);
  };
})(window);
