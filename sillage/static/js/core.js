/* ==========================================================================
   SILLAGE — noyau frontend : état, formatage, API, navigation, compte.
   ========================================================================== */
(function () {
  'use strict';

  const S = (window.Sillage = window.Sillage || {});

  const PALETTE = {
    ink: '#06090F', ink900: '#0B1119', panel: '#101823',
    ivory: '#F5F0E6', dim: '#D6D1C7', muted: '#8C97A8', faint: '#5F6B7C',
    gold: '#E5B36B', goldDeep: '#C7924B', goldBright: '#F0C583',
    bull: '#3DD9B0', bear: '#F07A6A', blue: '#7EA7E8',
    line: 'rgba(245, 240, 230, 0.08)', grid: 'rgba(245, 240, 230, 0.07)'
  };
  S.PALETTE = PALETTE;

  const VIEWS = {
    analyser: {
      label: 'Analyser', num: '01', icon: 'scan',
      eyebrow: 'Poste de trading · EUR/USD H1', title: 'Analyser une capture'
    },
    backtest: {
      label: 'Backtest', num: '02', icon: 'activity',
      eyebrow: 'Validation chiffrée · 2024–2026', title: 'Backtest de la stratégie'
    },
    execution: {
      label: 'Exécution', num: '03', icon: 'zap',
      eyebrow: 'Simulation papier · pont MT5', title: 'Exécution encadrée'
    },
    journal: {
      label: 'Journal', num: '04', icon: 'book',
      eyebrow: 'Trace des décisions · courbe de capital', title: 'Journal de bord'
    },
    reglages: {
      label: 'Réglages', num: '05', icon: 'sliders',
      eyebrow: 'Paramètres · méthode · limites', title: 'Réglages & méthode'
    }
  };
  S.VIEWS = VIEWS;

  const STAGES = [
    "OCR de l'en-tête et de l'axe des prix…",
    'Extraction des bougies et de la structure…',
    'Calcul EMA 50/200, RSI 14 et ATR…',
    'Application de la stratégie et du risk gate…'
  ];
  S.STAGES = STAGES;

  const DEFAULT_BACKTEST_INPUTS = {
    initial_balance: 20, risk_pct: 1, spread_pips: 1.2, slip_pips: 0.2,
    tp_r_multiple: 2, sl_atr_mult: 1.5, use_d1_filter: true, use_lot_rounding: true
  };
  S.DEFAULT_BACKTEST_INPUTS = DEFAULT_BACKTEST_INPUTS;

  const state = {
    route: 'analyser',
    config: null, configError: null,
    market: null, marketError: null,
    account: null, accountError: null,
    exec: null, execDraft: null, execError: null, execBusy: false,
    bridgeTest: null, bridgeError: null, bridgeBusy: false,
    analysis: null, analysisLoading: false, analysisMode: null,
    analysisStage: 0, analysisError: null, analysisAttempted: false,
    tab: 'capture', overlay: true, manualOpen: false,
    manualPrice: '', manualAmplitude: '', lastFile: null,
    backtest: null, backtestInputs: null, backtestLoading: false,
    backtestError: null, backtestAttempted: false, backtestBusy: false,
    journal: null, journalLoading: false, journalError: null, journalFilter: 'all',
    version: '1.0.0'
  };
  S.state = state;

  /* ------------------------------------------------------------------------
     Utilitaires DOM & texte
     ------------------------------------------------------------------------ */
  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));
  S.$ = $;
  S.$$ = $$;

  const ESC_MAP = { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' };
  function esc(value) {
    return String(value === null || value === undefined ? '' : value).replace(/[&<>"']/g, (c) => ESC_MAP[c]);
  }
  S.esc = esc;

  /* ------------------------------------------------------------------------
     Icônes (SVG inline, trait 1,8)
     ------------------------------------------------------------------------ */
  const ICONS = {
    scan: '<path d="M4 8V5a1 1 0 0 1 1-1h3"/><path d="M16 4h3a1 1 0 0 1 1 1v3"/><path d="M20 16v3a1 1 0 0 1-1 1h-3"/><path d="M8 20H5a1 1 0 0 1-1-1v-3"/><path d="m7 14 3-3 3 2 4-5"/>',
    activity: '<path d="M3 12h4l2.5-7 5 14L17 12h4"/>',
    zap: '<path d="M13 2 4 14h7l-1 8 9-12h-7l1-8Z"/>',
    book: '<path d="M4 19.5A2.5 2.5 0 0 1 6.5 17H20"/><path d="M6.5 2H20v20H6.5A2.5 2.5 0 0 1 4 19.5v-15A2.5 2.5 0 0 1 6.5 2Z"/>',
    sliders: '<path d="M4 6h9"/><path d="M17 6h3"/><circle cx="15" cy="6" r="2"/><path d="M4 12h3"/><path d="M11 12h9"/><circle cx="9" cy="12" r="2"/><path d="M4 18h9"/><path d="M17 18h3"/><circle cx="15" cy="18" r="2"/>',
    upload: '<path d="M12 16V4"/><path d="m7 9 5-5 5 5"/><path d="M4 16v3a1 1 0 0 0 1 1h14a1 1 0 0 0 1-1v-3"/>',
    image: '<rect x="3" y="3" width="18" height="18" rx="3"/><circle cx="8.5" cy="8.5" r="1.5"/><path d="m21 15-5-5L5 21"/>',
    sparkles: '<path d="m12 3 1.8 4.6L18 9.5l-4.2 1.9L12 16l-1.8-4.6L6 9.5l4.2-1.9L12 3Z"/><path d="m19 15 .8 2.2L22 18l-2.2.8L19 21l-.8-2.2L16 18l2.2-.8L19 15Z"/>',
    refresh: '<path d="M20 11a8 8 0 0 0-14.3-4.9L4 8"/><path d="M4 4v4h4"/><path d="M4 13a8 8 0 0 0 14.3 4.9L20 16"/><path d="M20 20v-4h-4"/>',
    copy: '<rect x="9" y="9" width="11" height="11" rx="2"/><path d="M5 15H4a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1h10a1 1 0 0 1 1 1v1"/>',
    check: '<path d="m5 12 4.5 4.5L19 7"/>',
    x: '<path d="M6 6l12 12"/><path d="M18 6 6 18"/>',
    alert: '<path d="M10.3 3.8 2.5 17a2 2 0 0 0 1.7 3h15.6a2 2 0 0 0 1.7-3L13.7 3.8a2 2 0 0 0-3.4 0Z"/><path d="M12 9v4"/><path d="M12 17h.01"/>',
    shield: '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.2 7.5 9.5 4.4-1.3 7.5-4.9 7.5-9.5V6L12 3Z"/>',
    shieldCheck: '<path d="M12 3 4.5 6v5.5c0 4.6 3.1 8.2 7.5 9.5 4.4-1.3 7.5-4.9 7.5-9.5V6L12 3Z"/><path d="m8.8 12 2.2 2.2 4.4-4.6"/>',
    target: '<circle cx="12" cy="12" r="8"/><circle cx="12" cy="12" r="3.5"/><path d="M12 2v2"/><path d="M12 20v2"/><path d="M2 12h2"/><path d="M20 12h2"/>',
    flag: '<path d="M5 21V4"/><path d="M5 5h11l-2 3.5L16 12H5"/>',
    lock: '<rect x="4" y="10" width="16" height="11" rx="2"/><path d="M8 10V7a4 4 0 0 1 8 0v3"/>',
    info: '<circle cx="12" cy="12" r="9"/><path d="M12 11v5"/><path d="M12 8h.01"/>',
    trash: '<path d="M4 7h16"/><path d="M9 7V4h6v3"/><path d="m6 7 1 13h10l1-13"/><path d="M10 11v5"/><path d="M14 11v5"/>',
    external: '<path d="M14 4h6v6"/><path d="m20 4-9 9"/><path d="M18 14v5a1 1 0 0 1-1 1H5a1 1 0 0 1-1-1V7a1 1 0 0 1 1-1h5"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    arrowUp: '<path d="M12 19V5"/><path d="m6 11 6-6 6 6"/>',
    arrowDown: '<path d="M12 5v14"/><path d="m6 13 6 6 6-6"/>',
    minus: '<path d="M5 12h14"/>',
    play: '<path d="m7 4 13 8-13 8V4Z"/>',
    save: '<path d="M5 3h11l3 3v13a1 1 0 0 1-1 1H6a1 1 0 0 1-1-1V4a1 1 0 0 1 1-1Z"/><path d="M8 3v5h7V3"/><rect x="8" y="13" width="8" height="7"/>',
    send: '<path d="m22 2-7 20-4-9-9-4 20-7Z"/><path d="M22 2 11 13"/>',
    link: '<path d="M10 13a5 5 0 0 0 7.1 0l2-2A5 5 0 0 0 12 4l-1.1 1.1"/><path d="M14 11a5 5 0 0 0-7.1 0l-2 2A5 5 0 0 0 12 20l1.1-1.1"/>',
    terminal: '<path d="m5 7 5 5-5 5"/><path d="M12 17h7"/>',
    search: '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    circleCheck: '<circle cx="12" cy="12" r="9"/><path d="m8.5 12 2.4 2.4 4.6-5"/>',
    circleX: '<circle cx="12" cy="12" r="9"/><path d="m9 9 6 6"/><path d="m15 9-6 6"/>',
    layers: '<path d="m12 3 9 5-9 5-9-5 9-5Z"/><path d="m3 13 9 5 9-5"/>',
    cpu: '<rect x="6" y="6" width="12" height="12" rx="2"/><path d="M9 2v4"/><path d="M15 2v4"/><path d="M9 18v4"/><path d="M15 18v4"/><path d="M2 9h4"/><path d="M2 15h4"/><path d="M18 9h4"/><path d="M18 15h4"/>',
    wifi: '<path d="M2.5 9a15 15 0 0 1 19 0"/><path d="M5.5 12.5a10.5 10.5 0 0 1 13 0"/><path d="M8.5 16a5.5 5.5 0 0 1 7 0"/><path d="M12 19.5h.01"/>',
    fileText: '<path d="M14 3H6a1 1 0 0 0-1 1v16a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V8l-5-5Z"/><path d="M14 3v5h5"/><path d="M9 13h6"/><path d="M9 17h6"/>',
    chevronRight: '<path d="m9 6 6 6-6 6"/>'
  };
  function icon(name, cls) {
    return '<svg' + (cls ? ' class="' + esc(cls) + '"' : '') +
      ' viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
      (ICONS[name] || '') + '</svg>';
  }
  S.icon = icon;

  /* ------------------------------------------------------------------------
     Formatage
     ------------------------------------------------------------------------ */
  function isNum(v) { return v !== null && v !== undefined && v !== '' && Number.isFinite(Number(v)); }
  function num(v, digits) {
    if (!isNum(v)) return '—';
    const d = digits === undefined ? 2 : digits;
    return Number(v).toLocaleString('fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, Number(v) || 0)); }
  function fmtPrice(v) {
    if (!isNum(v)) return '—';
    return Number(v).toLocaleString('fr-FR', { minimumFractionDigits: 5, maximumFractionDigits: 5 });
  }
  function fmtMoney(v, digits, signed) {
    if (!isNum(v)) return '—';
    const d = digits === undefined ? 2 : digits;
    let n = Number(v);
    if (Math.abs(n) < 0.5 * Math.pow(10, -d)) n = 0;
    const sign = n < 0 ? '−' : (signed && n > 0 ? '+' : '');
    return sign + Math.abs(n).toLocaleString('fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d }) + ' $';
  }
  function fmtPct(v, digits, signed) {
    if (!isNum(v)) return '—';
    const d = digits === undefined ? 1 : digits;
    let n = Number(v);
    if (Math.abs(n) < 0.5 * Math.pow(10, -d)) n = 0;
    const sign = n < 0 ? '−' : (signed && n > 0 ? '+' : '');
    return sign + Math.abs(n).toLocaleString('fr-FR', { minimumFractionDigits: d, maximumFractionDigits: d }) + ' %';
  }
  function fmtLots(v) {
    if (!isNum(v)) return '—';
    return num(v, 2) + ' lot' + (Math.abs(Number(v) - 1) > 1e-9 ? 's' : '');
  }
  S.fmt = {
    num, clamp, price: fmtPrice,
    usd: (v, d) => fmtMoney(v, d === undefined ? 2 : d, false),
    signedUsd: (v, d) => fmtMoney(v, d === undefined ? 2 : d, true),
    pct: (v, d) => fmtPct(v, d === undefined ? 1 : d, false),
    signedPct: (v, d) => fmtPct(v, d === undefined ? 1 : d, true),
    lots: fmtLots
  };

  const DTF_CACHE = {};
  function partsOf(iso, options) {
    if (!iso) return null;
    const d = iso instanceof Date ? iso : new Date(iso);
    if (Number.isNaN(d.getTime())) return null;
    const key = JSON.stringify(options);
    if (!DTF_CACHE[key]) {
      try {
        DTF_CACHE[key] = new Intl.DateTimeFormat('fr-FR', Object.assign({ timeZone: 'UTC' }, options));
      } catch (e) { return null; }
    }
    const out = {};
    DTF_CACHE[key].formatToParts(d).forEach((p) => { if (p.type !== 'literal') out[p.type] = p.value; });
    return out;
  }
  function fmtDate(iso, style) {
    const s = style || 'full';
    if (s === 'date') {
      const p = partsOf(iso, { day: '2-digit', month: 'short', year: 'numeric' });
      return p ? (p.day + ' ' + p.month + ' ' + p.year) : '—';
    }
    if (s === 'short') {
      const p = partsOf(iso, { day: '2-digit', month: '2-digit', hour: '2-digit', minute: '2-digit' });
      return p ? (p.day + '/' + p.month + ' · ' + p.hour + ':' + p.minute) : '—';
    }
    if (s === 'time') {
      const p = partsOf(iso, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
      return p ? (p.hour + ':' + p.minute + ':' + p.second) : '—';
    }
    if (s === 'monthYear') {
      const p = partsOf(iso, { month: 'short', year: '2-digit' });
      return p ? (p.month + ' ' + p.year) : '—';
    }
    if (s === 'dayMonth') {
      const p = partsOf(iso, { day: '2-digit', month: 'short' });
      return p ? (p.day + ' ' + p.month) : '—';
    }
    const p = partsOf(iso, { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' });
    return p ? (p.day + ' ' + p.month + ' ' + p.year + ' · ' + p.hour + ':' + p.minute + ' UTC') : '—';
  }
  S.fmtDate = fmtDate;
  S.utcClock = function () {
    return new Date().toISOString().slice(11, 19) + ' UTC';
  };

  function bail(html) { return html; }
  S.raw = bail;

  /* ------------------------------------------------------------------------
     Libellés métier
     ------------------------------------------------------------------------ */
  function sideLabel(side) {
    const s = String(side || '').toUpperCase();
    if (s === 'BUY') return 'Achat';
    if (s === 'SELL') return 'Vente';
    if (s === 'WAIT' || !s) return 'Attente';
    return s;
  }
  function sideClass(side) {
    const s = String(side || '').toUpperCase();
    if (s === 'BUY') return 'bull';
    if (s === 'SELL') return 'bear';
    return 'muted';
  }
  function sidePill(side) {
    const s = String(side || 'WAIT').toUpperCase();
    const cls = s === 'BUY' ? 'pill-bull' : s === 'SELL' ? 'pill-bear' : 'pill-muted';
    const ic = s === 'BUY' ? 'arrowUp' : s === 'SELL' ? 'arrowDown' : 'minus';
    return '<span class="pill ' + cls + '">' + icon(ic) + sideLabel(s) + '</span>';
  }
  function confluenceInfo(c) {
    if (c === 'match') return { label: 'D1 aligné', cls: 'pill-bull' };
    if (c === 'conflit') return { label: 'D1 divergent', cls: 'pill-bear' };
    return { label: 'D1 inconnu', cls: 'pill-muted' };
  }
  const REASON_LABELS = { tp: 'Take profit', sl: 'Stop loss', friday_close: 'Clôture vendredi', manual: 'Clôture manuelle', auto: 'Auto' };
  function reasonLabel(reason) { return REASON_LABELS[reason] || String(reason || '—'); }
  function reasonPill(reason) {
    const cls = reason === 'tp' ? 'pill-bull' : reason === 'sl' ? 'pill-bear' : reason === 'friday_close' ? 'pill-gold' : 'pill-muted';
    return '<span class="pill ' + cls + '">' + esc(reasonLabel(reason)) + '</span>';
  }
  function checkIcon(status) {
    return status === 'pass' ? 'check' : status === 'warn' ? 'minus' : 'x';
  }
  S.side = { label: sideLabel, cls: sideClass, pill: sidePill, confluence: confluenceInfo };
  S.reason = { label: reasonLabel, pill: reasonPill };
  S.checkIcon = checkIcon;

  /* ------------------------------------------------------------------------
     API & erreurs
     ------------------------------------------------------------------------ */
  function extractErrorMessage(data, status) {
    if (!data) return 'Le serveur local a répondu avec une erreur (' + status + ').';
    if (typeof data === 'string') return data.slice(0, 300);
    if (typeof data.detail === 'string') return data.detail;
    if (Array.isArray(data.detail)) {
      const msgs = data.detail.map((item) => {
        if (!item || typeof item !== 'object') return String(item);
        const field = Array.isArray(item.loc) ? item.loc.filter((x) => x !== 'body').join('.') : '';
        return (field ? field + ' : ' : '') + (item.msg || 'valeur invalide');
      });
      if (msgs.length) return msgs.join(' · ');
    }
    if (typeof data.error === 'string') return data.error;
    if (typeof data.message === 'string') return data.message;
    return 'Erreur inattendue (' + status + ').';
  }
  S.errorMessage = function (err) {
    if (!err) return 'Erreur inconnue.';
    return err.message || String(err);
  };

  async function api(path, options) {
    const opts = options || {};
    const init = { method: opts.method || 'GET', headers: { Accept: 'application/json' } };
    if (opts.body instanceof FormData) {
      init.body = opts.body;
    } else if (opts.body !== undefined && opts.body !== null) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(path, init);
    } catch (networkErr) {
      const err = new Error("Le serveur local SILLAGE ne répond pas. Vérifie qu'il tourne toujours puis recharge la page.");
      err.network = true;
      throw err;
    }
    let data = null;
    const text = await res.text();
    if (text) {
      try { data = JSON.parse(text); } catch (e) { data = null; }
    }
    if (!res.ok) {
      const err = new Error(extractErrorMessage(data, res.status));
      err.status = res.status;
      err.data = data;
      throw err;
    }
    return data;
  }
  S.api = api;

  /* ------------------------------------------------------------------------
     Toasts
     ------------------------------------------------------------------------ */
  function toast(message, type, timeout) {
    const root = $('#toasts');
    if (!root) return;
    const kind = type === 'success' || type === 'error' ? type : 'info';
    const el = document.createElement('div');
    el.className = 'toast ' + kind;
    el.setAttribute('role', kind === 'error' ? 'alert' : 'status');
    el.innerHTML = icon(kind === 'success' ? 'circleCheck' : kind === 'error' ? 'alert' : 'info', 't-icon') +
      '<div class="t-msg">' + esc(message) + '</div>' +
      '<button type="button" class="t-close" aria-label="Fermer la notification">×</button>';
    let removed = false;
    const remove = () => {
      if (removed) return;
      removed = true;
      el.style.opacity = '0';
      el.style.transform = 'translateY(6px)';
      el.style.transition = 'opacity .18s ease, transform .18s ease';
      setTimeout(() => el.remove(), 200);
    };
    el.querySelector('.t-close').addEventListener('click', remove);
    root.appendChild(el);
    while (root.children.length > 4) root.firstElementChild.remove();
    setTimeout(remove, timeout || 5600);
  }
  S.toast = toast;

  /* ------------------------------------------------------------------------
     Modale
     ------------------------------------------------------------------------ */
  let modalLastFocus = null;

  function modalIsOpen() {
    const root = $('#modal-root');
    return !!(root && !root.hidden);
  }
  function showModal(config) {
    const root = $('#modal-root');
    if (!root) return;
    modalLastFocus = document.activeElement;
    const variant = config.variant === 'live' ? ' live' : '';
    root.innerHTML =
      '<div class="modal' + variant + '" role="dialog" aria-modal="true" aria-labelledby="modal-title" tabindex="-1">' +
        '<button type="button" class="modal-close" data-action="close-modal" aria-label="Fermer la fenêtre">' + icon('x') + '</button>' +
        '<div class="modal-head">' +
          (config.eyebrow ? '<span class="eyebrow">' + esc(config.eyebrow) + '</span>' : '') +
          '<h2 id="modal-title">' + esc(config.title || '') + '</h2>' +
        '</div>' +
        '<div id="modal-error"></div>' +
        (config.body || '') +
        (config.actions ? '<div class="modal-actions">' + config.actions + '</div>' : '') +
      '</div>';
    root.hidden = false;
    document.body.style.overflow = 'hidden';
    const modal = root.querySelector('.modal');
    const preferred = root.querySelector('[data-autofocus]') || modal;
    setTimeout(() => { try { preferred.focus({ preventScroll: true }); } catch (e) { /* noop */ } }, 20);
    if (typeof config.onOpen === 'function') config.onOpen(root);
  }
  function closeModal() {
    const root = $('#modal-root');
    if (!root || root.hidden) return;
    root.hidden = true;
    root.innerHTML = '';
    document.body.style.overflow = '';
    if (modalLastFocus && typeof modalLastFocus.focus === 'function' && document.contains(modalLastFocus)) {
      try { modalLastFocus.focus({ preventScroll: true }); } catch (e) { /* noop */ }
    }
    modalLastFocus = null;
  }
  function setModalError(message) {
    const holder = $('#modal-error');
    if (!holder) return;
    holder.innerHTML = message
      ? '<div class="notice bear" style="margin-bottom:14px">' + icon('alert') + '<div>' + esc(message) + '</div></div>'
      : '';
    if (message) {
      const modal = holder.closest('.modal');
      if (modal) modal.scrollTop = 0;
    }
  }
  S.modal = { show: showModal, close: closeModal, isOpen: modalIsOpen, setError: setModalError };

  /* ------------------------------------------------------------------------
     Barre latérale & ticker
     ------------------------------------------------------------------------ */
  function normalizeRoute() {
    const raw = String(location.hash || '').replace(/^#\/?/, '').split('?')[0].toLowerCase();
    return VIEWS[raw] ? raw : 'analyser';
  }
  S.normalizeRoute = normalizeRoute;

  function sessionShort(session) {
    if (!session) return { open: false, text: 'Session inconnue' };
    return { open: !!session.is_open, text: session.is_open ? 'Session ouverte' : 'Hors session' };
  }

  function renderSideAccount() {
    if (!state.account) {
      return '<div class="skeleton" style="height:132px"></div>';
    }
    const acc = state.account;
    const mode = acc.mode === 'live' ? 'live' : 'paper';
    const isLive = mode === 'live';
    const paper = acc.paper || {};
    const live = acc.live || {};
    let balance = null;
    if (isLive) {
      if (isNum(acc.balance)) balance = Number(acc.balance);
      else if (state.bridgeTest && state.bridgeTest.account && isNum(state.bridgeTest.account.balance)) balance = Number(state.bridgeTest.account.balance);
    } else {
      balance = Number(acc.balance);
    }
    const sess = acc.session || (state.market && state.market.session) || null;
    const ss = sessionShort(sess);
    const dotClass = ss.open ? 'open' : 'closed';
    const tokenSet = !!(state.exec && state.exec.token_set);
    const rows = isLive
      ? '<div class="side-row"><span>Pont MT5</span><strong>' + (tokenSet ? 'configuré' : 'à configurer') + '</strong></div>' +
        '<div class="side-row"><span>Compte papier</span><strong>' + S.fmt.usd(paper.balance) + '</strong></div>'
      : '<div class="side-row"><span>Risque par trade</span><strong>' + S.fmt.usd(paper.risk_budget_usd) + '</strong></div>' +
        '<div class="side-row"><span>Flottant</span><strong class="' + (Number(paper.floating_usd) > 0 ? 'bull' : Number(paper.floating_usd) < 0 ? 'bear' : '') + '">' + S.fmt.signedUsd(paper.floating_usd) + '</strong></div>';
    return '' +
      '<div class="side-account-top">' +
        '<span class="eyebrow">' + (isLive ? 'Compte réel' : 'Compte papier') + '</span>' +
        '<span class="pill ' + (isLive ? 'pill-bear' : 'pill-gold') + '">' + (isLive ? 'Réel' : 'Simulation') + '</span>' +
      '</div>' +
      '<div class="side-balance">' + (balance === null ? '— $' : S.fmt.usd(balance)) + '</div>' +
      rows +
      '<div class="side-session"><span class="dot ' + dotClass + '"></span><span>' + esc(ss.text) + (sess && !ss.open && sess.label ? ' · ' + esc(sess.label) : '') + '</span></div>' +
      '<div class="side-clock" data-clock-utc>' + S.utcClock() + ' · Abidjan</div>';
  }

  function renderSidebar() {
    const root = $('#sidebar');
    if (!root) return;
    const nav = Object.keys(VIEWS).map((key) => {
      const v = VIEWS[key];
      const active = state.route === key;
      return '<a class="nav-item' + (active ? ' active' : '') + '" href="#/' + key + '"' + (active ? ' aria-current="page"' : '') + '>' +
        icon(v.icon) + '<span>' + esc(v.label) + '</span><span class="nav-num">' + esc(v.num) + '</span></a>';
    }).join('');
    root.innerHTML =
      '<a class="brand" href="#/analyser" aria-label="SILLAGE — Trading Desk, accueil">' +
        '<img src="/static/img/logo.svg" alt="" width="42" height="42">' +
        '<span><span class="brand-name">SILL<em>AGE</em></span><span class="brand-sub">Trading Desk</span></span>' +
      '</a>' +
      '<nav class="nav" aria-label="Navigation principale">' + nav + '</nav>' +
      '<div class="sidebar-foot">' +
        '<div class="side-account" id="side-account">' + renderSideAccount() + '</div>' +
        '<p class="side-note">Outil éducatif local. Simulation par défaut, aucun ordre réel sans pont MT5 configuré.</p>' +
      '</div>';
  }

  function refreshSideAccount() {
    const holder = $('#side-account');
    if (holder) holder.innerHTML = renderSideAccount();
  }

  function biasInfo(bias) {
    if (bias === 'bullish') return { label: 'Haussier', cls: 'up' };
    if (bias === 'bearish') return { label: 'Baissier', cls: 'down' };
    return { label: 'Neutre', cls: 'flat' };
  }

  function renderTicker() {
    if (!state.market) {
      if (state.marketError) {
        return '<span class="ticker-pair">EUR/USD · H1</span><span class="ticker-source">Marché indisponible</span>';
      }
      return '<span class="skeleton" style="width:320px;height:26px"></span>';
    }
    const m = state.market;
    const open = m.session ? !!m.session.is_open : false;
    const chg = Number(m.change_pct) || 0;
    const chgCls = chg > 0 ? 'up' : chg < 0 ? 'down' : '';
    const h1 = biasInfo(m.h1_bias);
    const d1 = biasInfo(m.d1_bias);
    const src = m.source === 'live' ? 'Live' : m.source === 'mixed' ? 'Mixte' : 'Démo';
    const exact = esc((m.source_label || '') + (m.as_of ? ' · ' + S.fmtDate(m.as_of, 'short') + ' UTC' : ''));
    return '' +
      '<span class="ticker-pair">EUR/USD · H1</span>' +
      '<span class="ticker-price">' + S.fmt.price(m.price) + '</span>' +
      '<span class="ticker-change ' + chgCls + '">' + S.fmt.signedPct(chg, 2) + '</span>' +
      '<span class="ticker-sep" aria-hidden="true"></span>' +
      '<span class="ticker-bias">H1 <strong class="' + h1.cls + '">' + h1.label + '</strong></span>' +
      '<span class="ticker-bias">D1 <strong class="' + d1.cls + '">' + d1.label + '</strong></span>' +
      '<span class="ticker-sep" aria-hidden="true"></span>' +
      '<span class="ticker-session" title="' + exact + '"><span class="dot ' + (open ? 'open' : 'closed') + '"></span>' + (open ? 'Session ouverte' : 'Hors session') + '</span>' +
      '<span class="ticker-source" title="' + exact + '">' + src + '</span>';
  }

  function updateTicker() {
    const ticker = $('#ticker');
    if (ticker) ticker.innerHTML = renderTicker();
  }

  function renderTopbar() {
    const root = $('#topbar');
    if (!root) return;
    const v = VIEWS[state.route] || VIEWS.analyser;
    root.innerHTML =
      '<div class="topbar-title"><span class="eyebrow">' + esc(v.eyebrow) + '</span><h1>' + esc(v.title) + '</h1></div>' +
      '<div class="ticker" id="ticker" aria-label="Contexte de marché">' + renderTicker() + '</div>';
  }

  function updateClock() {
    const value = S.utcClock();
    $$('[data-clock-utc]').forEach((el) => { el.textContent = value + ' · Abidjan'; });
  }

  S.renderSidebar = renderSidebar;
  S.refreshSideAccount = refreshSideAccount;
  S.updateTicker = updateTicker;
  S.renderTopbar = renderTopbar;
  S.updateClock = updateClock;
  S.renderTicker = renderTicker;

  /* ------------------------------------------------------------------------
     Chargements de données (config, marché, compte, réglages)
     ------------------------------------------------------------------------ */
  function initBacktestInputs(force) {
    const defaults = Object.assign({}, DEFAULT_BACKTEST_INPUTS);
    if (state.config && state.config.strategy) {
      const st = state.config.strategy;
      if (isNum(st.initial_balance)) defaults.initial_balance = Number(st.initial_balance);
      if (isNum(st.risk_pct)) defaults.risk_pct = Number(st.risk_pct);
      if (isNum(st.spread_pips)) defaults.spread_pips = Number(st.spread_pips);
      if (isNum(st.slip_pips)) defaults.slip_pips = Number(st.slip_pips);
      if (isNum(st.tp_r_multiple)) defaults.tp_r_multiple = Number(st.tp_r_multiple);
      if (isNum(st.sl_atr_mult)) defaults.sl_atr_mult = Number(st.sl_atr_mult);
    }
    if (!state.backtestInputs || force) state.backtestInputs = defaults;
  }
  S.initBacktestInputs = initBacktestInputs;

  async function loadConfig() {
    try {
      const data = await api('/api/config');
      state.config = data;
      state.configError = null;
      if (data.execution) state.exec = data.execution;
      if (data.version) state.version = data.version;
      initBacktestInputs(!state.backtestInputs);
      return data;
    } catch (err) {
      state.configError = S.errorMessage(err);
      initBacktestInputs(!state.backtestInputs);
      return null;
    }
  }
  S.loadConfig = loadConfig;

  async function loadMarket(options) {
    const refresh = options && options.refresh;
    try {
      const data = await api('/api/market' + (refresh ? '?refresh=true' : ''));
      if (data && data.error) throw new Error(data.detail || 'Marché indisponible');
      state.market = data;
      state.marketError = null;
    } catch (err) {
      state.marketError = S.errorMessage(err);
      if (!state.market) state.market = null;
    }
    updateTicker();
    if (state.account) refreshSideAccount();
    return state.market;
  }
  S.loadMarket = loadMarket;

  async function loadAccount() {
    try {
      const data = await api('/api/account');
      state.account = data;
      state.accountError = null;
    } catch (err) {
      state.accountError = S.errorMessage(err);
    }
    refreshSideAccount();
    const summary = $('#account-summary');
    if (summary && typeof S.renderAccountSummary === 'function') {
      summary.innerHTML = S.renderAccountSummary();
    }
    return state.account;
  }
  S.loadAccount = loadAccount;

  async function loadExecSettings() {
    try {
      const data = await api('/api/execution/settings');
      state.exec = data;
      state.execError = null;
    } catch (err) {
      state.execError = S.errorMessage(err);
    }
    return state.exec;
  }
  S.loadExecSettings = loadExecSettings;

  /* ------------------------------------------------------------------------
     Chargement de l'analyse (étapes animées)
     ------------------------------------------------------------------------ */
  let stageTimer = null;
  function stopAnalysisLoader() {
    if (stageTimer) { clearInterval(stageTimer); stageTimer = null; }
  }
  function startAnalysisLoader(mode) {
    stopAnalysisLoader();
    state.analysisMode = mode || 'demo';
    state.analysisStage = 0;
    stageTimer = setInterval(() => {
      if (!state.analysisLoading) { stopAnalysisLoader(); return; }
      state.analysisStage = (state.analysisStage + 1) % STAGES.length;
      const el = document.getElementById('analysis-stage');
      if (el) el.textContent = STAGES[state.analysisStage];
    }, 2800);
  }
  S.startAnalysisLoader = startAnalysisLoader;
  S.stopAnalysisLoader = stopAnalysisLoader;

})();
