# Exécution Exness / MT5 — guide complet

Ce guide explique comment passer de la simulation papier à l’exécution réelle via **Exness MetaTrader 5**, sans clé API Exness, avec le pont local `bridge/mt5_bridge.py`.

> **Rappel important — 17 ans :** reste sur la **simulation papier** de SILLAGE et un **compte démo Exness**. Un compte réel Exness ne s’ouvre qu’à la majorité (18 ans) et après vérification **KYC**. SILLAGE n’aide pas à contourner l’âge, le KYC ou les conditions du broker. Le trading à effet de levier peut effacer un capital.

---

## 1. Pourquoi un pont local ?

Exness ne fournit pas de clé API retail simple pour MetaTrader 5. Pour exécuter un ordre depuis SILLAGE, on utilise donc le paquet Python officiel **`MetaTrader5`** (Windows uniquement), qui dialogue avec le terminal MT5 ouvert et connecté. SILLAGE ne parle jamais directement à MT5 : il appelle un petit serveur HTTP local, le **pont**, qui :

- écoute uniquement sur `127.0.0.1:8787` par défaut ;
- exige un **jeton partagé** dans l’en-tête `X-Sillage-Token` (ou `Authorization: Bearer …`) ;
- expose `/health`, `/account`, `/quote`, `/positions`, `/order`, `/close`.

Trois modes à ne pas confondre :

| Mode | Où ça tourne | Effet |
|---|---|---|
| **Simulation papier SILLAGE** | SILLAGE seul | Positions fictives, aucun pont, risk gate complet, hors session toléré avec avertissement |
| **Pont `--simulate`** | Pont seul, tous OS | Broker en mémoire : même API, mêmes contrôles, **aucun ordre réel** — sert à tester le parcours « réel » |
| **Pont MT5 réel** | Windows + terminal Exness MT5 ouvert et connecté | Les ordres partent réellement sur le compte **démo** ou **réel** connecté dans MT5 |

---

## 2. Compte Exness recommandé

| Paramètre | Valeur |
|---|---|
| Type de compte | **Exness Standard Cent** |
| Symbole | **`EURUSDm`** (suffixe `m` minuscule, sensible à la casse) |
| Levier | 1:500 |
| Devise | USD (ou USC sur certains comptes Standard Cent : le pont normalise en USD) |
| Capital de départ | 20 $ |
| Type | **Démo** pour commencer |

Pourquoi Standard Cent ? 1 lot = 1 000 unités et le pip vaut environ **0,10 $ par lot**, ce qui rend un risque de 1 % (0,20 $) exploitable avec des lots de 0,05 à 0,13 et des stops de 15–30 pips. Sur un compte Standard classique (1 lot = 100 000 units), le lot minimum de 0,01 équivaudrait à 0,10 $/pip, soit 1,70 $ de risque pour 17 pips : plus de 8 % du compte.

SILLAGE vérifie que la valeur de pip par lot renvoyée par le pont est bien comprise entre **0,085 et 0,115 $** avant tout ordre réel ; sinon il refuse l’ordre (« Sécurité compte »).

---

## 3. Installer et lancer le pont

### 3.1 Option A — tester sans MT5 (`--simulate`)

Fonctionne sur Linux, macOS et Windows. Aucun paquet supplémentaire au-delà de `requirements.txt`.

```bash
python3 bridge/mt5_bridge.py --simulate --token dev-token --port 8787
```

Le pont affiche l’URL, le jeton et reste ouvert. Laisse la fenêtre ouverte. `--sim-balance 20 --sim-price 1.07` permettent de régler le solde et le prix simulés.

### 3.2 Option B — pont MT5 réel (Windows)

Prérequis :

1. **Windows** (le paquet `MetaTrader5` n’existe pas sous Linux/macOS).
2. **Python 3.10+ 64 bits**, idéalement dans un venv.
3. **Terminal Exness MetaTrader 5** installé, ouvert et **connecté** à un compte (démo d’abord).
4. Le symbole **`EURUSDm`** visible dans Market Watch : clic droit sur Market Watch → *Afficher tous les symboles* → ajouter `EURUSDm`.
5. Le bouton **Algo Trading** activé dans la barre d’outils MT5 (le paquet Python a besoin que le terminal accepte les opérations).

Installation :

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
pip install MetaTrader5
```

Lancement :

```powershell
python bridge\mt5_bridge.py --symbol EURUSDm --port 8787 --token "un-jeton-long-et-aleatoire"
```

- Si tu omets `--token` (et la variable `SILLAGE_BRIDGE_TOKEN`), le pont **génère un jeton aléatoire** et l’affiche au démarrage : copie-le pour le saisir dans SILLAGE.
- Le pont s’attache au terminal MT5 local via `mt5.initialize()`. Garde le terminal Exness ouvert et connecté. Si plusieurs terminaux MT5 sont installés, ferme les autres ou utilise une seule installation pour éviter toute ambiguïté.
- L’option `--allow-remote` existe pour écouter au-delà de `127.0.0.1`, mais elle est **fortement déconseillée** : le pont donne accès au compte de trading.

---

## 4. Configurer SILLAGE

1. Lance SILLAGE : `python3 -m sillage` (ou `python -m sillage` sous Windows, `./run.sh` sous Linux/macOS) puis ouvre `http://127.0.0.1:8080`.
2. Va dans **Exécution** (ou **Réglages**) et renseigne :
   - **URL du pont** : `http://127.0.0.1:8787` (ou `http://localhost:8787`) ;
   - **Jeton** : `dev-token` en simulation, ou le jeton affiché par le pont réel ;
   - **Symbole MT5** : `EURUSDm` — respecte la casse.
3. Clique **Tester le pont**. Résultat attendu : « Pont MT5 opérationnel », solde, équité, valeur du pip (≈ 0,10 $), contrat (1 000), levier (500). En simulation : compte `SILLAGE Simulate`, solde 20 $.
4. Choisis le mode **Réel** (papier reste le défaut). Le jeton n’est jamais réaffiché par l’API ; laisse le champ vide pour conserver le jeton enregistré.
5. Retourne dans **Analyser**, obtiens un plan validé (`SELL`/`BUY`, score ≥ 55, risk gate 13/13), puis clique **Exécuter** en mode réel :
   - une modale demande de **cocher la confirmation** et de taper **`EXECUTER`** ;
   - l’ordre n’est envoyé qu’après ces deux gestes.
6. La position apparaît avec un ticket `L-<ticket MT5>` (ex. `L-100001`). La clôture se fait depuis SILLAGE (**Clôturer**) ou directement dans MT5.

### Équivalent API (débogage)

```bash
# Configurer le pont (la casse du symbole est préservée)
curl -s -X PUT http://127.0.0.1:8080/api/execution/settings \
  -H 'Content-Type: application/json' \
  -d '{"mode":"live","bridge_url":"http://127.0.0.1:8787","bridge_token":"dev-token","symbol":"EURUSDm"}'

# Tester le pont
curl -s -X POST http://127.0.0.1:8080/api/execution/test

# Exécuter un plan (remplace plan_... par l'identifiant affiché par l'analyse)
curl -s -X POST http://127.0.0.1:8080/api/execute \
  -H 'Content-Type: application/json' \
  -d '{"plan_id":"plan_...","confirm":true,"phrase":"EXECUTER"}'

# Clôturer une position
curl -s -X POST http://127.0.0.1:8080/api/positions/L-100001/close
```

---

## 5. Séquence exacte d’un ordre réel

Avant tout envoi, `_execute_live` vérifie dans cet ordre :

1. **Confirmation forte** : `confirm=true` et `phrase="EXECUTER"` → sinon **428**.
2. **Jeton** configuré → sinon **400**.
3. **Session** ouverte (07h–17h UTC, vendredi avant 15h) → sinon **409**.
4. **Santé du pont** (`GET /health`) : joignable et `mt5_connected=true` → sinon **503**.
5. **Compte, cotation, positions** (`/account`, `/quote`, `/positions?symbol=EURUSDm`) → erreur pont → **502**.
6. **Solde** > 0 → sinon **409**.
7. **Valeur du pip** dans 0,085–0,115 $/lot (Standard Cent) → sinon **409 « Sécurité compte »**.
8. **Prix courant** (ask pour BUY, bid pour SELL) : écart au prix du plan ≤ 50 % de la distance de stop → sinon **409 « Prix actuel trop éloigné »**.
9. **Risk gate 13/13** recalculé sur les données réelles : solde du compte, spread bid/ask réel, positions ouvertes lues sur MT5, limites du jour → sinon **409**.
10. **Envoi** `POST /order` avec symbole, sens, volume arrondi, SL, TP, commentaire `SILLAGE <plan_id>`, déviation 20.
11. **Réponse** : ticket MT5, prix d’exécution, volume ; SILLAGE crée la position locale `L-<ticket>` et marque le plan comme exécuté.
12. **Clôture** : `POST /close` avec le ticket MT5 ; SILLAGE enregistre le P&L et relit le solde réel.

Si une étape échoue, **aucun ordre n’est envoyé** et le motif est renvoyé précisément. La modale et l’interface affichent le détail des contrôles bloquants.

---

## 6. Garde-fous et refus fréquents

| Situation | Code | Message / effet |
|---|---|---|
| Case non cochée ou phrase ≠ `EXECUTER` | 428 | Confirmation forte requise |
| Jeton manquant | 400 | Jeton du pont MT5 manquant |
| Hors session (nuit, week-end, vendredi ≥ 15h UTC) | 409 | Ordre réel bloqué : hors session |
| Pont arrêté ou port fermé | 503 | Pont MT5 injoignable |
| Terminal fermé / non connecté | 503 | Terminal MT5 non connecté |
| Symbole introuvable | 502 | Ajoute `EURUSDm` dans Market Watch |
| Compte non Standard Cent | 409 | Sécurité compte : pip value détectée hors 0,085–0,115 $ |
| Prix trop loin du plan (> 50 % du SL) | 409 | Relance l’analyse sur une capture actuelle |
| Position déjà ouverte (locale ou sur MT5) | 409 | Une seule position à la fois / risk gate |
| 2 trades ou 2 pertes déjà aujourd’hui | 409 | Risk gate : limites journalières |
| Perte du jour ≥ 3 % | 409 | Risk gate : perte journalière |
| Spread trop large | 409 | Risk gate : spread maîtrisé |
| Lot calculé < 0,01 | 409 | Risk gate : lot minimum trop risqué |
| Plan `WAIT`, score < 55 ou non actionnable | 422 | Plan non exécutable |
| Plan inconnu | 404 | Plan introuvable ou expiré |
| Jeton refusé par le pont (401 pont) | 502/503 | Jeton refusé par le pont |
| Volume/stops refusés par MT5 (ex. `10016`) | 502 | Ordre refusé par MT5 : code + commentaire |
| Coupure réseau pendant l’envoi | 502/503 | À vérifier directement dans MT5 avant de réessayer |

---

## 7. Comptes Standard Cent et devise USC

Certains comptes Standard Cent Exness sont libellés en **USC** (cents). Le pont détecte `USC`, `USX`, `USDC` ou `CENT` et divise solde, équité, marge et P&L par 100 pour que SILLAGE raisonne en **USD**. La valeur du pip est normalisée de la même façon (≈ 0,10 $). La réponse `/account` expose `currency` (devise brute) et `normalized_currency: "USD"`.

---

## 8. Simulation papier vs réel

| Aspect | Papier | Réel (pont MT5) |
|---|---|---|
| Compte | Interne (20 $) | Compte MT5 connecté (démo recommandé) |
| Session hors 07h–17h UTC | Autorisée avec avertissement | Refusée |
| Prix d’entrée | Prix du plan | Prix marché du pont (ask/bid) |
| Dépassement SL/TP à l’ouverture | Résolution immédiate au SL ou TP | MT5 exécute selon le marché |
| Risk gate | 13 contrôles sur le plan | 13 contrôles recalculés sur données réelles |
| Confirmation | Case + `EXECUTER` uniquement en réel | Case + `EXECUTER` obligatoires |
| Ticket | `P-000001`… | `L-<ticket MT5>` |
| Clôture | Cours courant simulé | Ordre de clôture MT5 |
| Journal | Local, réinitialisable | Local, conservé même après reset papier |
| BE / trailing | Non automatisés (SL/TP fixes) | Non automatisés (SL/TP portés par MT5) |

---

## 9. Sécurité et bonnes pratiques

- **Ne laisse jamais le pont écouter hors de `127.0.0.1`**. Utilise un jeton long et aléatoire (`python -c "import secrets; print(secrets.token_urlsafe(32))"`).
- Le jeton est stocké localement dans `state.json` (permissions `0600`) et n’est jamais renvoyé par l’API de configuration ; dans l’interface, laisse le champ vide pour le conserver, ou efface-le explicitement.
- Le pont limite les requêtes à 32 Ko, refuse les JSON invalides, les volumes hors pas de lot, les stops/targets du mauvais côté ou trop proches, et vide le corps des requêtes non autorisées.
- Commence toujours par le **pont `--simulate`** pour valider le parcours dans l’interface, puis par un **compte démo Exness** avec un ordre minimum (0,01 lot) avant toute considération réelle.
- Vérifie systématiquement le ticket, le prix, le SL et le TP dans MT5 après l’envoi : SILLAGE reste un outil d’aide, pas une garantie d’exécution.
- Les positions ouvertes manuellement dans MT5 sur `EURUSDm` comptent dans le contrôle « une seule position à la fois » (le pont les lit), mais SILLAGE ne gère pas leur clôture tant qu’il ne les a pas ouvertes.

---

## 10. Dépannage

| Symptôme | Piste |
|---|---|
| « Pont MT5 injoignable » | Pont arrêté, mauvais port, ou URL erronée. Teste `curl http://127.0.0.1:8787/health` (réponse 401 sans jeton = pont vivant). |
| Test du pont : « Jeton refusé » | Le jeton dans SILLAGE diffère de celui du pont. Relance le pont avec le même `--token` ou recopie le jeton affiché. |
| « MetaTrader5 introuvable » | Tu es sous Linux/macOS ou le paquet n’est pas installé : `pip install MetaTrader5` sous Windows, ou utilise `--simulate`. |
| « Terminal MT5 non connecté » | Ouvre Exness MT5, connecte-toi au compte, vérifie la connexion serveur, puis relance le test. |
| « Symbole introuvable dans Market Watch » | Ajoute `EURUSDm` dans Market Watch (clic droit → Afficher tous les symboles). Vérifie la casse exacte. |
| « Sécurité compte » | Ton compte n’est pas Standard Cent (ou la devise/pip value diffère). N’utilise pas le mode réel sur un compte Standard classique avec un plan calibré pour 20 $. |
| « Plan non exécutable » | Le plan est en attente ou son score < 55 : refais une analyse. |
| « Prix actuel trop éloigné du plan » | Le marché a bougé : relance l’analyse sur une capture récente. |
| Ordre refusé code MT5 | Lis le code et le commentaire renvoyés (souvent volume, filling mode ou stops trop proches). |
| Le pont ne démarre pas (port occupé) | Change `--port 8788` et l’URL dans SILLAGE. |
| Le pont s’attache au mauvais terminal | Ferme les autres terminaux MT5 ; garde un seul terminal Exness ouvert. |

---

## 11. Limites connues

- Le pont réel n’est **pas testable sur Linux** : valide-le d’abord sur Windows avec un compte **démo**.
- Ordres **marché uniquement** (pas d’ordres limites/stop en attente), clôture totale uniquement (pas de clôture partielle), un seul compte MT5 à la fois.
- Pas de synchronisation de l’historique complet MT5 ni des swaps/commissions dans le journal local.
- Pas de gestion automatique BE/trailing en réel : le SL/TP initial est posé sur l’ordre ; ajuste-les dans MT5 si tu veux suivre la gestion du backtest.
- La lecture des positions MT5 se limite au symbole configuré dans SILLAGE.
- Le pont ne chiffre pas le trafic (HTTP local sur loopback) et n’a pas de gestion multi-utilisateurs : c’est un outil local personnel.

---

## 12. Aide-mémoire

```bash
# Pont de test (tous OS)
python3 bridge/mt5_bridge.py --simulate --token dev-token --port 8787

# Pont réel (Windows, terminal Exness ouvert et connecté)
pip install MetaTrader5
python bridge\mt5_bridge.py --symbol EURUSDm --token "<jeton>" --port 8787

# SILLAGE
python3 -m sillage --no-browser --port 8080

# Vérifier le pont
curl -s http://127.0.0.1:8787/health -H "X-Sillage-Token: dev-token"
curl -s "http://127.0.0.1:8787/account?symbol=EURUSDm" -H "X-Sillage-Token: dev-token"
```

Référence technique des routes et du format des réponses : [`bridge/README.md`](../bridge/README.md).
