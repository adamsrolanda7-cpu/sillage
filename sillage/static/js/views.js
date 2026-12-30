/* ==========================================================================
   SILLAGE — vues Analyser et Backtest.
   ========================================================================== */
(function () {
  'use strict';

  const S = window.Sillage;
  const state = S.state;
  const esc = S.esc;
  const icon = S.icon;
  const F = S.fmt;

  function isNum(v) { return v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v)); }
  function mainEl() { return document.getElementById('main'); }

  function pageFoot() {
    return '<div class="page-foot">' +
      '<span>SILLAGE v' + esc(state.version) + ' · EUR/USD H1 · Exness Standard Cent · capital 20 $</span>' +
      '<span class="mono">Usage éducatif · simulation par défaut</span>' +
      '</div>';
  }
  S.pageFoot = pageFoot;

  /* ========================================================================
     ANALYSER — carte graphique
     ======================================================================== */
  function chartLoadingHTML() {
    const title = state.analysisMode === 'upload' ? 'Analyse de ta capture en cours' : 'Lecture de la capture de démonstration';
    const stage = S.STAGES[state.analysisStage] || S.STAGES[0];
    return '<div class="chart-loading">' +
      '<div class="skeleton-stage"></div>' +
      '<div class="loading-panel"><div class="loader-ring"></div><div>' +
        '<strong>' + esc(title) + '</strong>' +
        '<span id="analysis-stage">' + esc(stage) + '</span><br>' +
        '<span class="faint">OCR local, extraction des bougies puis stratégie. Compte 10 à 30 secondes selon la machine.</span>' +
      '</div></div>' +
      '</div>';
  }

  function dropzoneHTML() {
    return '<div class="dropzone" role="button" tabindex="0" data-action="choose-file" aria-label="Choisir une capture de graphique">' +
      '<div class="dropzone-icon">' + icon('upload') + '</div>' +
      '<h3>Dépose ta capture TradingView</h3>' +
      '<p>Colle avec <kbd>Ctrl</kbd> + <kbd>V</kbd>, glisse une image ou choisis un fichier. SILLAGE lit l\'échelle des prix, extrait les bougies et applique la stratégie EUR/USD H1.</p>' +
      '<div class="dropzone-actions">' +
        '<button type="button" class="btn btn-primary" data-action="choose-file">' + icon('image') + 'Choisir une capture</button>' +
        '<button type="button" class="btn btn-secondary" data-action="analyze-demo">' + icon('sparkles') + 'Voir la démonstration</button>' +
      '</div>' +
      '<p class="dropzone-hint">PNG, JPEG ou WebP · 8 Mo max · analyse 100 % locale</p>' +
      '</div>';
  }

  function metaChips(a) {
    const v = a.vision || {};
    const f = v.features || {};
    const sc = v.scale || {};
    const ocr = String(sc.source || '').indexOf('ocr') === 0;
    const chips = [];
    chips.push('<span class="meta-chip"><strong>' + esc(v.pair || 'EUR/USD') + '</strong> · ' + esc(v.timeframe || 'H1') + '</span>');
    chips.push('<span class="meta-chip"><strong>' + F.num(v.bars_detected, 0) + '</strong> bougies</span>');
    chips.push('<span class="meta-chip">' + (ocr ? 'Échelle OCR · <strong>' + F.num(sc.labels, 0) + '</strong> repères' : 'Échelle estimée') + '</span>');
    chips.push('<span class="meta-chip">RSI <strong>' + F.num(f.rsi, 1) + '</strong></span>');
    chips.push('<span class="meta-chip">ATR <strong>' + F.num(f.atr_pips, 1) + '</strong> pips</span>');
    chips.push('<span class="meta-chip">Clôture <strong>' + F.price(f.close) + '</strong></span>');
    if (f.trend) chips.push('<span class="meta-chip">Tendance <strong>' + esc(f.trend === 'bullish' ? 'haussière' : f.trend === 'bearish' ? 'baissière' : f.trend) + '</strong></span>');
    return '<div class="chart-meta">' + chips.join('') + '</div>';
  }

  function overlayHTML(a) {
    if (!state.overlay) return '';
    const plan = a.plan || {};
    const ov = (a.vision && a.vision.overlay) || {};
    if (plan.side !== 'BUY' && plan.side !== 'SELL') return '';
    const rows = [
      { key: 'entry', label: 'Entrée', pct: ov.entry, price: plan.entry },
      { key: 'sl', label: 'Stop', pct: ov.sl, price: plan.sl },
      { key: 'tp', label: 'Cible', pct: ov.tp, price: plan.tp }
    ];
    return rows.filter((r) => isNum(r.pct) && isNum(r.price)).map((r) => {
      const top = S.fmt.clamp(r.pct, 1, 99);
      return '<div class="overlay-line ' + r.key + '" style="top:' + top.toFixed(2) + '%">' +
        '<span class="overlay-tag ' + r.key + '"><span class="tag-label">' + r.label + '</span><span class="tag-price">' + F.price(r.price) + '</span></span>' +
        '</div>';
    }).join('');
  }

  function chartBodyHTML(a) {
    let html = '';
    if (state.analysisError) {
      html += '<div class="notice bear" style="margin-bottom:14px">' + icon('alert') +
        '<div><strong>Analyse impossible.</strong> ' + esc(state.analysisError) + '</div></div>';
    }
    if (state.analysisLoading) return html + chartLoadingHTML();
    if (!a) return html + dropzoneHTML();

    if (state.tab === 'extracted') {
      html += '<div class="extracted-wrap">' +
        '<div class="chart-legend">' +
          '<span class="legend-item"><span class="legend-swatch close"></span>Clôture</span>' +
          '<span class="legend-item"><span class="legend-swatch ema-fast"></span>EMA 50</span>' +
          '<span class="legend-item"><span class="legend-swatch ema-slow"></span>EMA 200</span>' +
          '<span class="legend-item"><span class="legend-swatch rsi"></span>RSI 14 (panneau bas)</span>' +
        '</div>' +
        S.extractedSVG(a) +
        '</div>' + metaChips(a);
      return html;
    }

    html += '<div class="chart-stage">' +
      '<img src="' + esc(a.image_url) + '" alt="Capture du graphique ' + esc((a.vision && a.vision.pair) || 'EUR/USD') + ' ' + esc((a.vision && a.vision.timeframe) || 'H1') + '" loading="eager" decoding="async">' +
      overlayHTML(a) +
      '</div>' + metaChips(a);
    return html;
  }

  function chartAdvancedHTML() {
    return '<details class="advanced" id="manual-details"' + (state.manualOpen ? ' open' : '') + '>' +
      '<summary>Repères manuels <span>si l\'OCR ou l\'échelle te semble imprécis</span></summary>' +
      '<div class="advanced-body">' +
        '<div class="field"><label for="manual-price">Prix courant connu</label>' +
          '<input class="input mono" id="manual-price" type="number" inputmode="decimal" step="0.00001" min="0.2" max="5000" placeholder="ex. 1.07025" value="' + esc(state.manualPrice) + '">' +
        '</div>' +
        '<div class="field"><label for="manual-amplitude">Amplitude visible (pips)</label>' +
          '<input class="input mono" id="manual-amplitude" type="number" inputmode="decimal" step="0.1" min="5" max="5000" placeholder="ex. 180" value="' + esc(state.manualAmplitude) + '">' +
        '</div>' +
        '<p class="hint">Renseigne le dernier prix si tu le connais, et/ou la distance en pips entre le haut et le bas visibles du graphique. Utile si l\'axe des prix n\'a pas été lu correctement.</p>' +
        '<div style="grid-column:1/-1;display:flex;justify-content:flex-end">' +
          '<button type="button" class="btn btn-secondary btn-sm" data-action="reanalyze"' + (state.analysisLoading ? ' disabled' : '') + '>' + icon('refresh') + 'Réanalyser avec ces repères</button>' +
        '</div>' +
      '</div>' +
      '</details>';
  }

  function renderChartCard() {
    const a = state.analysis;
    const tab = state.tab === 'extracted' ? 'extracted' : 'capture';
    const loading = state.analysisLoading;
    const showToggle = !!a && !loading && tab === 'capture' && (a.plan && (a.plan.side === 'BUY' || a.plan.side === 'SELL'));
    return '<section class="card" id="chart-card">' +
      '<div class="chart-toolbar">' +
        '<div class="chart-toolbar-left">' +
          '<div class="segmented" role="tablist" aria-label="Vue de la capture">' +
            '<button type="button" role="tab" aria-selected="' + (tab === 'capture') + '" class="' + (tab === 'capture' ? 'active' : '') + '" data-action="set-tab" data-tab="capture"' + (!a || loading ? ' disabled' : '') + '>Capture</button>' +
            '<button type="button" role="tab" aria-selected="' + (tab === 'extracted') + '" class="' + (tab === 'extracted' ? 'active' : '') + '" data-action="set-tab" data-tab="extracted"' + (!a || loading ? ' disabled' : '') + '>Lecture extraite</button>' +
          '</div>' +
          (showToggle
            ? '<label class="switch"><input type="checkbox" id="overlay-toggle"' + (state.overlay ? ' checked' : '') + '><span class="switch-track"></span>Niveaux</label>'
            : '') +
        '</div>' +
        '<div class="chart-toolbar-right">' +
          '<button type="button" class="btn btn-ghost btn-sm" data-action="analyze-demo"' + (loading ? ' disabled' : '') + '>' + icon('sparkles') + 'Démo</button>' +
          '<button type="button" class="btn btn-secondary btn-sm" data-action="choose-file"' + (loading ? ' disabled' : '') + '>' + icon('upload') + 'Nouvelle capture</button>' +
        '</div>' +
      '</div>' +
      '<div class="chart-body" id="chart-body">' +
        '<input type="file" id="chart-file" class="sr-only" accept="image/png,image/jpeg,image/webp" aria-label="Choisir une capture de graphique">' +
        chartBodyHTML(a) +
        chartAdvancedHTML() +
      '</div>' +
      '</section>';
  }

  /* ========================================================================
     ANALYSER — lecture & plan
     ======================================================================== */
  function checkItemHTML(c) {
    const st = c && (c.status === 'pass' || c.status === 'fail') ? c.status : 'warn';
    return '<div class="check-item ' + st + '">' +
      '<span class="check-icon">' + icon(S.checkIcon(st)) + '</span>' +
      '<div><div class="check-label">' + esc((c && c.label) || 'Contrôle') + '</div>' +
      '<div class="check-detail">' + esc((c && c.detail) || '') + '</div></div>' +
      '</div>';
  }

  function renderReadingCard() {
    const a = state.analysis;
    if (!a) {
      return '<section class="card">' +
        '<div class="card-head"><div><span class="eyebrow">Méthode</span><h2 class="card-title">Comment SILLAGE lit le marché</h2></div></div>' +
        '<div class="card-body">' +
          '<ul class="rationale">' +
            '<li><strong>Tendance :</strong> EMA 50 au-dessus de l\'EMA 200 en H1, avec le prix du bon côté ; le régime D1 (EMA 200) donne le contexte.</li>' +
            '<li><strong>Repli :</strong> le RSI 14 revient sous 40 en tendance haussière, ou au-dessus de 60 en tendance baissière.</li>' +
            '<li><strong>Déclencheur :</strong> le RSI 14 repasse au-dessus (achat) ou en dessous (vente) de 50.</li>' +
            '<li><strong>Risk gate :</strong> stop 1,5 × ATR borné entre 8 et 38 pips, cible 2R, 1 % du capital risqué, 2 trades et 2 pertes maximum par jour.</li>' +
            '<li><strong>Session :</strong> entrées de 07h à 17h UTC, dernière entrée le vendredi à 15h, clôture à 20h. Abidjan est sur UTC.</li>' +
          '</ul>' +
          '<div class="notice neutral" style="margin-top:16px">' + icon('info') +
            '<div>La plateforme ne devine pas : elle applique ces règles, puis affiche chaque contrôle. Une capture est une lecture visuelle approchée — vérifie toujours les niveaux sur ta plateforme.</div>' +
          '</div>' +
        '</div>' +
      '</section>';
    }

    const plan = a.plan || {};
    const checks = Array.isArray(plan.remaining_checks) ? plan.remaining_checks : [];
    const riskChecks = Array.isArray(plan.checks) ? plan.checks : [];
    const rationale = Array.isArray(plan.rationale) ? plan.rationale : [];
    const d1 = S.side.confluence(plan.d1_confluence);
    const mc = a.market_context || null;
    const srcTxt = mc && mc.source_label ? 'Contexte marché : ' + mc.source_label + (mc.as_of ? ' · ' + S.fmtDate(mc.as_of, 'short') + ' UTC' : '') + '.' : 'Contexte marché D1 indisponible.';
    const riskPass = riskChecks.filter((c) => c && c.status === 'pass').length;
    const riskWarn = riskChecks.filter((c) => c && c.status === 'warn').length;
    const riskFail = riskChecks.filter((c) => c && c.status === 'fail').length;
    const riskSummary = riskChecks.length
      ? riskPass + ' / ' + riskChecks.length + ' au vert' +
        (riskWarn ? ' · ' + riskWarn + ' avertissement' + (riskWarn > 1 ? 's' : '') : '') +
        (riskFail ? ' · ' + riskFail + ' bloquant' + (riskFail > 1 ? 's' : '') : '')
      : '';
    const riskDetails = riskChecks.length
      ? '<details class="advanced" id="risk-details">' +
          '<summary>Risk gate — ' + riskChecks.length + ' contrôles <span>' + esc(riskSummary) + '</span></summary>' +
          '<div class="advanced-body stack"><div class="checks-grid">' + riskChecks.map(checkItemHTML).join('') + '</div></div>' +
        '</details>'
      : '';

    return '<section class="card">' +
      '<div class="card-head"><div><span class="eyebrow">Lecture</span><h2 class="card-title">Pourquoi ce plan, contrôle par contrôle</h2></div>' +
        '<span class="pill ' + d1.cls + '">' + d1.label + '</span></div>' +
      '<div class="card-body">' +
        '<ul class="rationale">' + rationale.map((r) => '<li>' + esc(r) + '</li>').join('') + '</ul>' +
        '<div class="subhead">Contrôles de confluence</div>' +
        '<div class="checks-grid confluence-checks">' + checks.map(checkItemHTML).join('') + '</div>' +
        riskDetails +
        '<div class="notice neutral" style="margin-top:16px">' + icon('info') +
          '<div>Niveaux déduits de la capture : lecture visuelle approchée. ' + esc(srcTxt) + ' Vérifie le prix courant, la distance de stop et le spread avant toute exécution.</div>' +
        '</div>' +
      '</div>' +
      '</section>';
  }

  function levelsHTML(p) {
    const cfg = (state.config && state.config.strategy) || {};
    const slMult = isNum(cfg.sl_atr_mult) ? Number(cfg.sl_atr_mult) : 1.5;
    const rows = [
      { key: 'entry', label: 'Entrée', price: p.entry, icon: 'target', detail: 'Au marché · Ask pour un achat, Bid pour une vente' },
      { key: 'sl', label: 'Stop loss', price: p.sl, icon: 'shield', detail: F.num(p.sl_pips, 1) + ' pips · ' + F.num(slMult, 1) + ' × ATR' },
      { key: 'tp', label: 'Take profit', price: p.tp, icon: 'flag', detail: F.num(p.tp_pips, 1) + ' pips · ' + F.num(p.rr, 2) + 'R' }
    ];
    if (!isNum(p.entry) || !isNum(p.sl) || !isNum(p.tp)) return '';
    return '<div class="levels">' + rows.map((r) =>
      '<div class="level-row ' + r.key + '">' +
        '<span class="level-icon">' + icon(r.icon) + '</span>' +
        '<div><div class="level-label">' + r.label + '</div><div class="level-detail">' + esc(r.detail) + '</div></div>' +
        '<div class="level-price">' + F.price(r.price) + '</div>' +
      '</div>').join('') + '</div>';
  }

  function statTile(label, value, sub) {
    return '<div class="stat-tile"><div class="t-label">' + esc(label) + '</div><div class="t-value">' + value + '</div><div class="t-sub">' + esc(sub) + '</div></div>';
  }

  function planActionsHTML(p) {
    const validSide = p.side === 'BUY' || p.side === 'SELL';
    const mode = state.exec && state.exec.mode === 'live' ? 'live' : 'paper';
    let html = '';
    if (p.executed) {
      const modeTxt = p.executed_mode === 'live' ? 'Ordre réel transmis' : 'Exécuté en simulation';
      html += '<div class="executed-box">' + icon('shieldCheck') +
        '<div><strong>' + modeTxt + ' · ' + esc(p.ticket || '') + '</strong>' +
        'Plan ' + esc(p.id || '') + ' · ' + esc(S.fmtDate(p.executed_at, 'full')) + '<br>' +
        '<button type="button" class="ticket-link" data-action="go-execution">Suivre dans Exécution</button> · ' +
        '<button type="button" class="ticket-link" data-action="copy-ticket">Copier le ticket</button></div></div>';
      return html;
    }
    if (!validSide) {
      return '<div class="empty-inline"><strong>Aucun ordre à exécuter</strong>Le plan est en attente : la stratégie demande de rester à l\'écart.</div>';
    }
    const disabled = !p.actionable;
    const label = disabled ? 'Plan non exécutable' : (mode === 'live' ? 'Exécuter en réel' : 'Exécuter en simulation');
    html += '<div class="plan-actions">' +
      '<button type="button" class="btn btn-primary btn-lg btn-block" data-action="execute-plan"' + (disabled ? ' disabled' : '') + '>' + icon(mode === 'live' ? 'send' : 'play') + label + '</button>' +
      '<button type="button" class="btn btn-secondary btn-block" data-action="copy-ticket">' + icon('copy') + 'Copier le ticket</button>' +
      '<div class="plan-exec-note">' + icon(mode === 'live' ? 'shield' : 'lock') +
        (mode === 'live' ? 'Confirmation forte + risk gate complet + pont MT5 local' : 'Risk gate complet · aucun ordre réel envoyé') +
      '</div>' +
      '</div>';
    return html;
  }
  S.planActionsHTML = planActionsHTML;

  function renderPlanSkeleton() {
    return '<section class="card plan-card"><div class="plan-inner">' +
      '<div class="plan-head"><div><span class="eyebrow">Plan de trade</span><div class="skeleton" style="width:190px;height:26px;margin-top:9px"></div></div><div class="skeleton" style="width:82px;height:26px"></div></div>' +
      '<div class="skeleton" style="height:44px"></div>' +
      '<div class="skeleton" style="height:62px"></div><div class="skeleton" style="height:62px"></div><div class="skeleton" style="height:62px"></div>' +
      '<div class="stat-tiles"><div class="skeleton" style="height:66px"></div><div class="skeleton" style="height:66px"></div><div class="skeleton" style="height:66px"></div><div class="skeleton" style="height:66px"></div></div>' +
      '<div class="skeleton" style="height:48px"></div>' +
      '</div></section>';
  }

  function renderPlanCard() {
    const a = state.analysis;
    if (state.analysisLoading && !a) return renderPlanSkeleton();
    if (!a) {
      return '<section class="card plan-card"><div class="plan-inner">' +
        '<div class="plan-head"><div><span class="eyebrow">Plan de trade</span><h2 class="card-title" style="margin-top:6px">Aucun plan pour l\'instant</h2></div></div>' +
        '<p class="plan-summary">Dépose une capture ou lance la démonstration : SILLAGE en déduit le sens, les niveaux et la taille de position.</p>' +
        '<div class="empty-inline"><strong>La capture est la première étape</strong>Le plan apparaîtra ici avec entrée, stop loss, take profit, volume, risque en dollars et contrôles de confluence.</div>' +
      '</div></section>';
    }

    const p = a.plan || {};
    const side = p.side || 'WAIT';
    const validSide = side === 'BUY' || side === 'SELL';
    const mode = state.exec && state.exec.mode === 'live' ? 'live' : 'paper';
    const title = side === 'BUY' ? 'Acheter EUR/USD' : side === 'SELL' ? 'Vendre EUR/USD' : 'Rester à l\'écart';
    const conf = Number(p.confidence) || 0;
    const confDigits = Math.abs(conf - Math.round(conf)) > 0.05 ? 1 : 0;
    const confCls = side === 'BUY' ? 'bull' : side === 'SELL' ? 'bear' : '';
    const d1 = S.side.confluence(p.d1_confluence);
    const cfg = (state.config && state.config.strategy) || {};

    let tilesHtml = '';
    if (validSide) {
      tilesHtml = '<div class="stat-tiles">' +
        statTile('Volume', F.lots(p.volume), 'Pas de 0,01 lot · 1 lot = 1 000 unités') +
        statTile('Risque', F.usd(p.risk_usd, 2), F.num(p.risk_pct_actual, 2) + ' % du capital · budget ' + F.usd(p.risk_budget_usd, 2)) +
        statTile('Ratio R:R', isNum(p.rr) ? '1:' + F.num(p.rr, 2) : '—', 'Cible = ' + F.num(p.rr, 2) + ' × le risque') +
        statTile('Marge', '≈ ' + F.usd(p.margin_usd, 2), F.num(p.margin_pct, 1) + ' % du capital · levier 1:' + F.num(isNum(cfg.leverage) ? cfg.leverage : 500, 0)) +
        statTile('Stop', F.num(p.sl_pips, 1) + ' pips', 'ATR extrait ' + F.num(p.atr_pips, 1) + ' pips') +
        statTile('Cible', F.num(p.tp_pips, 1) + ' pips', isNum(p.tp) ? F.price(p.tp) : '—') +
        '</div>';
    } else {
      tilesHtml = '<div class="stat-tiles">' +
        statTile('Budget risque', F.usd(p.risk_budget_usd, 2), '1 % du capital papier') +
        statTile('Confiance', F.num(conf, confDigits) + ' / 100', 'Seuil d\'exécution : 55') +
        statTile('Setup', 'Aucun', 'Tendance, repli et retournement non alignés') +
        statTile('Session', p.session_open ? 'Ouverte' : 'Fermée', 'Fenêtre 07h–17h UTC') +
        '</div>';
    }

    const warnings = Array.isArray(p.warnings) ? p.warnings : [];
    const warningsHtml = warnings.length
      ? '<div style="display:flex;flex-direction:column;gap:8px">' +
          warnings.map((w) => '<div class="notice' + (p.d1_confluence === 'conflit' ? ' bear' : '') + '">' + icon('alert') + '<div>' + esc(w) + '</div></div>').join('') +
        '</div>'
      : '';

    return '<section class="card plan-card"><div class="plan-inner">' +
      '<div class="plan-head">' +
        '<div><span class="eyebrow">Plan de trade</span><h2 class="card-title" style="margin-top:6px">' + title + '</h2></div>' +
        '<div class="plan-direction">' + S.side.pill(side) + '<span class="pill ' + d1.cls + '">' + d1.label + '</span></div>' +
      '</div>' +
      '<div>' +
        '<div class="confidence-row"><span class="label">Confiance de confluence</span><span class="value">' + F.num(conf, confDigits) + ' <span>/ 100</span></span></div>' +
        '<div class="confidence-bar"><div class="confidence-fill ' + confCls + '" style="width:' + S.fmt.clamp(conf, 0, 100).toFixed(1) + '%"></div><div class="confidence-threshold" title="Seuil d\'exécution : 55"></div></div>' +
        '<div class="confidence-scale"><span>5</span><span>Seuil 55</span><span>96</span></div>' +
      '</div>' +
      '<p class="plan-summary">' + esc(p.summary || '') + '</p>' +
      (validSide ? levelsHTML(p) : '<div class="empty-inline"><strong>Pas de setup validé</strong>La stratégie préfère l\'attente à un trade forcé. Dépose une capture plus récente ou attends un alignement clair.</div>') +
      tilesHtml +
      planActionsHTML(p) +
      warningsHtml +
      '<div class="plan-exec-note" style="justify-content:flex-start">' + icon('clock') + 'Généré le ' + esc(S.fmtDate(p.created_at, 'full')) + ' · ' + esc(p.id || '') + '</div>' +
      '</div></section>';
  }

  S.renderAnalyser = function () {
    const main = mainEl();
    if (!main) return;
    main.innerHTML = '<div class="view">' +
      '<div class="analysis-grid">' +
        '<div class="analysis-left">' + renderChartCard() + renderReadingCard() + '</div>' +
        '<aside class="analysis-right" aria-label="Plan de trade">' + renderPlanCard() + '</aside>' +
      '</div>' +
      pageFoot() +
      '</div>';
  };

  /* ========================================================================
     BACKTEST
     ======================================================================== */
  function btInput(inputs, key) {
    if (inputs && isNum(inputs[key])) return String(inputs[key]);
    return String(S.DEFAULT_BACKTEST_INPUTS[key]);
  }

  function renderBacktestForm(inputs) {
    const loading = state.backtestLoading;
    return '<section class="card" id="backtest-form-card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Paramètres du test</span><h2 class="card-title">Reproduire la vérification</h2><small>Les valeurs par défaut correspondent au plan EUR/USD H1 de référence.</small></div>' +
        '<span class="pill pill-muted">Spread + slippage inclus</span></div>' +
      '<form class="bt-form" id="backtest-form" novalidate>' +
        '<div class="field"><label for="bt-balance">Capital initial ($)</label><input class="input mono" id="bt-balance" name="initial_balance" type="number" min="20" max="100000" step="1" value="' + esc(btInput(inputs, 'initial_balance')) + '" required></div>' +
        '<div class="field"><label for="bt-risk">Risque par trade (%)</label><input class="input mono" id="bt-risk" name="risk_pct" type="number" min="0.25" max="3" step="0.05" value="' + esc(btInput(inputs, 'risk_pct')) + '" required></div>' +
        '<div class="field"><label for="bt-spread">Spread (pips)</label><input class="input mono" id="bt-spread" name="spread_pips" type="number" min="0.2" max="5" step="0.1" value="' + esc(btInput(inputs, 'spread_pips')) + '" required></div>' +
        '<div class="field"><label for="bt-slip">Slippage (pips)</label><input class="input mono" id="bt-slip" name="slip_pips" type="number" min="0" max="2" step="0.1" value="' + esc(btInput(inputs, 'slip_pips')) + '" required></div>' +
        '<div class="field"><label for="bt-sl">Stop loss (× ATR)</label><input class="input mono" id="bt-sl" name="sl_atr_mult" type="number" min="0.5" max="3" step="0.1" value="' + esc(btInput(inputs, 'sl_atr_mult')) + '" required></div>' +
        '<div class="field"><label for="bt-tp">Take profit (× R)</label><input class="input mono" id="bt-tp" name="tp_r_multiple" type="number" min="1" max="4" step="0.1" value="' + esc(btInput(inputs, 'tp_r_multiple')) + '" required></div>' +
        '<div class="field"><span class="field-label">Options</span><div class="bt-toggles">' +
          '<label class="switch"><input type="checkbox" id="bt-d1" name="use_d1_filter"' + (inputs.use_d1_filter !== false ? ' checked' : '') + '><span class="switch-track"></span>Filtre de tendance D1</label>' +
          '<label class="switch"><input type="checkbox" id="bt-round" name="use_lot_rounding"' + (inputs.use_lot_rounding !== false ? ' checked' : '') + '><span class="switch-track"></span>Arrondi des lots (0,01)</label>' +
        '</div></div>' +
        '<div class="form-row-wide">' +
          '<p class="hint" style="max-width:560px">Même moteur que l\'analyse de capture et le risk gate : EMA 50/200, RSI 14, stop 1,5 × ATR borné, cible 2R, passage à break-even à 1R, trailing à partir de 1,5R, clôture le vendredi à 20h UTC.</p>' +
          '<div class="bt-actions">' +
            '<button type="button" class="btn btn-ghost" data-action="reset-backtest"' + (loading ? ' disabled' : '') + '>' + icon('refresh') + 'Valeurs par défaut</button>' +
            '<button type="submit" class="btn btn-primary"' + (loading ? ' disabled' : '') + '>' + icon('play') + (loading ? 'Calcul en cours…' : 'Lancer le backtest') + '</button>' +
          '</div>' +
        '</div>' +
      '</form>' +
      '</section>';
  }

  function kpiHTML(label, value, sub, valueClass) {
    return '<div class="kpi"><div class="k-label">' + esc(label) + '</div><div class="k-value ' + (valueClass || '') + '">' + value + '</div><div class="k-sub">' + esc(sub) + '</div></div>';
  }

  function btSourceLabel(bt) {
    if (bt.source_label) return bt.source_label;
    const src = bt.stats && bt.stats.source;
    return src === 'live' ? 'Yahoo Finance (live)' : 'Données embarquées (démo)';
  }

  function renderBacktestResults(bt, inputs) {
    const s = bt.stats || {};
    const trades = Array.isArray(bt.trades) ? bt.trades : [];
    const ret = Number(s.total_return_pct) || 0;
    const pf = Number(s.profit_factor);
    const srcLabel = bt.sourceLabel || btSourceLabel(bt);
    const period = S.fmtDate(s.period_start, 'date') + ' → ' + S.fmtDate(s.period_end, 'date');

    const kpis = '<div class="kpi-grid">' +
      kpiHTML('Solde final', F.usd(s.final_balance), 'Départ ' + F.usd(s.initial_balance) + ' · P&L ' + F.signedUsd(s.total_pnl_usd), 'gold') +
      kpiHTML('Rendement total', F.signedPct(ret, 2), 'Sur ' + period, ret >= 0 ? 'bull' : 'bear') +
      kpiHTML('Trades', F.num(s.trades, 0), F.num(s.trades_per_week, 2) + ' / semaine · ignorés : ' + F.num(s.skipped_signals, 0), '') +
      kpiHTML('Taux de réussite', F.pct(s.win_rate_pct, 1), 'Gain moy. ' + F.num(s.avg_win_r, 2) + ' R · perte moy. ' + F.num(s.avg_loss_r, 2) + ' R', '') +
      kpiHTML('Profit factor', isNum(s.profit_factor) ? F.num(pf, 2) : '—', 'Espérance ' + F.signedUsd(s.expectancy_usd, 3) + ' / trade · ' + F.num(s.avg_r, 3) + ' R', isNum(s.profit_factor) && pf >= 1 ? 'bull' : 'bear') +
      kpiHTML('Drawdown max', F.pct(s.max_drawdown_pct, 2), F.usd(-Math.abs(Number(s.max_drawdown_usd) || 0)) + ' · ' + F.num(s.max_consecutive_losses, 0) + ' pertes d\'affilée', 'bear') +
      '</div>';

    const equityCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Capital</span><h2 class="card-title">Courbe de capital</h2><small>' + F.num(s.trades, 0) + ' trades · capital composé, lots arrondis au pas de 0,01</small></div>' +
        '<span class="pill ' + (ret >= 0 ? 'pill-bull' : 'pill-bear') + '">' + F.signedPct(ret, 2) + '</span></div>' +
      '<div class="chart-box">' + S.equityChartSVG(bt.equity_curve, { id: 'bt-equity', width: 760, height: 276 }) + '</div>' +
      '<div class="chart-foot"><span>Départ ' + F.usd(s.initial_balance) + ' · Arrivée ' + F.usd(s.final_balance) + '</span><span>' + esc(srcLabel) + ' · ' + period + '</span></div>' +
      '</section>';

    const mc = bt.monte_carlo || {};
    const mcCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Robustesse</span><h2 class="card-title">Monte Carlo</h2><small>' + F.num(mc.paths, 0) + ' tirages · ordre des ' + F.num(s.trades, 0) + ' trades rebattu</small></div></div>' +
      '<div class="mc-stats" style="padding-top:14px">' +
        '<div class="mc-stat"><div class="m-label">Probabilité de profit</div><div class="m-value bull">' + F.pct(mc.probability_profit_pct, 1) + '</div></div>' +
        '<div class="mc-stat"><div class="m-label">Médiane</div><div class="m-value">' + F.signedPct(mc.median_return_pct, 1) + '</div></div>' +
        '<div class="mc-stat"><div class="m-label">Risque de ruine</div><div class="m-value">' + F.pct(mc.risk_of_ruin_pct, 1) + '</div></div>' +
        '<div class="mc-stat"><div class="m-label">5e percentile</div><div class="m-value bear">' + F.signedPct(mc.p5_return_pct, 1) + '</div></div>' +
        '<div class="mc-stat"><div class="m-label">95e percentile</div><div class="m-value bull">' + F.signedPct(mc.p95_return_pct, 1) + '</div></div>' +
        '<div class="mc-stat"><div class="m-label">Drawdown médian</div><div class="m-value">' + F.pct(mc.median_max_dd_pct, 1) + '</div></div>' +
      '</div>' +
      '<div class="mc-hist">' + S.histSVG(mc.distribution) + '</div>' +
      '<div class="chart-foot" style="padding:0 18px 16px"><span>Distribution des rendements sur la durée complète</span><span>Gain : turquoise · perte : corail</span></div>' +
      '</section>';

    const yearly = bt.yearly || {};
    const years = Object.keys(yearly).sort();
    const yearlyCard = '<section class="card">' +
      '<div class="card-head"><div><span class="eyebrow">Saisonnalité</span><h2 class="card-title">Par année</h2></div></div>' +
      '<div class="card-body">' +
        (years.length
          ? '<table class="mini-table"><thead><tr><th>Année</th><th class="num">Trades</th><th class="num">Réussite</th><th class="num">Rendement</th></tr></thead><tbody>' +
            years.map((y) => {
              const r = yearly[y] || {};
              return '<tr><td>' + esc(y) + '</td><td class="num">' + F.num(r.trades, 0) + '</td><td class="num">' + F.pct(r.win_rate_pct, 1) + '</td><td class="num ' + (Number(r.return_pct) >= 0 ? 'bull' : 'bear') + '">' + F.signedPct(r.return_pct, 2) + '</td></tr>';
            }).join('') +
            '</tbody></table>'
          : '<div class="empty-inline">Aucune année disponible.</div>') +
      '</div></section>';

    const bySide = bt.by_side || {};
    const sideCard = '<section class="card">' +
      '<div class="card-head"><div><span class="eyebrow">Répartition</span><h2 class="card-title">Par sens</h2></div></div>' +
      '<div class="card-body">' +
        '<table class="mini-table"><thead><tr><th>Signal</th><th class="num">Trades</th><th class="num">Réussite</th><th class="num">R moy.</th><th class="num">P&L</th></tr></thead><tbody>' +
        ['BUY', 'SELL'].map((key) => {
          const r = bySide[key] || {};
          return '<tr><td>' + S.side.label(key) + '</td><td class="num">' + F.num(r.trades, 0) + '</td><td class="num">' + F.pct(r.win_rate_pct, 1) + '</td><td class="num">' + F.num(r.avg_r, 2) + '</td><td class="num ' + (Number(r.pnl_usd) >= 0 ? 'bull' : 'bear') + '">' + F.signedUsd(r.pnl_usd) + '</td></tr>';
        }).join('') +
        '</tbody></table>' +
        '<div class="subhead" style="margin-top:20px">Audit express</div>' +
        '<table class="mini-table"><tbody>' +
          '<tr><td>Espérance par trade</td><td class="num">' + F.signedUsd(s.expectancy_usd, 3) + '</td></tr>' +
          '<tr><td>R moyen par trade</td><td class="num">' + F.num(s.avg_r, 3) + '</td></tr>' +
          '<tr><td>Meilleur / pire trade</td><td class="num">' + F.num(s.best_trade_r, 2) + ' R / ' + F.num(s.worst_trade_r, 2) + ' R</td></tr>' +
          '<tr><td>Stop moyen</td><td class="num">' + F.num(s.avg_sl_pips, 1) + ' pips</td></tr>' +
          '<tr><td>Durée moyenne</td><td class="num">' + F.num(s.avg_bars_held, 1) + ' h</td></tr>' +
        '</tbody></table>' +
      '</div></section>';

    const byReason = bt.by_reason || {};
    const reasons = Object.keys(byReason).map((k) => Object.assign({ key: k }, byReason[k]));
    const maxAbsPnl = Math.max.apply(null, reasons.map((r) => Math.abs(Number(r.pnl_usd) || 0)).concat([0.01]));
    const reasonCard = '<section class="card">' +
      '<div class="card-head"><div><span class="eyebrow">Sorties</span><h2 class="card-title">Comment les trades se terminent</h2></div></div>' +
      '<div class="card-body"><div class="breakdown">' +
        (reasons.length ? reasons.map((r) => {
          const pnl = Number(r.pnl_usd) || 0;
          const cls = pnl >= 0 ? 'bull' : 'bear';
          const width = Math.max(3, Math.min(100, Math.abs(pnl) / maxAbsPnl * 100));
          return '<div class="breakdown-row">' +
            '<div class="breakdown-top"><div><div class="breakdown-label">' + esc(r.label || S.reason.label(r.key)) + '</div>' +
              '<div class="breakdown-meta">' + F.num(r.trades, 0) + ' trades · ' + F.num(r.avg_r, 2) + ' R moyen</div></div>' +
              '<div class="breakdown-pnl ' + cls + '">' + F.signedUsd(pnl) + '</div></div>' +
            '<div class="breakdown-bar ' + cls + '"><span style="width:' + width.toFixed(1) + '%"></span></div>' +
            '</div>';
        }).join('') : '<div class="empty-inline">Aucune sortie enregistrée.</div>') +
      '</div>' +
      '<div class="notice neutral" style="margin-top:18px">' + icon('info') +
        '<div>Un taux de réussite sous 50 % peut rester profitable : la cible est à 2R pour 1R risqué. Le drawdown et les séries de pertes comptent autant que le rendement.</div>' +
      '</div></div></section>';

    const sensitivity = Array.isArray(bt.sensitivity) ? bt.sensitivity : [];
    const baseSpread = Number(inputs && inputs.spread_pips);
    const sensCard = sensitivity.length ? '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Fragilité</span><h2 class="card-title">Sensibilité au spread</h2><small>Même stratégie, même slippage de ' + F.num(inputs && inputs.slip_pips, 1) + ' pip, coûts de transaction variables.</small></div>' +
        '<span class="pill pill-muted">Lecture : plus le spread monte, plus le rendement s\'amincit</span></div>' +
      '<div class="card-body" style="padding-top:16px"><div class="sens-grid">' +
        sensitivity.map((r) => {
          const active = isNum(baseSpread) && Math.abs(Number(r.spread_pips) - baseSpread) < 0.01;
          const retS = Number(r.total_return_pct) || 0;
          return '<div class="sens-card' + (active ? ' active' : '') + '">' +
            '<div class="s-head">Spread ' + F.num(r.spread_pips, 1) + ' pip' + (active ? ' · testé' : '') + '<span>' + F.num(r.total_pips, 1) + ' pips coût total</span></div>' +
            '<div class="s-ret ' + (retS >= 0 ? 'bull' : 'bear') + '">' + F.signedPct(retS, 2) + '</div>' +
            '<div class="s-sub">PF ' + (isNum(r.profit_factor) ? F.num(r.profit_factor, 2) : '—') + ' · DD max ' + F.pct(r.max_drawdown_pct, 2) + ' · ' + F.num(r.trades, 0) + ' trades</div>' +
            '</div>';
        }).join('') +
      '</div></div></section>' : '';

    const reasonCls = (reason) => reason === 'tp' ? 'bull' : reason === 'sl' ? 'bear' : '';
    const tradesCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Détail</span><h2 class="card-title">' + F.num(trades.length, 0) + ' trades simulés</h2><small>Du plus récent au plus ancien · journaux arrondis à 4 décimales</small></div>' +
        '<span class="pill pill-muted">Risque ' + F.num(s.risk_pct, 2) + ' % · spread ' + F.num(s.spread_pips, 1) + ' + ' + F.num(s.slip_pips, 1) + ' pip</span></div>' +
      '<div class="card-body flush"><div class="table-wrap scroll-y" style="border:0;border-radius:0 0 var(--radius-xl) var(--radius-xl);max-height:480px">' +
        (trades.length
          ? '<table class="data"><thead><tr><th>#</th><th>Entrée</th><th>Sens</th><th class="num">Prix entrée</th><th class="num">Prix sortie</th><th class="num">Lots</th><th class="num">R</th><th class="num">P&amp;L</th><th class="num">Solde</th><th>Motif</th></tr></thead><tbody>' +
            trades.slice().reverse().map((t) => '<tr>' +
              '<td class="mono">' + esc(t.id) + '</td>' +
              '<td class="mono">' + esc(S.fmtDate(t.entry_time, 'short')) + '</td>' +
              '<td><span class="pill ' + (t.side === 'BUY' ? 'pill-bull' : 'pill-bear') + '">' + S.side.label(t.side) + '</span></td>' +
              '<td class="num">' + F.price(t.entry) + '</td>' +
              '<td class="num">' + F.price(t.exit) + '</td>' +
              '<td class="num">' + F.num(t.lots, 2) + '</td>' +
              '<td class="num ' + (Number(t.r_multiple) >= 0 ? 'bull' : 'bear') + '">' + F.num(t.r_multiple, 2) + '</td>' +
              '<td class="num ' + (Number(t.pnl_usd) >= 0 ? 'bull' : 'bear') + '">' + F.signedUsd(t.pnl_usd) + '</td>' +
              '<td class="num">' + F.usd(t.balance) + '</td>' +
              '<td>' + S.reason.pill(t.reason) + '</td>' +
              '</tr>').join('') +
            '</tbody></table>'
          : '<div class="empty-inline" style="margin:18px">Aucun trade sur la période avec ces paramètres.</div>') +
      '</div></div></section>';

    return '<div class="view" style="gap:18px">' + kpis + '<div class="bt-grid">' + equityCard + mcCard + '</div>' +
      '<div class="triple-grid">' + yearlyCard + sideCard + reasonCard + '</div>' + sensCard + tradesCard +
      '<div class="notice neutral">' + icon('info') +
        '<div><strong>Ce que ce test prouve — et ce qu\'il ne prouve pas.</strong> Il vérifie la cohérence des règles sur un historique précis (Yahoo Finance / données embarquées, ' + esc(srcLabel) + '), avec spread et slippage modélisés. Il ne prédit pas le futur, ne remplace pas la démo Exness, et les résultats réels dépendent du spread, de l\'exécution et de la discipline.</div>' +
      '</div>' +
      '</div>';
  }

  S.renderBacktest = function () {
    const main = mainEl();
    if (!main) return;
    const inputs = state.backtestInputs || S.DEFAULT_BACKTEST_INPUTS;
    const band = '<section class="card editorial-band">' +
      '<div class="editorial-quote">La stratégie n\'apprend pas.<em>Elle se vérifie.</em></div>' +
      '<div class="editorial-divider"></div>' +
      '<div class="editorial-text"><strong>Aucun modèle n\'est entraîné, aucune règle ne bouge toute seule.</strong> Les mêmes conditions EMA 50/200, RSI 14 et ATR sont appliquées à chaque bougie H1 depuis mars 2024, puis chaque trade est filtré par le risk gate. Le but n\'est pas de « trouver » un passé idéal, mais de mesurer la robustesse hors échantillon : rendement, drawdown, séries de pertes et sensibilité aux coûts.</div>' +
      '</section>';
    const form = renderBacktestForm(inputs);
    let results = '';
    if (state.backtestLoading) {
      results = '<section class="card"><div class="loading-panel"><div class="loader-ring"></div><div><strong>Backtest en cours…</strong><span>Simulation bougie par bougie, Monte Carlo et sensibilité au spread.</span></div></div></section>';
    } else if (state.backtestError) {
      results = '<div class="notice bear">' + icon('alert') + '<div><strong>Backtest impossible.</strong> ' + esc(state.backtestError) + '</div></div>';
    } else if (state.backtest) {
      results = renderBacktestResults(state.backtest, inputs);
    } else {
      results = '<div class="empty-inline"><strong>Prêt à vérifier</strong>Lance le backtest pour confronter la stratégie à près de trois ans de EUR/USD H1.</div>';
    }
    main.innerHTML = '<div class="view">' + band + form + results + pageFoot() + '</div>';
  };

})();
