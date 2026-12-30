/* ==========================================================================
   SILLAGE — contrôleur d'interface : actions, formulaires, modales, polling.
   ========================================================================== */
(function () {
  'use strict';

  const S = window.Sillage;
  const state = S.state;
  const F = S.fmt;
  const esc = S.esc;
  const icon = S.icon;

  function isNum(v) { return v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v)); }
  function byId(id) { return document.getElementById(id); }

  let pendingExecution = null;
  let modalBusy = false;
  let closingBusy = false;
  let initialized = false;

  /* ========================================================================
     Rendu & navigation
     ======================================================================== */

  function renderRoute() {
    S.renderSidebar();
    S.renderTopbar();
    S.updateClock();
    if (state.route === 'analyser') {
      S.renderAnalyser();
    } else if (state.route === 'backtest') {
      S.renderBacktest();
    } else if (state.route === 'execution') {
      S.renderExecutionView();
    } else if (state.route === 'journal') {
      S.renderJournalView();
    } else if (state.route === 'reglages') {
      S.renderSettingsView();
    }
    const view = S.VIEWS[state.route] || S.VIEWS.analyser;
    document.title = view.title + ' — SILLAGE · Trading Desk';
  }
  S.renderRoute = renderRoute;

  function syncDraftFromExec(force) {
    if (!state.exec) return;
    if (!state.execDraft || force) {
      state.execDraft = {
        bridge_url: state.exec.bridge_url || 'http://127.0.0.1:8787',
        bridge_token: '',
        symbol: state.exec.symbol || 'EURUSDm'
      };
    }
  }

  async function afterRouteEnter() {
    if (state.route === 'execution') {
      await Promise.allSettled([S.loadExecSettings(), S.loadAccount()]);
      syncDraftFromExec(false);
      if (state.route === 'execution') renderRoute();
    } else if (state.route === 'journal') {
      loadJournal();
    } else if (state.route === 'backtest') {
      maybeAutoRunBacktest();
    } else if (state.route === 'reglages' && !state.config) {
      await S.loadConfig();
      if (state.route === 'reglages') renderRoute();
    }
  }

  function onRouteChange() {
    const next = S.normalizeRoute();
    if (next === state.route && initialized) {
      const canonical = '#/' + next;
      if (location.hash !== canonical) history.replaceState(null, '', canonical);
      return;
    }
    closeModal(true);
    state.route = next;
    const canonical = '#/' + next;
    if (location.hash !== canonical) history.replaceState(null, '', canonical);
    renderRoute();
    try { window.scrollTo({ top: 0, behavior: 'auto' }); } catch (e) { window.scrollTo(0, 0); }
    afterRouteEnter();
  }

  /* ========================================================================
     Chargement des données de vue
     ======================================================================== */

  function startAnalysis(mode) {
    state.analysisLoading = true;
    state.analysisMode = mode;
    state.analysisError = null;
    state.analysis = null;
    state.analysisAttempted = true;
    S.startAnalysisLoader(mode);
    renderRoute();
  }

  function finishAnalysis() {
    state.analysisLoading = false;
    S.stopAnalysisLoader();
  }

  async function analyzeDemo() {
    if (state.analysisLoading) return;
    startAnalysis('demo');
    try {
      const data = await S.api('/api/analyze/demo', { method: 'POST' });
      state.analysis = data;
      state.analysisError = null;
      state.tab = 'capture';
      state.overlay = true;
      state.lastFile = null;
      state.analysisMode = 'demo';
    } catch (err) {
      state.analysisError = S.errorMessage(err);
    } finally {
      finishAnalysis();
      if (state.route === 'analyser') renderRoute();
      S.loadAccount();
    }
  }

  function isSupportedImage(file) {
    if (!file) return false;
    if (['image/png', 'image/jpeg', 'image/webp'].indexOf(file.type) !== -1) return true;
    return /\.(png|jpe?g|webp)$/i.test(file.name || '');
  }

  function readManualValues() {
    const priceEl = byId('manual-price');
    const ampEl = byId('manual-amplitude');
    if (priceEl) state.manualPrice = priceEl.value;
    if (ampEl) state.manualAmplitude = ampEl.value;
    const priceRaw = String(state.manualPrice === null || state.manualPrice === undefined ? '' : state.manualPrice).trim().replace(',', '.');
    const ampRaw = String(state.manualAmplitude === null || state.manualAmplitude === undefined ? '' : state.manualAmplitude).trim().replace(',', '.');
    let currentPrice = null;
    let amplitude = null;
    if (priceRaw !== '') {
      currentPrice = Number(priceRaw);
      if (!Number.isFinite(currentPrice) || currentPrice < 0.2 || currentPrice > 5000) {
        return { error: 'Prix courant manuel invalide : indique une valeur entre 0,2 et 5000 (ex. 1.07025).' };
      }
    }
    if (ampRaw !== '') {
      amplitude = Number(ampRaw);
      if (!Number.isFinite(amplitude) || amplitude < 5 || amplitude > 5000) {
        return { error: 'Amplitude manuelle invalide : indique 5 à 5000 pips (ex. 180).' };
      }
    }
    return { currentPrice, amplitude };
  }

  async function analyzeFile(file) {
    if (state.analysisLoading) return;
    if (!file) return;
    if (!isSupportedImage(file)) {
      S.toast('Format non supporté : utilise une capture PNG, JPEG ou WebP.', 'error');
      return;
    }
    if (file.size > 8 * 1024 * 1024) {
      S.toast('Image trop lourde : 8 Mo maximum.', 'error');
      return;
    }
    if (file.size === 0) {
      S.toast('Le fichier est vide.', 'error');
      return;
    }
    const manual = readManualValues();
    if (manual.error) {
      S.toast(manual.error, 'error');
      return;
    }
    const form = new FormData();
    form.append('file', file, file.name || 'capture.png');
    if (manual.currentPrice !== null) form.append('manual_current_price', String(manual.currentPrice));
    if (manual.amplitude !== null) form.append('manual_amplitude_pips', String(manual.amplitude));

    state.lastFile = file;
    startAnalysis('upload');
    try {
      const data = await S.api('/api/analyze', { method: 'POST', body: form });
      state.analysis = data;
      state.analysisError = null;
      state.tab = 'capture';
      state.overlay = true;
      state.analysisMode = 'upload';
    } catch (err) {
      state.analysisError = S.errorMessage(err);
    } finally {
      finishAnalysis();
      if (state.route === 'analyser') renderRoute();
      S.loadAccount();
    }
  }

  async function reanalyze() {
    if (state.analysisLoading) return;
    const manual = readManualValues();
    if (manual.error) {
      S.toast(manual.error, 'error');
      return;
    }
    state.manualOpen = true;
    if (state.lastFile) {
      analyzeFile(state.lastFile);
      return;
    }
    const isDemo = state.analysis && state.analysis.image_url === '/static/img/demo-chart.png';
    if (!isDemo) {
      S.toast("Lance d'abord une analyse (capture ou démonstration), puis ajuste les repères.", 'error');
      return;
    }
    try {
      S.toast('Relecture de la capture de démonstration avec tes repères…', 'info', 3600);
      const resp = await fetch('/static/img/demo-chart.png', { cache: 'force-cache' });
      if (!resp.ok) throw new Error('Capture de démonstration introuvable.');
      const blob = await resp.blob();
      const demoFile = new File([blob], 'demo-chart.png', { type: 'image/png' });
      await analyzeFile(demoFile);
    } catch (err) {
      S.toast(S.errorMessage(err), 'error');
    }
  }

  /* ------------------------------------------------------------------------
     Backtest
     ------------------------------------------------------------------------ */

  function readBacktestInputs() {
    const numVal = (id) => {
      const el = byId(id);
      return el ? Number(String(el.value).replace(',', '.')) : NaN;
    };
    const inputs = {
      initial_balance: numVal('bt-balance'),
      risk_pct: numVal('bt-risk'),
      spread_pips: numVal('bt-spread'),
      slip_pips: numVal('bt-slip'),
      sl_atr_mult: numVal('bt-sl'),
      tp_r_multiple: numVal('bt-tp'),
      use_d1_filter: !!(byId('bt-d1') && byId('bt-d1').checked),
      use_lot_rounding: !!(byId('bt-round') && byId('bt-round').checked)
    };
    const invalid = (v) => !Number.isFinite(v);
    if (invalid(inputs.initial_balance) || inputs.initial_balance < 20 || inputs.initial_balance > 100000) {
      return { error: 'Capital initial invalide (20 à 100 000 $).' };
    }
    if (invalid(inputs.risk_pct) || inputs.risk_pct < 0.25 || inputs.risk_pct > 3) {
      return { error: 'Risque par trade invalide (0,25 à 3 %).' };
    }
    if (invalid(inputs.spread_pips) || inputs.spread_pips < 0.2 || inputs.spread_pips > 5) {
      return { error: 'Spread invalide (0,2 à 5 pips).' };
    }
    if (invalid(inputs.slip_pips) || inputs.slip_pips < 0 || inputs.slip_pips > 2) {
      return { error: 'Slippage invalide (0 à 2 pips).' };
    }
    if (invalid(inputs.sl_atr_mult) || inputs.sl_atr_mult < 0.5 || inputs.sl_atr_mult > 3) {
      return { error: 'Multiplicateur de stop invalide (0,5 à 3 × ATR).' };
    }
    if (invalid(inputs.tp_r_multiple) || inputs.tp_r_multiple < 1 || inputs.tp_r_multiple > 4) {
      return { error: 'Take profit invalide (1 à 4 R).' };
    }
    return { inputs };
  }

  async function runBacktest(inputs) {
    if (state.backtestLoading) return;
    state.backtestInputs = Object.assign({}, inputs);
    state.backtestLoading = true;
    state.backtestAttempted = true;
    state.backtestError = null;
    if (state.route === 'backtest') renderRoute();
    try {
      const data = await S.api('/api/backtest', { method: 'POST', body: inputs });
      state.backtest = data;
      state.backtestError = null;
    } catch (err) {
      state.backtestError = S.errorMessage(err);
    } finally {
      state.backtestLoading = false;
      if (state.route === 'backtest') renderRoute();
    }
  }

  function maybeAutoRunBacktest() {
    if (state.backtest || state.backtestLoading || state.backtestAttempted) return;
    const parsed = readBacktestInputs();
    const inputs = parsed.inputs || Object.assign({}, S.DEFAULT_BACKTEST_INPUTS, state.backtestInputs || {});
    runBacktest(inputs);
  }

  function resetBacktest() {
    if (state.backtestLoading) return;
    S.initBacktestInputs(true);
    state.backtest = null;
    state.backtestError = null;
    state.backtestAttempted = false;
    if (state.route === 'backtest') renderRoute();
    S.toast('Paramètres du backtest réinitialisés.', 'info', 3200);
  }

  /* ------------------------------------------------------------------------
     Journal
     ------------------------------------------------------------------------ */

  async function loadJournal(options) {
    const notify = options && options.notify;
    if (state.journalLoading) return;
    state.journalLoading = true;
    state.journalError = null;
    if (state.route === 'journal') renderRoute();
    try {
      const data = await S.api('/api/journal?limit=200');
      state.journal = data;
      if (notify) S.toast('Journal mis à jour.', 'success', 3200);
    } catch (err) {
      state.journalError = S.errorMessage(err);
      if (notify || state.journal) S.toast(state.journalError, 'error');
    } finally {
      state.journalLoading = false;
      if (state.route === 'journal') renderRoute();
    }
  }

  /* ========================================================================
     Modales — outils
     ======================================================================== */

  function showModal(config) {
    modalBusy = false;
    S.modal.show(config);
  }

  function closeModal(force) {
    if (modalBusy && !force) return;
    modalBusy = false;
    pendingExecution = null;
    S.modal.close();
  }

  function lockModal() {
    modalBusy = true;
    const root = byId('modal-root');
    if (!root) return;
    const closeBtn = root.querySelector('.modal-close');
    if (closeBtn) closeBtn.disabled = true;
  }

  function unlockModal() {
    modalBusy = false;
    const root = byId('modal-root');
    if (!root) return;
    const closeBtn = root.querySelector('.modal-close');
    if (closeBtn) closeBtn.disabled = false;
  }

  function setButtonBusy(btn, label) {
    if (!btn) return;
    if (!btn.dataset.originalHtml) btn.dataset.originalHtml = btn.innerHTML;
    btn.disabled = true;
    btn.textContent = label;
  }

  function clearButtonBusy(btn) {
    if (!btn) return;
    if (btn.dataset.originalHtml) {
      btn.innerHTML = btn.dataset.originalHtml;
      delete btn.dataset.originalHtml;
    }
    btn.disabled = false;
  }

  function trapFocus(event) {
    const root = byId('modal-root');
    if (!root || root.hidden) return;
    const focusable = Array.from(root.querySelectorAll(
      'button:not([disabled]), [href], input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])'
    )).filter((el) => el.offsetParent !== null || el === document.activeElement);
    if (!focusable.length) {
      event.preventDefault();
      return;
    }
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    const active = document.activeElement;
    if (event.shiftKey) {
      if (active === first || !root.contains(active) || active === root.querySelector('.modal')) {
        event.preventDefault();
        last.focus();
      }
    } else if (active === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function modalKv(label, valueHtml, cls) {
    return '<div class="modal-kv"><div class="mk-label">' + esc(label) + '</div>' +
      '<div class="mk-value' + (cls ? ' ' + cls : '') + '">' + valueHtml + '</div></div>';
  }

  function planSummaryHTML(p, position, ticket) {
    const side = String(p.side || '').toUpperCase();
    const sideCls = side === 'BUY' ? 'bull' : side === 'SELL' ? 'bear' : '';
    const lots = position && isNum(position.lots) ? position.lots : p.volume;
    const entry = position && isNum(position.entry) ? position.entry : p.entry;
    const sl = position && isNum(position.sl) ? position.sl : p.sl;
    const tp = position && isNum(position.tp) ? position.tp : p.tp;
    const risk = isNum(p.risk_usd) ? F.usd(p.risk_usd, 2) : '—';
    const cells = [];
    cells.push(modalKv('Sens', esc(S.side.label(side)) + ' <span class="faint" style="font-weight:500">(' + esc(side) + ')</span>', sideCls));
    cells.push(modalKv('Volume', esc(F.num(lots, 2)) + ' lot' + (Math.abs(Number(lots) - 1) > 1e-9 ? 's' : '')));
    cells.push(modalKv('Entrée', esc(F.price(entry))));
    cells.push(modalKv('Stop loss', esc(F.price(sl)), 'bear'));
    cells.push(modalKv('Take profit', esc(F.price(tp)), 'bull'));
    cells.push(modalKv('Risque', esc(risk) + (isNum(p.risk_pct_actual) ? ' <span class="faint" style="font-weight:500">(' + esc(F.num(p.risk_pct_actual, 2)) + ' %)</span>' : '')));
    if (ticket) cells.push(modalKv('Ticket', esc(ticket), 'gold'));
    if (isNum(p.rr)) cells.push(modalKv('Ratio R:R', '1:' + esc(F.num(p.rr, 2))));
    return '<div class="modal-summary">' + cells.join('') + '</div>';
  }

  function warningNoticeHTML(warnings) {
    if (!Array.isArray(warnings) || !warnings.length) return '';
    return '<div class="notice" style="margin-bottom:14px">' + icon('alert') +
      '<div><strong>À savoir avant de continuer</strong><ul>' +
      warnings.map((w) => '<li>' + esc(w) + '</li>').join('') +
      '</ul></div></div>';
  }

  /* ========================================================================
     Exécution d'un plan
     ======================================================================== */

  function currentPlan() {
    return state.analysis && state.analysis.plan ? state.analysis.plan : null;
  }

  function syncBridgeBalanceFromAccount() {
    if (!state.bridgeTest || !state.bridgeTest.account) return;
    if (!state.account || state.account.mode !== 'live' || !isNum(state.account.balance)) return;
    state.bridgeTest.account.balance = Number(state.account.balance);
    if (isNum(state.account.equity)) state.bridgeTest.account.equity = Number(state.account.equity);
  }

  function confirmPhrase() {
    return String((state.exec && state.exec.confirm_phrase) || 'EXECUTER').toUpperCase();
  }

  function syncLiveConfirmButton() {
    const btn = byId('confirm-execute-btn');
    if (!btn) return;
    const check = byId('live-confirm-check');
    const input = byId('confirm-phrase');
    const ok = !!(check && check.checked && input && input.value.trim().toUpperCase() === confirmPhrase());
    if (modalBusy) {
      btn.disabled = true;
      return;
    }
    btn.disabled = !ok;
  }

  function openExecuteModal() {
    const p = currentPlan();
    if (!p) {
      S.toast("Aucun plan disponible : analyse d'abord une capture.", 'error');
      return;
    }
    const mode = state.exec && state.exec.mode === 'live' ? 'live' : 'paper';
    const side = String(p.side || '').toUpperCase();
    if (side !== 'BUY' && side !== 'SELL') {
      S.toast("Ce plan est en attente : aucun ordre à exécuter.", 'error');
      return;
    }
    if (!p.actionable) {
      S.toast("Plan non exécutable : le score de confluence est sous le seuil.", 'error');
      return;
    }
    if (p.executed) {
      S.toast('Ce plan a déjà été exécuté.', 'info');
      return;
    }
    pendingExecution = { planId: p.id, mode: mode };
    const warnings = Array.isArray(p.warnings) ? p.warnings : [];
    const summary = planSummaryHTML(p, null, null);

    if (mode === 'paper') {
      showModal({
        eyebrow: 'Simulation papier',
        title: 'Exécuter ce plan en simulation ?',
        body:
          '<p class="modal-lead">Aucun ordre réel ne sera envoyé. La position est ouverte dans ton compte papier au prix du plan, puis suit le cours EUR/USD.</p>' +
          summary +
          (warnings.length ? '<div class="notice neutral" style="margin-bottom:14px">' + icon('info') + '<div><ul>' +
            warnings.map((w) => '<li>' + esc(w) + '</li>').join('') + '</ul></div></div>' : '') +
          '<div class="notice neutral">' + icon('shieldCheck') +
          '<div>Le risk gate complet est appliqué : risque, limites journalières, position unique et score de confluence. Si le cours a déjà dépassé le stop ou la cible, la position est clôturée immédiatement.</div></div>',
        actions:
          '<button type="button" class="btn btn-secondary" data-action="close-modal">Annuler</button>' +
          '<button type="button" class="btn btn-primary" id="confirm-execute-btn" data-action="confirm-execute" data-autofocus>' +
          icon('play') + 'Exécuter en simulation</button>'
      });
      return;
    }

    showModal({
      variant: 'live',
      eyebrow: 'Confirmation réelle · Pont MT5',
      title: 'Envoyer un ordre réel ?',
      body:
        '<p class="modal-lead">Cet ordre sera transmis à ton compte Exness via le pont MT5 local. Vérifie le symbole, le volume et les niveaux : une fois exécuté, SILLAGE ne peut pas annuler l\'ordre à ta place.</p>' +
        summary +
        warningNoticeHTML(warnings) +
        '<div class="modal-stack">' +
          '<label class="confirm-check"><input type="checkbox" id="live-confirm-check">' +
            '<span>Je comprends que cet ordre est <strong>réel</strong>, que le risk gate et le pont MT5 doivent être au vert, et que la perte peut atteindre le montant risqué.</span></label>' +
          '<div class="phrase-field"><label for="confirm-phrase">Tape <span class="mono">' + esc(confirmPhrase()) + '</span> pour confirmer</label>' +
            '<input class="input mono" id="confirm-phrase" type="text" autocomplete="off" autocapitalize="characters" spellcheck="false" placeholder="' + esc(confirmPhrase()) + '"></div>' +
        '</div>' +
        '<div class="notice bear">' + icon('shield') +
        '<div>Conditions exigées : session ouverte, 100 % des contrôles au vert, pont joignable, MT5 connecté, compte Standard Cent (≈ 0,10 $/pip par lot) et prix proche du plan.</div></div>',
      actions:
        '<button type="button" class="btn btn-secondary" data-action="close-modal">Annuler</button>' +
        '<button type="button" class="btn btn-danger" id="confirm-execute-btn" data-action="confirm-execute" disabled>' +
        icon('send') + 'Envoyer l\'ordre réel</button>',
      onOpen: function () {
        syncLiveConfirmButton();
      }
    });
  }

  async function confirmExecution(btn) {
    if (!pendingExecution || modalBusy) return;
    const ctx = pendingExecution;
    const body = { plan_id: ctx.planId, confirm: true, phrase: '' };
    if (ctx.mode === 'live') {
      const check = byId('live-confirm-check');
      const input = byId('confirm-phrase');
      const phrase = input ? input.value.trim().toUpperCase() : '';
      if (!check || !check.checked || phrase !== confirmPhrase()) {
        S.modal.setError('Coche la case de confirmation et tape exactement ' + confirmPhrase() + ' pour continuer.');
        return;
      }
      body.phrase = phrase;
    }
    lockModal();
    setButtonBusy(btn, ctx.mode === 'live' ? 'Envoi de l\'ordre à MT5…' : 'Exécution en simulation…');
    try {
      const res = await S.api('/api/execute', { method: 'POST', body: body });
      if (state.analysis && res.plan) state.analysis.plan = res.plan;
      if (res.account) state.account = res.account;
      syncBridgeBalanceFromAccount();
      state.journal = null;
      state.lastExecutedPlan = res.plan || (state.analysis && state.analysis.plan) || null;
      unlockModal();
      closeModal(true);
      renderRoute();
      showExecutionResult(res, ctx.mode);
    } catch (err) {
      const message = S.errorMessage(err);
      const details = err && err.data ? err.data.details : null;
      unlockModal();
      if (err && err.status === 404) {
        closeModal(true);
        S.toast(message, 'error');
        renderRoute();
        return;
      }
      if (details && (details.risk || details.checks || details.session || details.account || details.price_now)) {
        closeModal(true);
        showRefusalModal(message, details, ctx.mode);
      } else {
        S.modal.setError(message);
        clearButtonBusy(btn);
        if (ctx.mode === 'live') syncLiveConfirmButton();
      }
    }
  }

  function checksFromDetails(details) {
    let checks = [];
    if (details.risk && Array.isArray(details.risk.checks)) checks = details.risk.checks;
    else if (Array.isArray(details.checks)) checks = details.checks;
    const problems = checks.filter((c) => c && (c.status === 'fail' || c.status === 'warn'));
    if (problems.length) {
      return problems.slice().sort((a, b) => (a.status === 'fail' ? 0 : 1) - (b.status === 'fail' ? 0 : 1));
    }
    if (details.risk && Array.isArray(details.risk.blocking)) {
      return details.risk.blocking.map((c) => Object.assign({ status: 'fail' }, c));
    }
    return [];
  }

  function showRefusalModal(message, details, mode) {
    const problems = checksFromDetails(details);
    const total = details.risk && Array.isArray(details.risk.checks) ? details.risk.checks.length : problems.length;
    const passed = total - problems.length;
    let body = '<p class="modal-lead">' + esc(message) + '</p>';
    if (problems.length) {
      body += '<div class="modal-lead" style="margin-bottom:9px">' +
        (total > problems.length ? '<strong style="color:var(--ivory)">' + Math.max(0, passed) + ' contrôle(s) sur ' + total + ' au vert.</strong> ' : '') +
        'Contrôles à corriger :</div>' +
        '<ul class="modal-checks" style="margin-bottom:16px">' + problems.map((c) =>
          '<li>' + icon(c.status === 'warn' ? 'minus' : 'x', '') .replace('<svg', '<svg style="color:' + (c.status === 'warn' ? 'var(--gold)' : 'var(--bear)') + '"') +
          '<div><strong>' + esc(c.label || 'Contrôle') + '</strong><span>' + esc(c.detail || '') + '</span></div></li>'
        ).join('') + '</ul>';
    }
    if (details.session && details.session.label) {
      body += '<div class="notice" style="margin-bottom:14px">' + icon('clock') + '<div><strong>Fenêtre de session</strong>' + esc(details.session.label) + '</div></div>';
    }
    if (details.account && isNum(details.account.balance)) {
      body += '<div class="notice neutral" style="margin-bottom:14px">' + icon('info') +
        '<div><strong>Compte lu sur le pont</strong>Solde ' + esc(F.usd(details.account.balance)) +
        (isNum(details.account.pip_value_per_lot) ? ' · valeur du pip ' + esc(F.num(details.account.pip_value_per_lot, 2)) + ' $/lot' : '') + '</div></div>';
    }
    if (details.price_now && isNum(details.plan_entry)) {
      body += '<div class="notice neutral" style="margin-bottom:14px">' + icon('info') +
        '<div><strong>Écart de prix</strong>Prix courant ' + esc(F.price(details.price_now)) + ' contre entrée du plan ' + esc(F.price(details.plan_entry)) + '.</div></div>';
    }
    const actions =
      '<button type="button" class="btn btn-secondary" data-action="close-modal" data-autofocus>Compris</button>' +
      (mode === 'live' ? '<button type="button" class="btn btn-ghost" data-action="go-execution">Ouvrir Exécution</button>' : '');
    showModal({
      variant: mode === 'live' ? 'live' : '',
      eyebrow: 'Risk gate',
      title: 'Exécution refusée',
      body: body,
      actions: actions
    });
  }

  function showExecutionResult(res, mode) {
    const p = res.plan || state.lastExecutedPlan || currentPlan() || {};
    const pos = res.position || null;
    const trade = res.trade || (Array.isArray(res.auto_closed) && res.auto_closed.length ? res.auto_closed[0] : null);
    const autoClosed = !!(trade && Array.isArray(res.auto_closed) && res.auto_closed.length);
    const isLive = mode === 'live';
    const eyebrow = isLive ? 'Ordre réel · Pont MT5' : 'Ordre exécuté · Simulation papier';
    let title = pos ? 'Position ouverte' : (autoClosed ? 'Position clôturée immédiatement' : 'Ordre exécuté');
    let body = '<p class="modal-lead">' + esc(res.message || 'Ordre exécuté.') + '</p>';
    body += planSummaryHTML(p, pos, res.ticket);
    if (autoClosed && trade) {
      const isTp = trade.reason === 'tp';
      const pnl = Number(trade.pnl_usd) || 0;
      body += '<div class="notice ' + (isTp ? 'bull' : 'bear') + '" style="margin-bottom:14px">' + icon(isTp ? 'target' : 'alert') +
        '<div><strong>Le cours actuel avait déjà dépassé ' + (isTp ? 'la cible' : 'le stop') + '.</strong>' +
        'Position clôturée immédiatement en ' + (isLive ? 'réel' : 'simulation') + ' à ' + esc(F.price(trade.exit)) +
        ' · P&amp;L ' + esc(F.signedUsd(pnl)) + ' (' + esc(F.num(trade.r_multiple, 2)) + ' R).</div></div>';
    }
    const warnings = Array.isArray(res.warnings) ? res.warnings : [];
    if (warnings.length) {
      body += '<div class="notice neutral" style="margin-bottom:14px">' + icon('info') +
        '<div><strong>Contrôles en avertissement</strong><ul>' +
        warnings.map((w) => '<li>' + esc(typeof w === 'string' ? w : (w.detail || w.label || '')) + '</li>').join('') +
        '</ul></div></div>';
    }
    const actions =
      '<button type="button" class="btn btn-ghost" data-action="copy-ticket">' + icon('copy') + 'Copier le ticket</button>' +
      '<button type="button" class="btn btn-secondary" data-action="go-execution">' + icon('zap') + 'Voir dans Exécution</button>' +
      '<button type="button" class="btn btn-primary" data-action="close-modal" data-autofocus>Fermer</button>';
    showModal({ eyebrow: eyebrow, title: title, body: body, actions: actions, variant: isLive ? 'live' : '' });
  }

  function payloadText(p) {
    const side = String(p.side || '').toUpperCase();
    const sideFr = side === 'BUY' ? 'ACHAT (BUY)' : side === 'SELL' ? 'VENTE (SELL)' : 'ATTENTE';
    const lines = [
      'SILLAGE — Ticket EUR/USD H1',
      'Plan : ' + (p.id || '—'),
      'Sens : ' + sideFr,
      'Entrée : ' + (isNum(p.entry) ? Number(p.entry).toFixed(5) : '—'),
      'Stop loss : ' + (isNum(p.sl) ? Number(p.sl).toFixed(5) : '—'),
      'Take profit : ' + (isNum(p.tp) ? Number(p.tp).toFixed(5) : '—'),
      'Volume : ' + (isNum(p.volume) ? Number(p.volume).toFixed(2) : '—') + ' lot — Exness Standard Cent (EURUSDm, 1 lot = 1000 unités)',
      'Risque : ' + (isNum(p.risk_usd) ? Number(p.risk_usd).toFixed(2) : '—') + ' USD' +
        (isNum(p.risk_pct_actual) ? ' (' + Number(p.risk_pct_actual).toFixed(2) + ' % du capital)' : ''),
      'Ratio R:R : ' + (isNum(p.rr) ? '1:' + Number(p.rr).toFixed(2) : '—'),
      'Confiance : ' + (isNum(p.confidence) ? Number(p.confidence).toFixed(0) + '/100' : '—')
    ];
    if (p.executed) {
      lines.push('Mode : ' + (p.executed_mode === 'live' ? 'Réel (pont MT5)' : 'Simulation papier'));
      lines.push('Ticket : ' + (p.ticket || '—'));
      if (p.executed_at) lines.push('Exécuté le : ' + S.fmtDate(p.executed_at, 'full'));
    } else {
      lines.push('Statut : à exécuter manuellement ou dans SILLAGE');
    }
    return lines.join('\n');
  }

  async function copyText(text) {
    try {
      if (navigator.clipboard && window.isSecureContext) {
        await navigator.clipboard.writeText(text);
        return true;
      }
    } catch (e) { /* repli ci-dessous */ }
    try {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.setAttribute('readonly', '');
      ta.style.position = 'fixed';
      ta.style.top = '-1000px';
      ta.style.opacity = '0';
      document.body.appendChild(ta);
      ta.select();
      const ok = document.execCommand('copy');
      ta.remove();
      return ok;
    } catch (e) {
      return false;
    }
  }

  async function copyTicket() {
    const p = currentPlan() || state.lastExecutedPlan;
    if (!p) {
      S.toast('Aucun ticket à copier pour le moment.', 'error');
      return;
    }
    const ok = await copyText(payloadText(p));
    if (ok) S.toast('Ticket copié dans le presse-papiers.', 'success', 3200);
    else S.toast('Copie impossible : sélectionne les valeurs manuellement.', 'error');
  }

  function goExecution() {
    closeModal(true);
    const already = state.route === 'execution' && location.hash === '#/execution';
    if (already) {
      renderRoute();
      afterRouteEnter();
    } else {
      location.hash = '#/execution';
    }
  }

  /* ========================================================================
     Clôture, réinitialisation, jeton
     ======================================================================== */

  function findPosition(ticket) {
    const pools = [];
    if (state.account) {
      if (Array.isArray(state.account.open_positions)) pools.push.apply(pools, state.account.open_positions);
      if (state.account.paper && Array.isArray(state.account.paper.open_positions)) pools.push.apply(pools, state.account.paper.open_positions);
    }
    if (state.journal && Array.isArray(state.journal.open_positions)) pools.push.apply(pools, state.journal.open_positions);
    return pools.find((p) => String(p.ticket) === String(ticket)) || null;
  }

  function openCloseModal(ticket) {
    const pos = findPosition(ticket);
    const isLive = pos && pos.mode === 'live';
    const side = pos ? pos.side : '';
    const summary = pos
      ? '<div class="modal-summary">' +
          modalKv('Ticket', esc(pos.ticket || ticket), 'gold') +
          modalKv('Mode', isLive ? 'Réel via MT5' : 'Simulation papier', isLive ? 'bear' : '') +
          modalKv('Sens', esc(S.side.label(side)) + ' <span class="faint" style="font-weight:500">(' + esc(side) + ')</span>', side === 'BUY' ? 'bull' : 'bear') +
          modalKv('Volume', esc(F.num(pos.lots, 2)) + ' lot' + (Math.abs(Number(pos.lots) - 1) > 1e-9 ? 's' : '')) +
          modalKv('Entrée', esc(F.price(pos.entry))) +
          modalKv('Flottant', esc(F.signedUsd(pos.floating_usd)), Number(pos.floating_usd) >= 0 ? 'bull' : 'bear') +
        '</div>'
      : '';
    showModal({
      variant: isLive ? 'live' : '',
      eyebrow: 'Gestion de position',
      title: 'Clôturer ' + ticket + ' ?',
      body:
        '<p class="modal-lead">' + (isLive
          ? 'La clôture sera envoyée au pont MT5 au prix de marché courant. Le solde réel sera mis à jour après confirmation de MT5.'
          : 'La position papier sera clôturée au cours de marché simulé disponible et le P&amp;L sera ajouté au journal.') + '</p>' +
        summary +
        '<div class="notice neutral">' + icon('info') + '<div>La clôture est définitive pour cette position. Les limites du jour restent comptabilisées.</div></div>',
      actions:
        '<button type="button" class="btn btn-secondary" data-action="close-modal">Annuler</button>' +
        '<button type="button" class="btn btn-danger" id="confirm-close-btn" data-action="confirm-close" data-ticket="' + esc(ticket) + '">' +
        icon('x') + 'Clôturer la position</button>'
    });
  }

  async function confirmClose(btn, ticket) {
    if (closingBusy || modalBusy) return;
    closingBusy = true;
    lockModal();
    setButtonBusy(btn, 'Clôture en cours…');
    try {
      const res = await S.api('/api/positions/' + encodeURIComponent(ticket) + '/close', { method: 'POST' });
      if (res.account) state.account = res.account;
      syncBridgeBalanceFromAccount();
      state.journal = null;
      unlockModal();
      closeModal(true);
      S.toast(res.message || 'Position clôturée.', 'success');
      if (state.route === 'journal') {
        renderRoute();
        loadJournal();
      } else {
        renderRoute();
      }
    } catch (err) {
      unlockModal();
      S.modal.setError(S.errorMessage(err));
      clearButtonBusy(btn);
    } finally {
      closingBusy = false;
    }
  }

  function openResetModal() {
    showModal({
      eyebrow: 'Compte papier',
      title: 'Réinitialiser la simulation ?',
      body:
        '<p class="modal-lead">Le compte papier revient à <strong>20,00 $</strong>. Les positions et trades papier sont effacés, ainsi que la courbe de capital simulée.</p>' +
        '<div class="notice neutral">' + icon('info') +
        '<div>Le compte réel via MT5, les réglages, les plans et l\'historique des analyses ne sont pas modifiés. Si une position réelle est ouverte, elle reste ouverte dans MT5.</div></div>',
      actions:
        '<button type="button" class="btn btn-secondary" data-action="close-modal">Annuler</button>' +
        '<button type="button" class="btn btn-danger" id="confirm-reset-btn" data-action="confirm-reset-paper">' +
        icon('refresh') + 'Réinitialiser le compte papier</button>'
    });
  }

  async function confirmReset(btn) {
    if (modalBusy) return;
    lockModal();
    setButtonBusy(btn, 'Réinitialisation…');
    try {
      const res = await S.api('/api/account/reset', { method: 'POST' });
      if (res.account) state.account = res.account;
      state.journal = null;
      unlockModal();
      closeModal(true);
      S.toast(res.message || 'Simulation réinitialisée : 20,00 $.', 'success');
      if (state.route === 'journal') {
        renderRoute();
        loadJournal();
      } else {
        renderRoute();
      }
    } catch (err) {
      unlockModal();
      S.modal.setError(S.errorMessage(err));
      clearButtonBusy(btn);
    }
  }

  function openClearTokenModal() {
    showModal({
      eyebrow: 'Pont MT5',
      title: 'Effacer le jeton du pont ?',
      body:
        '<p class="modal-lead">Le jeton enregistré sera supprimé de ce poste. Le mode réel et l\'URL du pont sont conservés, mais aucune exécution réelle ne sera possible avant d\'avoir saisi un nouveau jeton.</p>' +
        '<div class="notice">' + icon('lock') + '<div>Le jeton n\'est jamais renvoyé en clair par l\'API ni affiché dans l\'interface.</div></div>',
      actions:
        '<button type="button" class="btn btn-secondary" data-action="close-modal">Annuler</button>' +
        '<button type="button" class="btn btn-danger" id="confirm-clear-token-btn" data-action="confirm-clear-token">' +
        icon('trash') + 'Effacer le jeton</button>'
    });
  }

  async function confirmClearToken(btn) {
    if (modalBusy) return;
    lockModal();
    setButtonBusy(btn, 'Suppression…');
    try {
      const data = await S.api('/api/execution/settings', { method: 'PUT', body: { clear_bridge_token: true } });
      state.exec = data;
      const draft = state.execDraft || {};
      state.execDraft = {
        bridge_url: draft.bridge_url !== undefined ? draft.bridge_url : (data.bridge_url || ''),
        bridge_token: '',
        symbol: draft.symbol !== undefined ? draft.symbol : (data.symbol || 'EURUSDm')
      };
      state.bridgeTest = null;
      state.bridgeError = null;
      unlockModal();
      closeModal(true);
      S.toast('Jeton du pont effacé.', 'success');
      renderRoute();
      S.loadAccount();
    } catch (err) {
      unlockModal();
      S.modal.setError(S.errorMessage(err));
      clearButtonBusy(btn);
    }
  }

  /* ========================================================================
     Réglages d'exécution
     ======================================================================== */

  function readBridgeFields() {
    const urlEl = byId('bridge-url');
    const tokenEl = byId('bridge-token');
    const symEl = byId('bridge-symbol');
    const draft = state.execDraft || {};
    return {
      bridge_url: urlEl ? urlEl.value.trim() : String(draft.bridge_url || ''),
      bridge_token: tokenEl ? tokenEl.value.trim() : String(draft.bridge_token || '').trim(),
      symbol: symEl ? symEl.value.trim() : String(draft.symbol || 'EURUSDm')
    };
  }

  async function persistExecFields() {
    const fields = readBridgeFields();
    const payload = { bridge_url: fields.bridge_url, symbol: fields.symbol || 'EURUSDm' };
    if (fields.bridge_token) payload.bridge_token = fields.bridge_token;
    const data = await S.api('/api/execution/settings', { method: 'PUT', body: payload });
    state.exec = data;
    state.execDraft = { bridge_url: data.bridge_url, bridge_token: '', symbol: data.symbol };
    return data;
  }

  async function submitExecForm(btn) {
    if (state.execBusy || state.bridgeBusy) return;
    state.execBusy = true;
    state.execError = null;
    setButtonBusy(btn, 'Enregistrement…');
    try {
      const data = await persistExecFields();
      state.bridgeTest = null;
      state.bridgeError = null;
      await S.loadAccount();
      state.execBusy = false;
      if (state.route === 'execution') renderRoute();
      S.toast('Réglages d\'exécution enregistrés.', 'success');
    } catch (err) {
      state.execBusy = false;
      state.execError = S.errorMessage(err);
      if (state.route === 'execution') renderRoute();
      S.toast(state.execError, 'error');
    }
  }

  async function applyMode(mode) {
    if (!mode || ['paper', 'live'].indexOf(mode) === -1) return;
    if (state.execBusy || state.bridgeBusy) return;
    if (state.exec && state.exec.mode === mode) return;
    state.execBusy = true;
    state.execError = null;
    const form = byId('execution-form');
    if (form) Array.from(form.querySelectorAll('input, button')).forEach((el) => { el.disabled = true; });
    try {
      const data = await S.api('/api/execution/settings', { method: 'PUT', body: { mode: mode } });
      state.exec = data;
      syncDraftFromExec(false);
      await S.loadAccount();
      state.execBusy = false;
      if (state.route === 'execution') renderRoute();
      else S.refreshSideAccount();
      S.toast(mode === 'live'
        ? 'Mode réel activé : confirmation forte et risk gate complet exigés à chaque ordre.'
        : 'Mode simulation papier activé : aucun ordre réel ne sera envoyé.', mode === 'live' ? 'info' : 'success');
    } catch (err) {
      state.execBusy = false;
      state.execError = S.errorMessage(err);
      if (state.route === 'execution') renderRoute();
      S.toast(state.execError, 'error');
    }
  }

  async function testBridge(btn) {
    if (state.bridgeBusy || state.execBusy) return;
    state.bridgeBusy = true;
    state.bridgeTest = null;
    state.bridgeError = null;
    state.execError = null;
    setButtonBusy(btn, 'Test du pont…');
    try {
      await persistExecFields();
      const res = await S.api('/api/execution/test', { method: 'POST' });
      state.bridgeTest = res;
      state.bridgeError = null;
      if (res && res.ok) await S.loadAccount();
    } catch (err) {
      state.bridgeTest = null;
      state.bridgeError = S.errorMessage(err);
    } finally {
      state.bridgeBusy = false;
      if (state.route === 'execution') renderRoute();
      else S.refreshSideAccount();
    }
  }

  async function reloadConfig(btn) {
    setButtonBusy(btn, 'Rechargement…');
    state.configError = null;
    await S.loadConfig();
    if (state.configError) S.toast(state.configError, 'error');
    else S.toast('Configuration rechargée.', 'success', 3200);
    renderRoute();
  }

  /* ========================================================================
     Presse-papiers, glisser-déposer
     ======================================================================== */

  function openFilePicker() {
    if (state.analysisLoading) return;
    const input = byId('chart-file');
    if (input) input.click();
  }

  function onPaste(event) {
    if (state.route !== 'analyser' || S.modal.isOpen()) return;
    const cd = event.clipboardData;
    if (!cd || !cd.items) return;
    for (let i = 0; i < cd.items.length; i++) {
      const item = cd.items[i];
      if (item.kind === 'file' && item.type && item.type.indexOf('image/') === 0) {
        const file = item.getAsFile();
        if (file) {
          event.preventDefault();
          analyzeFile(file);
          return;
        }
      }
    }
  }

  function onDragOver(event) {
    if (state.route !== 'analyser' || state.analysisLoading) return;
    const dt = event.dataTransfer;
    if (!dt) return;
    const types = Array.from(dt.types || []);
    if (types.indexOf('Files') === -1) return;
    event.preventDefault();
    dt.dropEffect = 'copy';
    const dz = document.querySelector('.dropzone');
    if (dz) dz.classList.add('dragging');
  }

  function onDragLeave(event) {
    if (event.relatedTarget) return;
    const dz = document.querySelector('.dropzone');
    if (dz) dz.classList.remove('dragging');
  }

  function onDrop(event) {
    const dz = document.querySelector('.dropzone');
    if (dz) dz.classList.remove('dragging');
    if (state.route !== 'analyser' || state.analysisLoading) return;
    const dt = event.dataTransfer;
    if (!dt) return;
    const types = Array.from(dt.types || []);
    if (types.indexOf('Files') === -1) return;
    event.preventDefault();
    const files = dt.files;
    if (files && files.length) analyzeFile(files[0]);
  }

  /* ========================================================================
     Délégation des événements
     ======================================================================== */

  function onClick(event) {
    const root = byId('modal-root');
    if (root && event.target === root) {
      closeModal();
      return;
    }
    const target = event.target.closest ? event.target.closest('[data-action]') : null;
    if (!target) return;
    if (target.disabled) return;
    const action = target.dataset.action;
    switch (action) {
      case 'close-modal':
        closeModal();
        break;
      case 'choose-file':
        openFilePicker();
        break;
      case 'analyze-demo':
        analyzeDemo();
        break;
      case 'set-tab':
        state.tab = target.dataset.tab === 'extracted' ? 'extracted' : 'capture';
        if (state.route === 'analyser') S.renderAnalyser();
        break;
      case 'execute-plan':
        openExecuteModal();
        break;
      case 'confirm-execute':
        confirmExecution(target);
        break;
      case 'copy-ticket':
        copyTicket();
        break;
      case 'go-execution':
        goExecution();
        break;
      case 'reanalyze':
        reanalyze();
        break;
      case 'close-ticket':
        openCloseModal(target.dataset.ticket);
        break;
      case 'confirm-close':
        confirmClose(target, target.dataset.ticket);
        break;
      case 'reset-paper':
        openResetModal();
        break;
      case 'confirm-reset-paper':
        confirmReset(target);
        break;
      case 'test-bridge':
        testBridge(target);
        break;
      case 'clear-token':
        openClearTokenModal();
        break;
      case 'confirm-clear-token':
        confirmClearToken(target);
        break;
      case 'reset-backtest':
        resetBacktest();
        break;
      case 'refresh-journal':
        loadJournal({ notify: true });
        break;
      case 'filter-journal':
        state.journalFilter = target.dataset.filter || 'all';
        if (state.route === 'journal') S.renderJournalView();
        break;
      case 'reload-config':
        reloadConfig(target);
        break;
      default:
        break;
    }
  }

  function onSubmit(event) {
    const form = event.target;
    if (!form) return;
    if (form.id === 'backtest-form') {
      event.preventDefault();
      if (state.backtestLoading) return;
      const parsed = readBacktestInputs();
      if (parsed.error) {
        S.toast(parsed.error, 'error');
        return;
      }
      runBacktest(parsed.inputs);
    } else if (form.id === 'execution-form') {
      event.preventDefault();
      const btn = form.querySelector('button[type="submit"]');
      submitExecForm(btn);
    }
  }

  function onChange(event) {
    const t = event.target;
    if (!t) return;
    if (t.id === 'chart-file') {
      const file = t.files && t.files[0];
      t.value = '';
      if (file) analyzeFile(file);
    } else if (t.id === 'overlay-toggle') {
      state.overlay = !!t.checked;
      if (state.route === 'analyser') S.renderAnalyser();
    } else if (t.name === 'exec_mode') {
      applyMode(t.value);
    } else if (t.id === 'live-confirm-check') {
      syncLiveConfirmButton();
    }
  }

  function onInput(event) {
    const t = event.target;
    if (!t) return;
    if (t.id === 'manual-price') {
      state.manualPrice = t.value;
    } else if (t.id === 'manual-amplitude') {
      state.manualAmplitude = t.value;
    } else if (t.id === 'bridge-url' || t.id === 'bridge-token' || t.id === 'bridge-symbol') {
      if (!state.execDraft) syncDraftFromExec(true);
      if (t.id === 'bridge-url') state.execDraft.bridge_url = t.value;
      else if (t.id === 'bridge-token') state.execDraft.bridge_token = t.value;
      else state.execDraft.symbol = t.value;
      state.bridgeTest = null;
      state.bridgeError = null;
    } else if (t.id === 'confirm-phrase') {
      syncLiveConfirmButton();
    }
  }

  function onKeyDown(event) {
    if (S.modal.isOpen()) {
      if (event.key === 'Escape') {
        event.preventDefault();
        closeModal();
        return;
      }
      if (event.key === 'Tab') {
        trapFocus(event);
        return;
      }
      if (event.key === 'Enter' && event.target && event.target.id === 'confirm-phrase') {
        const btn = byId('confirm-execute-btn');
        if (btn && !btn.disabled) {
          event.preventDefault();
          btn.click();
        }
        return;
      }
    }
    const t = event.target;
    if (t && t.matches && t.matches('.dropzone[data-action="choose-file"]') && (event.key === 'Enter' || event.key === ' ')) {
      event.preventDefault();
      openFilePicker();
    }
  }

  function onToggle(event) {
    const t = event.target;
    if (t && t.id === 'manual-details') state.manualOpen = !!t.open;
  }

  /* ========================================================================
     Démarrage
     ======================================================================== */

  function startTimers() {
    setInterval(S.updateClock, 1000);
    setInterval(() => {
      if (document.hidden) return;
      S.loadMarket();
    }, 30000);
    setInterval(() => {
      if (document.hidden) return;
      S.loadAccount();
    }, 20000);
    document.addEventListener('visibilitychange', () => {
      if (!document.hidden) {
        S.loadMarket();
        S.loadAccount();
      }
    });
  }

  async function init() {
    if (initialized) return;
    initialized = true;

    state.route = S.normalizeRoute();
    const canonical = '#/' + state.route;
    if (location.hash !== canonical) {
      try { history.replaceState(null, '', canonical); } catch (e) { /* file:// */ }
    }

    document.addEventListener('click', onClick);
    document.addEventListener('submit', onSubmit);
    document.addEventListener('input', onInput);
    document.addEventListener('change', onChange);
    document.addEventListener('keydown', onKeyDown);
    document.addEventListener('paste', onPaste);
    document.addEventListener('toggle', onToggle, true);
    document.addEventListener('dragover', onDragOver);
    document.addEventListener('dragleave', onDragLeave);
    document.addEventListener('drop', onDrop);
    window.addEventListener('hashchange', onRouteChange);

    S.renderSidebar();
    S.renderTopbar();

    await Promise.allSettled([
      S.loadConfig(),
      S.loadMarket(),
      S.loadAccount(),
      S.loadExecSettings()
    ]);
    syncDraftFromExec(false);
    renderRoute();
    afterRouteEnter();
    startTimers();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }

})();
