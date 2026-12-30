/* ==========================================================================
   SILLAGE — graphiques SVG générés localement (aucune librairie externe).
   ========================================================================== */
(function () {
  'use strict';

  const S = window.Sillage;
  const C = S.PALETTE;
  const F = S.fmt;

  function isNum(v) { return v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v)); }
  function fmtAxisPrice(v) {
    return Number(v).toLocaleString('fr-FR', { minimumFractionDigits: 5, maximumFractionDigits: 5 });
  }
  function fmtAxisUsd(v) {
    return Number(v).toLocaleString('fr-FR', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' $';
  }

  /* ------------------------------------------------------------------------
     Lecture extraite : bougies simplifiées + EMA 50/200 + RSI 14
     ------------------------------------------------------------------------ */
  function pointsOf(values) {
    if (!Array.isArray(values)) return [];
    const out = [];
    values.forEach((v, i) => { if (isNum(v)) out.push([i, Number(v)]); });
    return out;
  }

  S.extractedSVG = function (analysis) {
    const v = (analysis && analysis.vision) || {};
    const series = v.chart_series || {};
    const close = (series.close || []).map((x) => (isNum(x) ? Number(x) : NaN));
    const high = (series.high || []).map((x) => (isNum(x) ? Number(x) : NaN));
    const low = (series.low || []).map((x) => (isNum(x) ? Number(x) : NaN));
    const emaFast = (series.ema_fast || []).map((x) => (isNum(x) ? Number(x) : NaN));
    const emaSlow = (series.ema_slow || []).map((x) => (isNum(x) ? Number(x) : NaN));
    const rsiArr = (series.rsi || []).map((x) => (isNum(x) ? Number(x) : NaN));
    const n = close.length;
    if (!n) {
      return '<div class="empty-inline"><strong>Lecture extraite indisponible</strong>Aucune série de bougies n\'a pu être reconstituée sur cette capture.</div>';
    }

    const W = 920, H = 404;
    const left = 18, right = 70, top = 16;
    const priceBottom = 264, sepY = 284, rsiTop = 300, rsiBottom = 388;

    const vals = [];
    for (let i = 0; i < n; i++) {
      if (Number.isFinite(close[i])) vals.push(close[i]);
      if (Number.isFinite(high[i])) vals.push(high[i]);
      if (Number.isFinite(low[i])) vals.push(low[i]);
      if (Number.isFinite(emaFast[i])) vals.push(emaFast[i]);
      if (Number.isFinite(emaSlow[i])) vals.push(emaSlow[i]);
    }
    if (!vals.length) {
      return '<div class="empty-inline"><strong>Lecture extraite indisponible</strong>Les valeurs extraites sont illisibles.</div>';
    }
    let pMin = Math.min.apply(null, vals);
    let pMax = Math.max.apply(null, vals);
    if (pMax - pMin < 1e-6) { pMin -= 0.0005; pMax += 0.0005; }
    const padP = (pMax - pMin) * 0.07;
    pMin -= padP; pMax += padP;

    const step = n > 1 ? (W - left - right) / (n - 1) : 0;
    const xAt = (i) => (n > 1 ? left + i * step : (left + W - right) / 2);
    const yAt = (p) => top + ((pMax - p) / (pMax - pMin)) * (priceBottom - top);
    const yRsi = (r) => rsiTop + ((100 - Math.max(0, Math.min(100, r))) / 100) * (rsiBottom - rsiTop);

    let out = '';
    out += '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Graphique extrait de la capture : bougies, EMA 50 et 200, RSI 14">';

    // Grille de prix + graduations droites
    for (let k = 0; k <= 4; k++) {
      const val = pMax - ((pMax - pMin) * k) / 4;
      const y = top + ((priceBottom - top) * k) / 4;
      out += '<line x1="' + left + '" y1="' + y.toFixed(1) + '" x2="' + (W - right) + '" y2="' + y.toFixed(1) + '" stroke="' + C.grid + '" stroke-width="1"/>';
      out += '<text x="' + (W - right + 7) + '" y="' + (y + 3.2).toFixed(1) + '" class="chart-tip">' + fmtAxisPrice(val) + '</text>';
    }

    // Bougies
    const bodyW = Math.max(2, Math.min(7, step * 0.56));
    for (let i = 0; i < n; i++) {
      if (!Number.isFinite(close[i])) continue;
      const open = i > 0 && Number.isFinite(close[i - 1]) ? close[i - 1] : close[i];
      const hi = Number.isFinite(high[i]) ? Math.max(high[i], open, close[i]) : Math.max(open, close[i]);
      const lo = Number.isFinite(low[i]) ? Math.min(low[i], open, close[i]) : Math.min(open, close[i]);
      const up = close[i] >= open;
      const col = up ? C.bull : C.bear;
      const x = xAt(i);
      const yHi = yAt(hi), yLo = yAt(lo);
      const yO = yAt(open), yC = yAt(close[i]);
      const bodyTop = Math.min(yO, yC);
      const bodyH = Math.max(1.2, Math.abs(yC - yO));
      out += '<line x1="' + x.toFixed(1) + '" y1="' + yHi.toFixed(1) + '" x2="' + x.toFixed(1) + '" y2="' + yLo.toFixed(1) + '" stroke="' + col + '" stroke-opacity="0.48" stroke-width="1"/>';
      out += '<rect x="' + (x - bodyW / 2).toFixed(1) + '" y="' + bodyTop.toFixed(1) + '" width="' + bodyW.toFixed(1) + '" height="' + bodyH.toFixed(1) + '" rx="0.7" fill="' + col + '" fill-opacity="' + (up ? '0.58' : '0.74') + '"/>';
    }

    // EMA 50 / 200
    function polyline(values, color, width, opacity) {
      const segs = [];
      let current = [];
      for (let i = 0; i < n; i++) {
        if (Number.isFinite(values[i])) current.push(xAt(i).toFixed(1) + ',' + yAt(values[i]).toFixed(1));
        else if (current.length) { segs.push(current); current = []; }
      }
      if (current.length) segs.push(current);
      return segs.map((pts) => '<polyline points="' + pts.join(' ') + '" fill="none" stroke="' + color + '" stroke-width="' + width + '" stroke-opacity="' + opacity + '" stroke-linejoin="round" stroke-linecap="round"/>').join('');
    }
    out += polyline(emaSlow, C.blue, 1.7, 0.85);
    out += polyline(emaFast, C.gold, 1.7, 0.95);

    // Niveaux du plan
    const plan = (analysis && analysis.plan) || {};
    if ((plan.side === 'BUY' || plan.side === 'SELL') && isNum(plan.entry) && isNum(plan.sl) && isNum(plan.tp)) {
      const levels = [
        ['Entrée', Number(plan.entry), C.gold],
        ['Stop', Number(plan.sl), C.bear],
        ['Cible', Number(plan.tp), C.bull]
      ];
      levels.forEach(([label, price, color]) => {
        if (price < pMin || price > pMax) return;
        const y = yAt(price);
        out += '<line x1="' + left + '" y1="' + y.toFixed(1) + '" x2="' + (W - right) + '" y2="' + y.toFixed(1) + '" stroke="' + color + '" stroke-width="1.1" stroke-dasharray="4 4" stroke-opacity="0.85"/>';
        const ty = y < top + 18 ? y + 12 : y - 5;
        out += '<text x="' + (left + 6) + '" y="' + ty.toFixed(1) + '" fill="' + color + '" font-size="9.5" font-weight="700" font-family="Manrope, sans-serif" stroke="' + C.ink + '" stroke-width="3" paint-order="stroke">' + label + ' ' + fmtAxisPrice(price) + '</text>';
      });
    }

    // Panneau RSI
    out += '<line x1="' + left + '" y1="' + sepY + '" x2="' + (W - right) + '" y2="' + sepY + '" stroke="' + C.line + '" stroke-width="1"/>';
    const lastRsi = (() => { for (let i = rsiArr.length - 1; i >= 0; i--) if (Number.isFinite(rsiArr[i])) return rsiArr[i]; return null; })();
    out += '<text x="' + (left + 2) + '" y="' + (rsiTop - 8) + '" fill="' + C.muted + '" font-size="9.5" font-weight="700" letter-spacing=".06em" font-family="Manrope, sans-serif">RSI 14' + (lastRsi !== null ? ' · ' + F.num(lastRsi, 1) : '') + '</text>';
    [[70, C.bear], [50, C.faint], [30, C.bull]].forEach(([level, color]) => {
      const y = yRsi(level);
      out += '<line x1="' + left + '" y1="' + y.toFixed(1) + '" x2="' + (W - right) + '" y2="' + y.toFixed(1) + '" stroke="' + color + '" stroke-width="1" stroke-dasharray="3 5" stroke-opacity="0.45"/>';
      out += '<text x="' + (W - right + 7) + '" y="' + (y + 3.2).toFixed(1) + '" class="chart-tip">' + level + '</text>';
    });
    // Aire + ligne RSI
    const rsiPts = [];
    for (let i = 0; i < n && i < rsiArr.length; i++) {
      if (Number.isFinite(rsiArr[i])) rsiPts.push([xAt(i), yRsi(rsiArr[i])]);
    }
    if (rsiPts.length) {
      const first = rsiPts[0], last = rsiPts[rsiPts.length - 1];
      const area = 'M ' + first[0].toFixed(1) + ' ' + rsiBottom + ' L ' + rsiPts.map((p) => p[0].toFixed(1) + ' ' + p[1].toFixed(1)).join(' L ') + ' L ' + last[0].toFixed(1) + ' ' + rsiBottom + ' Z';
      out += '<path d="' + area + '" fill="' + C.gold + '" fill-opacity="0.07"/>';
      out += '<polyline points="' + rsiPts.map((p) => p[0].toFixed(1) + ',' + p[1].toFixed(1)).join(' ') + '" fill="none" stroke="' + C.gold + '" stroke-width="1.8" stroke-linejoin="round" stroke-linecap="round"/>';
      out += '<circle cx="' + last[0].toFixed(1) + '" cy="' + last[1].toFixed(1) + '" r="3" fill="' + C.gold + '" stroke="' + C.ink + '" stroke-width="1.5"/>';
    }

    out += '</svg>';
    return out;
  };

  /* ------------------------------------------------------------------------
     Courbe de capital (backtest et journal)
     ------------------------------------------------------------------------ */
  S.equityChartSVG = function (curve, options) {
    const opts = options || {};
    const W = opts.width || 760, H = opts.height || 272;
    const id = opts.id || 'equity';
    const pts = (curve || [])
      .filter((p) => p && isNum(p.balance))
      .map((p) => ({ time: p.time, value: Number(p.balance) }));
    if (!pts.length) {
      return '<div class="empty-inline"><strong>Pas encore de courbe</strong>Les points d\'équité apparaîtront après les premiers trades clôturés.</div>';
    }

    const left = 58, right = 20, top = 18, bottom = H - 30;
    const values = pts.map((p) => p.value);
    const vMin = Math.min.apply(null, values);
    const vMax = Math.max.apply(null, values);
    let low, high;
    if (vMax - vMin < 0.05) {
      low = vMin - 0.6; high = vMax + 0.6;
    } else {
      const pad = (vMax - vMin) * 0.14;
      low = vMin - pad; high = vMax + pad;
    }
    if (low > 0 && vMin > 0 && vMax - vMin >= 0.05) low = Math.max(0, low);

    const xAt = (i) => (pts.length > 1 ? left + (i / (pts.length - 1)) * (W - left - right) : (left + W - right) / 2);
    const yAt = (v) => top + ((high - v) / (high - low)) * (bottom - top);

    let out = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Courbe de capital">';
    out += '<defs><linearGradient id="' + id + '-fill" x1="0" y1="0" x2="0" y2="1">' +
      '<stop offset="0" stop-color="' + C.gold + '" stop-opacity="0.28"/>' +
      '<stop offset="0.65" stop-color="' + C.gold + '" stop-opacity="0.06"/>' +
      '<stop offset="1" stop-color="' + C.gold + '" stop-opacity="0"/></linearGradient></defs>';

    // Grille + axe des soldes
    for (let k = 0; k <= 4; k++) {
      const val = high - ((high - low) * k) / 4;
      const y = top + ((bottom - top) * k) / 4;
      out += '<line x1="' + left + '" y1="' + y.toFixed(1) + '" x2="' + (W - right) + '" y2="' + y.toFixed(1) + '" stroke="' + C.grid + '" stroke-width="1"/>';
      out += '<text x="' + (left - 8) + '" y="' + (y + 3.2).toFixed(1) + '" text-anchor="end" class="chart-tip">' + fmtAxisUsd(val) + '</text>';
    }

    // Ligne de capital initial
    const initial = pts[0].value;
    if (initial >= low && initial <= high) {
      const yi = yAt(initial);
      out += '<line x1="' + left + '" y1="' + yi.toFixed(1) + '" x2="' + (W - right) + '" y2="' + yi.toFixed(1) + '" stroke="' + C.ivory + '" stroke-opacity="0.2" stroke-width="1" stroke-dasharray="3 5"/>';
    }

    // Aire + ligne
    const line = pts.map((p, i) => xAt(i).toFixed(1) + ' ' + yAt(p.value).toFixed(1));
    const area = 'M ' + xAt(0).toFixed(1) + ' ' + bottom + ' L ' + line.join(' L ') + ' L ' + xAt(pts.length - 1).toFixed(1) + ' ' + bottom + ' Z';
    out += '<path d="' + area + '" fill="url(#' + id + '-fill)"/>';
    out += '<polyline points="' + line.join(' ') + '" fill="none" stroke="' + C.gold + '" stroke-width="2.2" stroke-linejoin="round" stroke-linecap="round"/>';

    const last = pts[pts.length - 1];
    out += '<circle cx="' + xAt(0).toFixed(1) + '" cy="' + yAt(initial).toFixed(1) + '" r="3" fill="' + C.ink + '" stroke="' + C.gold + '" stroke-width="1.8"/>';
    out += '<circle cx="' + xAt(pts.length - 1).toFixed(1) + '" cy="' + yAt(last.value).toFixed(1) + '" r="4" fill="' + C.gold + '" stroke="' + C.ink + '" stroke-width="2"/>';

    // Dates (début, milieu, fin)
    const idxs = pts.length > 2 ? [0, Math.floor((pts.length - 1) / 2), pts.length - 1] : (pts.length === 2 ? [0, 1] : [0]);
    idxs.forEach((idx, k) => {
      const anchor = k === 0 ? 'start' : k === idxs.length - 1 ? 'end' : 'middle';
      const label = S.fmtDate(pts[idx].time, 'monthYear');
      out += '<text x="' + xAt(idx).toFixed(1) + '" y="' + (H - 8) + '" text-anchor="' + anchor + '" class="chart-tip">' + label + '</text>';
    });
    out += '</svg>';
    return out;
  };

  /* ------------------------------------------------------------------------
     Histogramme Monte Carlo
     ------------------------------------------------------------------------ */
  S.histSVG = function (distribution) {
    const bins = (distribution || [])
      .filter((d) => d && isNum(d.x) && isNum(d.count))
      .map((d) => ({ x: Number(d.x), count: Number(d.count) }));
    if (!bins.length) {
      return '<div class="empty-inline"><strong>Monte Carlo indisponible</strong>Aucune distribution à afficher.</div>';
    }
    const W = 560, H = 204, left = 14, right = 14, top = 20, bottom = H - 30;
    const xMin = bins[0].x, xMax = bins[bins.length - 1].x;
    const maxCount = Math.max.apply(null, bins.map((b) => b.count)) || 1;
    const plotW = W - left - right;
    const bw = plotW / bins.length;
    let out = '<svg viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Distribution Monte Carlo des rendements">';

    out += '<line x1="' + left + '" y1="' + bottom + '" x2="' + (W - right) + '" y2="' + bottom + '" stroke="' + C.line + '" stroke-width="1"/>';
    bins.forEach((b, i) => {
      const h = Math.max(b.count > 0 ? 2 : 0, (b.count / maxCount) * (bottom - top));
      const x = left + i * bw;
      const y = bottom - h;
      const positive = b.x >= 0;
      out += '<rect x="' + (x + Math.min(1.5, bw * 0.16)).toFixed(1) + '" y="' + y.toFixed(1) + '" width="' + Math.max(1, bw - Math.min(3, bw * 0.3)).toFixed(1) + '" height="' + h.toFixed(1) + '" rx="1.5" fill="' + (positive ? C.bull : C.bear) + '" fill-opacity="' + (positive ? '0.62' : '0.52') + '"/>';
    });
    if (xMin <= 0 && xMax >= 0 && xMax > xMin) {
      const zeroX = left + ((0 - xMin) / (xMax - xMin)) * plotW;
      out += '<line x1="' + zeroX.toFixed(1) + '" y1="' + (top - 6) + '" x2="' + zeroX.toFixed(1) + '" y2="' + bottom + '" stroke="' + C.ivory + '" stroke-opacity="0.35" stroke-dasharray="3 4" stroke-width="1"/>';
      out += '<text x="' + (zeroX + 5).toFixed(1) + '" y="' + (top - 7) + '" class="chart-tip">0 %</text>';
    }
    out += '<text x="' + left + '" y="' + (H - 9) + '" class="chart-tip">' + F.signedPct(xMin, 1) + '</text>';
    out += '<text x="' + (W - right) + '" y="' + (H - 9) + '" text-anchor="end" class="chart-tip">' + F.signedPct(xMax, 1) + '</text>';
    out += '</svg>';
    return out;
  };

})();
