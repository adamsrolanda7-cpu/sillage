# Recherche & backtest — SILLAGE EUR/USD H1

Ce document présente la méthode, les résultats de référence, les tests de robustesse, les variantes étudiées et les limites du backtest. **Le backtest sert à vérifier une stratégie, pas à l’entraîner** : aucune optimisation automatique, aucun machine learning, aucune règle modifiée après un trade.

---

## 1. Données

| Élément | Détail |
|---|---|
| Source | Yahoo Finance, `EURUSD=X` (H1 et D1) |
| Snapshot embarqué | `sillage/data/eurusd_h1.json` (17 515 barres H1), `sillage/data/eurusd_d1.json` (2 609 barres D1 depuis le 21/12/2016) |
| Période H1 couverte | **2024-03-05 00:00 UTC → 2026-12-21 17:42 UTC** |
| Période du backtest | **2024-03-05 → 2026-12-21** (dernier trade clôturé le 2026-12-18) |
| Pourquoi du D1 depuis 2016 | Chauffer l’EMA 200 journalière avant le début de l’échantillon H1 |
| Barres H1 | Heure pleine uniquement ; une barre en cours (moins de 55 min après son ouverture) est retirée en live |
| Mode hors ligne | `SILLAGE_OFFLINE=1` force le snapshot embarqué : résultats strictement reproductibles |

En usage normal, SILLAGE tente de rafraîchir H1 (730 jours) et D1 (10 ans) via Yahoo Finance, avec un cache local de 5 minutes et un repli automatique sur le snapshot embarqué si le réseau échoue.

---

## 2. Protocole du backtest

- **Signal** évalué sur une bougie H1 clôturée `i` ; **entrée** à l’ouverture de la bougie `i+1` si la fenêtre de session l’autorise.
- **Filtre D1** : la clôture et l’EMA 200 journalières utilisées sont celles de la veille (aucun lookahead).
- **Stop / cible** : SL = 1,5 × ATR 14 borné 8–38 pips, TP = 2R.
- **Gestion** : break-even à 1R (+1 pip), trailing 1,5 × ATR à partir de 1,5R, clôture vendredi à 20h UTC, clôture avant gap de week-end (> 3 h).
- **Coûts** : spread 1,2 pip + slippage 0,2 pip = **1,4 pip** déduits de chaque trade. Ni swap ni commission ne sont modélisés.
- **Exécution intra-bougie** : priorité au stop si SL et TP sont touchés dans la même bougie (hypothèse conservatrice) ; un gap défavorable sort à l’ouverture, pas au niveau du stop.
- **Taille** : Standard Cent, risque 1 %, arrondi au pas de 0,01 lot vers le bas (`use_lot_rounding=True` par défaut). La variante sans arrondi alloue exactement 1 % du solde courant.
- **Limites journalières** : 2 trades/jour, 2 pertes/jour, arrêt des entrées si perte du jour ≤ −3 %, une position à la fois.
- **Monte Carlo** : 2 000 rééchantillonnages bootstrap avec remise des R multiples des 74 trades, risque 1 % par trade, graine fixe 42.

---

## 3. Résultats de référence

Configuration par défaut : EMA 50/200 H1, filtre EMA 200 D1, RSI 14 repli 40/60 puis retour 50, SL 1,5 × ATR 8–38 pips, TP 2R, BE 1R, trailing 1,5 × ATR à 1,5R.

| Indicateur | Valeur |
|---|---|
| Capital initial → final | **20,00 $ → 21,76 $** |
| P&L net | **+1,76 $** |
| Rendement | **+8,78 %** |
| Période | 2024-03-05 → 2026-12-21 |
| Trades | **74** (0,51 / semaine) |
| Signaux ignorés (lot trop risqué) | 0 |
| Taux de réussite | **41,9 %** (31 gagnants / 43 perdants) |
| R moyen / trade | **+0,115 R** |
| R moyen gagnant / perdant | +1,63 R / −0,98 R |
| Meilleur / pire trade | +1,95 R / −1,42 R |
| Espérance | **+0,0237 $** par trade |
| Profit factor | **1,22** |
| Drawdown max | **13,88 %** (3,00 $) |
| Plus longue série de pertes | **8** |
| Durée moyenne d’un trade | 6,5 bougies H1 |
| SL moyen | 16,9 pips |
| Spread + slippage | 1,2 + 0,2 pip |
| Arrondi de lot | activé (0,01) |

Courbe d’équité : 75 points (solde initial 20,00 $ + un point par trade clôturé), dernier point 21,7564 $ après le trade n° 74 le 2026-12-18.

### 3.1 Ventilation annuelle

| Année | Trades | Taux de réussite | P&L | Rendement | Total R |
|---|---|---|---|---|---|
| 2024 | 21 | 42,9 % | +0,71 $ | +3,55 % | +3,37 |
| 2025 | 23 | 26,1 % | **−1,55 $** | −7,46 % | −7,98 |
| 2026 | 30 | 53,3 % | +2,59 $ | +13,53 % | +13,16 |

### 3.2 Ventilation par sens

| Sens | Trades | Taux de réussite | R moyen | P&L |
|---|---|---|---|---|
| BUY | 40 | 27,5 % | −0,314 | **−2,32 $** |
| SELL | 34 | 58,8 % | +0,621 | **+4,08 $** |

### 3.3 Ventilation par raison de sortie

| Raison | Trades | R moyen | P&L |
|---|---|---|---|
| Take profit (`tp`) | 25 | +1,90 | **+9,31 $** |
| Stop loss (`sl`) | 46 | −0,88 | **−7,85 $** |
| Clôture vendredi (`friday_close`) | 3 | +0,49 | +0,29 $ |

**Lecture honnête :** la performance sur cet échantillon est portée par les ventes ; les achats perdent de l’argent et l’année 2025 est négative. Le rendement total reste modeste (+8,78 % sur ~2,8 ans) et connaît une baisse de 13,88 % du capital (3 $ sur 20 $), avec 8 pertes consécutives. C’est une stratégie à petit edge, dépendante du régime de marché, pas une machine à gagner.

---

## 4. Robustesse

### 4.1 Sensibilité au spread (slippage fixe 0,2 pip)

| Spread | Coût total / trade | Trades | Rendement | Profit factor | DD max |
|---|---|---|---|---|---|
| 0,8 pip | 1,0 pip | 74 | **+10,6 %** | 1,27 | 13,39 % |
| **1,2 pip** | **1,4 pip** | **74** | **+8,78 %** | **1,22** | **13,88 %** |
| 1,8 pip | 2,0 pip | 74 | **+5,55 %** | 1,13 | 14,92 % |

La rentabilité reste positive jusqu’à 1,8 pip de spread, mais s’érode vite : sur ce capital et ce nombre de trades, **le coût d’exécution est un facteur de premier ordre**.

### 4.2 Arrondi de lot et effet de capital

| Variante | Capital | Final | Rendement | Trades | Win | PF | DD max |
|---|---|---|---|---|---|---|---|
| Référence (arrondi 0,01) | 20 $ | 21,76 $ | +8,78 % | 74 | 41,9 % | 1,22 | 13,88 % |
| Sans arrondi | 20 $ | 21,63 $ | +8,17 % | 74 | 41,9 % | 1,19 | 14,76 % |
| Sans arrondi | 3 300 $ | 3 569,62 $ | +8,17 % | 74 | 41,9 % | 1,19 | 14,76 % |

Sans arrondi, le rendement est identique en pourcentage quel que soit le capital (+8,17 %), ce qui confirme que le résultat ne repose pas sur un artefact de composition. L’arrondi au pas de 0,01 lot sur 20 $ arrondit vers le bas (risque réel légèrement inférieur à 1 %, ici 0,95 %), ce qui améliore marginalement le rendement mais rend la taille moins fine.

### 4.3 Monte Carlo (2 000 tirages, graine 42)

| Statistique | Valeur |
|---|---|
| Probabilité de fin positive | **74,7 %** |
| Rendement médian | **+8,0 %** |
| 5e percentile | **−11,0 %** |
| 95e percentile | **+30,3 %** |
| Drawdown max médian | **8,8 %** |
| Risque de ruine (capital ≤ 0) | **0 %** |

Environ **une trajectoire sur quatre** finit en perte, et 5 % des trajectoires perdent plus de 11 %. Le « risque de ruine 0 % » n’est valable que dans l’hypothèse i.i.d. de ce rééchantillonnage, avec un risque de 1 % par trade : il ne protège ni d’une série de gaps, ni d’un changement de régime, ni d’un spread qui s’élargit.

---

## 5. Variantes étudiées et décision

Toutes les variantes sont exécutées sur les mêmes données, avec arrondi de lot, spread 1,2 + slippage 0,2.

| Variante | Final | Rendement | Trades | Win | PF | DD max | Décision |
|---|---|---|---|---|---|---|---|
| **Référence** (TP 2R, SL 1,5 ATR, RSI 40/60, D1) | **21,76 $** | **+8,78 %** | 74 | 41,9 % | 1,22 | 13,88 % | **Retenue** |
| TP 1,5R | 21,36 $ | +6,78 % | 74 | 47,3 % | 1,17 | 12,74 % | Écartée : plus de réussite mais moins de rendement |
| TP 2,5R | 21,62 $ | +8,09 % | 74 | 40,5 % | 1,20 | 14,08 % | Écartée : pas de gain net |
| TP 3R | 22,28 $ | **+11,41 %** | 74 | 40,5 % | **1,27** | 13,71 % | Candidate à re-tester hors échantillon |
| SL 1,2 ATR | 19,75 $ | −1,27 % | 75 | 37,3 % | 0,97 | 18,80 % | Écartée : stop trop serré |
| SL 2,0 ATR | 20,01 $ | +0,04 % | 72 | 40,3 % | 1,00 | 14,09 % | Écartée : stop trop large, R:R dégradé |
| RSI 35/65 | 19,74 $ | −1,28 % | 30 | 40,0 % | 0,93 | 7,95 % | Écartée : trop peu de setups, perdante |
| RSI 45/55 | 19,37 $ | −3,16 % | 159 | 35,2 % | 0,96 | 26,72 % | Écartée : sur-trading, drawdown |
| Sans filtre D1 | 21,85 $ | +9,25 % | 111 | 38,7 % | 1,15 | 18,42 % | Écartée : plus de trades, PF et DD moins bons |

### Pourquoi garder la référence ?

- **SL 1,5 ATR** est le seul réglage de stop qui reste positif ; 1,2 et 2,0 dégradent le résultat. La borne 8–38 pips évite les stops absurdes sur les extrêmes de volatilité.
- **RSI 40/60** équilibre fréquence et qualité : resserrer à 35/65 assèche les signaux (30 trades) ; élargir à 45/55 sur-trade (159 trades) et double le drawdown.
- **Filtre D1** : sans lui, le rendement brut monte légèrement (+9,25 % contre +8,78 %) mais au prix de 50 % de trades en plus, d’un profit factor plus faible (1,15) et d’un drawdown plus élevé (18,42 %). Le filtre améliore la **qualité** des setups, pas le rendement absolu.
- **TP 3R** affiche un meilleur rendement sur cet échantillon (+11,41 %, PF 1,27). C’est un choix « laisser courir » qui, ici, gagne davantage avec un peu moins de trades gagnants (30 contre 31). Le retenir maintenant serait une optimisation **in-sample** sur 74 trades ; la référence 2R est plus conservatrice et plus facile à exécuter chez un broker. TP 3R est documenté comme candidate à valider sur une période hors échantillon, en démo, avant tout changement.
- Aucune autre recherche paramétrique n’a été menée : le but est d’éviter le sur-ajustement et de garder un moteur simple à expliquer.

---

## 6. Limites méthodologiques

1. **Taille d’échantillon** : 74 trades sur 2,8 ans, un seul instrument. Un profit factor de 1,22 avec 74 trades a un intervalle de confiance large ; la performance 2025 négative et la dépendance aux SELL le rappellent.
2. **Coûts simplifiés** : pas de swap (financement overnight), pas de commission explicite, spread et slippage constants. La sensibilité au spread montre que +0,6 pip suffit à amputer près d’un tiers du rendement.
3. **Données OHLC** : pas de données tick ; l’ordre SL/TP dans une même bougie est supposé conservateur (SL d’abord) ; les gaps sont modélisés par la règle « prochaine bougie à plus de 3 h ».
4. **Source des prix** : Yahoo Finance (`EURUSD=X`) donne des cotations indicatives, différentes des prix d’exécution Exness (`EURUSDm`), surtout sur le spread et les mèches.
5. **Arrondi de lot** : sur 20 $, la granularité de 0,01 lot rend le risque réel discret (souvent ~0,95 % au lieu de 1 %) et peut bloquer des trades si le stop est large.
6. **Monte Carlo** : suppose que les R passés sont représentatifs et indépendants ; il ne capture ni autocorrélation des pertes, ni changement de régime, ni risque de gap.
7. **Pas de promesse** : les résultats passés ne préjugent pas des résultats futurs. L’outil doit rester en simulation/démo pour apprendre.

---

## 7. Reproduire les résultats

```bash
# Suite de tests, dont les assertions numériques de référence
python3 -m pytest tests/test_backtest.py -q

# Via l'API locale (SILLAGE lancé sur le port 8080)
curl -s -X POST http://127.0.0.1:8080/api/backtest \
  -H 'Content-Type: application/json' -d '{}' | python3 -m json.tool | head -40

# Ou dans l'interface : onglet Backtest → « Lancer le backtest »
```

Les tests `tests/test_backtest.py` verrouillent : le résultat de référence, la courbe d’équité, les ventilations année/sens/raison, la sensibilité au spread, le Monte Carlo, les huit variantes et le déterminisme.
