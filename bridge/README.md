# Pont local SILLAGE ↔ MetaTrader 5

Petit serveur HTTP local qui permet à SILLAGE d’exécuter des ordres sur un terminal **Exness MetaTrader 5** (Windows) sans clé API Exness. Il embarque aussi un **broker simulé** (`--simulate`) pour tester tout le parcours « réel » sans risque, sur n’importe quel système.

- Écoute par défaut : `http://127.0.0.1:8787`
- Authentification : jeton partagé (`X-Sillage-Token` ou `Authorization: Bearer`)
- Aucune dépendance hors bibliothèque standard pour le mode simulé ; `MetaTrader5` (Windows) pour le mode réel.

> Guide utilisateur complet (compte Exness, configuration SILLAGE, dépannage) : [`docs/EXNESS_EXECUTION.md`](../docs/EXNESS_EXECUTION.md).

---

## 1. Lancer le pont

### Mode simulé (tous OS, aucun ordre réel)

```bash
python3 bridge/mt5_bridge.py --simulate --token dev-token --port 8787
```

### Mode MT5 réel (Windows)

Prérequis : terminal Exness MT5 ouvert et connecté (compte **démo** d’abord), symbole `EURUSDm` dans Market Watch, Algo Trading activé, paquet Python `MetaTrader5` installé.

```powershell
pip install MetaTrader5
python bridge\mt5_bridge.py --symbol EURUSDm --token "un-jeton-long-et-aleatoire" --port 8787
```

Sans `--token` (et sans `SILLAGE_BRIDGE_TOKEN`), un jeton aléatoire est généré et affiché au démarrage. Garde la fenêtre ouverte ; `Ctrl+C` pour arrêter.

### Options

| Option | Défaut | Description |
|---|---|---|
| `--host` | `127.0.0.1` | Adresse d’écoute ; toute adresse non locale exige `--allow-remote` (déconseillé) |
| `--port` | `8787` | Port d’écoute |
| `--token` | `SILLAGE_BRIDGE_TOKEN` ou jeton généré | Jeton partagé |
| `--symbol` | `EURUSDm` | Symbole par défaut (sensible à la casse) |
| `--simulate` | désactivé | Utilise `SimBroker` en mémoire, sans MT5 |
| `--sim-balance` | `20.0` | Solde initial du broker simulé (USD) |
| `--sim-price` | `1.07` | Prix mid simulé EUR/USD (spread simulé 1,2 pip) |
| `--allow-remote` | désactivé | Autorise une écoute non loopback ; à éviter |

---

## 2. Authentification

Toutes les routes exigent le jeton, dans l’un de ces en-têtes :

```http
X-Sillage-Token: dev-token
Authorization: Bearer dev-token
```

Sans jeton valide : **HTTP 401** `{"ok": false, "error": "Jeton SILLAGE manquant ou invalide."}`. Le corps des requêtes POST non autorisées est vidé avant la réponse pour préserver les connexions keep-alive.

Le jeton est comparé à temps constant (`hmac.compare_digest`). Il est stocké côté SILLAGE dans `state.json` (permissions `0600`) et n’est jamais renvoyé par l’API SILLAGE.

---

## 3. Routes

Base : `http://127.0.0.1:8787`. Toutes les réponses sont du JSON.

### `GET /health`

État du pont et du terminal.

```json
{
  "ok": true,
  "service": "sillage-mt5-bridge",
  "version": "1.0.0",
  "mode": "simulate",
  "server_time": "2026-12-30T12:00:00+00:00",
  "mt5_connected": true,
  "message": "",
  "terminal": {"company": "SILLAGE Simulate", "name": "simulate", "path": null, "trade_allowed": true}
}
```

En mode MT5 réel, `mode` vaut `"mt5"` et `mt5_connected` reflète l’état du terminal.

### `GET /account?symbol=EURUSDm`

Solde, équité, marge, levier, type de compte et caractéristiques du symbole. Les comptes en devise **USC/USX/USDC/CENT** sont normalisés en USD (division par 100).

```json
{
  "ok": true,
  "account": {
    "login": 999000,
    "server": "Sillage-Simulate",
    "currency": "USD",
    "normalized_currency": "USD",
    "balance": 20.0,
    "equity": 20.0,
    "margin": 0.0,
    "free_margin": 20.0,
    "leverage": 500,
    "trade_mode": "simulate",
    "is_demo": true,
    "symbol": "EURUSDm",
    "pip_value_per_lot": 0.1,
    "contract_size": 1000.0,
    "min_lot": 0.01,
    "lot_step": 0.01
  }
}
```

### `GET /quote?symbol=EURUSDm`

```json
{
  "ok": true,
  "symbol": "EURUSDm",
  "bid": 1.07,
  "ask": 1.07012,
  "spread_pips": 1.2,
  "time": "2026-12-30T12:00:00+00:00"
}
```

### `GET /positions[?symbol=EURUSDm]`

Sans `symbol`, renvoie toutes les positions du compte. Avec `symbol`, filtre **exactement** (sensible à la casse : `EURUSDM` ne correspond pas à `EURUSDm`).

```json
{
  "ok": true,
  "positions": [
    {
      "ticket": 100001,
      "symbol": "EURUSDm",
      "side": "SELL",
      "volume": 0.11,
      "price_open": 1.07,
      "price_current": 1.07,
      "sl": 1.07173,
      "tp": 1.06655,
      "profit": -0.0132,
      "time": "2026-12-30T12:00:00+00:00"
    }
  ]
}
```

### `POST /order`

Corps JSON :

```json
{
  "symbol": "EURUSDm",
  "side": "SELL",
  "volume": 0.11,
  "sl": 1.07173,
  "tp": 1.06655,
  "comment": "SILLAGE plan_abcd123456",
  "deviation": 20
}
```

Réponse :

```json
{
  "ok": true,
  "ticket": 100001,
  "price": 1.07,
  "volume": 0.11,
  "retcode": 10009,
  "comment": "simulated"
}
```

Contrôles effectués (réel et simulé) :

- `side` ∈ `BUY` / `SELL` ; `volume` entre 0,01 et 200, multiple du pas de lot (0,01 en simulé ; pas du symbole en réel) ;
- SL du bon côté du prix (ask pour un achat, bid pour une vente) et à distance minimale du broker en réel ;
- TP du bon côté du prix et à distance minimale ;
- en réel : `mt5.order_send` avec `TRADE_ACTION_DEAL`, `ORDER_TIME_GTC`, mode de remplissage détecté sur le symbole, magic `726001` ;
- échec MT5 : HTTP 400 avec le code et le commentaire (`MT5 a refusé l'ordre : code …`).

### `POST /close`

Corps : `{"ticket": 100001}`.

```json
{
  "ok": true,
  "ticket": 100001,
  "close_price": 1.07012,
  "volume": 0.11,
  "profit": -0.0132
}
```

Ferme la position au marché (prix courant : bid pour un achat, ask pour une vente). Position inconnue : HTTP 400 « introuvable ».

### Erreurs

| Code | Forme | Cas |
|---|---|---|
| 400 | `{"ok": false, "error": "..."}` | Validation, JSON invalide, volume/stops incorrects, position inconnue, erreur broker |
| 401 | idem | Jeton absent ou invalide |
| 404 | idem | Route inconnue |
| 500 | idem | Filet de sécurité (erreur inattendue) |

Taille maximale du corps : **32 Ko** (le pont ferme la connexion au-delà).

---

## 4. Exemples `curl`

```bash
TOKEN=dev-token
curl -s http://127.0.0.1:8787/health -H "X-Sillage-Token: $TOKEN"
curl -s "http://127.0.0.1:8787/account?symbol=EURUSDm" -H "Authorization: Bearer $TOKEN"
curl -s "http://127.0.0.1:8787/quote?symbol=EURUSDm" -H "X-Sillage-Token: $TOKEN"

curl -s -X POST http://127.0.0.1:8787/order \
  -H "X-Sillage-Token: $TOKEN" -H "Content-Type: application/json" \
  -d '{"symbol":"EURUSDm","side":"SELL","volume":0.11,"sl":1.07173,"tp":1.06655}'

curl -s -X POST http://127.0.0.1:8787/close \
  -H "X-Sillage-Token: $TOKEN" -H "Content-Type: application/json" \
  -d '{"ticket":100001}'
```

---

## 5. Intégration avec SILLAGE

Dans SILLAGE → **Exécution** :

1. URL `http://127.0.0.1:8787`, jeton, symbole `EURUSDm`.
2. **Tester le pont** (`POST /api/execution/test`) : SILLAGE appelle `/health` puis `/account?symbol=…` et vérifie la cohérence du compte.
3. Mode **réel** : chaque exécution refait `/health`, `/account`, `/quote`, `/positions` puis `POST /order` après confirmation `EXECUTER` et risk gate 13/13.
4. Clôture : `POST /close` via `/api/positions/{ticket}/close`, puis relecture du solde.

SILLAGE n’accepte que des URL de pont loopback (`http://127.0.0.1:…` ou `http://localhost:…`).

---

## 6. Sécurité

- **Loopback uniquement** par défaut ; `--allow-remote` est un échappatoire explicite et déconseillé.
- **Jeton obligatoire** sur toutes les routes, comparaison à temps constant.
- **Corps borné** à 32 Ko ; les POST refusés vident leur corps (ou ferment la connexion si trop volumineux) pour ne pas désynchroniser le keep-alive.
- **Validation stricte** des volumes, stops et take profits avant tout appel MT5.
- **Aucun secret en dur** : le jeton vient de `--token`, de `SILLAGE_BRIDGE_TOKEN` ou est généré aléatoirement (`secrets.token_urlsafe(24)`).
- **Mode simulé** : aucun ordre réel, solde et positions en mémoire uniquement.
- Le pont journalise chaque requête sur `stderr` (méthode, route, code HTTP), sans le corps ni le jeton.

---

## 7. Tests

```bash
python3 -m pytest tests/test_bridge.py -q
```

Les tests démarrent un pont simulé sur un port libre et vérifient : authentification (en-tête et Bearer), `/health`, `/account`, `/quote`, `/positions`, ordre/position/clôture, casse du symbole, validations (side, volume, pas de lot, stops, TP, JSON invalide, ticket manquant), routes inconnues, et l’erreur propre si `MetaTrader5` est absent. Le test manuel du pont réel reste à faire sur Windows avec un compte démo.

---

## 8. Limites

- Windows requis pour le mode MT5 réel ; le pont s’attache au terminal local via `mt5.initialize()` (garde un seul terminal Exness ouvert).
- Ordres marché uniquement, clôture totale uniquement, pas d’ordres en attente ni de modification de SL/TP.
- Pas de synchronisation de l’historique MT5 ni des swaps/commissions.
- Pas de chiffrement TLS (HTTP sur loopback) ni de multi-utilisateurs.
- Les positions ouvertes hors SILLAGE sont visibles via `/positions` et comptent dans le risk gate, mais SILLAGE ne les clôture pas.
