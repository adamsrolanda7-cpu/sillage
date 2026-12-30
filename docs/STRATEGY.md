# Stratégie SILLAGE — EUR/USD H1 Trend Pullback

Ce document décrit **exactement** les règles implémentées dans `sillage/strategy.py`, partagées par l’analyse de capture, le backtest et le risk gate. Aucune règle n’est apprise ni modifiée automatiquement.

---

## 1. Instrument et compte

| Paramètre | Valeur |
|---|---|
| Symbole MT5 | `EURUSDm` (sensible à la casse) |
| Affichage | EUR/USD |
| Unité de temps | H1 (bougies horaires UTC) |
| Type de compte | Exness Standard Cent |
| Contrat | 1 lot = 1 000 unités |
| Pip | 0,0001 · **0,10 $ par pip et par lot** |
| Pas de lot | 0,01 (minimum 0,01, maximum 200) |
| Levier | 1:500 |
| Capital de départ | 20,00 $ |

---

## 2. Indicateurs

Tous sont calculés sur les clôtures H1, sauf le filtre D1.

| Indicateur | Formule |
|---|---|
| EMA rapide / lente | EMA 50 et EMA 200 H1, lissage exponentiel `span` (ajustement désactivé) |
| RSI 14 | RSI de Wilder : moyenne lissée des gains/pertes avec `alpha = 1/14`, `min_periods = 14` ; RSI = 100 quand la perte moyenne est nulle |
| ATR 14 | ATR de Wilder sur le True Range (`high − low`, `|high − close précédente|`, `|low − close précédente|`) |
| Filtre D1 | EMA 200 sur les clôtures journalières ; la valeur utilisée pour une journée H1 est **celle de la journée précédente** (`merge_asof` backward sans correspondance exacte) → aucun lookahead |

---

## 3. Conditions d’entrée

Le signal est évalué sur une **bougie H1 clôturée** `i`. L’entrée a lieu à l’**ouverture de la bougie `i+1`** (backtest) ou au prix du plan (papier) / prix marché (réel).

### Achat (BUY)

1. **Régime D1** : clôture D1 > EMA 200 D1.
2. **Tendance H1** : EMA 50 > EMA 200 **et** clôture > EMA 200.
3. **Repli RSI** : le RSI a atteint **≤ 40** dans les 5 bougies précédant la bougie courante (minimum du RSI sur ces 5 bougies).
4. **Retournement** : RSI précédent ≤ 50 **et** RSI courant > 50.

### Vente (SELL)

1. **Régime D1** : clôture D1 < EMA 200 D1.
2. **Tendance H1** : EMA 50 < EMA 200 **et** clôture < EMA 200.
3. **Repli RSI** : le RSI a atteint **≥ 60** dans les 5 bougies précédentes.
4. **Retournement** : RSI précédent ≥ 50 **et** RSI courant < 50.

Sans alignement complet, aucun trade (`signal = 0`). En mode d’analyse de capture, un signal incomplet mais proche peut donner un plan « en formation » (score ≥ 55) qui n’est **pas exécutable** (`actionable = false`).

---

## 4. Fenêtre de session (UTC — Abidjan = UTC)

| Règle | Valeur |
|---|---|
| Jours | Lundi à vendredi |
| Entrées | 07h00 ≤ heure < 17h00 UTC |
| Vendredi | Dernière entrée avant **15h00 UTC** |
| Clôture forcée vendredi | À partir de **20h00 UTC** (sortie à l’ouverture de la bougie) |
| Week-end | Marché fermé ; toute position encore ouverte est clôturée avant le gap |

Analyse et simulation papier : hors fenêtre = **avertissement** (plan valable en simulation). Mode réel : hors fenêtre = **refus** (HTTP 409).

---

## 5. Stop loss, take profit et gestion

À l’entrée :

```text
ATR_pips  = ATR14 / 0,0001
SL_pips   = clamp(1,5 × ATR_pips, 8, 38)
SL        = arrondi(entrée ∓ SL_pips × 0,0001, 5 décimales)
TP        = arrondi(entrée ± 2,0 × SL_pips × 0,0001, 5 décimales)
```

- Achat : SL sous l’entrée, TP au-dessus. Vente : SL au-dessus, TP en dessous.
- Le prix SL arrondi à 5 décimales est utilisé pour le calcul de la distance effective (ex. démo : 1,07000 → SL 1,07173 = 17,3 pips effectifs ; le champ théorique `sl_pips` vaut 17,25).
- **R:R cible** : 2,0 ; le risk gate exige ≥ 1,8 (tolérance de 10 %).

### Gestion en cours de trade (appliquée par le backtest)

À la clôture de chaque bougie H1 où la position n’a pas été sortie pendant la bougie :

- **Break-even** : si le gain latent (`close` vs entrée) ≥ **1R**, le stop est remonté à l’entrée **+1 pip** (achat) ou **−1 pip** (vente).
- **Trailing** : si le gain latent ≥ **1,5R** et l’ATR valide, le stop devient `close − 1,5 × ATR` (achat) ou `close + 1,5 × ATR` (vente). Le stop ne s’éloigne jamais dans le sens défavorable.

> En exécution (papier ou réel), SILLAGE ne déplace pas automatiquement le stop : en réel, l’ordre MT5 porte le SL et le TP initiaux ; en papier, la position est résolue au SL/TP ou clôturée manuellement. Le backtest, lui, applique bien BE + trailing.

---

## 6. Taille de position et marge

```text
budget_risque = solde × 1 %                       (0,20 $ pour 20 $)
perte_par_lot = SL_pips × 0,10 $                  (pip value Standard Cent)
lots_bruts    = budget_risque / perte_par_lot
lots          = floor(lots_bruts / 0,01) × 0,01   (plafonné à 200, refusé si < 0,01)
risque_usd    = lots × perte_par_lot
marge_usd     = lots × 1 000 × prix / 500
```

Exemple de référence (SELL 1,07000, SL 1,07173, 17,3 pips) :

- `0,20 / (17,3 × 0,10) = 0,1156` → **0,11 lot** (arrondi vers le bas, jamais au-dessus du risque).
- Risque réel : **0,1903 $** = **0,952 %** du capital.
- Marge : **0,2354 $** = **1,18 %** du capital.
- Si même 0,01 lot dépasse le budget (stop trop large ou solde trop faible), le plan est refusé (« Lot minimum 0,01 trop risqué »).

---

## 7. Limites de risque et de discipline

| Règle | Valeur | Portée |
|---|---|---|
| Risque par trade | **1 %** du capital (0,20 $ à 20 $) | Risk gate |
| Perte journalière max | **3 %** — nouvelles entrées bloquées si P&L du jour ≤ −3 % | Risk gate + backtest |
| Trades par jour | **2** maximum | Risk gate + backtest |
| Pertes par jour | **2** maximum | Risk gate + backtest |
| Positions simultanées | **1** (papier et réel confondus pour l’exécution) | Risk gate |
| Marge | ≤ **20 %** du capital | Risk gate |
| Spread | ≤ **2,5 pips** et ≤ **25 %** de la distance de stop | Risk gate |
| Qualité du setup | Score de confluence ≥ **55** | Risk gate |

---

## 8. Risk gate — 13 contrôles

Chaque contrôle renvoie `pass`, `warn` ou `fail`. Un seul `fail` ⇒ `decision = blocked` et exécution refusée.

| # | Clé | Libellé | Condition de passage |
|---|---|---|---|
| 1 | `geometry` | Géométrie SL / TP | SL, TP et entrée du bon côté, distances > 0 |
| 2 | `rr` | Ratio risque / rendement | `R:R ≥ 1,8` (90 % de la cible 2R) |
| 3 | `sl_bounds` | Distance de stop cohérente | SL effectif entre 8 et 38 pips |
| 4 | `lot` | Taille de position | Lot ≥ 0,01 calculable dans le budget |
| 5 | `risk_cap` | Risque ≤ 1 % du capital | Risque réel ≤ 1,05 % (tolérance d’arrondi) |
| 6 | `margin` | Marge ≤ 20 % du capital | Marge requise ≤ 20 % du solde |
| 7 | `spread` | Spread maîtrisé | Spread ≤ 2,5 pips **et** ≤ 25 % du SL |
| 8 | `session` | Fenêtre de session | Dans 07h–17h UTC (vendredi avant 15h) ; `warn` si `allow_outside_session` |
| 9 | `one_position` | Une seule position à la fois | 0 position ouverte |
| 10 | `daily_trades` | Maximum 2 trades par jour | `trades_today < 2` |
| 11 | `daily_losses` | Maximum 2 pertes par jour | `losses_today < 2` |
| 12 | `daily_loss` | Perte journalière < 3 % | `daily_pnl_pct > −3 %` |
| 13 | `confidence` | Qualité du setup | Score ≥ 55 (contrôle présent quand le score est fourni ; 12 contrôles sinon) |

Contexte d’exécution :

- **Papier** : `allow_outside_session = True` ; entrée, SL, TP et confiance viennent du plan ; solde et limites du jour viennent du compte papier.
- **Réel** : `allow_outside_session = False` ; l’entrée est le prix courant du pont (ask pour un achat, bid pour une vente), le solde et les positions viennent de MT5, le spread est le spread réel du pont, les limites du jour viennent du journal local.

---

## 9. Lecture de capture et score de confluence

### 9.1 Pipeline vision

1. Validation de l’image (PNG/JPEG/WebP, ≤ 8 Mo, ≤ 16 Mpx, ≥ 400×300).
2. OCR (Tesseract si présent) : en-tête pour la paire et l’unité de temps ; axe des prix pour les niveaux.
3. Extraction des bougies par détection des couleurs et de la géométrie, reconstruction open/high/low/close et échelle de prix.
4. Si l’OCR échoue : échelle `estimation` à partir du prix courant (live ou saisi) et de l’amplitude (saisie, ou 160 pips par défaut) ; l’analyse continue avec un avertissement.
5. Calcul des indicateurs et de la structure, puis score de vision (0–100) :
   - signal exact : `72 + 8 (structure alignée) + 6 (dernière bougie dans le sens)` ;
   - tendance sans croisement : base 30 + 20 (repli) + 22 (croisement) ou 10 (impulsion + repli) + 10 (structure) + 5 (dernière bougie) ;
   - range : 24 ;
   - pénalités : −8 si échelle estimée, −15 si paire ≠ EUR/USD ; borne 5–96.
6. Ajustement D1 dans `analysis.py` : +5 si le biais D1 confirme le sens, −4 sinon ; borne 5–96.

Le plan est `actionable` si le score final ≥ 55 et le sens BUY/SELL.

### 9.2 Les 7 contrôles de confluence (affichés avec le plan)

| Contrôle | `pass` | `warn` / `fail` |
|---|---|---|
| Tendance H1 (EMA 50/200) | Tendance alignée avec le sens | `fail` sinon |
| Régime D1 (EMA 200) | Biais D1 aligné | `warn` si conflit ou indisponible |
| Repli RSI (≤ 40 / ≥ 60) | Repli observé | `warn` sinon |
| Retournement RSI(14) > 50 / < 50 | Croisement confirmé | `warn` si impulsion sans croisement exact, `fail` sinon |
| Structure de marché | Sommets/creux alignés | `warn` si structure mixte |
| Fenêtre 07h–17h UTC | Session ouverte | `warn` hors session |
| Lecture de l’échelle | Source `ocr` ou `ocr+manuel` | `warn` si échelle estimée |

Ces contrôles expliquent le plan ; le **risk gate** reste seul juge de l’exécution.

---

## 10. Règles du backtest

- Données H1/D1 : historique embarqué (`sillage/data/eurusd_h1.json` / `eurusd_d1.json`), source `bundled` en mode hors ligne ; sinon Yahoo Finance si disponible.
- Période de référence : **2024-03-05 → 2026-12-21**.
- Coûts : spread **1,2 pip** + slippage **0,2 pip** = 1,4 pip déduit du mouvement brut à chaque trade. Ni swap ni commission ne sont modélisés.
- Ordre de priorité dans une bougie où une position est ouverte :
  1. clôture vendredi ≥ 20h UTC → sortie à l’ouverture (`friday_close`) ;
  2. gap > 3 h avant la bougie suivante (week-end) → sortie à la clôture (`week_end`) ;
  3. SL touché en premier → sortie au stop, ou à l’ouverture si gap défavorable ;
  4. TP touché → sortie à la cible, ou à l’ouverture si gap favorable.
  - Si SL et TP sont touchés dans la même bougie, **le SL est retenu** (hypothèse conservatrice).
- Mise à jour BE/trailing uniquement sur les bougies sans sortie, à la clôture.
- P&L :
  - avec arrondi de lot : `pnl = risque_usd × (mouvement net / distance de stop)` ;
  - sans arrondi : `pnl = solde × 1 % × R`.
- Limites journalières réinitialisées au changement de date UTC ; signaux ignorés (`skipped_signals`) quand le lot minimum est trop risqué.
- Les trades renvoyés par l’API sont triés du **plus récent au plus ancien** (`id` décroissant) ; les statistiques sont calculées dans l’ordre chronologique.
- Backtest déterministe : aucune graine aléatoire hors Monte Carlo (graine fixe 42, 2 000 tirages).

Résultats chiffrés et variantes : [`RESEARCH.md`](RESEARCH.md).
