/* ==========================================================================
   SILLAGE — vues Exécution, Journal et Réglages.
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
  function clamp(v, lo, hi) { return Math.min(hi, Math.max(lo, Number(v) || 0)); }

  /* ========================================================================
     Compte & positions
     ======================================================================== */
  function renderPositionItem(pos) {
    if (!pos) return '';
    const pnl = isNum(pos.floating_usd) ? Number(pos.floating_usd) : 0;
    const pnlCls = pnl > 0 ? 'bull' : pnl < 0 ? 'bear' : '';
    const r = isNum(pos.floating_r) ? F.num(pos.floating_r, 2) + ' R' : '';
    const isLive = pos.mode === 'live';
    const ticket = String(pos.ticket || '');
    return '<div class="pos-item">' +
      '<div class="pos-top">' +
        '<div class="pos-id">' + S.side.pill(pos.side) + '<strong>' + esc(ticket) + '</strong>' +
          '<span class="pill ' + (isLive ? 'pill-bear' : 'pill-gold') + '">' + (isLive ? 'Réel' : 'Papier') + '</span></div>' +
        '<div class="mono ' + pnlCls + '" style="font-weight:700;font-size:13px">' + F.signedUsd(pnl) +
          (r ? ' <span class="faint" style="font-weight:500">(' + r + ')</span>' : '') + '</div>' +
      '</div>' +
      '<div class="pos-grid">' +
        '<div><div class="pg-label">Entrée</div><div class="pg-value">' + F.price(pos.entry) + '</div></div>' +
        '<div><div class="pg-label">Volume</div><div class="pg-value">' + F.num(pos.lots, 2) + ' lot' + (Math.abs(Number(pos.lots) - 1) > 1e-9 ? 's' : '') + '</div></div>' +
        '<div><div class="pg-label">Risque</div><div class="pg-value">' + F.usd(pos.risk_usd) + '</div></div>' +
        '<div><div class="pg-label">Ouvert le</div><div class="pg-value">' + esc(S.fmtDate(pos.opened_at, 'short')) + '</div></div>' +
      '</div>' +
      '<div class="pos-foot">' +
        '<span class="pf-note">Marque ' + F.price(pos.mark_price) + ' · SL ' + F.price(pos.sl) + ' · TP ' + F.price(pos.tp) + '</span>' +
        '<button type="button" class="btn btn-secondary btn-sm" data-action="close-ticket" data-ticket="' + esc(ticket) + '">' + icon('x') + 'Clôturer</button>' +
      '</div>' +
    '</div>';
  }
  S.renderPositionItem = renderPositionItem;

  function gaugeHTML(label, valueText, pct, sub, warn) {
    return '<div class="gauge' + (warn ? ' warn' : '') + '">' +
      '<div class="g-label">' + esc(label) + '</div>' +
      '<div class="g-value">' + esc(valueText) + '</div>' +
      '<div class="g-track"><div class="g-fill" style="width:' + clamp(pct, 0, 100).toFixed(1) + '%"></div></div>' +
      '<div class="g-sub">' + esc(sub) + '</div>' +
      '</div>';
  }

  S.renderAccountSummary = function () {
    const acc = state.account;
    if (!acc) {
      return '<div class="loading-panel"><div class="loader-ring"></div><div><strong>Lecture du compte…</strong><span>Chargement des soldes et positions.</span></div></div>';
    }
    const mode = acc.mode === 'live' ? 'live' : 'paper';
    const isPaper = mode === 'paper';
    const paper = acc.paper || {};
    const bridgeInfo = state.bridgeTest && state.bridgeTest.account ? state.bridgeTest.account : null;
    let balance = isPaper ? acc.balance : (isNum(acc.balance) ? acc.balance : (bridgeInfo && isNum(bridgeInfo.balance) ? bridgeInfo.balance : null));
    let equity = isPaper ? acc.equity : (isNum(acc.equity) ? acc.equity : null);
    const positions = Array.isArray(acc.open_positions) ? acc.open_positions : [];
    const daily = acc.daily || paper.daily || null;
    const limits = acc.limits || paper.limits || { risk_pct: 1, max_daily_loss_pct: 3, max_trades_per_day: 2, max_losses_per_day: 2 };

    const floating = isNum(acc.floating_usd) ? Number(acc.floating_usd) : 0;
    let heroSub;
    if (isPaper) {
      heroSub = 'Équité ' + F.usd(equity) + ' · flottant ' + F.signedUsd(floating);
    } else if (isNum(acc.balance)) {
      heroSub = 'Relevé du dernier échange avec le pont MT5';
    } else {
      heroSub = 'Lance « Tester le pont » pour afficher le solde MT5';
    }

    let gauges = '';
    if (isPaper && daily) {
      const maxDaily = Number(limits.max_daily_loss_pct) || 3;
      const lossUsed = Math.max(0, -(Number(daily.pnl_pct) || 0));
      const maxTrades = Number(limits.max_trades_per_day) || 2;
      const maxLosses = Number(limits.max_losses_per_day) || 2;
      const tradesToday = Number(daily.trades_today) || 0;
      const lossesToday = Number(daily.losses_today) || 0;
      gauges = '<div class="gauges">' +
        gaugeHTML('Perte journalière', F.pct(lossUsed, 2) + ' / ' + F.pct(maxDaily, 1),
          lossUsed / maxDaily * 100,
          'P&L du jour ' + F.signedUsd(daily.realized_pnl_usd) + ' (' + F.signedPct(daily.pnl_pct) + ')',
          lossUsed >= maxDaily) +
        gaugeHTML('Trades aujourd\'hui', tradesToday + ' / ' + maxTrades,
          tradesToday / maxTrades * 100,
          (Number(daily.closed_trades_today) || 0) + ' clôturé(s) aujourd\'hui',
          tradesToday >= maxTrades) +
        gaugeHTML('Pertes aujourd\'hui', lossesToday + ' / ' + maxLosses,
          lossesToday / maxLosses * 100,
          'Deux pertes = arrêt jusqu\'à demain',
          lossesToday >= maxLosses) +
        '</div>';
    } else if (!isPaper) {
      gauges = '<div class="notice neutral" style="margin-top:14px">' + icon('info') +
        '<div>En mode réel, les limites de perte journalière et de trades sont contrôlées à chaque ordre par le risk gate, juste avant l\'envoi au pont. Le solde affiché provient du dernier relevé MT5.</div></div>';
    }

    const positionsHtml = '<div class="subhead" style="margin-top:18px">Positions ouvertes (' + positions.length + ')</div>' +
      (positions.length
        ? '<div class="pos-list">' + positions.map(renderPositionItem).join('') + '</div>'
        : '<div class="empty-inline"><strong>Aucune position ouverte</strong>' +
          (isPaper ? 'Exécute un plan depuis Analyser pour la voir apparaître ici et suivre son flottant.' : 'Aucune position réelle n\'est suivie pour le moment.') +
          '</div>');

    return '<div class="account-hero">' +
        '<div>' +
          '<div class="a-label">' + (isPaper ? 'Solde simulé' : 'Solde MT5 (USD)') + '</div>' +
          '<div class="a-value">' + (balance === null || balance === undefined ? '— $' : F.usd(balance)) + '</div>' +
          '<div class="a-sub">' + esc(heroSub) + '</div>' +
        '</div>' +
        '<div class="a-side">' +
          '<span class="pill ' + (isPaper ? 'pill-gold' : 'pill-bear') + '">' + (isPaper ? 'Simulation papier' : 'Compte réel') + '</span>' +
          '<strong>' + (isPaper ? 'Budget risque ' + F.usd(acc.risk_budget_usd) : 'Pont MT5 local') + '</strong>' +
          '<span>' + (isPaper ? 'Prix marché ' + (isNum(acc.market_price) ? F.price(acc.market_price) : '—') : 'Risk gate complet à chaque ordre') + '</span>' +
        '</div>' +
      '</div>' +
      gauges +
      positionsHtml +
      '<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap;margin-top:16px;padding-top:14px;border-top:1px solid var(--line)">' +
        '<span class="pf-note" style="font-size:10.5px;color:var(--faint)">Réinitialiser efface uniquement le compte papier (20,00 $).</span>' +
        '<button type="button" class="btn btn-danger-ghost btn-sm" data-action="reset-paper"' + (state.execBusy ? ' disabled' : '') + '>' + icon('refresh') + 'Réinitialiser la simulation</button>' +
      '</div>' +
      '<div class="plan-exec-note" style="justify-content:flex-start;margin-top:12px"><a href="#/journal">Ouvrir le journal complet</a></div>';
  };

  /* ========================================================================
     EXÉCUTION
     ======================================================================== */
  function renderBridgeResult() {
    if (state.bridgeError && !state.bridgeTest) {
      return '<div class="bridge-result fail">' + icon('alert') + '<div><strong>Réglages non enregistrés</strong>' + esc(state.bridgeError) + '</div></div>';
    }
    const t = state.bridgeTest;
    if (!t) return '';
    const ok = !!t.ok;
    const parts = [];
    if (isNum(t.latency_ms)) parts.push('Latence ' + F.num(t.latency_ms, 0) + ' ms');
    if (t.account) {
      const a = t.account;
      parts.push('Compte ' + esc(a.login || '—') + ' · ' + esc(a.server || 'serveur inconnu'));
      if (isNum(a.balance)) parts.push('Solde ' + F.usd(a.balance));
      if (isNum(a.pip_value_per_lot)) parts.push('Valeur du pip ' + F.num(a.pip_value_per_lot, 2) + ' $ / lot');
      if (a.is_demo === true) parts.push('Démo');
      if (a.is_demo === false) parts.push('RÉEL');
    }
    return '<div class="bridge-result ' + (ok ? 'ok' : 'fail') + '">' + icon(ok ? 'shieldCheck' : 'alert') +
      '<div><strong>' + (ok ? 'Pont MT5 opérationnel' : 'Pont non opérationnel') + '</strong>' +
      esc(t.message || (ok ? 'Connexion vérifiée.' : 'Vérifie le pont et le jeton.')) +
      (parts.length ? '<span class="meta">' + parts.join(' · ') + '</span>' : '') +
      '</div></div>';
  }

  function renderLastPlanCard() {
    const a = state.analysis;
    const p = a && a.plan;
    let body;
    if (!p) {
      body = '<div class="empty-inline"><strong>Aucun plan analysé pour l\'instant</strong>Commence par analyser une capture ou la démonstration : le dernier plan apparaîtra ici, prêt à être exécuté ou copié.</div>' +
        '<div style="margin-top:12px"><a href="#/analyser" class="btn btn-secondary btn-sm">' + icon('scan') + 'Ouvrir Analyser</a></div>';
    } else {
      const side = p.side || 'WAIT';
      const valid = side === 'BUY' || side === 'SELL';
      const conf = Number(p.confidence) || 0;
      const confDigits = Math.abs(conf - Math.round(conf)) > 0.05 ? 1 : 0;
      const grid = valid
        ? '<div class="pos-grid" style="margin-top:14px">' +
            '<div><div class="pg-label">Entrée</div><div class="pg-value">' + F.price(p.entry) + '</div></div>' +
            '<div><div class="pg-label">Stop loss</div><div class="pg-value">' + F.price(p.sl) + '</div></div>' +
            '<div><div class="pg-label">Take profit</div><div class="pg-value">' + F.price(p.tp) + '</div></div>' +
            '<div><div class="pg-label">Volume</div><div class="pg-value">' + F.num(p.volume, 2) + ' lot' + (Math.abs(Number(p.volume) - 1) > 1e-9 ? 's' : '') + '</div></div>' +
          '</div>' +
          '<div class="plan-exec-note" style="justify-content:flex-start;margin-top:10px">Risque ' + F.usd(p.risk_usd) + ' (' + F.num(p.risk_pct_actual, 2) + ' %) · R:R 1:' + F.num(p.rr, 2) + ' · ' + esc(p.summary || '') + '</div>'
        : '<div class="empty-inline" style="margin-top:12px"><strong>Plan en attente</strong>' + esc(p.summary || 'Aucun setup validé sur la dernière capture.') + '</div>';
      body = '<div style="display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap">' +
          '<div style="display:flex;align-items:center;gap:9px">' + S.side.pill(side) + '<span class="mono" style="font-size:11px;color:var(--muted)">' + esc(p.id || '') + '</span></div>' +
          '<span class="pill ' + (conf >= 55 ? 'pill-gold' : 'pill-muted') + '">Confiance ' + F.num(conf, confDigits) + ' %</span>' +
        '</div>' + grid +
        '<div style="margin-top:14px">' + S.planActionsHTML(p) + '</div>';
    }
    return '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">File d\'attente</span><h2 class="card-title">Dernier plan analysé</h2></div>' +
        '<a href="#/analyser" class="btn btn-ghost btn-sm">' + icon('scan') + 'Analyser</a></div>' +
      '<div class="card-body" style="padding-top:16px">' + body + '</div>' +
      '</section>';
  }

  function bridgeGuideHTML() {
    return '<details class="guide">' +
      '<summary>Configurer le pont Exness MT5 (Windows) ou le tester en simulateur</summary>' +
      '<div class="guide-body">' +
        '<p><strong>Pourquoi un pont ?</strong> Exness ne propose pas de clé API retail simple pour MetaTrader 5. SILLAGE reste local et parle à un petit pont Python installé sur ta machine Windows, qui utilise le paquet officiel <strong>MetaTrader5</strong> pour lire le compte et envoyer les ordres.</p>' +
        '<ol>' +
          '<li>Ouvre le terminal <strong>Exness MetaTrader 5</strong> (commence par un compte démo <strong>Standard Cent</strong>), connecte-le et ajoute <strong>EURUSDm</strong> dans Market Watch.</li>' +
          '<li>Active le bouton <strong>Algo Trading</strong> dans MT5, puis installe le pont :</li>' +
        '</ol>' +
        '<pre class="code-block">pip install MetaTrader5\npython bridge\\mt5_bridge.py --token MON_JETON_SECRET</pre>' +
        '<p>Le pont écoute uniquement sur <strong>127.0.0.1:8787</strong> et affiche le jeton à recopier ci-contre avec l\'URL <span class="mono">http://127.0.0.1:8787</span>. Clique ensuite sur <strong>Tester le pont</strong>.</p>' +
        '<p><strong>Sans MT5 (Linux, macOS, test) :</strong> lance le pont en mode simulé — mêmes routes, mêmes contrôles, aucun ordre réel :</p>' +
        '<pre class="code-block">python3 bridge/mt5_bridge.py --simulate --token dev-token</pre>' +
        '<p>Le pont refuse un compte dont la valeur du pip par lot n\'est pas proche de <strong>0,10 $</strong> (Standard Cent). En mode réel, SILLAGE vérifie aussi la session, le risk gate, le prix courant et conserve la taille du plan.</p>' +
      '</div>' +
      '</details>';
  }

  S.renderExecutionView = function () {
    const main = mainEl();
    if (!main) return;
    if (!state.exec) {
      main.innerHTML = '<div class="view"><section class="card"><div class="loading-panel"><div class="loader-ring"></div><div><strong>Préparation de l\'exécution…</strong><span>Lecture des réglages et du compte.</span></div></div></section>' + S.pageFoot() + '</div>';
      return;
    }
    const exec = state.exec;
    const draft = state.execDraft || {};
    const mode = exec.mode === 'live' ? 'live' : 'paper';
    const urlVal = draft.bridge_url !== undefined ? draft.bridge_url : (exec.bridge_url || 'http://127.0.0.1:8787');
    const tokenVal = draft.bridge_token !== undefined ? draft.bridge_token : '';
    const symbolVal = draft.symbol !== undefined ? draft.symbol : (exec.symbol || 'EURUSDm');
    const tokenSet = !!exec.token_set;
    const busy = !!state.execBusy;
    const testBusy = !!state.bridgeBusy;

    const modeCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Canal d\'exécution</span><h2 class="card-title">Simulation ou pont MT5 réel</h2><small>Le mode s\'applique immédiatement ; les champs du pont s\'enregistrent avec le bouton.</small></div>' +
        '<span class="pill ' + (mode === 'live' ? 'pill-bear' : 'pill-gold') + '">' + (mode === 'live' ? 'Mode réel' : 'Mode papier') + '</span></div>' +
      '<form class="exec-form" id="execution-form" novalidate>' +
        '<div class="mode-options">' +
          '<label class="mode-option">' +
            '<input type="radio" name="exec_mode" value="paper"' + (mode === 'paper' ? ' checked' : '') + (busy || testBusy ? ' disabled' : '') + '>' +
            '<span class="mode-icon">' + icon('shieldCheck') + '</span>' +
            '<span><span class="mode-title">Simulation papier</span><span class="mode-desc">Risk gate complet, hors session toléré avec avertissement. Aucun ordre réel n\'est envoyé.</span></span>' +
          '</label>' +
          '<label class="mode-option live">' +
            '<input type="radio" name="exec_mode" value="live"' + (mode === 'live' ? ' checked' : '') + (busy || testBusy ? ' disabled' : '') + '>' +
            '<span class="mode-icon">' + icon('send') + '</span>' +
            '<span><span class="mode-title">Réel via pont MT5</span><span class="mode-desc">Confirmation forte, session ouverte, compte Standard Cent vérifié, pont local joignable.</span></span>' +
          '</label>' +
        '</div>' +
        '<div class="bridge-fields" id="bridge-fields">' +
          '<div class="field"><label for="bridge-url">URL du pont</label>' +
            '<input class="input mono" id="bridge-url" name="bridge_url" type="url" value="' + esc(urlVal) + '" placeholder="http://127.0.0.1:8787" autocomplete="off" spellcheck="false"></div>' +
          '<div class="field"><label for="bridge-token">Jeton du pont</label>' +
            '<input class="input mono" id="bridge-token" name="bridge_token" type="password" value="' + esc(tokenVal) + '" placeholder="' + (tokenSet ? 'Jeton enregistré — laisse vide pour conserver' : 'Jeton affiché par le pont') + '" autocomplete="new-password" spellcheck="false"></div>' +
          '<div class="field"><label for="bridge-symbol">Symbole MT5</label>' +
            '<input class="input mono" id="bridge-symbol" name="symbol" type="text" value="' + esc(symbolVal) + '" placeholder="EURUSDm" maxlength="20" autocomplete="off" spellcheck="false"></div>' +
        '</div>' +
        '<p class="hint" style="margin-top:-4px;font-size:11px;color:var(--faint);line-height:1.5">Le pont doit rester sur <span class="mono">127.0.0.1</span> ou <span class="mono">localhost</span>. Le jeton n\'est jamais renvoyé en clair par l\'API : ' + (tokenSet ? 'un jeton est déjà enregistré (chiffré côté affichage, fichier local en 0600).' : 'aucun jeton enregistré pour l\'instant.') + '</p>' +
        (state.execError ? '<div class="notice bear">' + icon('alert') + '<div>' + esc(state.execError) + '</div></div>' : '') +
        '<div class="bridge-actions">' +
          '<button type="submit" class="btn btn-primary"' + (busy || testBusy ? ' disabled' : '') + '>' + icon('save') + (busy ? 'Enregistrement…' : 'Enregistrer les réglages') + '</button>' +
          '<button type="button" class="btn btn-secondary" data-action="test-bridge"' + (busy || testBusy ? ' disabled' : '') + '>' + icon('wifi') + (testBusy ? 'Test du pont…' : 'Tester le pont') + '</button>' +
          (tokenSet ? '<button type="button" class="btn btn-danger-ghost btn-sm" data-action="clear-token"' + (busy || testBusy ? ' disabled' : '') + '>' + icon('trash') + 'Effacer le jeton</button>' : '') +
        '</div>' +
        renderBridgeResult() +
        (mode === 'live'
          ? '<div class="notice bear">' + icon('alert') + '<div><strong>Mode réel actif.</strong> Chaque exécution exige la phrase <span class="mono">EXECUTER</span>, une session ouverte, 100 % des contrôles au vert, un pont joignable et un compte Standard Cent vérifié. Commence par une démo Exness et un petit capital.</div></div>'
          : '<div class="notice neutral">' + icon('info') + '<div><strong>Mode simulation papier.</strong> Le risk gate complet s\'applique ; une entrée hors session est tolérée avec un avertissement. Aucun ordre n\'est envoyé à MT5 tant que tu ne passes pas en mode réel.</div></div>') +
        bridgeGuideHTML() +
      '</form>' +
      '</section>';

    const summaryTitle = (state.account && state.account.mode === 'live') ? 'Compte réel via pont' : 'Compte de simulation';
    const accountCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Compte & risque</span><h2 class="card-title">' + summaryTitle + '</h2></div>' +
        '<span class="pill ' + (state.account && state.account.mode === 'live' ? 'pill-bear' : 'pill-gold') + '">' + (state.account && state.account.mode === 'live' ? 'Réel' : 'Papier') + '</span></div>' +
      '<div class="card-body" id="account-summary">' + S.renderAccountSummary() + '</div>' +
      '</section>';

    const rulesCard = '<section class="card info-card">' +
      '<h3>Ce que le risk gate vérifie</h3>' +
      '<ul class="info-list">' +
        '<li><strong>Risque :</strong> 1 % du capital par trade, soit environ 0,20 $ sur 20 $.</li>' +
        '<li><strong>Limites du jour :</strong> 3 % de perte maximum, 2 trades et 2 pertes maximum.</li>' +
        '<li><strong>Position unique :</strong> un seul plan ouvert à la fois, papier ou réel.</li>' +
        '<li><strong>Contexte :</strong> fenêtre 07h–17h UTC, vendredi dernière entrée 15h, clôture 20h.</li>' +
        '<li><strong>Compte :</strong> en réel, valeur du pip par lot ≈ 0,10 $ exigée, prix à moins de 50 % de la distance du stop.</li>' +
      '</ul>' +
      '</section>';

    main.innerHTML = '<div class="view">' +
      '<div class="exec-grid">' +
        '<div style="display:flex;flex-direction:column;gap:22px;min-width:0">' + modeCard + renderLastPlanCard() + '</div>' +
        '<div style="display:flex;flex-direction:column;gap:22px;min-width:0">' + accountCard + rulesCard + '</div>' +
      '</div>' + S.pageFoot() + '</div>';
  };

  /* ========================================================================
     JOURNAL
     ======================================================================== */
  function statusFr(st) {
    const map = { valid: 'valide', wait: 'attente', forming: 'en formation', invalid: 'invalide' };
    return map[String(st || '').toLowerCase()] || String(st || '—');
  }

  S.renderJournalView = function () {
    const main = mainEl();
    if (!main) return;
    if (!state.journal && state.journalLoading) {
      main.innerHTML = '<div class="view"><section class="card"><div class="loading-panel"><div class="loader-ring"></div><div><strong>Ouverture du journal…</strong><span>Lecture des trades, analyses et événements locaux.</span></div></div></section>' + S.pageFoot() + '</div>';
      return;
    }
    if (!state.journal) {
      main.innerHTML = '<div class="view"><div class="notice bear">' + icon('alert') + '<div><strong>Journal indisponible.</strong> ' + esc(state.journalError || 'Erreur inconnue.') + '</div></div>' +
        '<div><button type="button" class="btn btn-secondary" data-action="refresh-journal">' + icon('refresh') + 'Réessayer</button></div>' + S.pageFoot() + '</div>';
      return;
    }
    const j = state.journal;
    const stats = j.stats || {};
    const acc = state.account;
    const paper = (acc && acc.paper) || {};
    let paperBalance = isNum(paper.balance) ? Number(paper.balance) : null;
    if (paperBalance === null && Array.isArray(j.equity) && j.equity.length) paperBalance = Number(j.equity[j.equity.length - 1].balance);
    const starting = isNum(paper.starting_balance) ? Number(paper.starting_balance) : 20;
    const filter = state.journalFilter || 'all';
    const trades = Array.isArray(j.trades) ? j.trades : [];
    const filtered = filter === 'all' ? trades : trades.filter((t) => (t.mode === 'live' ? 'live' : 'paper') === filter);
    const net = Number(stats.net_pnl_usd) || 0;
    const avgR = Number(stats.avg_r) || 0;

    const kpis = '<div class="kpi-grid">' +
      '<div class="kpi"><div class="k-label">Solde simulé</div><div class="k-value gold">' + (paperBalance === null ? '—' : F.usd(paperBalance)) + '</div><div class="k-sub">Départ ' + F.usd(starting) + ' · compte papier</div></div>' +
      '<div class="kpi"><div class="k-label">P&amp;L net</div><div class="k-value ' + (net >= 0 ? 'bull' : 'bear') + '">' + F.signedUsd(net) + '</div><div class="k-sub">Gains ' + F.usd(stats.gross_profit_usd) + ' · pertes ' + F.usd(stats.gross_loss_usd) + '</div></div>' +
      '<div class="kpi"><div class="k-label">Trades clôturés</div><div class="k-value">' + F.num(stats.total_trades, 0) + '</div><div class="k-sub">' + F.num(stats.wins, 0) + ' gagnants · ' + F.num(stats.losses, 0) + ' perdants</div></div>' +
      '<div class="kpi"><div class="k-label">Taux de réussite</div><div class="k-value">' + F.pct(stats.win_rate_pct, 1) + '</div><div class="k-sub">Sur papier + réel</div></div>' +
      '<div class="kpi"><div class="k-label">Profit factor</div><div class="k-value ' + (isNum(stats.profit_factor) && Number(stats.profit_factor) >= 1 ? 'bull' : Number(stats.profit_factor) > 0 ? 'bear' : '') + '">' + (isNum(stats.profit_factor) ? F.num(stats.profit_factor, 2) : '—') + '</div><div class="k-sub">Meilleur ' + F.signedUsd(stats.best_usd) + ' · pire ' + F.signedUsd(stats.worst_usd) + '</div></div>' +
      '<div class="kpi"><div class="k-label">R moyen</div><div class="k-value ' + (avgR >= 0 ? 'bull' : 'bear') + '">' + F.num(avgR, 2) + '</div><div class="k-sub">Par trade clôturé</div></div>' +
      '</div>';

    const equityCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Simulation papier</span><h2 class="card-title">Courbe de capital</h2><small>Un point par trade papier clôturé, dans l\'ordre chronologique.</small></div>' +
        '<button type="button" class="btn btn-ghost btn-sm" data-action="refresh-journal">' + icon('refresh') + 'Rafraîchir</button></div>' +
      '<div class="chart-box">' + S.equityChartSVG(j.equity, { id: 'journal-equity', width: 760, height: 248 }) + '</div>' +
      '<div class="chart-foot"><span>Départ ' + F.usd(starting) + ' · ' + Math.max(0, (j.equity || []).length - 1) + ' trade(s) papier</span><span>Les trades réels sont exclus de cette courbe</span></div>' +
      '</section>';

    const filterButtons = [['all', 'Tous'], ['paper', 'Papier'], ['live', 'Réel']].map(([key, label]) =>
      '<button type="button" class="' + (filter === key ? 'active' : '') + '" data-action="filter-journal" data-filter="' + key + '">' + label + '</button>'
    ).join('');

    const tradesTable = filtered.length
      ? '<table class="data"><thead><tr><th>Fermé le</th><th>Ticket</th><th>Mode</th><th>Sens</th><th class="num">Lots</th><th class="num">Entrée</th><th class="num">Sortie</th><th class="num">R</th><th class="num">P&amp;L</th><th>Motif</th></tr></thead><tbody>' +
        filtered.map((t) => '<tr>' +
          '<td class="mono">' + esc(S.fmtDate(t.closed_at, 'short')) + '</td>' +
          '<td class="mono">' + esc(t.ticket || '—') + '</td>' +
          '<td><span class="pill ' + (t.mode === 'live' ? 'pill-bear' : 'pill-gold') + '">' + (t.mode === 'live' ? 'Réel' : 'Papier') + '</span></td>' +
          '<td><span class="pill ' + (t.side === 'BUY' ? 'pill-bull' : 'pill-bear') + '">' + S.side.label(t.side) + '</span></td>' +
          '<td class="num">' + F.num(t.lots, 2) + '</td>' +
          '<td class="num">' + F.price(t.entry) + '</td>' +
          '<td class="num">' + F.price(t.exit) + '</td>' +
          '<td class="num ' + (Number(t.r_multiple) >= 0 ? 'bull' : 'bear') + '">' + F.num(t.r_multiple, 2) + '</td>' +
          '<td class="num ' + (Number(t.pnl_usd) >= 0 ? 'bull' : 'bear') + '">' + F.signedUsd(t.pnl_usd) + '</td>' +
          '<td>' + S.reason.pill(t.reason) + '</td>' +
          '</tr>').join('') +
        '</tbody></table>'
      : '<div class="empty-inline" style="margin:18px"><strong>Aucun trade ' + (filter === 'all' ? '' : filter === 'paper' ? 'papier ' : 'réel ') + 'clôturé</strong>Exécute un plan en simulation pour remplir le journal ; les trades réels n\'apparaissent qu\'après clôture via le pont.</div>';

    const tradesCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Historique</span><h2 class="card-title">Trades clôturés</h2><small>' + filtered.length + ' trade(s) affiché(s) sur ' + trades.length + ' · du plus récent au plus ancien</small></div>' +
        '<div class="segmented" role="group" aria-label="Filtrer les trades">' + filterButtons + '</div></div>' +
      '<div class="card-body flush"><div class="table-wrap scroll-y" style="border:0;border-radius:0 0 var(--radius-xl) var(--radius-xl);max-height:560px">' + tradesTable + '</div></div>' +
      '</section>';

    const openPositions = Array.isArray(j.open_positions) ? j.open_positions : [];
    const openCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">En cours</span><h2 class="card-title">Positions ouvertes</h2></div>' +
        '<span class="pill ' + (openPositions.length ? 'pill-gold' : 'pill-muted') + '">' + openPositions.length + '</span></div>' +
      '<div class="card-body">' + (openPositions.length
        ? '<div class="pos-list">' + openPositions.map(renderPositionItem).join('') + '</div>'
        : '<div class="empty-inline"><strong>Aucune position ouverte</strong>Les positions papier et réelles encore ouvertes s\'affichent ici avec leur flottant.</div>') + '</div>' +
      '</section>';

    const analyses = Array.isArray(j.analyses) ? j.analyses : [];
    const analysesCard = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Décisions</span><h2 class="card-title">Analyses récentes</h2></div></div>' +
      '<div class="card-body">' + (analyses.length
        ? '<div class="list-rows">' + analyses.slice(0, 12).map((a) => '<div class="list-row">' +
            '<div class="lr-main"><div class="lr-title">' + S.side.label(a.side) + ' · ' + esc(statusFr(a.status)) + '</div>' +
              '<div class="lr-sub">' + esc(S.fmtDate(a.time, 'short')) + ' · confiance ' + F.num(a.confidence, 0) + ' %</div></div>' +
            '<div class="lr-right">' + F.price(a.entry) + '<br><span class="faint">SL ' + F.price(a.sl) + '</span></div>' +
            '</div>').join('') + '</div>'
        : '<div class="empty-inline"><strong>Aucune analyse enregistrée</strong>Les captures analysées laissent une trace ici, même sans exécution.</div>') + '</div>' +
      '</section>';

    const events = Array.isArray(j.events) ? j.events : [];
    const eventsCard = '<section class="card">' +
      '<div class="card-head"><div><span class="eyebrow">Trace</span><h2 class="card-title">Événements</h2></div></div>' +
      '<div class="card-body">' + (events.length
        ? '<div class="timeline" style="max-height:360px;overflow:auto;padding-right:4px">' + events.slice(0, 24).map((ev) => '<div class="timeline-item">' +
            '<span class="timeline-dot"></span><div class="timeline-body"><span class="timeline-time">' + esc(S.fmtDate(ev.time, 'full')) + '</span>' + esc(ev.message || ev.kind || '') + '</div>' +
            '</div>').join('') + '</div>'
        : '<div class="empty-inline"><strong>Journal d\'événements vide</strong>Les exécutions, clôtures et changements de réglages seront tracés ici.</div>') + '</div>' +
      '</section>';

    main.innerHTML = '<div class="view">' + kpis +
      '<div class="journal-grid">' +
        '<div style="display:flex;flex-direction:column;gap:22px;min-width:0">' + equityCard + tradesCard + '</div>' +
        '<div style="display:flex;flex-direction:column;gap:22px;min-width:0">' + openCard + analysesCard + eventsCard + '</div>' +
      '</div>' + S.pageFoot() + '</div>';
  };

  /* ========================================================================
     RÉGLAGES & MÉTHODE
     ======================================================================== */
  function defRow(label, value, isText) {
    return '<div class="def-row"><span class="d-label">' + esc(label) + '</span><span class="d-value' + (isText ? ' text' : '') + '">' + esc(value) + '</span></div>';
  }
  function defGroup(label) {
    return '<div class="def-group">' + esc(label) + '</div>';
  }

  S.renderSettingsView = function () {
    const main = mainEl();
    if (!main) return;
    const cfg = state.config;
    if (!cfg || !cfg.strategy) {
      if (!state.configError) {
        main.innerHTML = '<div class="view"><section class="card"><div class="card-body">' +
          '<div class="loading-panel"><div class="loader-ring"></div><div><strong>Chargement des réglages…</strong><span>Lecture de la configuration locale.</span></div></div>' +
          '</div></section>' + S.pageFoot() + '</div>';
        return;
      }
      main.innerHTML = '<div class="view"><div class="notice bear">' + icon('alert') +
        '<div><strong>Réglages indisponibles.</strong> ' + esc(state.configError) + '</div></div>' +
        '<div><button type="button" class="btn btn-secondary" data-action="reload-config">' + icon('refresh') + 'Recharger la configuration</button></div>' +
        S.pageFoot() + '</div>';
      return;
    }
    const s = cfg.strategy;
    const defs = '<section class="card">' +
      '<div class="card-head bordered"><div><span class="eyebrow">Stratégie EUR/USD H1</span><h2 class="card-title">Paramètres actifs</h2><small>Ces règles sont figées dans le code et partagées par l\'analyse de capture, le backtest et le risk gate.</small></div>' +
        '<span class="pill pill-gold">Version ' + esc(cfg.version || state.version) + '</span></div>' +
      '<div class="def-grid">' +
        defGroup('Instrument & compte') +
        defRow('Instrument', s.display_symbol + ' (' + s.symbol + ')', true) +
        defRow('Unité de temps', s.timeframe, true) +
        defRow('Type de compte', s.account_type, true) +
        defRow('Levier', '1:' + F.num(s.leverage, 0), true) +
        defRow('Capital de départ', F.usd(s.initial_balance), true) +
        defRow('Valeur du pip', F.num(s.pip_value_per_lot, 2) + ' $ / lot', true) +
        defRow('Taille de lot', '1 lot = ' + F.num(s.contract_size, 0) + ' unités', true) +
        defRow('Pas de volume', F.num(s.lot_step, 2) + ' lot (min ' + F.num(s.min_lot, 2) + ')', true) +
        defGroup('Tendance & momentum') +
        defRow('EMA rapide', 'EMA ' + s.ema_fast + ' · H1', true) +
        defRow('EMA lente', 'EMA ' + s.ema_slow + ' · H1', true) +
        defRow('Filtre de régime', 'EMA ' + s.d1_ema + ' · D1', true) +
        defRow('RSI', 'RSI ' + s.rsi_period, true) +
        defRow('Zone de repli', '≤ ' + F.num(s.rsi_pullback_low, 0) + ' / ≥ ' + F.num(s.rsi_pullback_high, 0), true) +
        defRow('Déclencheur', 'Retour au-dessus / en dessous de 50', true) +
        defRow('Fenêtre de repli', s.rsi_lookback + ' dernières bougies', true) +
        defRow('ATR', 'ATR ' + s.atr_period, true) +
        defGroup('Niveaux & risque') +
        defRow('Risque par trade', F.num(s.risk_pct, 2) + ' % du capital', true) +
        defRow('Perte journalière max', F.num(s.max_daily_loss_pct, 1) + ' %', true) +
        defRow('Trades max / jour', String(s.max_trades_per_day), true) +
        defRow('Pertes max / jour', String(s.max_losses_per_day), true) +
        defRow('Stop loss', F.num(s.sl_atr_mult, 1) + ' × ATR, borné ' + F.num(s.min_sl_pips, 0) + '–' + F.num(s.max_sl_pips, 0) + ' pips', true) +
        defRow('Take profit', F.num(s.tp_r_multiple, 1) + ' R', true) +
        defRow('Gestion', 'Break-even à 1R (+1 pip) · trailing 1,5 × ATR dès 1,5R', true) +
        defRow('Positions simultanées', '1 maximum (papier ou réel)', true) +
        defGroup('Session & coûts') +
        defRow('Fenêtre d\'entrée', F.num(s.session_start, 0) + 'h–' + F.num(s.session_end, 0) + 'h UTC', true) +
        defRow('Vendredi', 'Dernière entrée ' + F.num(s.friday_last_entry, 0) + 'h · clôture ' + F.num(s.friday_close, 0) + 'h UTC', true) +
        defRow('Spread (backtest)', F.num(s.spread_pips, 1) + ' pip', true) +
        defRow('Slippage (backtest)', F.num(s.slip_pips, 1) + ' pip', true) +
        defRow('Fuseau de référence', 'UTC — Abidjan est sur UTC toute l\'année', true) +
        defRow('Données locales', cfg.data_dir || '—', true) +
      '</div>' +
      '</section>';

    const infoStack = '<div class="info-stack">' +
      '<section class="card info-card">' +
        '<span class="eyebrow">Question fréquente</span>' +
        '<h3>La plateforme apprend-elle toute seule ?</h3>' +
        '<p><strong>Non — et c\'est volontaire.</strong> SILLAGE n\'entraîne aucun modèle de machine learning et ne modifie aucune règle après un trade. Une capture est lue par OCR et analyse d\'image, puis les mêmes règles déterministes décident. Le backtest sert à <strong>vérifier</strong> la stratégie sur un historique, pas à l\'entraîner. Ce qui s\'améliore, c\'est ta lecture des résultats grâce au journal.</p>' +
      '</section>' +
      '<section class="card info-card">' +
        '<span class="eyebrow">Méthode</span>' +
        '<h3>La plateforme ou la stratégie, d\'abord ?</h3>' +
        '<p>La stratégie est le moteur ; la plateforme est ce qui la rend visible et exécutable. Ici, un seul code partagé produit le plan d\'une capture, le backtest et le risk gate. Améliorer la stratégie se fait en modifiant des règles puis en les retestant — pas en maquillant l\'interface.</p>' +
        '<ul class="info-list">' +
          '<li><strong>Analyser</strong> montre le plan et ses contrôles.</li>' +
          '<li><strong>Backtest</strong> mesure la robustesse sur 2024–2026.</li>' +
          '<li><strong>Exécution</strong> applique le risk gate, en papier ou via le pont MT5.</li>' +
          '<li><strong>Journal</strong> garde la trace des décisions et des trades.</li>' +
        '</ul>' +
      '</section>' +
      '<section class="card info-card warning">' +
        '<span class="eyebrow">Cadre & sécurité</span>' +
        '<h3>Limites à connaître</h3>' +
        '<ul class="info-list">' +
          '<li><strong>Usage éducatif :</strong> SILLAGE n\'est pas un conseil en investissement et ne garantit aucun gain. Le trading à effet de levier peut effacer un capital.</li>' +
          '<li><strong>Reste en démo :</strong> à 17 ans, entraîne-toi sur le compte papier et une démo Exness. N\'ouvre un compte réel qu\'une fois majeur et après le KYC Exness — ne cherche jamais à contourner ces règles.</li>' +
          '<li><strong>Pont local :</strong> le pont MT5 écoute sur 127.0.0.1 avec un jeton ; ne l\'expose pas sur Internet. SILLAGE n\'a besoin d\'aucune clé API Exness.</li>' +
          '<li><strong>Capture ≠ certitude :</strong> l\'OCR peut se tromper. Vérifie toujours le prix, le stop et la cible dans MT5 avant d\'exécuter.</li>' +
          '<li><strong>Données :</strong> l\'état et les captures restent sur ta machine ; seuls les cours H1/D1 publics sont demandés à Yahoo Finance, avec repli sur l\'historique embarqué.</li>' +
        '</ul>' +
      '</section>' +
      '</div>';

    main.innerHTML = '<div class="view">' +
      '<div class="settings-grid">' + defs + infoStack + '</div>' +
      S.pageFoot() + '</div>';
  };

})();
