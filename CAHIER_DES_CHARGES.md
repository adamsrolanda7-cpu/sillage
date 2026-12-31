# Cahier des charges — SILLAGE · Trading Desk

**Version 1.0.0 — 30 décembre 2026**
**Périmètre : EUR/USD · H1 · Exness Standard Cent · capital 20 $ · usage local**

---

## 1. Résumé exécutif

SILLAGE est une application web locale qui transforme une capture de graphique TradingView en **plan de trade complet et contrôlé** : entrée, stop loss, take profit, taille de lot, risque en dollars, marge, score de confluence et 13 contrôles de risk gate. La même stratégie déterministe alimente l’analyse d’image, le backtest historique et le contrôle avant exécution.

L’application ne cherche pas à « apprendre » : elle rend une stratégie **visible, testable et exécutable avec discipline**. Par défaut, elle fonctionne en **simulation papier**. L’exécution réelle passe par un **pont local MetaTrader 5** vers un terminal Exness, avec confirmation forte et garde-fous de compte.

Le choix de l’actif s’est porté sur **EUR/USD (`EURUSDm`)** pour un compte **Exness Standard Cent** avec **20 $** de départ ; XAU/USD a été écarté.

---

## 2. Contexte et contraintes

### 2.1 Profil et cadre d’usage

| Élément | Contrainte prise en compte |
|---|---|
| Utilisateur | 17 ans, Côte d’Ivoire (fuseau **UTC/Abidjan**, identique à UTC toute l’année) |
| Capital | **20 $** — priorité à la survie du capital et à l’apprentissage, pas à la performance |
| Compte | **Exness Standard Cent** (démo d’abord), levier 1:500, plus petit pas 0,01 lot |
| Statut | **Mode papier et démo uniquement** à ce stade ; compte réel réservé aux majeurs après KYC Exness |
| Usage | Local, sur la machine de l’utilisateur ; aucune exposition publique |
| Compétence | Débutant en trading ; l’interface doit expliquer sans jargon inutile et ne jamais masquer la décision |

**Règle de sécurité produit :** SILLAGE n’aide pas à contourner l’âge légal, le KYC ou les conditions d’Exness. L’application affiche ces limites dans ses Réglages et pousse vers la démo.

### 2.2 Demande initiale et questions posées

1. Lancer une interface web et analyser une capture TradingView (coller ou uploader) selon une stratégie définie.
2. Obtenir entry / SL / TP / lot et « tout ce qu’il faut » pour comprendre et exécuter.
3. Se connecter à Exness pour exécuter sur clic, ou basculer sur une exécution manuelle avec un ticket clair.
4. Intégrer un backtest.
5. Répondre à deux confusions :
   - **« Le programme apprend-il ? »**
   - **« Faut-il construire la plateforme ou la stratégie d’abord ? »**
6. Choisir **un seul actif** entre EUR/USD et XAU/USD pour 20 $.
7. Soigner la direction artistique : interface intuitive, inspirante, jamais illisible ni « tout rouge ».
8. Préparer le dépôt en vue d’un push GitHub.

---

## 3. Décisions structurantes

### 3.1 Actif retenu : EUR/USD (`EURUSDm`) plutôt que XAU/USD

Compte de référence : Standard Cent, 1 lot = 1 000 unités, pip = 0,10 $/lot, pas de lot 0,01, levier 1:500.

| Critère | EUR/USD | XAU/USD | Verdict |
|---|---|---|---|
| Risque minimal exploitable | Stop 15–30 pips → 0,05–0,13 lot pour ~0,20 $ de risque | 0,01 lot déjà sensible à chaque dollar de mouvement ; stop H1 typique de plusieurs dollars → risque souvent > 10 % du compte | **EUR/USD** |
| Spread vs stop | ~1,2 pip pour un stop ~17 pips (≈ 7 %) | Spread élargi et volatilité élevée | **EUR/USD** |
| Marge | 0,11 lot ≈ 0,24 $ de marge | Marge et exposition disproportionnées à 20 $ | **EUR/USD** |
| Lisibilité pédagogique | Pips, ATR et R:R faciles à lire | Volatilité plus brutale, stops plus difficiles à borner | **EUR/USD** |
| Données | H1/D1 EUR/USD disponibles, historique embarqué | Non retenu | **EUR/USD** |

Le symbole MT5 **`EURUSDm`** (suffixe minuscule Exness) est conservé tel quel dans tout le code, le pont et l’interface : il est sensible à la casse.

### 3.2 Pas de machine learning : la stratégie est déterministe

**Réponse à « le programme apprend-il ? » : non, et c’est volontaire.**

- Aucun modèle n’est entraîné, aucun poids n’est ajusté, aucune règle ne change après un trade.
- La lecture d’une capture combine OCR (Tesseract, optionnel) et analyse d’image (détection des bougies, échelle, structure) ; puis **les mêmes règles** que le backtest prennent la décision.
- Le backtest sert à **vérifier** la stratégie sur un historique, pas à l’entraîner. Il ne « choisit » pas la meilleure variante à la place de l’utilisateur : les variantes sont documentées et comparées, la décision reste humaine et assumée.
- Ce qui s’améliore avec l’usage, c’est la **lecture des résultats** par l’utilisateur grâce au journal.

### 3.3 Plateforme ou stratégie, d’abord ?

**La stratégie est le moteur ; la plateforme est ce qui la rend visible et exécutable.** Les deux ne sont pas concurrentes :

1. La stratégie est définie d’abord, sous forme de règles écrites et testables (tendance, repli, retournement, stop, cible, session, risque).
2. Un **moteur unique** (`strategy.py`) est partagé par l’analyse de capture, le backtest et le risk gate : impossible d’avoir une règle dans l’interface et une autre dans le simulateur.
3. La plateforme rend le raisonnement visible : niveaux sur la capture, rationale, contrôles, avertissements, journal.
4. Améliorer la stratégie consiste à modifier des règles puis à les retester ; l’interface ne « maquille » jamais une stratégie faible.

### 3.4 Exness : pas de clé API retail, un pont local MT5

Exness ne propose pas de clé API retail simple pour MetaTrader 5. Trois voies possibles :

- **Simulation papier** (défaut) : interne à SILLAGE, risk gate complet, aucune connexion broker.
- **Pont local MT5** (`bridge/mt5_bridge.py`) : petit serveur HTTP sur `127.0.0.1` utilisant le paquet officiel `MetaTrader5` sous Windows pour parler au terminal Exness connecté (comptes démo ou réels).
- **Mode `--simulate`** du pont : broker en mémoire qui reproduit les contrôles de volume, stops et valorisation pour tester le parcours « réel » sans MT5, sur Linux, macOS ou Windows.

Les ordres manuels restent possibles : le plan et le ticket copiable donnent tous les paramètres à saisir dans MT5/Exness.

---

## 4. Objectifs et critères de succès

| Objectif | Critère d’acceptation |
|---|---|
| Lire une capture | Une capture TradingView valide produit un plan cohérent ; la capture de démo donne SELL 1,07000 / SL 1,07173 / TP 1,06655 / 0,11 lot |
| Décider de façon transparente | Chaque plan expose ses niveaux, son rationale, 7 contrôles de confluence et 13 contrôles de risk gate |
| Backtester | Le backtest de référence redonne exactement 21,76 $, 74 trades, PF 1,22, DD 13,88 % |
| Exécuter sans risque par défaut | Mode papier actif au premier lancement ; aucune position réelle sans confirmation `EXECUTER` + case + pont + MT5 + contrôles |
| Protéger le compte | Refus si lot minimum trop risqué, hors session en réel, spread excessif, pip value non Standard Cent, prix trop loin du plan, position déjà ouverte, limites journalières atteintes |
| Rester local et sûr | Écoute `127.0.0.1`, CSP stricte, état `0600`, jeton jamais exposé par l’API |
| Être compréhensible | Interface en français, FAQ intégrée, messages d’erreur actionnables |
| Être vérifiable | 108 tests automatisés verts + validation du parcours frontend |

---

## 5. Périmètre fonctionnel

### 5.1 Navigation

Cinq espaces : **Analyser**, **Backtest**, **Exécution**, **Journal**, **Réglages**. Barre latérale persistante avec compte papier/réel, solde, budget de risque et statut de session.

### 5.2 Analyser

- **Démo intégrée** : capture générée localement (`demo-chart.png`, 110 bougies H1) et plan de référence, sans upload.
- **Capture personnelle** : dépôt de fichier ou collage presse-papiers ; PNG, JPEG, WebP ; 8 Mo max ; 16 mégapixels max ; validation avant écriture disque.
- **Repères manuels optionnels** : prix courant et amplitude en pips pour ancrer/estimer l’échelle si l’OCR n’est pas disponible ou si l’utilisateur veut corriger.
- **Pipeline vision** : OCR de l’en-tête (paire, unité de temps) et de l’axe des prix, détection des bougies par couleur/forme, reconstruction OHLC, calcul EMA 50/200, RSI 14 Wilder, ATR 14, structure (sommets/creux), support/résistance.
- **Résultat** : graphique avec niveaux superposés, plan complet, confiance de vision ajustée par la confluence D1, 7 contrôles de confluence, 13 contrôles de risk gate (dépliables), avertissements, rationale en français.
- **Statut du setup** : `valid` (signal complet), `forming` (impulsion en formation, score ≥ 55), `wait` (rester à l’écart). Un plan `WAIT` n’est pas exécutable.
- **Avertissements explicites** : échelle estimée, paire ou unité de temps différente, Tesseract absent, conflit D1, niveaux déduits d’une capture à vérifier.
- **Capture** : sauvegarde locale sous nom aléatoire `chart_*.png` servie via `/api/charts/{name}` avec protection contre la traversée de répertoire ; 50 captures max.

### 5.3 Plan de trade

Champs principaux : `side` (BUY/SELL/WAIT), `entry`, `sl`, `tp`, `sl_pips`, `tp_pips`, `rr`, `atr_pips`, `volume` (lot), `risk_budget_usd`, `risk_usd`, `risk_pct_actual`, `margin_usd`, `margin_pct`, `confidence`, `decision`, `checks`, `remaining_checks`, `rationale`, `warnings`, `levels`, `session`, `status`, `actionable`, `id`, `analysis_id`.

Pour la démo : **SELL 1,07000 · SL 1,07173 (17,25 pips) · TP 1,06655 (34,5 pips) · 0,11 lot · risque 0,1903 $ (0,952 %) · marge 0,2354 $ (1,18 %) · confiance 83/100 · R:R 2,0**.

### 5.4 Risk gate (13 contrôles)

1. Géométrie SL / TP · 2. Ratio risque/rendement (≥ 1,8R) · 3. Distance de stop cohérente (8–38 pips) · 4. Taille de position (lot valide) · 5. Risque ≤ 1 % du capital · 6. Marge ≤ 20 % · 7. Spread maîtrisé (≤ 2,5 pips et ≤ 25 % du stop) · 8. Fenêtre de session (07h–17h UTC ; vendredi avant 15h) · 9. Une seule position à la fois · 10. Maximum 2 trades par jour · 11. Maximum 2 pertes par jour · 12. Perte journalière < 3 % · 13. Qualité du setup (score ≥ 55).

Un contrôle en échec bloque l’exécution (`decision: blocked`). Un avertissement (session hors fenêtre en papier, par exemple) n’empêche pas la simulation mais est affiché.

### 5.5 Backtest

- Moteur déterministe barre par barre sur les données H1/D1 embarquées (2024-03-05 → 2026-12-21), sans lookahead.
- Paramètres ajustables depuis l’interface : capital initial, risque %, spread, slippage, multiple TP, multiple SL ATR, filtre D1, arrondi du lot.
- Résultats : statistiques complètes, courbe d’équité, liste des trades (du plus récent au plus ancien), répartition par année, par sens et par raison de sortie, sensibilité au spread (0,8 / 1,2 / 1,8 pip) et Monte Carlo (2 000 tirages, graine fixe 42).
- Exécution dans un thread pour ne pas bloquer l’API ; résultats mis en cache quelques minutes.

### 5.6 Exécution

#### Mode papier (défaut)

- Risk gate complet avec `allow_outside_session=True` (hors session = avertissement).
- Position ouverte au **prix du plan**, taille calculée par le risk gate.
- Vérification immédiate du cours courant : si le SL ou le TP est déjà dépassé, la position est résolue au niveau du stop ou de la cible (pas au cours courant).
- Clôture manuelle au cours marché ; P&L converti en dollars, R multiple et pourcentage de risque ; journal et équité mis à jour.
- Tickets `P-000001`, `P-000002`… ; compteur remis à zéro par « Réinitialiser la simulation » (qui ne touche pas au journal réel).

#### Mode réel (pont MT5)

Conditions cumulatives avant l’envoi :

1. Case de confirmation cochée **et** phrase `EXECUTER` saisie (sinon HTTP 428).
2. Jeton du pont configuré (sinon 400).
3. Session ouverte au sens strict (07h–17h UTC, vendredi avant 15h) — sinon 409.
4. Pont joignable, santé OK, terminal MT5 connecté — sinon 503.
5. Compte relu : solde > 0, valeur de pip par lot dans **0,085–0,115 $** (Standard Cent) — sinon 409 « Sécurité compte ».
6. Prix courant (ask pour un achat, bid pour une vente) à moins de **50 % de la distance de stop** du prix du plan — sinon 409.
7. Risk gate 13/13 approuvé sur les données réelles du compte (solde, spread bid/ask, positions ouvertes lues sur MT5, limites du jour) — sinon 409.
8. Ordre marché envoyé au pont avec SL/TP ; ticket `L-100001`… enregistré dans le plan et le journal local.
9. Clôture via le pont (`POST /close`), P&L relu, solde réel réactualisé depuis MT5 et mis en cache pour l’affichage.

Limites assumées : le pont ne synchronise pas l’historique complet MT5 ; le break-even et le trailing ne sont pas déplacés automatiquement en réel (SL/TP initiaux portés par l’ordre MT5) ; une position ouverte hors SILLAGE dans MT5 sur le même symbole est détectée par le comptage des positions du pont et bloque une nouvelle entrée.

### 5.7 Journal

- Trades clôturés (papier + réel) avec filtres par mode/sens/résultat.
- Positions ouvertes valorisées au cours courant.
- Analyses récentes (80 max).
- Courbe d’équité et statistiques (total, gagnants, perdants, P&L net, meilleur/pire trade).
- Événements (exécution, clôture, reset, réglages) — 300 max.
- Réinitialiser le papier ne supprime pas les trades réels du journal.

### 5.8 Réglages

- Paramètres actifs de la stratégie (lecture seule, versionnés dans le code).
- Configuration du pont : URL locale (`http://127.0.0.1:…` ou `http://localhost:…` uniquement), jeton (jamais relu en clair), symbole sensible à la casse, test de connexion, mode papier/réel, effacement du jeton.
- FAQ « La plateforme apprend-elle toute seule ? » et « La plateforme ou la stratégie, d’abord ? ».
- Cadre & sécurité : usage éducatif, démo/majorité/KYC, pont local, capture ≠ certitude, données locales.

---

## 6. Stratégie et gestion des risques (résumé)

**EUR/USD H1 — Trend Pullback**

- **Tendance H1** : EMA 50 > EMA 200 et clôture > EMA 200 (achat) ; inverse pour la vente.
- **Régime D1** : clôture D1 > EMA 200 D1 pour les achats, < pour les ventes (filtre activé par défaut, sans lookahead).
- **Repli RSI 14** : RSI a touché ≤ 40 dans les 5 dernières barres (achat) ou ≥ 60 (vente).
- **Retournement** : RSI passe de ≤ 50 à > 50 (achat) ou de ≥ 50 à < 50 (vente).
- **Stop** : 1,5 × ATR 14, borné 8–38 pips. **Cible** : 2R.
- **Gestion (backtest)** : break-even à 1R (+1 pip), trailing 1,5 × ATR à partir de 1,5R.
- **Session** : lundi–vendredi 07h–17h UTC (Abidjan = UTC) ; vendredi dernière entrée 15h, clôture 20h.
- **Risque** : 1 % par trade, perte journalière max 3 %, 2 trades/jour max, 2 pertes/jour max, une position à la fois, marge ≤ 20 %, spread ≤ 2,5 pips et ≤ 25 % du stop.

Les formules exactes, les 7 contrôles de confluence et les règles d’exécution du backtest sont dans [`docs/STRATEGY.md`](docs/STRATEGY.md).

---

## 7. Direction artistique — « Nocturne éditorial »

### 7.1 Intention

Un **poste de trading de nuit, calme et éditorial** : fond encre profond, typographie de revue pour les titres, chiffres en monospace, accents rares. On veut que l’utilisateur voie d’abord **le plan et les niveaux**, pas une mosaïque d’alertes rouges. L’inspiration mêle les cartes marines (le sillage, la trace), les salles de marché feutrées et les belles pages imprimées.

### 7.2 Palette

| Rôle | Couleur | Hex |
|---|---|---|
| Encre profonde (fond application) | Noir bleuté | `#06090F` |
| Surface / panneaux | Encre levée | `#0B1119` |
| Texte principal | Ivoire | `#F5F0E6` |
| Accent éditorial / marque | Or doux | `#E5B36B` |
| Haussier / validation | Turquoise | `#3DD9B0` |
| Baissier / risque | Corail | `#F07A6A` |

Règles : le rouge corail n’est **jamais** un fond dominant ni une alerte permanente ; haussier et baissier sont symétriques en poids visuel ; l’or signale la marque et les points d’attention positives ; les états neutres restent en ivoire/gris bleuté. Contrastes vérifiés sur fond encre.

### 7.3 Typographie

- **Fraunces** (300–700, italiques) : titres, chiffres de section, mots éditoriaux.
- **Manrope** (400–800) : texte d’interface, libellés, boutons.
- **JetBrains Mono** (400–600) : prix, lots, pips, montants, tickets, code.
- Polices embarquées localement (`sillage/static/fonts/`, licences SIL OFL) — aucune dépendance CDN, cohérence hors ligne.

### 7.4 Principes d’interface

1. **Une hiérarchie claire** : barre latérale (navigation + compte), en-tête contextuel (statut marché/session), contenu en cartes larges.
2. **Le plan est le héros** : côté (BUY/SELL), entrée/SL/TP en grands chiffres monospace, risque et lot en regard, explication en français.
3. **Progressivité** : les 13 contrôles du risk gate sont repliés derrière un résumé « Risk gate — 13 contrôles » ; les 7 contrôles de confluence restent visibles.
4. **La capture reste lisible** : overlay SVG fin (niveaux, zones) plutôt qu’un aplat qui masque les bougies.
5. **Mouvement sobre** : transitions courtes, respect de `prefers-reduced-motion`, aucun clignotement.
6. **Accessibilité** : lien d’évitement, focus visibles, rôles ARIA, contrastes élevés, libellés explicites, messages d’erreur en français.
7. **Responsive** : barre latérale repliable, grilles qui passent en une colonne sur mobile/tablette.
8. **Anti-patterns évités** : pas de « tout rouge », pas de dégradés criards, pas de dashboard surchargé, pas de jargon anglais inutile, pas de faux signaux de confiance.

### 7.5 Identité

- Nom **SILLAGE**, signature **Trading Desk**, baseline « EUR/USD · H1 · Exness Standard Cent · 20 $ ».
- Logo et favicon SVG : trace/sillage évoquant une courbe de prix et un cap, or sur encre.
- Ton éditorial : précis, calme, tutoiement discret, jamais promotionnel.

---

## 8. Architecture technique

### 8.1 Vue d’ensemble

```text
Capture TradingView
       │  upload / collage / démo
       ▼
 chart_vision.py ──► analysis.py ──► strategy.py (moteur unique)
 (OCR + bougies)     (plan, checks)      │  build_plan_from_setup / check_risk
                                         ▼
 market_data.py ◄──► app.py (FastAPI) ◄── backtest.py
 (Yahoo / embarqué)   │  API JSON
                      ▼
              static/ (HTML/CSS/JS)
                      │
                      ▼  mode réel uniquement
        execution.py ──► bridge/mt5_bridge.py ──► MT5 (Exness)
                      │      (127.0.0.1 + jeton)      ou SimBroker
                      ▼
               storage.py (~/.local/share/sillage, 0600)
```

### 8.2 Modules

| Module | Responsabilité |
|---|---|
| `sillage/__main__.py` | CLI `python3 -m sillage` : hôte/port, `--lan` (accès téléphone), ouverture navigateur, garde loopback |
| `sillage/app.py` | Application FastAPI, routes API/statiques, en-têtes de sécurité, CSP, validation |
| `sillage/strategy.py` | Indicateurs, signaux, session, taille de position, risk gate, construction de plan |
| `sillage/backtest.py` | Simulation barre par barre, statistiques, sensibilité, Monte Carlo |
| `sillage/chart_vision.py` | OCR (Tesseract optionnel), extraction des bougies, échelle, features, score de vision |
| `sillage/analysis.py` | Orchestration capture → vision → plan, checklist de confluence, rationale |
| `sillage/market_data.py` | Cours H1/D1 Yahoo Finance avec cache 5 min + repli embarqué, mode hors ligne |
| `sillage/execution.py` | Broker papier, pont MT5, risk gate d’exécution, clôture, journal, réglages |
| `sillage/storage.py` | État JSON atomique, plans, analyses, événements, captures, permissions |
| `bridge/mt5_bridge.py` | Pont HTTP local MT5 + `SimBroker`, authentification par jeton |
| `sillage/static/*` | Interface : `core.js`, `charts.js`, `views.js`, `views-exec.js`, `actions.js`, styles, polices, SVG |

### 8.3 API HTTP (SILLAGE)

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/` | Interface |
| GET | `/api/health` | Santé, version, mode hors ligne |
| GET | `/api/config` | Stratégie publique + configuration d’exécution (sans jeton) |
| GET | `/api/market?refresh=` | Snapshot marché, session, sparkline |
| POST | `/api/analyze` | Upload capture multipart + repères manuels optionnels |
| POST | `/api/analyze/demo` | Analyse de la capture de démonstration |
| GET | `/api/charts/{name}` | Sert une capture locale |
| POST | `/api/backtest` | Backtest avec paramètres optionnels |
| GET | `/api/account` | Compte papier ou réel (snapshot) |
| POST | `/api/account/reset` | Réinitialise la simulation papier |
| POST | `/api/execute` | Exécute un plan (`plan_id`, `confirm`, `phrase`) |
| POST | `/api/positions/{ticket}/close` | Clôture une position papier ou réelle |
| GET / PUT | `/api/execution/settings` | Lit / met à jour la config du pont (URL locale, jeton, symbole, mode) |
| POST | `/api/execution/test` | Teste le pont et le terminal MT5 |
| GET | `/api/journal` | Trades, positions, analyses, équité, événements |

Codes d’erreur métier : JSON `{ok: false, detail, details?}` avec 400/404/409/422/428/502/503.

### 8.4 Pont MT5 (référence rapide)

Toutes les routes exigent `X-Sillage-Token: <jeton>` (ou `Authorization: Bearer <jeton>`).

| Méthode | Route | Rôle |
|---|---|---|
| GET | `/health` | État du pont et du terminal MT5 |
| GET | `/account?symbol=` | Solde, équité, type de compte, pip value, contrat, pas de lot |
| GET | `/quote?symbol=` | Bid / ask, spread en pips |
| GET | `/positions?symbol=` | Positions ouvertes (filtre symbole sensible à la casse) |
| POST | `/order` | Ordre marché avec SL/TP |
| POST | `/close` | Clôture par ticket |

Détails : [`bridge/README.md`](bridge/README.md) et [`docs/EXNESS_EXECUTION.md`](docs/EXNESS_EXECUTION.md).

### 8.5 Stockage local

- `state.json` (0600) : comptes papier/réel, plans (60 derniers), analyses (80 dernières), événements (300 derniers), réglages d’exécution.
- `charts/` : 50 captures max, noms `chart_<timestamp>_<aléa>.<ext>`.
- `cache/` : réponses Yahoo Finance H1/D1, TTL 5 minutes, ignorées en mode hors ligne.
- Écritures atomiques (fichier temporaire + `os.replace`), état corrompu sauvegardé puis recréé.

### 8.6 Sécurité

- Écoute loopback par défaut pour SILLAGE et le pont ; `--lan` (SILLAGE, accès téléphone sur Wi-Fi privé, sans authentification) et `--allow-remote` explicites et déconseillés hors réseau maîtrisé.
- CSP `default-src 'self'; script-src 'self'` : aucun script inline, délégation d’événements via `data-action`.
- Jeton du pont : comparaison à temps constant (`hmac.compare_digest`), jamais renvoyé par l’API, corps des requêtes non autorisées vidé pour préserver les connexions keep-alive.
- Validation stricte des entrées : URL de pont limitée à `http://127.0.0.1`/`localhost`, jeton sans caractères de contrôle (256 max), symbole `^[A-Za-z0-9._#-]{2,32}$` en préservant la casse, images vérifiées (format, taille, dimensions), noms de captures contrôlés.
- Aucun secret dans le dépôt ; `.env` ignoré.

### 8.7 Mode hors ligne

`SILLAGE_OFFLINE=1` force l’usage de l’historique embarqué (`sillage/data/eurusd_h1.json`, `eurusd_d1.json`). C’est le mode des tests et des démonstrations reproductibles ; le backtest de référence est calculé sur ces données.

---

## 9. Données et vie privée

- Les captures, l’état, les plans et le journal restent dans `SILLAGE_DATA_DIR` sur la machine.
- Seule requête externe : cours publics Yahoo Finance (`EURUSD=X`, H1 730 jours, D1 10 ans) quand le mode hors ligne est désactivé ; en cas d’échec, repli silencieux sur les données embarquées.
- Aucun compte, aucun tracking, aucune télémétrie, aucune police ou bibliothèque chargée depuis un CDN.
- En mode réel, les échanges avec le pont restent sur `127.0.0.1`.

---

## 10. Tests et validation

### 10.1 Suite automatisée (108 tests)

| Fichier | Couverture |
|---|---|
| `tests/test_cli.py` | Port par défaut 8080, `--lan` (écoute réseau et adresses locales), refus d’écoute distante sans option |
| `tests/test_desktop.py` | Syntaxe des scripts shell, installation/désinstallation du raccourci bureau et du menu, lanceur qui ouvre le navigateur si SILLAGE tourne déjà, arrêt sûr sans tuer un processus étranger |
| `tests/test_strategy.py` | Taille de position, marge, pips, session (bornes, week-end, vendredi, naïve UTC), signaux BUY/SELL et filtres, 13 contrôles du risk gate et blocages isolés, construction de plan, configuration publique |
| `tests/test_backtest.py` | Résultats de référence, courbe d’équité, ventilation année/sens/raison, cohérence chronologique, sensibilité, Monte Carlo, variantes, déterminisme |
| `tests/test_chart_vision.py` | Lecture de la capture de démo avec/sans ancrage, décalage d’échelle, échelle estimée, rejets (vide/trop petite), parsing paire/unité de temps |
| `tests/test_analysis_api.py` | Statiques + en-têtes de sécurité/CSP, config/health/market/account/journal, analyse démo, upload + service des captures, validations, backtest API, réglages d’exécution (sans fuite de jeton), routes inconnues et traversée de répertoire |
| `tests/test_execution.py` | Parcours papier complet (exécution, clôture, journal, reset), double exécution, résolution immédiate SL/TP, hors session, limites journalières, plans non exécutables ; mode réel : confirmation, session, prix, pip value, pont injoignable, exécution/clôture via pont simulé, casse du symbole, soldes ; validations des réglages ; parcours API papier et réel |
| `tests/test_bridge.py` | Authentification (en-tête et Bearer), `/health`, `/account`, `/quote`, `/positions`, ordre/position/clôture, validation des volumes et stops, JSON invalide, 404, exigence du paquet MetaTrader5 |

**Résultat de référence : `108 passed`** en environ 90 secondes (Tesseract inclus).

### 10.2 Validation de l’interface

- Vérification syntaxique de tous les scripts JS (`node --check`).
- Harnais de rendu Node/jsdom de tous les écrans (sans erreur JavaScript).
- Parcours E2E jsdom développé hors dépôt : 59 contrôles couvrant démo, plan, contrôles, exécution papier, clôture, journal, backtest, réglages, configuration du pont, test du pont, passage réel, confirmation, position réelle, clôture, retour papier, reset, plan inconnu, upload de capture.
- Limite : aucun navigateur headless classique (Chromium/Playwright) n’était disponible dans l’environnement de développement ; la validation visuelle finale reste à faire dans un vrai navigateur.

### 10.3 Validation du pont

- Mode `--simulate` testé en HTTP (curl + tests + E2E), y compris authentification, keep-alive après un POST refusé et casse du symbole.
- Mode MT5 réel non exécutable sur Linux ; le chemin d’appel `MetaTrader5` est testé pour son message d’erreur d’absence, et devra être validé sur une machine Windows avec un compte **démo** Exness avant tout usage réel.

---

## 11. Risques et limites connues

| Risque / limite | Traitement |
|---|---|
| L’OCR peut mal lire un prix sur une capture atypique | Repères manuels, avertissement « échelle estimée », vérification humaine avant exécution, overlay visuel |
| Tesseract absent ou lent | Repli sur échelle estimée, timeouts dédiés, cache d’extraction non empoisonné, avertissement explicite |
| Le backtest ne modélise ni swaps ni commissions | Documenté ; spreads/slippage paramétrables, sensibilité testée ; à considérer comme une borne indicative |
| Échantillon court (74 trades sur ~2,8 ans) | Monte Carlo, variantes documentées, pas d’optimisation cachée ; résultats non garantis |
| Ordres BDD (SL avant TP dans la même bougie) | Choix conservateur explicité dans `docs/RESEARCH.md` |
| Mode papier simplifié | Pas de BE/trailing en papier (le backtest les applique) ; clôture au cours courant, résolution immédiate si SL/TP déjà franchi |
| Pas de synchronisation complète du compte MT5 | Le pont lit positions/solde/cotation à la demande ; le journal local trace les actions SILLAGE |
| Dépendance future à Yahoo Finance | Repli embarqué systématique, mode hors ligne |
| Sécurité d’un pont local | Loopback + jeton + validation ; ne jamais utiliser `--allow-remote` sur un réseau non maîtrisé |

---

## 12. Livrables et exploitation

- Code applicatif complet (`sillage/`), pont MT5 (`bridge/`), capture de démo (`tools/make_demo_chart.py`), tests (`tests/`).
- Documentation : ce cahier des charges, README, `docs/STRATEGY.md`, `docs/RESEARCH.md`, `docs/EXNESS_EXECUTION.md`, `bridge/README.md`.
- Fichiers de dépôt : `requirements.txt`, `requirements-dev.txt`, `.gitignore`, `.env.example`, `run.sh`, `LICENSE` MIT.
- Lancement : `./run.sh` (crée `.venv`, installe les dépendances, puis `python3 -m sillage` sur `127.0.0.1:8080`) ; `--lan` pour l’accès téléphone sur le même Wi-Fi.
- Pont de test : `python3 bridge/mt5_bridge.py --simulate --token dev-token --port 8787`.

### Mise en ligne GitHub

Le dépôt local est déjà initialisé sur `main` avec le commit de SILLAGE 1.0. Seule l’authentification GitHub manque dans l’environnement de développement. Une fois `gh` connecté (`gh auth login`) :

```bash
cd sillage
gh repo create sillage --private --source=. --remote=origin --push
```

Sinon, créer un dépôt vide sur GitHub puis :

```bash
git remote add origin https://github.com/<compte>/sillage.git
git push -u origin main
```

---

## 13. Hors périmètre et évolutions possibles

- Multi-actifs et multi-utilités de temps (la stratégie est calibrée EUR/USD H1).
- Apprentissage automatique ou optimisation paramétrique automatique (hors philosophie du produit).
- Clé API Exness / trading algorithmique sans MT5 (non disponible en retail simple).
- Gestion automatique BE/trailing en réel (à faire côté EA MT5 ou dans une évolution du pont).
- Synchronisation de l’historique complet MT5 et des swaps/commissions dans le journal.
- Comptes multi-utilisateurs, authentification web, déploiement serveur (l’outil est local par conception).
- Export CSV/PDF du journal et des rapports.

---

## 14. Annexes

### 14.1 Glossaire

- **Pip** : 0,0001 sur EUR/USD. **Lot Standard Cent** : 1 lot = 1 000 unités, pip ≈ 0,10 $/lot.
- **R** : risque initial d’un trade. TP 2R = gain égal à 2 fois le risque.
- **Risk gate** : contrôle bloquant/avertissant avant exécution.
- **Profit factor** : gains bruts / pertes brutes. **Drawdown max** : pire baisse depuis un sommet d’équité.
- **Monte Carlo** : rééchantillonnage bootstrap des trades pour estimer la dispersion des résultats.

### 14.2 Résultats de référence

Backtest de base : **20 $ → 21,76 $ (+8,78 %)**, 74 trades, win rate 41,9 %, PF 1,22, DD max 13,88 %, 8 pertes consécutives. Monte Carlo : P(profit) 74,7 %, p5 −11,0 %, p95 +30,3 %, ruine 0 %. Détail des variantes : [`docs/RESEARCH.md`](docs/RESEARCH.md).
